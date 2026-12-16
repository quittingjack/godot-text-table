@tool
class_name Loc
extends RefCounted
## Runtime localization facade for Godot Text Table.
##
## Usage:
##   Loc.text("ui.demo.title")
##   Loc.text("feedback.craft_success", {"player": "Alex", "count": 3, "item": Loc.text("item.iron_sword.name")})
##   Loc.apply_locale("es")

## Slot prefix for automatic input action lookup: <key_interact> resolves from InputMap.
const KEY_SLOT_PREFIX := "key_"

## Optional custom callable (action: String) -> String to override <key_*> lookup.
## Leave invalid/empty to use Godot's built-in InputMap automatically.
static var key_name_resolver: Callable = Callable()

static var _slot_regex: RegEx


## Translates a text table ID for the active locale and fills <slot> parameters from args.
## Strings that are not in the table pass through TranslationServer unchanged.
static func text(id: String, args: Dictionary = {}) -> String:
	if id.is_empty():
		return id
	TextTable.ensure_installed()
	var result := String(TranslationServer.translate(id))
	return fill(result, args) if not args.is_empty() or result.contains("<" + KEY_SLOT_PREFIX) else result


## Replaces <name> placeholders in template in a single pass (inserted values are never re-expanded).
## <key_action> placeholders fall back to key_name_resolver or InputMap when not provided in args.
static func fill(template: String, args: Dictionary) -> String:
	if not template.contains("<"):
		return template
	if _slot_regex == null:
		_slot_regex = RegEx.create_from_string("<([a-z][a-z0-9_]*)>")
	var result := ""
	var cursor := 0
	for m in _slot_regex.search_all(template):
		var key := m.get_string(1)
		result += template.substr(cursor, m.get_start() - cursor)
		if args.has(key):
			result += str(args[key])
		elif key.begins_with(KEY_SLOT_PREFIX):
			var action_label := _key_text(key.trim_prefix(KEY_SLOT_PREFIX))
			result += action_label if not action_label.is_empty() else m.get_string()
		else:
			result += m.get_string()
		cursor = m.get_end()
	return result + template.substr(cursor)


static func _key_text(action: String) -> String:
	if key_name_resolver.is_valid():
		return String(key_name_resolver.call(action))
	var action_name := StringName(action)
	if not InputMap.has_action(action_name):
		return ""
	var events := InputMap.action_get_events(action_name)
	if events.is_empty():
		return ""
	var label := events[0].as_text()
	# Strip trailing "(Physical)" suffix added by Godot for physical key events.
	return label.get_slice(" (", 0)


## Returns configured locales that currently have loaded translations: [{code, label}, ...].
static func available_locales() -> Array[Dictionary]:
	TextTable.ensure_loaded()
	var result: Array[Dictionary] = []
	for entry: Dictionary in TextTableConfig.supported_locales():
		if TextTable.has_locale(String(entry["code"])):
			result.append(entry)
	return result


## Finds the best index in available_locales() matching locale (exact match, then language prefix).
static func supported_locale_index(locale: String) -> int:
	var locales := available_locales()
	var normalized := locale.replace("-", "_")
	for index in locales.size():
		if String(locales[index]["code"]) == normalized:
			return index
	var prefix := normalized.get_slice("_", 0)
	for index in locales.size():
		if String(locales[index]["code"]).get_slice("_", 0) == prefix:
			return index
	return 0


## Returns the currently active TranslationServer locale.
static func current_locale() -> String:
	return TranslationServer.get_locale()


## Switches the active runtime locale immediately.
## Godot broadcasts NOTIFICATION_TRANSLATION_CHANGED to auto-translated controls,
## and TextTableBoot emits locale_changed for scripts that rebuild dynamic strings.
static func apply_locale(locale: String) -> void:
	if locale.is_empty():
		return
	TextTable.ensure_installed()
	TranslationServer.set_locale(locale)
	var tree := Engine.get_main_loop() as SceneTree
	if tree != null and tree.root != null:
		var boot := tree.root.get_node_or_null(^"TextTableBoot")
		if boot != null and boot.has_signal(&"locale_changed"):
			boot.emit_signal(&"locale_changed", locale)
