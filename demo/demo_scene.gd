extends Control
## Interactive demo scene for Godot Text Table.
## Demonstrates native .tscn auto-translation, {id} cross-references, whole-sentence fallback,
## <slot> parameter interpolation, <key_*> InputMap resolution, and live locale switching.

const DEMO_ITEMS: Array[String] = [
	"item.iron_sword.name",
	"item.healing_potion.name",
	"item.oak_shield.name",
]

var _locales: Array[Dictionary] = []
var _locale_buttons: Dictionary = {}
var _craft_count := 0
var _capture_path := ""


func _ready() -> void:
	TextTable.ensure_installed()
	_parse_user_args()
	_build_locale_controls()
	_populate_item_options()

	%LocaleOption.item_selected.connect(_on_locale_option_selected)
	%PlayerName.text_changed.connect(func(_t: String): _refresh_dynamic_ui())
	%ItemOption.item_selected.connect(func(_idx: int): _refresh_dynamic_ui())
	%QuantitySpin.value_changed.connect(func(_v: float): _refresh_dynamic_ui())
	%CraftButton.pressed.connect(_on_craft_pressed)
	%InspectButton.pressed.connect(_on_inspect_pressed)
	%ReloadButton.pressed.connect(_on_reload_pressed)

	var boot := get_node_or_null(^"/root/TextTableBoot")
	if boot != null and boot.has_signal(&"locale_changed"):
		boot.locale_changed.connect(func(_loc: String): _refresh_all())

	var initial := Loc.current_locale()
	if initial.is_empty() or not TextTable.has_locale(initial):
		initial = TextTableConfig.source_locale()
	Loc.apply_locale(initial)
	_refresh_all()

	if not _capture_path.is_empty():
		_capture_and_quit.call_deferred()


func _parse_user_args() -> void:
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--locale="):
			var loc := arg.trim_prefix("--locale=").strip_edges()
			if not loc.is_empty():
				Loc.apply_locale(loc)
		elif arg.begins_with("--capture="):
			_capture_path = arg.trim_prefix("--capture=").strip_edges()


func _build_locale_controls() -> void:
	_locales = Loc.available_locales()
	%LocaleOption.clear()
	for child in %LocaleButtons.get_children():
		child.queue_free()
	_locale_buttons.clear()

	for entry in _locales:
		var code := String(entry["code"])
		var label := String(entry["label"])
		%LocaleOption.add_item("%s (%s)" % [label, code])
		var btn := Button.new()
		btn.text = label
		btn.toggle_mode = true
		btn.tooltip_text = "Switch locale to %s" % code
		btn.pressed.connect(func(): switch_locale(code))
		%LocaleButtons.add_child(btn)
		_locale_buttons[code] = btn


func _populate_item_options() -> void:
	var selected: int = maxi(0, %ItemOption.selected)
	%ItemOption.clear()
	for item_id in DEMO_ITEMS:
		%ItemOption.add_item(Loc.text(item_id))
	%ItemOption.select(mini(selected, DEMO_ITEMS.size() - 1))


func switch_locale(locale: String) -> void:
	Loc.apply_locale(locale)
	_refresh_all()


func _on_locale_option_selected(index: int) -> void:
	if index >= 0 and index < _locales.size():
		switch_locale(String(_locales[index]["code"]))


func _on_craft_pressed() -> void:
	_craft_count += 1
	_refresh_dynamic_ui()


func _on_inspect_pressed() -> void:
	var item_id := _selected_item_id()
	var desc_id := item_id.replace(".name", ".description")
	%ActionFeedback.text = "%s: %s" % [Loc.text(item_id), Loc.text(desc_id)]


func _on_reload_pressed() -> void:
	TextTable.refresh()
	_build_locale_controls()
	_refresh_all()
	%ActionFeedback.text = "Reloaded %d CSV rows from %s." % [TextTable.rows().size(), TextTableConfig.text_dir()]


func _selected_item_id() -> String:
	var idx: int = clampi(%ItemOption.selected, 0, DEMO_ITEMS.size() - 1)
	return DEMO_ITEMS[idx]


