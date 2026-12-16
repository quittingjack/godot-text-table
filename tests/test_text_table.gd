extends Node
## Automated headless test runner for Godot Text Table.
## Run with:
##   godot --headless --path . res://tests/test_text_table.tscn --quit-after 600

const NoteStripExportPlugin := preload("res://addons/text_table/editor/note_strip_export_plugin.gd")
const DemoScene := preload("res://demo/demo_scene.tscn")

var _passed := 0
var _failed := 0


func _ready() -> void:
	_run_all()
	print("========================================")
	print("Godot Text Table Tests: %d passed, %d failed" % [_passed, _failed])
	print("========================================")
	get_tree().quit.call_deferred(0 if _failed == 0 else 1)


func _check(condition: bool, label: String) -> void:
	if condition:
		_passed += 1
		print("[PASS] %s" % label)
	else:
		_failed += 1
		push_error("[FAIL] %s" % label)


func _run_all() -> void:
	_test_boot_and_config()
	_test_canonical_csv_and_imports()
	_test_reference_resolution_and_fallback()
	_test_interpolation_and_key_slots()
	_test_live_locale_switching_and_auto_translate()
	_test_override_missing()
	_test_set_and_remove_in_isolated_dir()
	_test_note_strip_export_plugin()
	_test_demo_scene_smoke()


func _test_boot_and_config() -> void:
	var boot := get_node_or_null(^"/root/TextTableBoot")
	_check(boot != null, "TextTableBoot autoload is active")
	TextTable.install()
	_check(TextTableConfig.source_locale() == "en", "Config source_locale is 'en'")
	_check(TextTableConfig.inline_locales() == ["en", "es", "fr"], "Config inline_locales loaded")
	_check(TextTableConfig.extra_locales() == ["de", "pt_BR"], "Config extra_locales loaded")
	_check(TextTable.rows().size() >= 25, "Loaded %d text rows from sample tables" % TextTable.rows().size())
	_check(TextTable.extra_locales() == ["de", "pt_BR"], "Extra locale CSV files loaded (de, pt_BR)")
	_check(Loc.available_locales().size() == 5, "Five locales available in Loc.available_locales()")


func _test_canonical_csv_and_imports() -> void:
	for category: String in TextTableConfig.categories():
		var path := TextTable.file_path(category)
		_check(FileAccess.file_exists(path), "Category CSV exists: %s" % path)
		var disk := FileAccess.get_file_as_string(path)
		_check(disk == TextTable.serialize(category), "Canonical CSV round-trip matches disk: %s" % path)
		var imp := FileAccess.get_file_as_string(path + ".import")
		_check(imp.contains('importer="keep"'), "Category CSV has importer=\"keep\": %s.import" % path)
	for locale in TextTableConfig.extra_locales():
		var path := TextTable.locale_file_path(locale)
		var imp := FileAccess.get_file_as_string(path + ".import")
		_check(imp.contains('importer="keep"'), "Extra locale CSV has importer=\"keep\": %s.import" % path)


func _test_reference_resolution_and_fallback() -> void:
	_check(
		TextTable.resolved("item.iron_sword.description", "en") == "A balanced blade forged by Master Rowan.",
		"{id} resolves in source locale (en)"
	)
	_check(
		TextTable.resolved("item.iron_sword.description", "es") == "Una hoja equilibrada forjada por Maestro Rowan.",
		"{id} resolves in inline locale (es)"
	)
	_check(
		TextTable.resolved("item.iron_sword.description", "de") == "Eine ausgewogene Klinge geschmiedet von Meister Rowan.",
		"{id} resolves in extra locale (de)"
	)
	_check(
		TextTable.resolved("dialogue.blacksmith.greeting.1", "pt_BR")
		== "Bem-vindo à minha Forja, viajante! Procurando uma boa Espada de ferro?",
		"Multiple {id} references resolve in extra locale (pt_BR)"
	)
	# Whole-sentence fallback: ui.demo.fallback_demo is intentionally blank outside en
	var expected_fallback := "Untranslated notice: bring the Iron Sword to Master Rowan."
	for loc in ["es", "fr", "de", "pt_BR"]:
		_check(
			TextTable.resolved("ui.demo.fallback_demo", loc) == expected_fallback,
			"Whole-sentence fallback preserves English references for '%s'" % loc
		)


func _test_interpolation_and_key_slots() -> void:
	Loc.apply_locale("en")
	var crafted := Loc.text("feedback.craft_success", {
		"player": "Alex",
		"count": 3,
		"item": Loc.text("item.iron_sword.name"),
	})
	_check(crafted == "Alex crafted 3 x Iron Sword at the Workbench!", "Loc.text fills <slot> parameters")

	# Single-pass safety: value containing <item> must NOT be expanded again
	var safe := Loc.fill("<player> found <item>", {"player": "<item>", "item": "Sword"})
	_check(safe == "<item> found Sword", "Loc.fill is single-pass (no recursive slot expansion)")

	# InputMap auto-resolution for <key_*>
	var hint := Loc.text("feedback.interact_hint", {"npc": Loc.text("npc.blacksmith.name")})
	_check(
		hint == "Press [E] to talk to Master Rowan, or [I] to check your Iron Sword.",
		"<key_*> slots resolve automatically from InputMap"
	)

	# Custom key_name_resolver hook
	Loc.key_name_resolver = func(action: String) -> String: return "BTN_" + action.to_upper()
	var custom_hint := Loc.text("feedback.interact_hint", {"npc": "Rowan"})
	Loc.key_name_resolver = Callable()
	_check(
		custom_hint.contains("[BTN_INTERACT]") and custom_hint.contains("[BTN_OPEN_INVENTORY]"),
		"Custom Loc.key_name_resolver overrides InputMap lookup"
	)


