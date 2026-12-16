@tool
extends EditorProperty
## Custom Inspector property editor for String/StringName properties holding a TextTable ID.
## Shows the immutable ID above and an inline source-locale editor below.
## Commits changes back to the category CSV on focus exit or Ctrl+Enter with Undo/Redo.

const TextFieldBinding := preload("res://addons/text_table/editor/text_field_binding.gd")

var undo_redo: EditorUndoRedoManager
var _id_label := Label.new()
var _editor := TextEdit.new()
var _updating := false


func _init() -> void:
	var box := VBoxContainer.new()
	_id_label.add_theme_color_override(&"font_color", Color(0.6, 0.65, 0.72))
	_id_label.clip_text = true
	_editor.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	_editor.scroll_fit_content_height = true
	_editor.custom_minimum_size.y = 32
	_editor.focus_exited.connect(_commit)
	_editor.gui_input.connect(_on_editor_gui_input)
	box.add_child(_id_label)
	box.add_child(_editor)
	add_child(box)
	add_focusable(_editor)
	set_bottom_editor(box)


func _update_property() -> void:
	var id := str(get_edited_object().get(get_edited_property()))
	_updating = true
	_id_label.text = id
	var csv_path := TextTable.file_path(TextTable.category_of(id))
	_id_label.tooltip_text = "Text Table ID (%s) — edits write back to %s" % [TextTableConfig.source_locale(), csv_path]
	var raw := TextTable.source_text(id)
	var resolved := TextTable.resolved(id)
	_editor.tooltip_text = ("Preview: " + resolved) if resolved != raw else "Press Ctrl+Enter or unfocus to save to CSV."
	if not _editor.has_focus():
		_editor.text = raw
	_updating = false


func _on_editor_gui_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and event.ctrl_pressed \
			and (event.keycode == KEY_ENTER or event.keycode == KEY_KP_ENTER):
		_commit()
		_editor.accept_event()


func _commit() -> void:
	if _updating:
		return
	var id := str(get_edited_object().get(get_edited_property()))
	if TextTable.source_text(id) == _editor.text:
		return
	TextFieldBinding.commit(undo_redo, id, id, _editor.text, "Edit text: %s" % id)
