# Godot Text Table

A **CSV-first localization system, zero-dependency XLSX round-trip editor, and runtime helper** for **Godot 4.7+**.

If your AI agents usually maintain your localization tables and you only open the tool occasionally to review copy, tweak strings in Excel/LibreOffice, or add a language—this guide gets you up to speed in **5 minutes**.

![Godot Text Table Demo (English)](docs/demo_screenshot.png)

---

## Why This Exists (The 30-Second Mental Model)

Godot's built-in CSV importer compiles `.csv` files into binary `.translation` resources, which makes diffs noisy, lacks cross-references between terms, and offers no safe round-trip spreadsheet editing or terminology checks.

**Godot Text Table** flips the workflow around a clean, Git-friendly architecture:

```
  localization/text/*.csv           <-- SOURCE OF TRUTH (UTF-8, LF, sorted by ID)
  localization/text/locales/*.csv   <-- Optional extra languages (1 file per locale)
  localization/glossary.csv         <-- Optional terminology rules (avoid/allow)
        |                     ^
        | Export XLSX         | Apply XLSX (3-way merge + validation)
        v                     |
  tools/text_table/text_table.xlsx  <-- DISPOSABLE SPREADSHEET VIEW (gitignored)
        (Edit yellow columns in Excel, LibreOffice Calc, or Google Sheets)

  At runtime in Godot:
  TextTableBoot autoload -> TextTable -> TranslationServer
        |
        +-> Static .tscn Labels / Buttons auto-translate via TranslationServer
        +-> Loc.text("id", {args}) fills <slot> params and <key_*> InputMap hints
```

Key benefits:
- **Zero external Python dependencies**: The XLSX reader/writer (`tools/text_table/xlsx_io.py`) uses only Python 3's standard library (`zipfile` + `xml.etree.ElementTree`). **No `pip install` required.**
- **Safe 3-way merge**: If your AI agent or a teammate edits a CSV after you exported an XLSX, **Apply XLSX** detects the conflict instead of silently overwriting their change.
- **Reusable `{id}` references**: Write `"Forged by {npc.blacksmith.name}."` once—if the character's name changes, every string referencing `{npc.blacksmith.name}` updates automatically in every language.
- **Whole-sentence fallback**: Missing translations fall back cleanly to the fallback/source locale *including* their `{id}` references, so players never see two languages mixed mid-sentence.
- **Note stripping on export**: Translator notes in the `note` column are automatically stripped from exported `.pck` builds without touching your source CSVs.

---

## 60-Second Quick Start

### Try the Playable Demo

1. Open `project.godot` in **Godot 4.7+**.
2. Press **F5** (Play) to run `demo/demo_scene.tscn`.
3. Click the language pills (`English`, `Español`, `Français`, `Deutsch`, `Português (Brasil)`) at the top:
   - Watch static `.tscn` buttons (`Craft Item`, `Inspect Workbench`) translate automatically with zero GDScript glue.
   - Watch `{npc.blacksmith.name}` and `{item.iron_sword.name}` expand in each language.
   - Watch the yellow **Fallback** card (`ui.demo.fallback_demo`) gracefully fall back whole-sentence to English when untranslated.
   - Edit **Player Name**, **Item**, or **Quantity** to see live `<slot>` and `<key_interact>` (`[E]`) / `<key_open_inventory>` (`[I]`) interpolation.

![Godot Text Table Demo (Spanish locale with English fallback)](docs/demo_screenshot_es.png)

### Try the Excel / LibreOffice Round-Trip

1. In the Godot Editor, open the **Text Table** tab in the bottom dock (or go to **Project → Tools → Text Table**).
2. Click **Export XLSX** — this generates `tools/text_table/text_table.xlsx` (gitignored).
3. Click **Open XLSX** — edit any **yellow** cell on the `Text` or `Glossary` sheet and save.
4. Back in Godot, click **Check Changes** to preview the 3-way diff, then click **Apply XLSX** to write validated edits back to `localization/text/*.csv` and refresh Godot immediately.

