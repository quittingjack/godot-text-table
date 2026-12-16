@tool
extends RefCounted
## Helper binding custom editor text fields to TextTable rows.
## Resources store stable text IDs while editor fields display and edit the source-locale text.
## Edits write straight back to the category CSV with full EditorUndoRedoManager support.


## Returns raw source text (keeping {id} references intact) for editable fields,
## or the original value unchanged if it is not a TextTable ID.
static func display(value: Variant) -> String:
	var text := str(value)
	return TextTable.source_text(text) if TextTable.has(text) else text


## Returns resolved source text ({id} references expanded) for read-only labels/lists/search.
static func preview(value: Variant) -> String:
	var text := str(value)
	return TextTable.resolved(text) if TextTable.has(text) else text


## Formats a list/dropdown entry as "<resolved text> [<resource_id>]".
static func label(value: Variant, resource_id: Variant) -> String:
	return "%s [%s]" % [preview(value), resource_id]


## Writes new_text to the TextTable row (reusing current_value if it is an existing ID,
## otherwise creating id_hint). Returns the ID to store on the resource.
static func commit(undo_redo: EditorUndoRedoManager, current_value: Variant, id_hint: String, new_text: String,
		action_label: String, context: Object = null) -> String:
	var current := str(current_value)
	var id := current if TextTable.has(current) else id_hint
	if TextTable.has(id) and TextTable.source_text(id) == new_text:
		return id
	var existed := TextTable.has(id)
	var before := TextTable.source_text(id) if existed else ""
	if undo_redo == null:
		TextTable.set_text(id, new_text)
		return id
	undo_redo.create_action(action_label, UndoRedo.MERGE_DISABLE, context)
	undo_redo.add_do_method(TextTable, &"set_text", id, new_text)
	if existed:
		undo_redo.add_undo_method(TextTable, &"set_text", id, before)
	else:
		undo_redo.add_undo_method(TextTable, &"remove_text", id)
	undo_redo.commit_action()
	return id
