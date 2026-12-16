@tool
extends VBoxContainer
## Bottom dock for Godot Text Table: export CSVs to XLSX, check 3-way diff & validation,
## apply edits back to CSVs, validate CSVs on disk, reload into editor memory, or watch for saves.
## All spreadsheet I/O and validation live in tools/text_table/workbook.py (zero pip dependencies).

const SCRIPT := "res://tools/text_table/workbook.py"

var _thread: Thread
var _busy := false
var _job := ""
var _poll := 0.0
var _observed_hash := ""
var _pending_hash := ""
var _stable_elapsed := 0.0


func _ready() -> void:
	%Export.pressed.connect(func(): _start("export"))
	%Check.pressed.connect(func(): _start("check"))
	%Apply.pressed.connect(func(): _start("apply"))
	%Validate.pressed.connect(func(): _start("validate"))
	%Reload.pressed.connect(_reload_csvs)
	%Open.pressed.connect(_open_workbook)
	%Workbook.text_submitted.connect(func(_text): _reset_watch())
	%Workbook.focus_exited.connect(_reset_watch)
	%Python.focus_exited.connect(_save_preferences)
	%Watch.toggled.connect(func(_value): _reset_watch())

	var default_workbook := TextTableConfig.workbook_path()
	if Engine.is_editor_hint():
		var settings := EditorInterface.get_editor_settings()
		%Workbook.text = settings.get_project_metadata("text_table", "workbook", default_workbook)
		%Python.text = settings.get_project_metadata("text_table", "python", "")
		%Watch.button_pressed = settings.get_project_metadata("text_table", "watch", false)
	else:
		%Workbook.text = default_workbook
	_reset_watch()
	set_process(DisplayServer.get_name() != "headless")


func _book_path() -> String:
	return ProjectSettings.globalize_path(%Workbook.text.strip_edges())


func _save_preferences() -> void:
	if not Engine.is_editor_hint():
		return
	var settings := EditorInterface.get_editor_settings()
	settings.set_project_metadata("text_table", "workbook", %Workbook.text)
	settings.set_project_metadata("text_table", "python", %Python.text)
	settings.set_project_metadata("text_table", "watch", %Watch.button_pressed)


func _reset_watch() -> void:
	_save_preferences()
	_observed_hash = FileAccess.get_sha256(_book_path()) if FileAccess.file_exists(_book_path()) else ""
	_pending_hash = ""
	_stable_elapsed = 0.0


## File watcher: waits until the workbook SHA-256 stays stable for 1.0s before applying,
## avoiding partial reads while Excel or LibreOffice is still writing the file.
func _process(delta: float) -> void:
	if _busy or not %Watch.button_pressed:
		return
	_poll += delta
	if _poll < 0.5:
		return
	var elapsed := _poll
	_poll = 0.0
	if not FileAccess.file_exists(_book_path()):
		return
	var fingerprint := FileAccess.get_sha256(_book_path())
	if fingerprint == "" or fingerprint == _observed_hash:
		_pending_hash = ""
		return
	if fingerprint != _pending_hash:
		_pending_hash = fingerprint
		_stable_elapsed = 0.0
		return
	_stable_elapsed += elapsed
	if _stable_elapsed >= 1.0:
		_observed_hash = fingerprint
		_start("apply")


func _open_workbook() -> void:
	if not FileAccess.file_exists(_book_path()):
		%Result.text = "No workbook found at:\n%s\nClick \"Export XLSX\" first." % _book_path()
		return
	OS.shell_open(_book_path())


func _reload_csvs() -> void:
	TextTable.refresh()
	var row_count := TextTable.rows().size()
	var locales: Array[String] = []
	for entry in Loc.available_locales():
		locales.append(String(entry["code"]))
	%Result.text = "Reloaded %d text rows from %s.\nActive locales: %s" % [
		row_count, TextTableConfig.text_dir(), ", ".join(locales)]


func _python() -> String:
	var explicit: String = %Python.text.strip_edges()
	if explicit != "":
		return explicit
	var configured := OS.get_environment("TEXT_TABLE_PYTHON")
	if configured != "":
		return configured
	return "python" if OS.has_feature("windows") else "python3"


func _start(action: String) -> void:
	if _busy:
		return
	if action in ["check", "apply"] and not FileAccess.file_exists(_book_path()):
		%Result.text = "Workbook not found:\n%s\nClick \"Export XLSX\" first." % _book_path()
		return
	_job = action
	_set_busy(true)
	%Result.text = "Running '%s'..." % action
	var arguments := PackedStringArray([
		ProjectSettings.globalize_path(SCRIPT),
		action,
		"--config",
		ProjectSettings.globalize_path(TextTableConfig.config_path()),
	])
	if action in ["export", "check", "apply"]:
		arguments.append("--workbook")
		arguments.append(_book_path())
	if action == "export":
		arguments.append("--overwrite")
	_thread = Thread.new()
	var error := _thread.start(_worker.bind(_python(), arguments))
	if error != OK:
		_thread = null
		_finish("Failed to start background worker: %s" % error_string(error))


func _worker(executable: String, arguments: PackedStringArray) -> void:
	var output: Array = []
	var code := OS.execute(executable, arguments, output, true, false)
	_worker_finished.call_deferred(code, "\n".join(output))


func _worker_finished(code: int, output: String) -> void:
	_thread.wait_to_finish()
	_thread = null
	if _job == "apply" and code == 0:
		_observed_hash = FileAccess.get_sha256(_book_path())
		TextTable.refresh()
		if Engine.is_editor_hint():
			EditorInterface.get_resource_filesystem().scan()
	elif _job == "export" and code == 0:
		_reset_watch()
	var cleaned := output.strip_edges()
	if cleaned.is_empty():
		cleaned = "Finished '%s' (exit code %d)." % [_job, code]
	_finish(cleaned)


func _finish(message: String) -> void:
	%Result.text = message
	_set_busy(false)


func _set_busy(value: bool) -> void:
	_busy = value
	for button in [%Export, %Check, %Apply, %Validate, %Reload]:
		button.disabled = value
	%Workbook.editable = not value
	%Python.editable = not value


func _exit_tree() -> void:
	if _thread != null:
		_thread.wait_to_finish()
		_thread = null
