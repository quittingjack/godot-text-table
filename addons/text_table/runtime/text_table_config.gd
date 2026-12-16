@tool
class_name TextTableConfig
extends RefCounted
## Configuration loader for Godot Text Table.
## Reads ProjectSettings "text_table/config_path" (default: res://localization/text_table.json)
## so Godot runtime, editor plugin, and Python CLI tools share one single source of truth.

const SETTING_CONFIG_PATH := "text_table/config_path"
const DEFAULT_CONFIG_PATH := "res://localization/text_table.json"

static var _loaded := false
static var _override_path := ""
static var _data: Dictionary = {}


static func defaults() -> Dictionary:
	return {
		"text_dir": "localization/text",
		"locales_dir": "localization/text/locales",
		"glossary_path": "localization/glossary.csv",
		"workbook_path": "tools/text_table/text_table.xlsx",
		"dialogue_dir": "",
		"source_locale": "en",
		"inline_locales": ["en"],
		"extra_locales": [],
		"extra_fallback_locale": "en",
		"locale_labels": {"en": "English"},
		"categories": {"ui": "UI"},
		"prefix_category": {"ui": "ui"},
		"reference_categories": [],
		"glossary_categories": [""],
		"glossary_skip_prefixes": ["dialogue."],
		"excluded_prefixes": [],
		"excluded_ids": [],
	}


static func config_path() -> String:
	if not _override_path.is_empty():
		return _override_path
	if ProjectSettings.has_setting(SETTING_CONFIG_PATH):
		var configured := str(ProjectSettings.get_setting(SETTING_CONFIG_PATH)).strip_edges()
		if not configured.is_empty():
			return configured
	return DEFAULT_CONFIG_PATH


## Override the config path programmatically (useful for isolated tests).
static func set_config_path(path: String) -> void:
	_override_path = path
	refresh()


static func refresh() -> void:
	_loaded = false
	_data = {}
	ensure_loaded()


static func ensure_loaded() -> void:
	if _loaded:
		return
	_data = defaults()
	var path := config_path()
	if FileAccess.file_exists(path):
		var raw := FileAccess.get_file_as_string(path)
		var parsed: Variant = JSON.parse_string(raw)
		if parsed is Dictionary:
			for key: String in parsed:
				_data[key] = parsed[key]
		else:
			push_error("TextTableConfig: Invalid JSON in %s" % path)
	_loaded = true


static func _res_path(raw: String) -> String:
	var cleaned := raw.strip_edges().replace("\\", "/")
	if cleaned.is_empty():
		return ""
	if cleaned.begins_with("res://") or cleaned.begins_with("user://") or cleaned.is_absolute_path():
		return cleaned.trim_suffix("/")
	return ("res://" + cleaned.trim_prefix("/")).trim_suffix("/")


static func text_dir() -> String:
	ensure_loaded()
	return _res_path(str(_data.get("text_dir", "localization/text")))


static func locales_dir() -> String:
	ensure_loaded()
	var explicit := str(_data.get("locales_dir", "")).strip_edges()
	if explicit.is_empty():
		return text_dir().path_join("locales")
	return _res_path(explicit)


static func glossary_path() -> String:
	ensure_loaded()
	return _res_path(str(_data.get("glossary_path", "localization/glossary.csv")))


static func workbook_path() -> String:
	ensure_loaded()
	return _res_path(str(_data.get("workbook_path", "tools/text_table/text_table.xlsx")))


static func source_locale() -> String:
	ensure_loaded()
	return str(_data.get("source_locale", "en"))


static func inline_locales() -> Array[String]:
	ensure_loaded()
	var result: Array[String] = []
	var raw: Variant = _data.get("inline_locales", [source_locale()])
	if raw is Array:
		for item in raw:
			var code := str(item).strip_edges()
			if not code.is_empty() and not result.has(code):
				result.append(code)
	if result.is_empty():
		result.append(source_locale())
	return result


static func extra_locales() -> Array[String]:
	ensure_loaded()
	var result: Array[String] = []
	var raw: Variant = _data.get("extra_locales", [])
	if raw is Array:
		for item in raw:
			var code := str(item).strip_edges()
			if not code.is_empty() and not result.has(code):
				result.append(code)
	return result


static func extra_fallback_locale() -> String:
	ensure_loaded()
	var fallback := str(_data.get("extra_fallback_locale", "")).strip_edges()
	return source_locale() if fallback.is_empty() else fallback


static func locale_labels() -> Dictionary:
	ensure_loaded()
	var raw: Variant = _data.get("locale_labels", {})
	return raw if raw is Dictionary else {}


static func categories() -> Dictionary:
	ensure_loaded()
	var raw: Variant = _data.get("categories", {})
	return raw if raw is Dictionary else {}


static func prefix_category() -> Dictionary:
	ensure_loaded()
	var raw: Variant = _data.get("prefix_category", {})
	return raw if raw is Dictionary else {}


static func header() -> Array[String]:
	var cols: Array[String] = ["id"]
	cols.append_array(inline_locales())
	cols.append("note")
	return cols


static func locale_header() -> Array[String]:
	return ["id", "source", "text"]


static func supported_locales() -> Array[Dictionary]:
	var labels := locale_labels()
	var result: Array[Dictionary] = []
	for code in inline_locales() + extra_locales():
		result.append({
			"code": code,
			"label": str(labels.get(code, code)),
		})
	return result
