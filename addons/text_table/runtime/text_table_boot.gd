extends Node
## Autoload registered as TextTableBoot.
## Installs TextTable translations during _init() before any scene enters the tree so
## auto-translated .tscn Labels/Buttons resolve on their very first frame.

signal locale_changed(new_locale: String)


func _init() -> void:
	TextTable.ensure_installed()


func _exit_tree() -> void:
	TextTable.uninstall()
