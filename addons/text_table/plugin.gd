@tool
extends EditorPlugin
## Main EditorPlugin for Godot Text Table.
## Adds the bottom "Text Table" dock, Project -> Tools -> Text Table entry,
## inline Inspector editor for text IDs, and note-stripping export plugin.

const AUTOLOAD_NAME := "TextTableBoot"
const AUTOLOAD_PATH := "res://addons/text_table/runtime/text_table_boot.gd"
const PANEL_NAME := "Text Table"

var _panel: Control
var _inspector: EditorInspectorPlugin
var _note_strip: EditorExportPlugin


func _enable_plugin() -> void:
	_register_project_settings()
	add_autoload_singleton(AUTOLOAD_NAME, AUTOLOAD_PATH)


func _disable_plugin() -> void:
	remove_autoload_singleton(AUTOLOAD_NAME)


func _enter_tree() -> void:
	_register_project_settings()
	_note_strip = preload("res://addons/text_table/editor/note_strip_export_plugin.gd").new()
	add_export_plugin(_note_strip)
	_panel = preload("res://addons/text_table/editor/panel.tscn").instantiate()
	add_control_to_bottom_panel(_panel, PANEL_NAME)
	add_tool_menu_item(PANEL_NAME, _show_panel)
	_inspector = preload("res://addons/text_table/editor/text_id_inspector_plugin.gd").new()
	_inspector.undo_redo = get_undo_redo()
	add_inspector_plugin(_inspector)


func _show_panel() -> void:
	if _panel != null:
		make_bottom_panel_item_visible(_panel)


func _exit_tree() -> void:
	if _note_strip != null:
		remove_export_plugin(_note_strip)
		_note_strip = null
	if _inspector != null:
		remove_inspector_plugin(_inspector)
		_inspector = null
	remove_tool_menu_item(PANEL_NAME)
	if _panel != null:
		remove_control_from_bottom_panel(_panel)
		_panel.queue_free()
		_panel = null
	# Remove any GDScript Translation instances registered during editor preview before shutdown.
	TextTable.uninstall()


func _register_project_settings() -> void:
	if not ProjectSettings.has_setting(TextTableConfig.SETTING_CONFIG_PATH):
		ProjectSettings.set_setting(TextTableConfig.SETTING_CONFIG_PATH, TextTableConfig.DEFAULT_CONFIG_PATH)
	ProjectSettings.set_initial_value(TextTableConfig.SETTING_CONFIG_PATH, TextTableConfig.DEFAULT_CONFIG_PATH)
	ProjectSettings.add_property_info({
		"name": TextTableConfig.SETTING_CONFIG_PATH,
		"type": TYPE_STRING,
		"hint": PROPERTY_HINT_FILE,
		"hint_string": "*.json",
	})