---

## Core Concepts in 2 Minutes

### 1. Text IDs & Category Files

Every player-visible string has a stable, dot-separated lowercase ID (for example `ui.demo.action_craft` or `item.iron_sword.name`). The **first segment** determines which CSV file under `localization/text/` owns that row, configured in `localization/text_table.json`:

| File | Prefix(es) | Purpose |
|---|---|---|
| `localization/text/ui.csv` | `ui` | Labels, buttons, headings |
| `localization/text/item.csv` | `item` | Item names and descriptions |
| `localization/text/npc.csv` | `npc` | Character names, roles, speaker tags |
| `localization/text/dialogue.csv` | `dialogue` | Dialogue lines and choices |
| `localization/text/feedback.csv` | `feedback` | Toast messages, prompts, notifications |

> **Why `.csv.import` files contain `importer="keep"`:** Godot normally imports `.csv` files as built-in `Translation` resources. Pairing each CSV with `importer="keep"` leaves the raw CSV untouched so `TextTable` can parse it cleanly in both the editor and exported `.pck` builds. The Python tools and `TextTable.set_text()` create `.csv.import` automatically whenever a new CSV is created.

### 2. Inline Locales vs. Extra Locale Files

- **Inline locales** (default: `en`, `es`, `fr`) live side-by-side in each category CSV (`id,en,es,fr,note`) and appear directly in the exported XLSX workbook.
- **Extra locales** (default: `de`, `pt_BR`) live in one file per language under `localization/text/locales/<lang>.csv` (`id,source,text`). Keeping extra languages in separate files prevents merge conflicts when multiple translators or AI agents translate in parallel, and the `source` column tracks the exact source text at the time of translation so `locale_tool.py status` can flag stale translations automatically.

### 3. Placeholders: `{id}` vs. `<slot>` vs. `<key_action>`

| Syntax | Example | Resolved When | Who Controls It |
|---|---|---|---|
| `{text.id}` | `Forged by {npc.blacksmith.name}.` | Table load (per locale) | Writers / translators |
| `<slot>` | `<player> crafted <count> x <item>!` | Runtime via `Loc.text(id, args)` | Code (`args` dictionary) |
| `<key_action>` | `Press [<key_interact>] to talk` | Runtime via `InputMap` (or `Loc.key_name_resolver`) | Automatic from Godot `InputMap` |

Validation enforces that `<slot>` names cannot be accidentally renamed, added, or dropped by a translator, and that every `{text.id}` exists and has no circular references.

### 4. Translator Notes & `[max_width=N]`

The `note` column documents what `<slot>` values contain and optional UI length limits like `[max_width=24]`.
- `locale_tool.py` checks resolved strings (excluding `<slot>` tags) against `[max_width=N]`.
- On Godot export, `addons/text_table/editor/note_strip_export_plugin.gd` strips the `note` column automatically so internal notes never ship in player builds.

---

## Godot Editor UI & Button Walkthrough

### Bottom Dock (`Text Table`)

Open via the bottom dock tab **Text Table** or **Project → Tools → Text Table**.

