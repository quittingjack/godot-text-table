"""Comprehensive zero-dependency test suite for Godot Text Table Python tools.

Run from repo root:
    python -m unittest discover -s tools/text_table -v
or:
    python -m unittest tools.text_table.test_text_table -v
"""
from __future__ import annotations

import json
import pathlib
import shutil
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from config import TextTableConfig, load_config  # noqa: E402
import glossary  # noqa: E402
import locale_tool  # noqa: E402
import table_io  # noqa: E402
import workbook  # noqa: E402
import xlsx_io  # noqa: E402

SAMPLE_DIALOGUE = """~ greeting
npc.blacksmith.speaker: Forge a {item.iron_sword.name} today. [ID:dialogue.blacksmith.greeting.1]
- Sounds good! [ID:dialogue.blacksmith.greeting.2] => END
"""


def _row(en: str, es: str = "", fr: str = "", note: str = "") -> dict:
    return {"en": en, "es": es, "fr": fr, "note": note}


def _mutate_xlsx_cell(path: pathlib.Path, sheet_name: str, row_idx_1based: int, col_name: str, new_value: str) -> None:
    """Helper that edits a single cell in an .xlsx workbook using only stdlib xlsx_io."""
    wb = xlsx_io.read_xlsx(path)
    rows = wb.sheets[sheet_name]
    header = rows[0]
    col_idx = header.index(col_name)
    while len(rows) < row_idx_1based:
        rows.append([""] * len(header))
    while len(rows[row_idx_1based - 1]) <= col_idx:
        rows[row_idx_1based - 1].append("")
    rows[row_idx_1based - 1][col_idx] = new_value

    specs = [
        xlsx_io.SheetSpec(name=name, rows=sheet_rows, hidden=(name in wb.hidden_sheets))
        for name, sheet_rows in wb.sheets.items()
    ]
    xlsx_io.write_xlsx(path, specs, identifier=wb.identifier, description=wb.description)


class SandboxBase(unittest.TestCase):
    """Creates an isolated temp project with config, CSVs, glossary, dialogue, and exported XLSX."""

    def setUp(self) -> None:
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="godot_text_table_test_"))
        self.cfg = TextTableConfig(
            root=self.tmp,
            text_dir=self.tmp / "localization" / "text",
            locales_dir=self.tmp / "localization" / "text" / "locales",
            glossary_path=self.tmp / "localization" / "glossary.csv",
            workbook_path=self.tmp / "tools" / "text_table" / "text_table.xlsx",
            dialogue_dir=self.tmp / "demo" / "dialogue",
            history_dir=self.tmp / ".godot" / "text_table",
            source_locale="en",
            inline_locales=["en", "es", "fr"],
            extra_locales=["de", "pt_BR"],
            extra_fallback_locale="en",
            locale_labels={"en": "English", "es": "Español", "fr": "Français", "de": "Deutsch", "pt_BR": "Português"},
            categories={"ui": "UI", "item": "Items", "npc": "Characters", "dialogue": "Dialogue", "feedback": "Feedback"},
            prefix_category={"ui": "ui", "item": "item", "npc": "npc", "dialogue": "dialogue", "feedback": "feedback"},
            reference_categories=["item", "npc"],
            glossary_categories=("Place", "Mechanic", "Concept", ""),
            glossary_skip_prefixes=("dialogue.",),
            excluded_prefixes=("debug.",),
            excluded_ids=("ui.sample.excluded",),
        )
        glossary.write([
            {
                "term": "Credits",
                "category": "Mechanic",
                "definition": "Standard currency.",
                "avoid": "Gold;Coins",
                "allow": "",
                "es": "Créditos",
                "fr": "Crédits",
                "note": "",
            },
            {
                "term": "Stamina",
                "category": "Mechanic",
                "definition": "Action energy resource.",
                "avoid": "Energy",
                "allow": "Energy Drink",
                "es": "Resistencia",
                "fr": "Endurance",
                "note": "",
            },
        ], self.cfg)
        self.cfg.dialogue_dir.mkdir(parents=True, exist_ok=True)
        (self.cfg.dialogue_dir / "blacksmith.dialogue").write_text(SAMPLE_DIALOGUE, encoding="utf-8", newline="\n")
        table_io.write_all({
            "item.iron_sword.name": _row("Iron Sword", "Espada de hierro", "Épée de fer"),
            "npc.blacksmith.speaker": _row("Rowan", "Rowan", "Rowan"),
            "dialogue.blacksmith.greeting.1": _row("Forge a {item.iron_sword.name} today."),
            "dialogue.blacksmith.greeting.2": _row("Sounds good!", "¡Suena bien!", "Ça marche !"),
            "feedback.order": _row("<player> earned <amount> Credits.", note="player & amount"),
            "ui.sample.button": _row("Craft", "Forjar", "Fabriquer", "[max_width=12]"),
            "ui.sample.quote": _row('He said: "Hello, world"\nLine 2'),
            "ui.sample.excluded": _row("Internal fallback only"),
        }, self.cfg)
        self.book = self.tmp / "book.xlsx"
        workbook.export(self.book, self.cfg)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def edit_text(self, text_id: str, column: str, value: str) -> None:
        wb = xlsx_io.read_xlsx(self.book)
        rows = wb.sheets[workbook.TEXT_SHEET]
        id_col = rows[0].index("ID")
        for idx, row in enumerate(rows[1:], start=2):
            if row[id_col] == text_id:
                _mutate_xlsx_cell(self.book, workbook.TEXT_SHEET, idx, column, value)
                return
        raise AssertionError(f"ID {text_id} not found in workbook")


