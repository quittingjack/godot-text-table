@tool
class_name TextTable
extends RefCounted
## CSV-first localization text table backed by TranslationServer.
##
## Category CSVs (e.g. localization/text/ui.csv) hold inline locales + translator notes
## (id,<inline_locales...>,note). Extra per-language CSVs (localization/text/locales/<lang>.csv)
## hold id,source,text.
##
## Features:
## - {id} cross-references expand recursively per locale with cycle protection.
## - Missing translations fall back whole-sentence (including references) so two languages
##   never mix mid-sentence.
## - Registers a TextTableTranslation per loaded locale so Godot's native auto-translate
##   (.tscn Labels, Buttons, tooltips) and Loc.text() share the exact same table.

const MAX_REFERENCE_DEPTH := 8
const KEEP_IMPORT := "[remap]\n\nimporter=\"keep\"\n"

static var _rows: Dictionary = {}
static var _installed: Array[Translation] = []
static var _loaded := false
static var _extra_loaded: Array[String] = []
static var _closed := false
static var _id_regex: RegEx
static var _reference_regex: RegEx


## Returns true if value matches a valid dot-separated text ID (e.g. "item.iron_sword.name").
static func is_text_id(value: String) -> bool:
	return _id_pattern().search(value) != null


## Loads CSVs and registers translations once. Safe to call repeatedly.
## After uninstall() during shutdown, will not re-register on late tree exits.
static func ensure_installed() -> void:
	if not _loaded and not _closed:
		install()


## Reloads all CSV tables from disk and replaces registered TranslationServer objects.
static func install() -> void:
	_closed = false
	TextTableConfig.refresh()
	_rows = load_rows()
	_loaded = true
	if _rows.is_empty():
		push_error("TextTable: No rows loaded from %s; UI will display raw text IDs." % TextTableConfig.text_dir())
	for translation in _installed:
		TranslationServer.remove_translation(translation)
	_installed.clear()
	for locale in TextTableConfig.inline_locales() + _extra_loaded:
		var translation := TextTableTranslation.new()
		translation.locale = locale
		TranslationServer.add_translation(translation)
		_installed.append(translation)


## Reloads CSVs from disk; refreshes TranslationServer if already installed.
## Named refresh() (not reload()) to avoid shadowing GDScript's built-in Script.reload().
static func refresh() -> void:
	if _installed.is_empty():
		TextTableConfig.refresh()
		_rows = load_rows()
		_loaded = true
	else:
		install()


## Temporarily fills missing translations for a locale in memory without writing to disk.
## Returns the number of rows patched.
static func override_missing(locale: String, texts: Dictionary) -> int:
	ensure_loaded()
	var count := 0
	for id: String in texts:
		if _rows.has(id) and String(_rows[id].get(locale, "")).is_empty():
			_rows[id][locale] = String(texts[id])
			count += 1
	if count > 0:
		for translation in _installed:
			(translation as TextTableTranslation).invalidate()
	return count


## Sets a text value for id and writes the category CSV back to disk.
## Creates a new row if id does not exist yet. Defaults to the configured source locale.
static func set_text(id: String, text: String, locale: String = "") -> Error:
	ensure_loaded()
	var target_locale := TextTableConfig.source_locale() if locale.is_empty() else locale
	var category := category_of(id)
	if category.is_empty() or not is_text_id(id):
		push_error("TextTable: Invalid ID format or unregistered prefix: %s" % id)
		return ERR_INVALID_PARAMETER
	var row: Dictionary = _rows.get(id, _empty_row(category))
	row[target_locale] = text
	_rows[id] = row
	return _save_category(category)


## Removes a row by id and updates its category CSV (used by editor undo).
static func remove_text(id: String) -> Error:
	ensure_loaded()
	if not _rows.has(id):
		return OK
	var category := String(_rows[id].category)
	_rows.erase(id)
	return _save_category(category)


static func _empty_row(category: String) -> Dictionary:
	var row := {"note": "", "category": category}
	for loc in TextTableConfig.inline_locales():
		row[loc] = ""
	return row


