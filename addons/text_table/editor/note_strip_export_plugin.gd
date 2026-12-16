@tool
extends EditorExportPlugin
## Strips the translator "note" column from TextTable CSVs during project export so internal
## notes never ship in exported .pck archives while source CSVs on disk stay untouched.

const NOTE_COLUMN := "note"


func _get_name() -> String:
	return "TextTableNoteStrip"


func _export_file(path: String, _type: String, _features: PackedStringArray) -> void:
	if path.get_extension() != "csv" or path.get_base_dir() != TextTableConfig.text_dir():
		return
	skip()
	add_file(path, strip_notes(path).to_utf8_buffer(), false)


## Returns CSV content with the "note" column cleared; all other columns and quoting are preserved.
static func strip_notes(path: String) -> String:
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null:
		return ""
	var header := file.get_csv_line()
	var note_index := header.find(NOTE_COLUMN)
	var lines: PackedStringArray = [_to_csv_line(header)]
	while not file.eof_reached():
		var fields := file.get_csv_line()
		if fields.size() == 1 and fields[0].is_empty():
			continue
		if note_index >= 0 and fields.size() == header.size():
			fields[note_index] = ""
		lines.append(_to_csv_line(fields))
	return "\n".join(lines) + "\n"


static func _to_csv_line(fields: PackedStringArray) -> String:
	var cells: PackedStringArray = []
	for field in fields:
		var needs_quotes := field.contains(",") or field.contains("\"") or field.contains("\n") or field.contains("\r")
		cells.append("\"%s\"" % field.replace("\"", "\"\"") if needs_quotes else field)
	return ",".join(cells)