class XlsxIoTests(unittest.TestCase):
    def test_write_read_roundtrip_and_xml_escaping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "test.xlsx"
            specs = [
                xlsx_io.SheetSpec(
                    name="Text",
                    rows=[
                        ["ID", "en", "fr"],
                        ["ui.test.special", 'A < B & "C" > D\nLine 2', "Épée, déjà & ça"],
                    ],
                    widths=[20, 30, 30],
                    editable_cols={1, 2},
                    wrap_cols={1, 2},
                    freeze_rows=1,
                    freeze_cols=1,
                    auto_filter=True,
                ),
                xlsx_io.SheetSpec(
                    name="_meta",
                    rows=[["key", "value"], ["workbook_id", "fallback-uuid-123"]],
                    hidden=True,
                ),
            ]
            xlsx_io.write_xlsx(path, specs, identifier="core-uuid-456", description="unit test")
            data = xlsx_io.read_xlsx(path)
            self.assertEqual(data.identifier, "core-uuid-456")
            self.assertEqual(data.hidden_sheets, {"_meta"})
            self.assertEqual(data.sheets["Text"][1][1], 'A < B & "C" > D\nLine 2')
            self.assertEqual(data.sheets["Text"][1][2], "Épée, déjà & ça")

            # Strip docProps/core.xml to verify _meta fallback recovers workbook UUID
            stripped = pathlib.Path(tmp) / "stripped.xlsx"
            with zipfile.ZipFile(path, "r") as src, zipfile.ZipFile(stripped, "w") as dst:
                for info in src.infolist():
                    if info.filename != "docProps/core.xml":
                        dst.writestr(info, src.read(info.filename))
            recovered = xlsx_io.read_xlsx(stripped)
            self.assertEqual(recovered.identifier, "fallback-uuid-123")

    def test_reads_excel_shared_strings_and_rich_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "excel_like.xlsx"
            with zipfile.ZipFile(path, "w") as zf:
                zf.writestr(
                    "xl/workbook.xml",
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                    '<sheets><sheet name="Text" sheetId="1" r:id="rId1"/></sheets></workbook>',
                )
                zf.writestr(
                    "xl/_rels/workbook.xml.rels",
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
                    'Target="/xl/worksheets/sheet1.xml"/></Relationships>',
                )
                zf.writestr(
                    "xl/sharedStrings.xml",
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="2" uniqueCount="2">'
                    "<si><t>ID</t></si>"
                    "<si><r><t>Rich </t></r><r><t>Text</t></r></si>"
                    "</sst>",
                )
                zf.writestr(
                    "xl/worksheets/sheet1.xml",
                    '<?xml version="1.0" encoding="UTF-8"?>'
                    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                    "<sheetData>"
                    '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c></row>'
                    "</sheetData></worksheet>",
                )
            data = xlsx_io.read_xlsx(path)
            self.assertEqual(data.sheets["Text"], [["ID", "", "Rich Text"]])