| Control | What It Does |
|---|---|
| **Workbook** (`LineEdit`) | Path to the generated `.xlsx` file (defaults to `workbook_path` in `localization/text_table.json`, saved per project in Editor Settings). |
| **Open XLSX** | Opens the exported `.xlsx` file in your OS default spreadsheet app (Excel, LibreOffice Calc, etc.). |
| **Python** (`LineEdit`) | Optional path to a Python 3 executable. Leave blank to auto-detect (`TEXT_TABLE_PYTHON` env var, then `python` / `python3` on `PATH`). |
| **Export XLSX** | Generates a styled `.xlsx` with `Text`, `Reference`, and `Glossary` sheets plus hidden `_base`, `_glossary_base`, and `_meta` sheets for 3-way merging. Refuses to overwrite if the workbook contains unapplied edits. |
| **Check Changes** | Runs the 3-way diff and all validation rules without modifying any CSV files. Shows pending edits, conflicts, and errors in the output log. |
| **Apply XLSX** | Validates all edits atomically—if any error exists, nothing is written. Otherwise updates modified CSVs, syncs `glossary.csv` and `.dialogue` mirrors (if configured), reloads `TextTable` in memory, and triggers a Godot filesystem rescan. |
| **Validate CSVs** | Validates all CSV tables and `glossary.csv` directly on disk without needing an `.xlsx` file. |
| **Reload CSVs** | Calls `TextTable.refresh()` to reload CSVs from disk into Godot Editor memory. Click this after an AI agent or external editor updates CSV files. |
| **Auto-apply on save** (`CheckBox`) | Polls the `.xlsx` file's SHA-256 hash and automatically triggers **Apply XLSX** once the file stays unchanged for 1 second after saving. |
| **Result** (`TextEdit`) | Read-only output log showing diffs, conflicts, validation errors, and written file paths. |

### Inspector Inline Editor

Select any node (`Label`, `Button`, etc.) or `Resource` in the Godot Inspector whose `String` or `StringName` property contains a known Text Table ID (e.g., `ui.demo.action_craft`):
- The plugin automatically replaces the plain text field with a **gray read-only ID label** above an **editable source-language text box**.
- Hover the ID to see which CSV file it writes to; hover the text box to preview resolved `{id}` references.
- Press **Ctrl+Enter** or click outside the box to write directly back to the category CSV—with full **Ctrl+Z / Ctrl+Y Undo/Redo** support!

---

## CLI & AI-Agent Workflow

All CLI tools run with standard Python 3.10+ (**zero `pip install` needed**). Run commands from the project root:

### Workbook & CSV Validation (`tools/text_table/workbook.py`)

```powershell
# Validate all CSVs, references, slots, formatting, and glossary rules on disk
python tools/text_table/workbook.py validate

# Safely add or update a single inline string (canonical sorting & quoting)
python tools/text_table/workbook.py set ui.menu.play "Play Game" --note "[max_width=16] Main menu"
python tools/text_table/workbook.py set ui.menu.play "Jugar" --locale es

# Export CSVs + glossary to XLSX (safe overwrite refuses to drop pending edits; add --force to discard)
python tools/text_table/workbook.py export --overwrite

# Dry-run 3-way diff & validation against the exported workbook
python tools/text_table/workbook.py check

# Apply validated workbook edits back to CSVs, glossary, and .dialogue mirrors
python tools/text_table/workbook.py apply

# Sync [ID:...] lines in configured .dialogue files from source-locale CSV text
python tools/text_table/workbook.py sync-dialogue
```

### Extra-Locale Pipeline (`tools/text_table/locale_tool.py`)

```powershell
# Check coverage, stale strings, orphan IDs, and validation errors across all extra locales
python tools/text_table/locale_tool.py status --list

# Export ordered Markdown translation sheets for missing (or --stale) strings
python tools/text_table/locale_tool.py sheets de --out tmp/sheets_de --stale

# Apply a JSON batch {"text.id": "Translated string"} into locales/de.csv
python tools/text_table/locale_tool.py apply de translations_de.json

# Apply a multi-locale JSON batch {"text.id": {"de": "...", "pt_BR": "..."}}
python tools/text_table/locale_tool.py add new_strings.json

# Export a side-by-side resolved review sheet (source vs. target locale)
python tools/text_table/locale_tool.py review de --out tmp/review_de.md

# Mark minor source wording tweaks as accepted without retranslating
python tools/text_table/locale_tool.py accept de ui.demo.title

# Remove orphan IDs that were deleted from base category CSVs
python tools/text_table/locale_tool.py prune
```

### Windows PowerShell Wrapper (`text_table.ps1`)

Works in both Windows PowerShell 5.1 and PowerShell 7+:

```powershell
.\text_table.ps1 -Action validate
.\text_table.ps1 -Action export -Overwrite
.\text_table.ps1 -Action check
.\text_table.ps1 -Action apply
.\text_table.ps1 -Action sync-dialogue
.\text_table.ps1 -Action status
```