static func _save_category(category: String) -> Error:
	var path := file_path(category)
	var dir_path := path.get_base_dir()
	DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(dir_path))
	var file := FileAccess.open(path, FileAccess.WRITE)
	if file == null:
		return FileAccess.get_open_error()
	file.store_string(serialize(category))
	file.close()
	var import_path := path + ".import"
	if not FileAccess.file_exists(import_path):
		var imp := FileAccess.open(import_path, FileAccess.WRITE)
		if imp != null:
			imp.store_string(KEEP_IMPORT)
			imp.close()
	if not _installed.is_empty():
		install()
	return OK


## Serializes a category to canonical CSV format (sorted by id, LF endings, minimal RFC 4180 quoting).
static func serialize(category: String) -> String:
	ensure_loaded()
	var header := TextTableConfig.header()
	var ids: Array[String] = []
	for id: String in _rows:
		if String(_rows[id].category) == category:
			ids.append(id)
	ids.sort()
	var lines := PackedStringArray([",".join(header)])
	for id in ids:
		var fields := PackedStringArray()
		for column: String in header:
			fields.append(_csv_field(id if column == "id" else String(_rows[id].get(column, ""))))
		lines.append(",".join(fields))
	return "\n".join(lines) + "\n"


static func _csv_field(value: String) -> String:
	if value.contains(",") or value.contains("\"") or value.contains("\n") or value.contains("\r"):
		return "\"%s\"" % value.replace("\"", "\"\"")
	return value


## Unregisters all GDScript Translation objects before engine/plugin shutdown.
static func uninstall() -> void:
	for translation in _installed:
		TranslationServer.remove_translation(translation)
	_installed.clear()
	_closed = true


## Returns all loaded rows keyed by text ID.
static func rows() -> Dictionary:
	ensure_loaded()
	return _rows


static func ensure_loaded() -> void:
	if not _loaded:
		_rows = load_rows()
		_loaded = true


static func has(id: String) -> bool:
	return rows().has(id)


## Raw source-locale text (with {id} references unexpanded); used for editing.
static func source_text(id: String) -> String:
	var row: Dictionary = rows().get(id, {})
	return String(row.get(TextTableConfig.source_locale(), ""))


## Raw text for any specific locale without fallback or reference expansion.
static func raw_text(id: String, locale: String = "") -> String:
	var target := TextTableConfig.source_locale() if locale.is_empty() else locale
	var row: Dictionary = rows().get(id, {})
	return String(row.get(target, ""))


## Returns resolved text for id in locale with {id} references expanded and whole-sentence fallback.
static func resolved(id: String, locale: String = "") -> String:
	var target := TextTableConfig.source_locale() if locale.is_empty() else locale
	return _resolve(id, target, 0, {})


## Returns true if locale is either an inline locale or a loaded extra locale file.
static func has_locale(locale: String) -> bool:
	ensure_loaded()
	return TextTableConfig.inline_locales().has(locale) or _extra_loaded.has(locale)


## Returns extra locales whose CSV files were found and contained at least one valid row.
static func extra_locales() -> Array[String]:
	ensure_loaded()
	return _extra_loaded.duplicate()


static func locale_file_path(locale: String) -> String:
	return "%s/%s.csv" % [TextTableConfig.locales_dir(), locale]


static func category_of(id: String) -> String:
	var prefix := id.get_slice(".", 0)
	var mapping := TextTableConfig.prefix_category()
	if mapping.has(prefix):
		return String(mapping[prefix])
	if TextTableConfig.categories().has(prefix):
		return prefix
	return ""


static func file_path(category: String) -> String:
	return "%s/%s.csv" % [TextTableConfig.text_dir(), category]