class CsvAndResolveTests(SandboxBase):
    def test_round_trip_is_byte_identical_and_creates_keep_imports(self) -> None:
        before = {p.name: p.read_bytes() for p in self.cfg.text_dir.glob("*.csv")}
        table_io.write_all(table_io.read_all(self.cfg), self.cfg)
        after = {p.name: p.read_bytes() for p in self.cfg.text_dir.glob("*.csv")}
        self.assertEqual(before, after)
        ui_csv = (self.cfg.text_dir / "ui.csv").read_text(encoding="utf-8")
        self.assertTrue(ui_csv.startswith("id,en,es,fr,note\n"))
        self.assertIn('"He said: ""Hello, world""\nLine 2"', ui_csv)
        self.assertTrue((self.cfg.text_dir / "ui.csv.import").exists())

    def test_resolve_expands_references_and_falls_back_whole_sentence(self) -> None:
        table = table_io.read_all(self.cfg)
        self.assertEqual(table_io.resolve(table, "dialogue.blacksmith.greeting.1", "en", self.cfg), "Forge a Iron Sword today.")
        # Untranslated in es -> falls back to en WITH en references (no mixed languages)
        self.assertEqual(table_io.resolve(table, "dialogue.blacksmith.greeting.1", "es", self.cfg), "Forge a Iron Sword today.")
        table["dialogue.blacksmith.greeting.1"]["es"] = "Forja una {item.iron_sword.name} hoy."
        self.assertEqual(table_io.resolve(table, "dialogue.blacksmith.greeting.1", "es", self.cfg), "Forja una Espada de hierro hoy.")