---

## GDScript Runtime API Cheat Sheet

Static `.tscn` labels and buttons need **zero code**—just set their `.text` property to a text ID (e.g. `ui.demo.action_craft`).

For dynamic strings in GDScript:

```gdscript
# Basic lookup (automatically resolves {id} references and <key_*> InputMap actions)
var title := Loc.text("ui.demo.title")

# Runtime <slot> interpolation (single-pass; values are never re-expanded)
var msg := Loc.text("feedback.craft_success", {
	"player": "Alex",
	"count": 3,
	"item": Loc.text("item.iron_sword.name"),
})

# Switch language at runtime (auto-translated nodes update automatically)
Loc.apply_locale("es")

# Listen for locale changes to rebuild dynamic text in scripts
TextTableBoot.locale_changed.connect(func(new_locale: String): _refresh_ui())

# List configured locales that have loaded translations: [{code, label}, ...]
var locales := Loc.available_locales()

# Optional: override <key_*> action label lookup with a custom keybinding manager
Loc.key_name_resolver = func(action: String) -> String: return MyBindings.label_for(action)

# Reload CSVs from disk at runtime or in editor tools
TextTable.refresh()

# Patch untranslated rows temporarily in memory without modifying CSVs on disk
TextTable.override_missing("fr", {"ui.demo.fallback_demo": "Texte temporaire"})
```

---

## Running Automated Tests

Both the Python CLI test suite and the Godot headless verification suite run in under 2 seconds:

```powershell
# 1. Python unit & integration tests (zero external dependencies)
python -m unittest discover -s tools/text_table -v

# 2. Godot 4.7 headless automated test scene (58 assertions)
godot --headless --path . res://tests/test_text_table.tscn --quit-after 600

# 3. Godot 4.7 headless editor plugin load check
godot --headless --editor --path . --quit --quit-after 600
```

*(On Windows, use `Godot_v4.7.2-stable_win64_console.exe` to view stdout/stderr directly in PowerShell.)*

---

## Installing Into Another Godot 4 Project

1. Copy these two folders into your project root:
   - `addons/text_table/`
   - `tools/text_table/` (and optionally `text_table.ps1`)
2. Create `localization/text_table.json` (start by copying the one in this repo and customizing `source_locale`, `inline_locales`, `extra_locales`, `categories`, and `prefix_category`).
3. Create your category CSVs in `localization/text/<category>.csv` with header `id,<inline_locales...>,note` (or run `python tools/text_table/workbook.py set ui.hello.world "Hello!"` to generate the first CSV and its `.csv.import` automatically).
4. In Godot, open **Project → Project Settings → Plugins** and enable **Text Table**.
   - Enabling the plugin automatically registers the `TextTableBoot` autoload and the `text_table/config_path` Project Setting.
5. Make sure `TextTableBoot` is near the top of **Project Settings → Globals → Autoload** so translations are installed before other autoloads or your main scene load.

---

## Folder Layout

