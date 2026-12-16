@tool
class_name TextTableTranslation
extends Translation
## TranslationServer adapter for a single locale backed by TextTable.
## Messages are lazily resolved on first lookup so projects with many locales
## pay zero startup cost for unused languages.

var _table: Dictionary = {}
var _built := false


## Clears the resolved message cache so subsequent lookups reflect updated rows.
func invalidate() -> void:
	_built = false


func _get_message(src_message: StringName, _context: StringName) -> StringName:
	return StringName(_messages().get(src_message, ""))


func _get_plural_message(src_message: StringName, _src_plural_message: StringName, _n: int,
		_context: StringName) -> StringName:
	return StringName(_messages().get(src_message, ""))


func _messages() -> Dictionary:
	if not _built:
		_table = TextTable.resolved_messages(locale)
		_built = true
	return _table
