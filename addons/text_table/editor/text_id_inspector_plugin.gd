@tool
extends EditorInspectorPlugin
## Replaces any Inspector String/StringName field whose value is a known TextTable ID
## with an inline ID + source-text editor that writes directly back to the CSV table.

const TextIdProperty := preload("res://addons/text_table/editor/text_id_property.gd")

var undo_redo: EditorUndoRedoManager


func _can_handle(_object: Object) -> bool:
	return true


func _parse_property(object: Object, type: Variant.Type, name: String, _hint_type: PropertyHint,
		_hint_string: String, _usage_flags: int, _wide: bool) -> bool:
	if type != TYPE_STRING and type != TYPE_STRING_NAME:
		return false
	var value := str(object.get(name))
	if value.is_empty() or not TextTable.has(value):
		return false
	var editor := TextIdProperty.new()
	editor.undo_redo = undo_redo
	add_property_editor(name, editor)
	return true