```
godot-text-table/
├── addons/text_table/
│   ├── plugin.cfg                         # Godot plugin manifest
│   ├── plugin.gd                          # EditorPlugin registration & autoload lifecycle
│   ├── runtime/
│   │   ├── text_table_config.gd           # Shared JSON config loader (TextTableConfig)
│   │   ├── text_table.gd                  # Core CSV loader/writer & {id} resolver (TextTable)
│   │   ├── text_table_translation.gd      # Lazy TranslationServer adapter
│   │   ├── loc.gd                         # Runtime Loc.text() & <slot>/<key_*> helper
│   │   └── text_table_boot.gd             # Autoload installing/uninstalling translations
│   └── editor/
│       ├── panel.tscn / panel.gd          # Bottom "Text Table" dock
│       ├── text_id_inspector_plugin.gd    # Custom Inspector plugin for text IDs
│       ├── text_id_property.gd            # Inline ID + source-text property editor
│       ├── text_field_binding.gd          # Undo/Redo CSV binding helper
│       └── note_strip_export_plugin.gd    # Strips "note" column on project export
├── tools/text_table/
│   ├── config.py                          # Shared JSON config loader for Python
│   ├── table_io.py                        # Canonical CSV reader/writer & {id} resolver
│   ├── glossary.py                        # Terminology glossary validator & I/O
│   ├── xlsx_io.py                         # Zero-dependency pure-Python OOXML (.xlsx) I/O
│   ├── workbook.py                        # export / check / apply / validate / set / sync-dialogue CLI
│   ├── locale_tool.py                     # status / sheets / apply / add / review / accept / prune CLI
│   └── test_text_table.py                 # Python unit & integration tests
├── localization/
│   ├── text_table.json                    # Single source of truth config (Godot + Python)
│   ├── glossary.csv (+ .import)           # Sample terminology glossary
│   └── text/
│       ├── ui.csv, item.csv, npc.csv, dialogue.csv, feedback.csv (+ .import)
│       └── locales/de.csv, pt_BR.csv (+ .import)
├── demo/
│   ├── demo_scene.tscn / demo_scene.gd    # Playable localization showcase
│   └── dialogue/blacksmith.dialogue       # Sample .dialogue file synced by sync-dialogue
├── tests/
│   └── test_text_table.tscn / .gd         # Headless Godot automated test suite
├── docs/
│   ├── demo_screenshot.png                # Demo UI (English)
│   └── demo_screenshot_es.png             # Demo UI (Spanish + English fallback)
├── text_table.ps1                         # PowerShell CLI wrapper
├── project.godot                          # Runnable Godot 4.7 project
├── icon.svg
└── LICENSE                                # MIT License
```

---

## Troubleshooting FAQ

**Q: Godot shows raw text IDs like `ui.demo.title` instead of translated text.**
- Check that **TextTableBoot** is enabled under **Project → Project Settings → Globals → Autoload**.
- Verify `localization/text_table.json` matches your CSV filenames and header columns (`id,<inline_locales...>,note`).
- Check that each CSV has a matching `.csv.import` file containing `importer="keep"`. If Godot imported a CSV as a `Translation`, delete the generated `.translation` files, set `importer="keep"` in `.csv.import`, and reopen the project.

**Q: "Export XLSX" refuses to overwrite my workbook.**
- Your existing `.xlsx` still has unapplied edits, conflicts, or errors. Click **Check Changes** to inspect them, then click **Apply XLSX** first—or run `python tools/text_table/workbook.py export --force` from the terminal if you intentionally want to discard those spreadsheet edits.

**Q: "Apply XLSX" reported `[CONFLICT]` on a cell and skipped it.**
- Both your `.xlsx` file and the underlying CSV changed the same cell since export (for example, an AI agent edited the CSV while you had Excel open). Nothing was overwritten. Review the diff printed in the log, decide which wording to keep, and either apply manually or re-export a fresh `.xlsx`.

**Q: Why is the reload method named `TextTable.refresh()` instead of `reload()`?**
- In GDScript, `TextTable` is a `GDScript` (`Script`) object, and `Script` already defines a built-in `reload()` method. Calling `TextTable.reload()` would invoke `Script.reload()` and reset static state instead of reloading CSV files. Always use `TextTable.refresh()` (and `TextTableConfig.refresh()`).

**Q: The dock says it cannot find Python.**
- Ensure Python 3.10+ is installed and on `PATH`, set the `TEXT_TABLE_PYTHON` environment variable, or paste the full path to `python.exe` / `python3` into the **Python** field of the bottom dock. No third-party `pip` packages are required.

**Q: Can I add brand-new text IDs inside Excel?**
- No—by design, **Apply XLSX** rejects unknown IDs so category assignment, code references, and CSV structure stay clean. Add new rows via `python tools/text_table/workbook.py set <id> "<text>"` (or `TextTable.set_text()`), then re-export the workbook.

---

## License

MIT — see [LICENSE](LICENSE).