class WorkbookWorkflowTests(SandboxBase):
    def test_untouched_workbook_has_no_changes(self) -> None:
        res = workbook.plan_changes(self.book, self.cfg)
        self.assertEqual((res["apply"], res["conflicts"], res["errors"]), ([], [], []))

    def test_apply_writes_csv_syncs_dialogue_and_updates_history(self) -> None:
        self.edit_text("dialogue.blacksmith.greeting.1", "en", "Craft a fine {item.iron_sword.name}!")
        self.edit_text("item.iron_sword.name", "es", "Espada Férrea")
        self.assertEqual(workbook.apply(self.book, self.cfg), 0)

        table = table_io.read_all(self.cfg)
        self.assertEqual(table["dialogue.blacksmith.greeting.1"]["en"], "Craft a fine {item.iron_sword.name}!")
        self.assertEqual(table["item.iron_sword.name"]["es"], "Espada Férrea")
        dlg = (self.cfg.dialogue_dir / "blacksmith.dialogue").read_text(encoding="utf-8")
        self.assertIn("npc.blacksmith.speaker: Craft a fine {item.iron_sword.name}! [ID:dialogue.blacksmith.greeting.1]", dlg)

        # Second edit in same workbook uses saved history as base (no false conflict)
        self.edit_text("item.iron_sword.name", "es", "Espada de Acero")
        res = workbook.plan_changes(self.book, self.cfg)
        self.assertEqual(len(res["apply"]), 1)
        self.assertEqual(res["conflicts"], [])

    def test_external_csv_edit_triggers_conflict(self) -> None:
        table = table_io.read_all(self.cfg)
        table["item.iron_sword.name"]["en"] = "Steel Sword"
        table_io.write_all(table, self.cfg)

        self.edit_text("item.iron_sword.name", "en", "Bronze Sword")
        res = workbook.plan_changes(self.book, self.cfg)
        self.assertEqual(len(res["conflicts"]), 1)
        self.assertEqual(res["apply"], [])

    def test_validation_rejects_bad_slots_refs_cycles_and_dialogue_newlines(self) -> None:
        self.edit_text("feedback.order", "en", "<hero> earned <amount> Credits.")
        self.edit_text("item.iron_sword.name", "en", "{item.missing.name}")
        self.edit_text("dialogue.blacksmith.greeting.1", "en", "Line 1\nLine 2")
        res = workbook.plan_changes(self.book, self.cfg)
        reasons = " ".join(e["reason"] for e in res["errors"])
        self.assertIn("<slot>", reasons)
        self.assertIn("does not exist", reasons)
        self.assertIn("line breaks", reasons)
        self.assertNotEqual(workbook.apply(self.book, self.cfg), 0)
        # Atomic: CSV untouched
        self.assertEqual(table_io.read_all(self.cfg)["item.iron_sword.name"]["en"], "Iron Sword")

    def test_reference_cycle_is_rejected(self) -> None:
        self.edit_text("item.iron_sword.name", "en", "{npc.blacksmith.speaker}")
        self.edit_text("npc.blacksmith.speaker", "en", "{item.iron_sword.name}")
        res = workbook.plan_changes(self.book, self.cfg)
        self.assertTrue(any("Circular reference" in e["reason"] for e in res["errors"]))

    def test_export_refuses_to_drop_pending_edits_unless_forced(self) -> None:
        self.edit_text("item.iron_sword.name", "en", "Copper Sword")
        with self.assertRaises(SystemExit):
            workbook.export(self.book, self.cfg, overwrite=True)
        workbook.export(self.book, self.cfg, overwrite=True, force=True)
        self.assertEqual(workbook.plan_changes(self.book, self.cfg)["apply"], [])

    def test_glossary_rules_and_sheet_round_trip(self) -> None:
        # Avoided word outside dialogue rejected; allow exception ("Energy Drink") & non-word-boundary ("Synergy") accepted;
        # dialogue.* skipped
        self.edit_text("feedback.order", "en", "<player> earned <amount> Gold.")
        self.edit_text("ui.sample.button", "en", "Energy Drink Synergy")
        self.edit_text("dialogue.blacksmith.greeting.2", "en", "Take my Gold!")
        res = workbook.plan_changes(self.book, self.cfg)
        reasons = [e["reason"] for e in res["errors"]]
        self.assertEqual(len(reasons), 1, reasons)
        self.assertIn("avoided term 'Gold'", reasons[0])

        # Edit existing glossary row and append a new row
        workbook.export(self.book, self.cfg, overwrite=True, force=True)
        _mutate_xlsx_cell(self.book, workbook.GLOSSARY_SHEET, 2, "Definition", "Updated currency definition.")
        _mutate_xlsx_cell(self.book, workbook.GLOSSARY_SHEET, 4, "Term", "Mana")
        _mutate_xlsx_cell(self.book, workbook.GLOSSARY_SHEET, 4, "Category", "Mechanic")
        _mutate_xlsx_cell(self.book, workbook.GLOSSARY_SHEET, 4, "Avoid", "MP")
        self.assertEqual(workbook.apply(self.book, self.cfg), 0)
        g_rows = {r["term"]: r for r in glossary.read(self.cfg)}
        self.assertEqual(g_rows["Credits"]["definition"], "Updated currency definition.")
        self.assertEqual(g_rows["Mana"]["avoid"], "MP")

    def test_set_entry_and_validate_disk(self) -> None:
        self.assertEqual(workbook.validate_disk(self.cfg), [])
        code = workbook.set_entry("ui.sample.new_label", "Settings", "en", "Main menu button", self.cfg)
        self.assertEqual(code, 0)
        self.assertEqual(table_io.read_all(self.cfg)["ui.sample.new_label"]["en"], "Settings")
        self.assertEqual(workbook.validate_disk(self.cfg), [])


