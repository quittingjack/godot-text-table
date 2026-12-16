#!/usr/bin/env python3
"""Excel/XLSX editing workflow and CSV validator for Godot Text Table.

Usage (from project root):
    python tools/text_table/workbook.py export [--workbook PATH] [--config PATH] [--overwrite] [--force]
    python tools/text_table/workbook.py check  [--workbook PATH] [--config PATH]
    python tools/text_table/workbook.py apply  [--workbook PATH] [--config PATH]
    python tools/text_table/workbook.py validate [--config PATH]
    python tools/text_table/workbook.py sync-dialogue [--config PATH]
    python tools/text_table/workbook.py set <id> <text> [--locale LOCALE] [--note NOTE] [--config PATH]

Zero external Python dependencies: uses Python's standard library for CSV and XLSX I/O.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import io
import json
import pathlib
import re
import sys
import uuid

if __package__:
    from .config import TextTableConfig, load_config
    from . import glossary, table_io, xlsx_io
else:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from config import TextTableConfig, load_config  # noqa: E402
    import glossary  # noqa: E402
    import table_io  # noqa: E402
    import xlsx_io  # noqa: E402

TEXT_SHEET = "Text"
REFERENCE_SHEET = "Reference"
GLOSSARY_SHEET = "Glossary"
BASE_SHEET = "_base"
GLOSSARY_BASE_SHEET = "_glossary_base"
META_SHEET = "_meta"
GLOSSARY_KEY_PREFIX = "Glossary:"

PLACEHOLDER = re.compile(r"%[-+ 0#]*\d*(?:\.\d+)?[sdfixXcv]")
BBCODE_TAG = re.compile(r"\[(/?)([a-zA-Z_]+)[^\]]*\]")
DIALOGUE_CONTROL = re.compile(
    r"^(~|=>|=><|#|- |if\b|elif\b|else\b|do\b|do!|set\b|while\b|match\b|when\b|import\b|using\b|%)"
)
STATIC_ID = re.compile(r"\[ID:([^\]]+)\]")


def subcategory(text_id: str) -> str:
    parts = text_id.split(".")
    return parts[1] if len(parts) > 2 else parts[0]


def _text_columns(cfg: TextTableConfig) -> list[str]:
    return ["Category", "Subcategory", "ID", cfg.source_locale, "Preview", "Note", *cfg.non_source_inline_locales]


def _editable_column_map(cfg: TextTableConfig) -> dict[str, str]:
    mapping = {cfg.source_locale: cfg.source_locale, "Note": "note"}
    for loc in cfg.non_source_inline_locales:
        mapping[loc] = loc
    return mapping


def _glossary_column_map(cfg: TextTableConfig) -> dict[str, str]:
    mapping = {
        "Term": "term",
        "Category": "category",
        "Definition": "definition",
        "Avoid": "avoid",
        "Allow": "allow",
    }
    for loc in cfg.non_source_inline_locales:
        mapping[loc] = loc
    mapping["Note"] = "note"
    return mapping


# ---------- Export ----------

def export(path: pathlib.Path, cfg: TextTableConfig | None = None,
           overwrite: bool = False, force: bool = False) -> pathlib.Path:
    cfg = cfg or load_config()
    if path.exists():
        if not overwrite:
            raise SystemExit(f"{path} already exists; pass --overwrite to replace it.")
        if not force:
            pending = plan_changes(path, cfg)
            if pending["apply"] or pending["conflicts"] or pending["errors"] or pending["unknown"]:
                report(pending, applied=False)
                raise SystemExit(
                    "Workbook has unapplied edits; refusing to overwrite. Apply them first or pass --force to discard."
                )

    table = table_io.read_all(cfg)
    cat_order = list(cfg.categories)

    def sort_key(text_id: str) -> tuple[int, str]:
        cat = table[text_id]["category"]
        idx = cat_order.index(cat) if cat in cat_order else len(cat_order)
        return (idx, text_id)

    ids = sorted(table, key=sort_key)
    columns = _text_columns(cfg)
    editable_map = _editable_column_map(cfg)
    editable_indices = {i for i, col in enumerate(columns) if col in editable_map}
    wrap_indices = {i for i, col in enumerate(columns) if col in editable_map or col == "Preview"}

    text_rows: list[list[str]] = [columns]
    for text_id in ids:
        row = table[text_id]
        cat_label = cfg.categories.get(row["category"], row["category"])
        preview = table_io.resolve(table, text_id, cfg.source_locale, cfg)
        entry = [cat_label, subcategory(text_id), text_id, row.get(cfg.source_locale, ""), preview, row.get("note", "")]
        for loc in cfg.non_source_inline_locales:
            entry.append(row.get(loc, ""))
        text_rows.append(entry)

    widths = [14.0, 18.0, 38.0, 48.0, 48.0, 28.0] + [44.0 for _ in cfg.non_source_inline_locales]
    sheets: list[xlsx_io.SheetSpec] = [
        xlsx_io.SheetSpec(
            name=TEXT_SHEET,
            rows=text_rows,
            widths=widths,
            editable_cols=editable_indices,
            wrap_cols=wrap_indices,
            freeze_rows=1,
            freeze_cols=3,
            auto_filter=True,
        )
    ]

    # Reference lookup sheet for common entity names ({item.xxx.name}, {npc.xxx.name}, ...)
    ref_cats = set(cfg.reference_categories)
    ref_header = ["Category", "Subcategory", "ID", cfg.source_locale]
    if cfg.non_source_inline_locales:
        ref_header.append(cfg.non_source_inline_locales[0])
    ref_rows: list[list[str]] = [ref_header]
    for text_id in ids:
        row = table[text_id]
        suffix = text_id.rsplit(".", 1)[-1]
        if (not ref_cats or row["category"] in ref_cats) and suffix in ("name", "speaker", "role", "title"):
            item = [
                cfg.categories.get(row["category"], row["category"]),
                subcategory(text_id),
                text_id,
                row.get(cfg.source_locale, ""),
            ]
            if cfg.non_source_inline_locales:
                item.append(row.get(cfg.non_source_inline_locales[0], ""))
            ref_rows.append(item)

    if len(ref_rows) > 1:
        ref_widths = [14.0, 16.0, 36.0, 28.0] + ([28.0] if len(ref_header) > 4 else [])
        sheets.append(
            xlsx_io.SheetSpec(
                name=REFERENCE_SHEET,
                rows=ref_rows,
                widths=ref_widths,
                editable_cols=set(),
                wrap_cols=set(),
                freeze_rows=1,
                auto_filter=True,
            )
        )

    # Glossary sheet (if glossary file exists)
    glossary_rows = glossary.read(cfg)
    if cfg.glossary_path is not None and cfg.glossary_path.exists():
        g_map = _glossary_column_map(cfg)
        g_cols = list(g_map.keys())
        g_sheet_rows = [g_cols] + [[row.get(field, "") for field in g_map.values()] for row in glossary_rows]
        g_widths = [16.0, 14.0, 44.0, 24.0, 20.0] + [24.0 for _ in cfg.non_source_inline_locales] + [34.0]
        sheets.append(
            xlsx_io.SheetSpec(
                name=GLOSSARY_SHEET,
                rows=g_sheet_rows,
                widths=g_widths,
                editable_cols=set(range(1, len(g_cols))),
                wrap_cols={2, len(g_cols) - 1},
                freeze_rows=1,
                freeze_cols=1,
                auto_filter=True,
            )
        )

    # Hidden _base snapshot
    base_rows = [["id", *cfg.editable_fields]]
    for text_id in ids:
        base_rows.append([text_id, *[table[text_id].get(f, "") for f in cfg.editable_fields]])
    sheets.append(xlsx_io.SheetSpec(name=BASE_SHEET, rows=base_rows, hidden=True))

    # Hidden _glossary_base snapshot
    if cfg.glossary_path is not None and cfg.glossary_path.exists():
        g_base_rows = [cfg.glossary_header]
        for row in glossary_rows:
            g_base_rows.append([row.get(f, "") for f in cfg.glossary_header])
        sheets.append(xlsx_io.SheetSpec(name=GLOSSARY_BASE_SHEET, rows=g_base_rows, hidden=True))

    # Hidden _meta snapshot (preserves workbook UUID even if spreadsheet app strips docProps/core.xml)
    workbook_id = str(uuid.uuid4())
    timestamp = datetime.now().isoformat(timespec="seconds")
    meta_rows = [
        ["key", "value"],
        ["workbook_id", workbook_id],
        ["exported_at", timestamp],
        ["source_locale", cfg.source_locale],
    ]
    sheets.append(xlsx_io.SheetSpec(name=META_SHEET, rows=meta_rows, hidden=True))

    xlsx_io.write_xlsx(
        path,
        sheets,
        identifier=workbook_id,
        description=f"godot-text-table export {timestamp}",
    )
    print(f"Exported {len(ids)} text rows to {path}")
    return path


# ---------- Read & 3-way diff ----------

def _read_glossary_sheets(wb: xlsx_io.WorkbookData, cfg: TextTableConfig) -> tuple[dict[str, dict], dict[str, dict]]:
    if GLOSSARY_SHEET not in wb.sheets or GLOSSARY_BASE_SHEET not in wb.sheets:
        return {}, {}
    g_map = _glossary_column_map(cfg)
    g_fields = [f for f in cfg.glossary_header if f != "term"]

    ws_rows = wb.sheets[GLOSSARY_SHEET]
    if not ws_rows:
        return {}, {}
    header = ws_rows[0]
    for col_name in g_map:
        if col_name not in header:
            raise SystemExit(f"'{GLOSSARY_SHEET}' sheet header was modified (missing column '{col_name}').")

    cells: dict[str, dict] = {}
    for line_no, values in enumerate(ws_rows[1:], start=2):
        row = {
            field: (values[header.index(name)] if header.index(name) < len(values) else "").strip()
            for name, field in g_map.items()
        }
        term = row.get("term", "")
        if not term:
            continue
        where = f"{GLOSSARY_SHEET} row {line_no}"
        if term in cells:
            raise SystemExit(f"{where}: duplicate glossary term '{term}'")
        cells[term] = {**{field: row.get(field, "") for field in g_fields}, "_row": where}

    base: dict[str, dict] = {}
    for values in wb.sheets[GLOSSARY_BASE_SHEET][1:]:
        if values and values[0]:
            base[values[0]] = {
                field: (values[i] if i < len(values) else "")
                for i, field in enumerate(cfg.glossary_header)
                if field != "term"
            }
    return cells, base


def read_workbook(path: pathlib.Path, cfg: TextTableConfig | None = None) -> tuple[
    str, dict[str, dict], dict[str, dict], dict[str, dict], dict[str, dict]
]:
    cfg = cfg or load_config()
    wb = xlsx_io.read_xlsx(path)
    if TEXT_SHEET not in wb.sheets or BASE_SHEET not in wb.sheets:
        raise SystemExit(f"{path} is not a valid Text Table workbook (missing '{TEXT_SHEET}' or '{BASE_SHEET}' sheet).")

    editable_map = _editable_column_map(cfg)
    ws_rows = wb.sheets[TEXT_SHEET]
    if not ws_rows:
        raise SystemExit(f"'{TEXT_SHEET}' sheet is empty.")
    header = ws_rows[0]
    required = ["ID", *editable_map.keys()]
    try:
        col_idx = {name: header.index(name) for name in required}
    except ValueError as err:
        raise SystemExit(f"'{TEXT_SHEET}' sheet header was modified: {err}")

    cells: dict[str, dict] = {}
    for line_no, values in enumerate(ws_rows[1:], start=2):
        id_col = col_idx["ID"]
        text_id = values[id_col].strip() if id_col < len(values) else ""
        if not text_id:
            continue
        where = f"{TEXT_SHEET} row {line_no}"
        if text_id in cells:
            raise SystemExit(f"{where}: duplicate text ID '{text_id}'")
        row_data = {
            field: (values[col_idx[name]] if col_idx[name] < len(values) else "")
            for name, field in editable_map.items()
        }
        row_data["_row"] = where
        cells[text_id] = row_data

    base_rows = wb.sheets[BASE_SHEET]
    base_header = base_rows[0] if base_rows else ["id", *cfg.editable_fields]
    base: dict[str, dict] = {}
    for values in base_rows[1:]:
        if values and values[0]:
            base[values[0]] = {
                field: (values[i] if i < len(values) else "")
                for i, field in enumerate(base_header)
                if field != "id"
            }

    g_cells, g_base = _read_glossary_sheets(wb, cfg)
    return wb.identifier, cells, base, g_cells, g_base


def history_path(identifier: str, cfg: TextTableConfig) -> pathlib.Path:
    return cfg.history_dir / f"{identifier or 'unknown'}.json"


def load_history(identifier: str, cfg: TextTableConfig) -> dict:
    path = history_path(identifier, cfg)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def plan_changes(path: pathlib.Path, cfg: TextTableConfig | None = None) -> dict:
    cfg = cfg or load_config()
    identifier, cells, base, term_cells, term_base = read_workbook(path, cfg)
    history = load_history(identifier, cfg)
    repo = table_io.read_all(cfg)
    result: dict = {
        "identifier": identifier,
        "apply": [],
        "already": [],
        "conflicts": [],
        "errors": [],
        "unknown": [],
        "table": repo,
    }

    for text_id, cell in cells.items():
        if text_id not in repo:
            result["unknown"].append((cell["_row"], text_id))
            continue
        for field in cfg.editable_fields:
            new = cell.get(field, "")
            reference = history.get(text_id, {}).get(field, base.get(text_id, {}).get(field))
            if reference is None or new == reference:
                continue
            current = repo[text_id].get(field, "")
            entry = {
                "row": cell["_row"],
                "id": text_id,
                "field": field,
                "base": reference,
                "current": current,
                "new": new,
            }
            if current == new:
                result["already"].append(entry)
            elif current == reference:
                result["apply"].append(entry)
            else:
                result["conflicts"].append(entry)

    terms = _plan_glossary(result, term_cells, term_base, history, cfg)
    text_entries = [e for e in result["apply"] if not e["id"].startswith(GLOSSARY_KEY_PREFIX)]
    candidate = {i: dict(r) for i, r in repo.items()}
    for entry in text_entries:
        candidate[entry["id"]][entry["field"]] = entry["new"]

    for entry in text_entries:
        for message in validate_field(candidate, entry["id"], entry["field"], repo[entry["id"]], cfg, terms):
            result["errors"].append({**entry, "reason": message})

    for chain in table_io.reference_cycles(candidate, cfg):
        result["errors"].append({
            "row": "",
            "id": chain[0],
            "field": cfg.source_locale,
            "base": "",
            "current": "",
            "new": "",
            "reason": f"Circular reference: {' -> '.join(chain)}",
        })

    result["candidate"] = candidate
    return result


def _plan_glossary(result: dict, cells: dict, base: dict, history: dict, cfg: TextTableConfig) -> list[dict]:
    repo = glossary.read(cfg)
    rows = [dict(row) for row in repo]
    by_term = {row["term"]: row for row in rows}
    current_rows = {row["term"]: row for row in repo}
    g_fields = [f for f in cfg.glossary_header if f != "term"]

    for term, cell in cells.items():
        key = GLOSSARY_KEY_PREFIX + term
        if term not in base and term not in current_rows:
            by_term[term] = {"term": term, **{field: cell.get(field, "") for field in g_fields}}
            rows.append(by_term[term])
            result["apply"].append({
                "row": cell["_row"],
                "id": key,
                "field": "term",
                "base": "",
                "current": "",
                "new": term,
            })
            continue
        for field in g_fields:
            new = cell.get(field, "")
            reference = history.get(key, {}).get(field, base.get(term, {}).get(field))
            if reference is None or new == reference:
                continue
            if term not in current_rows:
                result["errors"].append({
                    "row": cell["_row"],
                    "id": key,
                    "field": field,
                    "base": reference,
                    "current": "",
                    "new": new,
                    "reason": "Term was removed from glossary.csv after export",
                })
                break
            current = current_rows[term].get(field, "")
            entry = {
                "row": cell["_row"],
                "id": key,
                "field": field,
                "base": reference,
                "current": current,
                "new": new,
            }
            if current == new:
                result["already"].append(entry)
            elif current == reference:
                result["apply"].append(entry)
                by_term[term][field] = new
            else:
                result["conflicts"].append(entry)

    for message in glossary.problems(rows, cfg):
        result["errors"].append({
            "row": GLOSSARY_SHEET,
            "id": GLOSSARY_SHEET,
            "field": "term",
            "base": "",
            "current": "",
            "new": "",
            "reason": message,
        })
    result["glossary"] = rows
    return rows


# ---------- Validation ----------

def _unbalanced_tags(text: str) -> list[str]:
    balance: dict[str, int] = {}
    for closing, name in BBCODE_TAG.findall(text):
        if name.startswith("ID") or name.startswith("#") or name in ("if", "wait", "do", "set"):
            continue
        balance[name.lower()] = balance.get(name.lower(), 0) + (-1 if closing else 1)
    return sorted(name for name, count in balance.items() if count != 0)


def _code_slots(value: str) -> list[str]:
    return sorted(s for s in table_io.SLOT.findall(value) if not s.startswith("key_"))


def validate_field(table: dict, text_id: str, field: str, original: dict,
                   cfg: TextTableConfig | None = None, terms: list[dict] | None = None) -> list[str]:
    """Validate a single edited cell. Returns a list of error strings."""
    cfg = cfg or load_config()
    errors: list[str] = []
    row = table[text_id]
    text = row.get(field, "")
    source_loc = cfg.source_locale
    if field == "note":
        return errors
    if field == source_loc and not text.strip():
        errors.append(f"Source text ({source_loc}) cannot be empty")
    if not text:
        return errors

    source_slots = _code_slots(original.get(source_loc, ""))
    if _code_slots(text) != source_slots:
        expected = " ".join(f"<{s}>" for s in source_slots) or "(none)"
        errors.append(f"<slot> placeholders are filled by code and cannot be added/renamed/removed (expected: {expected})")

    if PLACEHOLDER.findall(text) != PLACEHOLDER.findall(original.get(source_loc, "")):
        errors.append("Printf placeholders (%d/%s/etc.) must match the source text")

    for ref in table_io.REFERENCE.findall(text):
        if ref not in table:
            errors.append(f"Referenced text ID does not exist: {{{ref}}}")

    unbalanced = _unbalanced_tags(text)
    if unbalanced:
        errors.append(f"Unbalanced BBCode tags: {', '.join(unbalanced)}")

    if field == source_loc and glossary.checks(text_id, cfg):
        g_rows = glossary.read(cfg) if terms is None else terms
        errors += glossary.format_violations(text_id, glossary.violations(g_rows, text))

    if text_id.startswith("dialogue."):
        if "\n" in text:
            errors.append("Dialogue lines cannot contain line breaks")
        if field == source_loc and (DIALOGUE_CONTROL.match(text) or text != text.strip()):
            errors.append("Dialogue lines cannot start with dialogue syntax (~, =>, #, -, if/do) or leading/trailing spaces")
    return errors


def validate_disk(cfg: TextTableConfig | None = None) -> list[str]:
    """Validate all CSVs and glossary directly on disk without needing an XLSX workbook."""
    cfg = cfg or load_config()
    errors: list[str] = []
    try:
        table = table_io.read_all(cfg)
    except ValueError as err:
        return [str(err)]

    if not table:
        return [f"No text rows found in {cfg.text_dir}"]

    terms = glossary.read(cfg)
    errors += [f"Glossary: {msg}" for msg in glossary.problems(terms, cfg)]

    # Check canonical formatting of each category CSV
    for category in cfg.categories:
        path = table_io.file_path(category, cfg)
        if not path.exists():
            continue
        rows_for_cat = [{**row, "id": tid} for tid, row in table.items() if row["category"] == category]
        expected_csv = table_io.serialize(rows_for_cat, cfg)
        if path.read_text(encoding="utf-8") != expected_csv:
            errors.append(f"{cfg.display_path(path)}: not in canonical format (sort order, quoting, or line endings)")

    for text_id, row in sorted(table.items()):
        if not table_io.is_text_id(text_id):
            errors.append(f"{text_id}: invalid ID format (use lowercase dot-separated segments)")
        expected_cat = table_io.category_of(text_id, cfg)
        if expected_cat and expected_cat != row["category"]:
            errors.append(f"{text_id}: found in {row['category']}.csv, expected {expected_cat}.csv")
        for loc in cfg.inline_locales:
            for msg in validate_field(table, text_id, loc, row, cfg, terms):
                errors.append(f"{text_id} [{loc}]: {msg}")

    for chain in table_io.reference_cycles(table, cfg):
        errors.append(f"Circular reference: {' -> '.join(chain)}")

    return errors


# ---------- Dialogue mirror sync ----------

def sync_dialogue(table: dict, cfg: TextTableConfig | None = None, write: bool = True) -> list[str]:
    """Update [ID:x] mirror lines in cfg.dialogue_dir/*.dialogue from source-locale CSV text."""
    cfg = cfg or load_config()
    if cfg.dialogue_dir is None or not cfg.dialogue_dir.exists():
        return []
    changed: list[str] = []
    source_loc = cfg.source_locale
    for path in sorted(cfg.dialogue_dir.glob("*.dialogue")):
        with io.open(path, encoding="utf-8", newline="") as f:
            content = f.read()
        lines = content.split("\n")
        for index, line in enumerate(lines):
            m = STATIC_ID.search(line)
            if not m or m.group(1) not in table:
                continue
            new_text = table[m.group(1)].get(source_loc, "")
            body = line.lstrip("\t ")
            indent = line[: len(line) - len(body)]
            if " [ID:" not in body:
                continue
            text_end = body.index(" [ID:")
            if body.startswith("- "):
                lines[index] = indent + "- " + new_text + body[text_end:]
            else:
                sep = body.find(": ")
                start = sep + 2 if 0 < sep < text_end else 0
                lines[index] = indent + body[:start] + new_text + body[text_end:]
        new_content = "\n".join(lines)
        if new_content != content:
            changed.append(cfg.display_path(path))
            if write:
                with io.open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(new_content)
    return changed


# ---------- Reporting & Apply ----------

def report(result: dict, applied: bool) -> int:
    lines: list[str] = []
    for row, text_id in result["unknown"]:
        lines.append(f"[ERROR] {row}: unknown ID '{text_id}' (add new IDs to CSV first, not in Excel)")
    for e in result["errors"]:
        prefix = f"{e['row']} " if e["row"] else ""
        lines.append(f"[ERROR] {prefix}{e['id']} [{e['field']}]: {e['reason']}")
    for e in result["conflicts"]:
        lines.append(
            f"[CONFLICT] {e['row']} {e['id']} [{e['field']}]: CSV changed after export "
            f"(CSV={e['current']!r} vs XLSX={e['new']!r}) -- skipped"
        )
    verb = "APPLIED" if applied else "PENDING"
    for e in result["apply"]:
        lines.append(f"[{verb}] {e['id']} [{e['field']}]: {e['base']!r} -> {e['new']!r}")
    blocked = bool(result["errors"] or result["unknown"])
    summary = (
        f"Summary: {len(result['apply'])} change(s), {len(result['already'])} already up-to-date, "
        f"{len(result['conflicts'])} conflict(s), {len(result['errors']) + len(result['unknown'])} error(s)"
    )
    if blocked:
        summary += " -- aborted (no files written because of errors)"
    print("\n".join([*lines, summary]))
    return 1 if blocked else 0


def apply(path: pathlib.Path, cfg: TextTableConfig | None = None) -> int:
    cfg = cfg or load_config()
    result = plan_changes(path, cfg)
    if result["errors"] or result["unknown"]:
        return report(result, applied=False)

    table = result["candidate"]
    written = table_io.write_all(table, cfg)
    if any(entry["id"].startswith(GLOSSARY_KEY_PREFIX) for entry in result["apply"]):
        glossary.write(result["glossary"], cfg)
        if cfg.glossary_path is not None:
            written.append(cfg.glossary_path)
    dialogue_changed = sync_dialogue(table, cfg)

    history = load_history(result["identifier"], cfg)
    g_fields = [f for f in cfg.glossary_header if f != "term"]
    added = {GLOSSARY_KEY_PREFIX + row["term"]: row for row in result["glossary"]}
    for entry in result["apply"] + result["already"]:
        if entry["field"] == "term":
            history[entry["id"]] = {field: added[entry["id"]].get(field, "") for field in g_fields}
            continue
        history.setdefault(entry["id"], {})[entry["field"]] = entry["new"]

    cfg.history_dir.mkdir(parents=True, exist_ok=True)
    history_path(result["identifier"], cfg).write_text(
        json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    code = report(result, applied=True)
    for p in written:
        print(f"Wrote {cfg.display_path(p)}")
    for p in dialogue_changed:
        print(f"Synced dialogue {p}")
    return code


def set_entry(text_id: str, text: str, locale: str | None = None, note: str | None = None,
              cfg: TextTableConfig | None = None) -> int:
    """Safely add or update a single text table entry and rewrite its category CSV canonically."""
    cfg = cfg or load_config()
    target_locale = locale or cfg.source_locale
    if target_locale not in cfg.inline_locales:
        print(f"[ERROR] Locale '{target_locale}' is not an inline locale ({', '.join(cfg.inline_locales)}). Use locale_tool.py for extra locales.")
        return 1
    if not table_io.is_text_id(text_id):
        print(f"[ERROR] Invalid text ID format: '{text_id}' (expected lowercase dot-separated segments like ui.menu.play)")
        return 1
    category = table_io.category_of(text_id, cfg)
    if not category:
        prefix = text_id.split(".", 1)[0]
        print(f"[ERROR] Unregistered prefix '{prefix}' for '{text_id}'. Register it in text_table.json.")
        return 1

    table = table_io.read_all(cfg)
    existed = text_id in table
    row = dict(table.get(text_id, {loc: "" for loc in cfg.inline_locales} | {"note": "", "category": category}))
    original = dict(row)
    row[target_locale] = text
    if note is not None:
        row["note"] = note
    table[text_id] = row

    if existed:
        errs = validate_field(table, text_id, target_locale, original, cfg)
        if errs:
            for err in errs:
                print(f"[ERROR] {err}")
            return 1
    cycles = table_io.reference_cycles(table, cfg)
    if cycles:
        for chain in cycles:
            print(f"[ERROR] Circular reference: {' -> '.join(chain)}")
        return 1

    written = table_io.write_all(table, cfg)
    dialogue_changed = sync_dialogue(table, cfg) if target_locale == cfg.source_locale else []
    verb = "Updated" if existed else "Added"
    print(f"[OK] {verb} {text_id} [{target_locale}]")
    for p in written:
        print(f"Wrote {cfg.display_path(p)}")
    for p in dialogue_changed:
        print(f"Synced dialogue {p}")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)

    def add_common(p: argparse.ArgumentParser, with_workbook: bool = True) -> None:
        p.add_argument("--config", type=pathlib.Path, default=None, help="Path to text_table.json")
        if with_workbook:
            p.add_argument("--workbook", type=pathlib.Path, default=None, help="Path to XLSX workbook")

    p_export = sub.add_parser("export", help="Export CSV tables and glossary to XLSX")
    add_common(p_export, with_workbook=True)
    p_export.add_argument("--overwrite", action="store_true", help="Replace existing workbook if no pending edits")
    p_export.add_argument("--force", action="store_true", help="Replace existing workbook even if it has pending edits")

    p_check = sub.add_parser("check", help="Preview 3-way diff, conflicts, and validation errors")
    add_common(p_check, with_workbook=True)

    p_apply = sub.add_parser("apply", help="Validate and apply XLSX edits back to CSV files")
    add_common(p_apply, with_workbook=True)

    p_val = sub.add_parser("validate", help="Validate all CSV tables and glossary directly on disk")
    add_common(p_val, with_workbook=False)

    p_sync = sub.add_parser("sync-dialogue", help="Sync [ID:...] lines in .dialogue files from source CSV")
    add_common(p_sync, with_workbook=False)

    p_set = sub.add_parser("set", help="Safely add or update a single inline text entry")
    add_common(p_set, with_workbook=False)
    p_set.add_argument("id", help="Text ID (e.g. ui.menu.start)")
    p_set.add_argument("text", help="Text value")
    p_set.add_argument("--locale", default=None, help="Target inline locale (defaults to source_locale)")
    p_set.add_argument("--note", default=None, help="Optional translator note")

    args = parser.parse_args(argv)
    cfg = load_config(args.config)

    if args.action == "validate":
        errors = validate_disk(cfg)
        if errors:
            for err in errors:
                print(f"[ERROR] {err}")
            print(f"Validation failed with {len(errors)} error(s).")
            return 1
        table = table_io.read_all(cfg)
        print(f"[OK] Validated {len(table)} text rows across {len(cfg.categories)} categories with 0 errors.")
        return 0

    if args.action == "sync-dialogue":
        changed = sync_dialogue(table_io.read_all(cfg), cfg)
        print("\n".join(f"Synced dialogue {p}" for p in changed) or "[OK] Dialogue files are already in sync.")
        return 0

    if args.action == "set":
        return set_entry(args.id, args.text, args.locale, args.note, cfg)

    wb_path = args.workbook or cfg.workbook_path
    if args.action == "export":
        export(wb_path, cfg, overwrite=(args.overwrite or args.force), force=args.force)
        return 0

    if not wb_path.exists():
        print(f"[ERROR] Workbook not found: {wb_path}\nRun 'export' first.")
        return 1

    if args.action == "check":
        return report(plan_changes(wb_path, cfg), applied=False)
    return apply(wb_path, cfg)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main(sys.argv[1:]))