func _refresh_all() -> void:
	var active := Loc.current_locale()
	var idx := Loc.supported_locale_index(active)
	if idx >= 0 and idx < %LocaleOption.item_count:
		%LocaleOption.select(idx)
	for code: String in _locale_buttons:
		var btn: Button = _locale_buttons[code]
		btn.set_pressed_no_signal(code == active)
	_populate_item_options()
	_refresh_dynamic_ui()


func _refresh_dynamic_ui() -> void:
	var active := Loc.current_locale()
	var player := String(%PlayerName.text).strip_edges()
	if player.is_empty():
		player = "Alex"
	var item_id := _selected_item_id()
	var qty := int(%QuantitySpin.value)

	# Auto-translate inspector summary
	%StaticIdsLabel.text = "IDs: ui.demo.action_craft -> \"%s\"  |  ui.demo.action_inspect -> \"%s\"" % [
		Loc.text("ui.demo.action_craft"), Loc.text("ui.demo.action_inspect")]

	# {id} cross-reference preview
	var raw_desc := TextTable.raw_text("item.iron_sword.description", active)
	if raw_desc.is_empty():
		raw_desc = TextTable.source_text("item.iron_sword.description")
	%RefRawLabel.text = "Raw (item.iron_sword.description):  %s" % raw_desc
	%RefResolvedLabel.text = "Resolved:  %s" % Loc.text("item.iron_sword.description")

	# Whole-sentence fallback preview
	%FallbackRawLabel.text = "Raw (ui.demo.fallback_demo, blank in non-%s):  %s" % [
		TextTableConfig.source_locale(), TextTable.source_text("ui.demo.fallback_demo")]
	%FallbackResolvedLabel.text = "Resolved in '%s':  %s" % [active, Loc.text("ui.demo.fallback_demo")]

	# Runtime <slot> and <key_*> interpolation
	%CraftResultLabel.text = Loc.text("feedback.craft_success", {
		"player": player,
		"count": qty,
		"item": Loc.text(item_id),
	})
	%InteractHintLabel.text = Loc.text("feedback.interact_hint", {
		"npc": Loc.text("npc.blacksmith.name"),
	})
	%CreditsLabel.text = Loc.text("feedback.insufficient_credits", {
		"amount": qty * 25,
	})
	if _craft_count > 0:
		%ActionFeedback.text = "Crafted %d time(s): %s" % [_craft_count, %CraftResultLabel.text]
	elif %ActionFeedback.text.is_empty():
		var desc_id := item_id.replace(".name", ".description")
		%ActionFeedback.text = "%s: %s" % [Loc.text(item_id), Loc.text(desc_id)]

	# Dialogue preview
	%DialogueSpeakerLabel.text = "%s (%s)" % [Loc.text("npc.blacksmith.speaker"), Loc.text("npc.blacksmith.name")]
	%DialogueLineLabel.text = "\"%s\"" % Loc.text("dialogue.blacksmith.greeting.1")
	%DialogueChoicesLabel.text = "1. %s\n2. %s" % [
		Loc.text("dialogue.blacksmith.greeting.2"),
		Loc.text("dialogue.blacksmith.greeting.3"),
	]

	# Footer status
	var extras := ", ".join(TextTable.extra_locales())
	%StatusLabel.text = "Loaded %d rows from %s  |  Active locale: %s  |  Inline: %s  |  Extra: %s" % [
		TextTable.rows().size(),
		TextTableConfig.text_dir(),
		active,
		", ".join(TextTableConfig.inline_locales()),
		extras if not extras.is_empty() else "(none)",
	]


func _capture_and_quit() -> void:
	for _i in range(4):
		await RenderingServer.frame_post_draw
	var img := get_viewport().get_texture().get_image()
	if img != null:
		var abs_path := ProjectSettings.globalize_path(_capture_path) if _capture_path.begins_with("res://") else _capture_path
		DirAccess.make_dir_recursive_absolute(abs_path.get_base_dir())
		var err := img.save_png(abs_path)
		if err == OK:
			print("Saved demo screenshot: %s (%dx%d)" % [abs_path, img.get_width(), img.get_height()])
		else:
			push_error("Failed to save screenshot to %s: %s" % [abs_path, error_string(err)])
	get_tree().quit(0)