class LocaleToolTests(SandboxBase):
    def test_sheets_apply_status_accept_prune_review(self) -> None:
        sheets_dir = self.tmp / "sheets"
        self.assertEqual(locale_tool.main(["sheets", "de", "--out", str(sheets_dir), "--config", str(self._write_cfg())]), 0)
        sheet_files = sorted(sheets_dir.glob("sheet_*.md"))
        self.assertTrue(len(sheet_files) >= 1)
        content = sheet_files[0].read_text(encoding="utf-8")
        # Referenced term item.iron_sword.name appears first
        self.assertIn("item.iron_sword.name", content)

        # Apply valid + invalid batch
        batch = self.tmp / "de_batch.json"
        batch.write_text(json.dumps({
            "item.iron_sword.name": "Eisenschwert",
            "ui.sample.button": "Herstellen",
            "feedback.order": "<wrong> earned <amount>.",  # invalid slot
        }), encoding="utf-8")
        cfg_file = self._write_cfg()
        self.assertEqual(locale_tool.main(["apply", "de", str(batch), "--config", str(cfg_file)]), 1)
        de_rows = table_io.read_locale("de", self.cfg)
        self.assertIn("item.iron_sword.name", de_rows)
        self.assertIn("ui.sample.button", de_rows)
        self.assertNotIn("feedback.order", de_rows)

        # max_width rejection
        wide = self.tmp / "de_wide.json"
        wide.write_text(json.dumps({"ui.sample.button": "SuperLongButtonLabelOver12"}), encoding="utf-8")
        self.assertEqual(locale_tool.main(["apply", "de", str(wide), "--config", str(cfg_file)]), 1)

        # Stale detection & accept
        table = table_io.read_all(self.cfg)
        table["item.iron_sword.name"]["en"] = "Iron Longsword"
        table_io.write_all(table, self.cfg)
        rep = locale_tool.locale_report(locale_tool.load_table(self.cfg, ["de"]), "de", self.cfg)
        self.assertIn("item.iron_sword.name", rep["stale"])
        self.assertEqual(locale_tool.main(["accept", "de", "item.iron_sword.name", "--config", str(cfg_file)]), 0)
        rep2 = locale_tool.locale_report(locale_tool.load_table(self.cfg, ["de"]), "de", self.cfg)
        self.assertEqual(rep2["stale"], [])

        # Orphan prune
        de_rows = table_io.read_locale("de", self.cfg)
        de_rows["ui.deleted.row"] = {"source": "Old", "text": "Alt"}
        table_io.write_locale("de", de_rows, self.cfg)
        self.assertEqual(locale_tool.main(["prune", "de", "--config", str(cfg_file)]), 0)
        self.assertNotIn("ui.deleted.row", table_io.read_locale("de", self.cfg))

        # Review output (auto-creates missing parent directory)
        review_out = self.tmp / "nested_review" / "review_de.md"
        self.assertEqual(locale_tool.main(["review", "de", "--out", str(review_out), "--config", str(cfg_file)]), 0)
        self.assertIn("Eisenschwert", review_out.read_text(encoding="utf-8"))

    def _write_cfg(self) -> pathlib.Path:
        cfg_file = self.tmp / "localization" / "text_table.json"
        cfg_file.parent.mkdir(parents=True, exist_ok=True)
        cfg_file.write_text(json.dumps({
            "text_dir": "localization/text",
            "locales_dir": "localization/text/locales",
            "glossary_path": "localization/glossary.csv",
            "workbook_path": "tools/text_table/text_table.xlsx",
            "dialogue_dir": "demo/dialogue",
            "source_locale": "en",
            "inline_locales": ["en", "es", "fr"],
            "extra_locales": ["de", "pt_BR"],
            "extra_fallback_locale": "en",
            "categories": self.cfg.categories,
            "prefix_category": self.cfg.prefix_category,
            "reference_categories": self.cfg.reference_categories,
            "glossary_categories": list(self.cfg.glossary_categories),
            "glossary_skip_prefixes": list(self.cfg.glossary_skip_prefixes),
            "excluded_prefixes": list(self.cfg.excluded_prefixes),
            "excluded_ids": list(self.cfg.excluded_ids),
        }), encoding="utf-8")
        return cfg_file


class RepoSampleIntegrationTests(unittest.TestCase):
    def test_repo_sample_tables_validate_cleanly(self) -> None:
        cfg = load_config()
        self.assertEqual(workbook.validate_disk(cfg), [])
        self.assertEqual(workbook.sync_dialogue(table_io.read_all(cfg), cfg, write=False), [])
        table = locale_tool.load_table(cfg)
        for loc in table_io.existing_locales(cfg):
            rep = locale_tool.locale_report(table, loc, cfg)
            self.assertEqual(rep["missing"], [], f"{loc} missing rows")
            self.assertEqual(rep["stale"], [], f"{loc} stale rows")
            self.assertEqual(rep["orphan"], [], f"{loc} orphan rows")
            self.assertEqual(rep["errors"], [], f"{loc} errors")


if __name__ == "__main__":
    unittest.main()