static func load_rows() -> Dictionary:
	var result := {}
	var header := TextTableConfig.header()
	var categories := TextTableConfig.categories()
	var category_names: Array[String] = []
	for category: String in categories:
		category_names.append(category)
	if category_names.is_empty():
		for filename in ResourceLoader.list_directory(TextTableConfig.text_dir()):
			if filename.ends_with(".csv"):
				category_names.append(filename.get_basename())
		category_names.sort()

	for category in category_names:
		var path := file_path(category)
		if not FileAccess.file_exists(path):
			continue
		var file := FileAccess.open(path, FileAccess.READ)
		if file == null:
			push_error("TextTable: Failed to open %s" % path)
			continue
		var file_header := file.get_csv_line()
		if file_header != PackedStringArray(header):
			push_error("TextTable: Header mismatch in %s (expected %s, got %s)" % [
				path, ",".join(header), ",".join(file_header)])
			continue
		while not file.eof_reached():
			var fields := file.get_csv_line()
			if fields.size() == 1 and fields[0].is_empty():
				continue
			if fields.size() != header.size():
				push_error("TextTable: Column count mismatch in %s: %s" % [path, ",".join(fields)])
				continue
			var entry := {"category": category}
			for i in range(1, header.size()):
				entry[header[i]] = fields[i]
			result[fields[0]] = entry

	_extra_loaded = []
	for locale in TextTableConfig.extra_locales():
		if _load_locale_file(locale, result) > 0:
			_extra_loaded.append(locale)
	return result


static func _load_locale_file(locale: String, rows_by_id: Dictionary) -> int:
	var path := locale_file_path(locale)
	if not FileAccess.file_exists(path):
		return 0
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null:
		push_error("TextTable: Failed to open locale file %s" % path)
		return 0
	var expected_header := TextTableConfig.locale_header()
	var header := file.get_csv_line()
	if header != PackedStringArray(expected_header):
		push_error("TextTable: Locale header mismatch in %s (expected %s, got %s)" % [
			path, ",".join(expected_header), ",".join(header)])
		return 0
	var count := 0
	while not file.eof_reached():
		var fields := file.get_csv_line()
		if fields.size() == 1 and fields[0].is_empty():
			continue
		if fields.size() != expected_header.size():
			push_error("TextTable: Locale column count mismatch in %s: %s" % [path, ",".join(fields)])
			continue
		if rows_by_id.has(fields[0]) and not fields[2].is_empty():
			rows_by_id[fields[0]][locale] = fields[2]
			count += 1
	return count


## Returns a Dictionary of StringName(id) -> resolved string for the given locale.
static func resolved_messages(locale: String) -> Dictionary:
	var messages := {}
	for id: String in rows():
		messages[StringName(id)] = resolved(id, locale)
	return messages


## Returns all {id} reference IDs embedded in text in order of appearance.
static func references(text: String) -> PackedStringArray:
	var result := PackedStringArray()
	for m in _reference_pattern().search_all(text):
		result.append(m.get_string(1))
	return result


static func _resolve(id: String, locale: String, depth: int, visiting: Dictionary) -> String:
	ensure_loaded()
	if not _rows.has(id):
		return id
	var source_loc := TextTableConfig.source_locale()
	var row: Dictionary = _rows[id]
	if locale != source_loc and String(row.get(locale, "")).is_empty():
		var fallback := TextTableConfig.extra_fallback_locale() if TextTableConfig.extra_locales().has(locale) else source_loc
		locale = fallback if not String(row.get(fallback, "")).is_empty() else source_loc
	var text := String(row.get(locale, ""))
	if depth >= MAX_REFERENCE_DEPTH or visiting.has(id) or not text.contains("{"):
		return text
	visiting[id] = true
	var result := ""
	var cursor := 0
	for m in _reference_pattern().search_all(text):
		var ref := m.get_string(1)
		result += text.substr(cursor, m.get_start() - cursor)
		result += _resolve(ref, locale, depth + 1, visiting) if _rows.has(ref) and not visiting.has(ref) else m.get_string()
		cursor = m.get_end()
	result += text.substr(cursor)
	visiting.erase(id)
	return result


static func _id_pattern() -> RegEx:
	if _id_regex == null:
		_id_regex = RegEx.create_from_string("^[a-z][a-z0-9_]*(?:\\.[a-z0-9_]+)+$")
	return _id_regex


static func _reference_pattern() -> RegEx:
	if _reference_regex == null:
		_reference_regex = RegEx.create_from_string("\\{([a-z][a-z0-9_]*(?:\\.[a-z0-9_]+)+)\\}")
	return _reference_regex