func _test_live_locale_switching_and_auto_translate() -> void:
	var signaled: Array[String] = []
	var boot := get_node_or_null(^"/root/TextTableBoot")
	var cb := func(loc: String): signaled.append(loc)
	if boot != null:
		boot.locale_changed.connect(cb)

	var label := Label.new()
	add_child(label)
	label.text = "ui.demo.action_craft"

	Loc.apply_locale("fr")
	_check(Loc.text("ui.demo.action_craft") == "Fabriquer", "Loc.apply_locale('fr') updates Loc.text()")
	_check(label.atr(label.text) == "Fabriquer", "Label auto-translation resolves in 'fr'")

	Loc.apply_locale("de")
	_check(Loc.text("ui.demo.action_craft") == "Herstellen", "Loc.apply_locale('de') updates Loc.text() for extra locale")
	_check(label.atr(label.text) == "Herstellen", "Label auto-translation resolves in 'de'")
	_check(signaled.has("fr") and signaled.has("de"), "TextTableBoot.locale_changed signal fired")

	if boot != null:
		boot.locale_changed.disconnect(cb)
	label.queue_free()
	Loc.apply_locale("en")


func _test_override_missing() -> void:
	Loc.apply_locale("fr")
	var patched := TextTable.override_missing("fr", {"ui.demo.fallback_demo": "Avis temporaire : {item.iron_sword.name}."})
	_check(patched == 1, "override_missing patched 1 untranslated row")
	_check(
		Loc.text("ui.demo.fallback_demo") == "Avis temporaire : Épée de fer.",
		"override_missing invalidates TranslationServer cache and resolves {id} in target locale"
	)
	# Refresh restores clean disk state
	TextTable.refresh()
	var after_reload := Loc.text("ui.demo.fallback_demo")
	_check(
		after_reload == "Untranslated notice: bring the Iron Sword to Master Rowan.",
		"TextTable.refresh() restores clean disk state after override_missing (got: %s)" % after_reload
	)
	Loc.apply_locale("en")


func _test_set_and_remove_in_isolated_dir() -> void:
	var tmp_root := "user://text_table_test_tmp"
	var abs_root := ProjectSettings.globalize_path(tmp_root)
	var cfg_path := tmp_root + "/text_table.json"
	DirAccess.make_dir_recursive_absolute(abs_root.path_join("text"))
	var seed_csv := FileAccess.open(tmp_root + "/text/ui.csv", FileAccess.WRITE)
	seed_csv.store_string("id,en,es,note\nui.temp.seed,Seed,Semilla,\n")
	seed_csv.close()
	var cfg_json := JSON.stringify({
		"text_dir": tmp_root + "/text",
		"locales_dir": tmp_root + "/text/locales",
		"source_locale": "en",
		"inline_locales": ["en", "es"],
		"extra_locales": [],
		"categories": {"ui": "UI"},
		"prefix_category": {"ui": "ui"},
	})
	var f := FileAccess.open(cfg_path, FileAccess.WRITE)
	f.store_string(cfg_json)
	f.close()

	TextTableConfig.set_config_path(cfg_path)
	TextTable.refresh()
	var err := TextTable.set_text("ui.temp.greeting", "Hello, \"world\"\nLine 2")
	_check(err == OK, "TextTable.set_text writes new row cleanly")
	_check(TextTable.source_text("ui.temp.greeting") == "Hello, \"world\"\nLine 2", "Multiline + quoted CSV value round-trips")

	# Re-read from disk to confirm persistence
	TextTable.refresh()
	_check(TextTable.source_text("ui.temp.greeting") == "Hello, \"world\"\nLine 2", "Persisted CSV re-reads identically")
	_check(FileAccess.file_exists(tmp_root + "/text/ui.csv.import"), "set_text auto-creates .csv.import keep file")

	var rm_err := TextTable.remove_text("ui.temp.greeting")
	_check(rm_err == OK and not TextTable.has("ui.temp.greeting"), "TextTable.remove_text deletes row cleanly")

	# Restore project config and clean up temp dir
	TextTableConfig.set_config_path("")
	TextTable.install()
	_remove_dir_recursive(abs_root)


func _test_note_strip_export_plugin() -> void:
	var stripped := NoteStripExportPlugin.strip_notes("res://localization/text/ui.csv")
	_check(stripped.begins_with("id,en,es,fr,note\n"), "NoteStripExportPlugin preserves CSV header")
	_check(not stripped.contains("Primary button"), "NoteStripExportPlugin strips translator notes")
	_check(stripped.contains("ui.demo.action_craft,Craft Item,Forjar objeto,Fabriquer,\n"), "NoteStripExportPlugin preserves translations")


func _test_demo_scene_smoke() -> void:
	var demo := DemoScene.instantiate()
	add_child(demo)
	for entry in Loc.available_locales():
		var code := String(entry["code"])
		demo.switch_locale(code)
		_check(Loc.current_locale() == code, "Demo scene switches cleanly to '%s'" % code)
	var status: Label = demo.get_node("%StatusLabel")
	_check(status != null and status.text.contains("Loaded"), "Demo scene populated status bar")
	demo.queue_free()
	Loc.apply_locale("en")


static func _remove_dir_recursive(abs_path: String) -> void:
	var dir := DirAccess.open(abs_path)
	if dir == null:
		return
	dir.list_dir_begin()
	var item := dir.get_next()
	while not item.is_empty():
		if item != "." and item != "..":
			var child := abs_path.path_join(item)
			if dir.current_is_dir():
				_remove_dir_recursive(child)
			else:
				DirAccess.remove_absolute(child)
		item = dir.get_next()
	dir.list_dir_end()
	DirAccess.remove_absolute(abs_path)
