#!/usr/bin/env python3
"""Extra-locale translation pipeline tool (localization/text/locales/<lang>.csv).

Usage (from project root):
    python tools/text_table/locale_tool.py status [locales...] [--list] [--config PATH]
    python tools/text_table/locale_tool.py sheets <locale> --out <dir> [--limit N] [--stale] [--config PATH]
    python tools/text_table/locale_tool.py apply  <locale> <json_files...> [--config PATH]
    python tools/text_table/locale_tool.py add    <json_file> [--config PATH]
    python tools/text_table/locale_tool.py review <locale> [--prefix ui.] [--out FILE] [--config PATH]
    python tools/text_table/locale_tool.py accept <locale> <ids...> [--config PATH]
    python tools/text_table/locale_tool.py prune  [locales...] [--config PATH]
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

if __package__:
    from .config import TextTableConfig, load_config
    from . import table_io, workbook
else:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from config import TextTableConfig, load_config  # noqa: E402
    import table_io  # noqa: E402
    import workbook  # noqa: E402

WIDTH_LIMIT = re.compile(r"\[max_width=(\d+)\]")
COLOR_TAG = re.compile(r"\[color=[^\]]*\]")
INTERPOLATION = re.compile(r"\{\{.*?\}\}")
SHEET_LIMIT = 24000


def is_translated_row(text_id: str, cfg: TextTableConfig) -> bool:
    if text_id in cfg.excluded_ids:
        return False
    return not any(text_id.startswith(prefix) for prefix in cfg.excluded_prefixes)


def display_width(text: str) -> int:
    """Display width estimate: East Asian wide characters count as 2, others as 1."""
    width = 0
    for char in text:
        code = ord(char)
        wide = (
            0x2E80 <= code <= 0x9FFF
            or 0xF900 <= code <= 0xFAFF
            or 0xFF00 <= code <= 0xFFEF
            or 0xAC00 <= code <= 0xD7A3
            or 0x1100 <= code <= 0x11FF
        )
        width += 2 if wide else 1
    return width


def width_limit(note: str) -> int | None:
    found = WIDTH_LIMIT.search(note)
    return int(found.group(1)) if found else None


def load_table(cfg: TextTableConfig, locales: list[str] | None = None) -> dict[str, dict]:
    """Load base text table merged with the requested extra locale CSVs."""
    table = table_io.read_all(cfg)
    for locale in (cfg.extra_locales if locales is None else locales):
        for text_id, row in table_io.read_locale(locale, cfg).items():
            if text_id in table:
                table[text_id][locale] = row["text"]
    return table


def check_text(table: dict[str, dict], locale: str, text_id: str, text: str, cfg: TextTableConfig) -> list[str]:
    """Validate a single translated string against the source text and note constraints."""
    if text_id not in table:
        return ["Text ID does not exist in base CSV tables"]
    row = table[text_id]
    row[locale] = text
    source = row.get(cfg.source_locale, "")
    if not text.strip():
        if not source.strip() and text.strip(" \t\r\n"):
            return []
        return ["Translation is empty"]

    errors = workbook.validate_field(table, text_id, locale, row, cfg)
    if text_id.startswith("dialogue.") and text != text.strip():
        errors.append("Dialogue translations cannot have leading or trailing spaces")

    extra_refs = set(table_io.REFERENCE.findall(text)) - set(table_io.REFERENCE.findall(source))
    if extra_refs:
        errors.append("References not present in source text: " + ", ".join(sorted(extra_refs)))

    if sorted(COLOR_TAG.findall(text)) != sorted(COLOR_TAG.findall(source)):
        errors.append("[color=...] tags must match source text")

    if sorted(INTERPOLATION.findall(text)) != sorted(INTERPOLATION.findall(source)):
        errors.append("{{...}} interpolation blocks must match source text")

    limit = width_limit(row.get("note", ""))
    if limit is not None:
        shown = table_io.SLOT.sub("", table_io.resolve(table, text_id, locale, cfg))
        width = display_width(shown)
        if width > limit:
            errors.append(f"Exceeds max_width ({width} > {limit}): '{shown}'")
    return errors


def target_rows(table: dict[str, dict], cfg: TextTableConfig) -> list[dict]:
    """Order rows for translation: referenced terms first, then by category."""
    referenced: set[str] = set()
    for text_id, row in table.items():
        if is_translated_row(text_id, cfg):
            referenced.update(table_io.REFERENCE.findall(row.get(cfg.source_locale, "")))

    ordered: list[dict] = []
    placed: set[str] = set()

    def add(text_id: str, group: str) -> None:
        if text_id in table and text_id not in placed and is_translated_row(text_id, cfg):
            placed.add(text_id)
            ordered.append({"id": text_id, "group": group})

    for category in cfg.categories:
        for text_id in sorted(i for i in referenced if i in table and table[i]["category"] == category):
            add(text_id, group="Referenced Terms (translate first)")
    for category, label in cfg.categories.items():
        for text_id in sorted(i for i in table if table[i]["category"] == category):
            add(text_id, group=label)
    for text_id in sorted(table):
        add(text_id, group=table[text_id]["category"])
    return ordered


def _sheet_entry(table: dict[str, dict], locale: str, entry: dict, cfg: TextTableConfig,
                 had: dict | None = None, problems: list[str] | None = None) -> str:
    text_id = entry["id"]
    row = table[text_id]
    source_loc = cfg.source_locale
    lines = [f"### {text_id}", f"Category: {entry['group']}"]
    lines.append(f"{source_loc}: " + row.get(source_loc, "").replace("\n", "\\n"))
    if had and had.get("text"):
        if had.get("source", "") != row.get(source_loc, ""):
            lines.append(f"previous_{source_loc}: " + had["source"].replace("\n", "\\n"))
        lines.append("previous_translation: " + had["text"].replace("\n", "\\n"))
        if problems:
            lines.append("previous_issues: " + "; ".join(problems))
    refs = list(dict.fromkeys(table_io.REFERENCE.findall(row.get(source_loc, ""))))
    if refs:
        lines.append(
            "references: "
            + "; ".join(
                f"{{{ref}}}={table_io.resolve(table, ref, source_loc, cfg)} / "
                f"{(table[ref].get(locale) or '(untranslated)') if ref in table else '?'}"
                for ref in refs
            )
        )
    if row.get("note"):
        lines.append("note: " + row["note"].replace("\n", " "))
    limit = width_limit(row.get("note", ""))
    if limit is not None:
        lines.append(f"max_width: {limit} (excluding <slot> tags, after expanding {{id}} references)")
    return "\n".join(lines) + "\n\n"


def locale_report(table: dict[str, dict], locale: str, cfg: TextTableConfig) -> dict[str, list[str]]:
    rows = table_io.read_locale(locale, cfg)
    wanted = [i for i in sorted(table) if is_translated_row(i, cfg)]
    source_loc = cfg.source_locale
    rep: dict[str, list[str]] = {
        "missing": [i for i in wanted if not rows.get(i, {}).get("text")],
        "stale": [i for i in sorted(rows) if i in table and rows[i]["source"] != table[i].get(source_loc, "")],
        "orphan": [i for i in sorted(rows) if i not in table],
        "errors": [],
    }
    for text_id, row in sorted(rows.items()):
        if text_id in table:
            rep["errors"] += [f"{text_id}: {p}" for p in check_text(table, locale, text_id, row["text"], cfg)]
    return rep


def _apply_texts(locale: str, texts: dict[str, str], table: dict[str, dict],
                 cfg: TextTableConfig) -> tuple[int, list[str]]:
    rows = table_io.read_locale(locale, cfg)
    # Pre-populate batch so width checks see cross-referenced terms from the same batch.
    for text_id, text in texts.items():
        if text_id in table:
            table[text_id][locale] = text

    written = 0
    errors: list[str] = []
    source_loc = cfg.source_locale
    for text_id, text in texts.items():
        problems = check_text(table, locale, text_id, text, cfg)
        if text_id in table and not is_translated_row(text_id, cfg):
            problems.append("Row is excluded from translation in text_table.json")
        if problems:
            errors += [f"{locale} {text_id}: {problem}" for problem in problems]
            if text_id in table:
                table[text_id].pop(locale, None)
            continue
        rows[text_id] = {"source": table[text_id].get(source_loc, ""), "text": text}
        written += 1

    if written:
        table_io.write_locale(locale, rows, cfg)
    return written, errors


def cmd_sheets(args: argparse.Namespace, cfg: TextTableConfig) -> int:
    locale = args.locale
    if locale not in cfg.extra_locales:
        print(f"[ERROR] '{locale}' is not listed in extra_locales ({', '.join(cfg.extra_locales)}).")
        return 1
    table = load_table(cfg, [locale])
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("sheet_*.md"):
        old.unlink()
    current_rows = table_io.read_locale(locale, cfg)
    redo: dict[str, list[str]] = {}
    if args.stale:
        rep = locale_report(table, locale, cfg)
        redo = {text_id: [] for text_id in rep["stale"]}
        for line in rep["errors"]:
            tid, problem = line.split(": ", 1)
            redo.setdefault(tid, []).append(problem)

    entries = [
        entry for entry in target_rows(table, cfg)
        if not table[entry["id"]].get(locale) or entry["id"] in redo
    ]
    chunks: list[str] = []
    current = ""
    current_group = ""
    for entry in entries:
        text = _sheet_entry(table, locale, entry, cfg, current_rows.get(entry["id"]), redo.get(entry["id"]))
        split_section = current_group.startswith("Referenced Terms") != entry["group"].startswith("Referenced Terms")
        if current and (len(current) + len(text) > args.limit or split_section):
            chunks.append(current)
            current = ""
        current += text
        current_group = entry["group"]
    if current:
        chunks.append(current)

    for number, chunk in enumerate(chunks, start=1):
        (out / f"sheet_{number:03d}.md").write_text(chunk, encoding="utf-8", newline="\n")
    print(f"{locale}: {len(entries)} string(s) to translate ({len(redo)} stale/flagged) -> {len(chunks)} sheet(s) in {out}")
    return 0


def cmd_apply(args: argparse.Namespace, cfg: TextTableConfig) -> int:
    if args.locale not in cfg.extra_locales:
        print(f"[ERROR] '{args.locale}' is not listed in extra_locales ({', '.join(cfg.extra_locales)}).")
        return 1
    table = load_table(cfg, [args.locale])
    failed = False
    for path_str in args.files:
        texts = json.loads(pathlib.Path(path_str).read_text(encoding="utf-8"))
        written, errors = _apply_texts(args.locale, texts, table, cfg)
        print(f"{path_str}: wrote {written}, rejected {len(texts) - written}")
        for error in errors:
            print("  [ERROR] " + error)
        failed = failed or bool(errors)
    return 1 if failed else 0


def cmd_add(args: argparse.Namespace, cfg: TextTableConfig) -> int:
    table = load_table(cfg)
    entries = json.loads(pathlib.Path(args.file).read_text(encoding="utf-8"))
    by_locale: dict[str, dict[str, str]] = {}
    for text_id, texts in entries.items():
        for locale, text in texts.items():
            by_locale.setdefault(locale, {})[text_id] = text

    failed = False
    for locale, texts in by_locale.items():
        if locale not in cfg.extra_locales:
            print(f"[ERROR] '{locale}' is not an extra locale (inline locales live in base CSV files).")
            failed = True
            continue
        written, errors = _apply_texts(locale, texts, table, cfg)
        print(f"{locale}: wrote {written}, rejected {len(texts) - written}")
        for error in errors:
            print("  [ERROR] " + error)
        failed = failed or bool(errors)

    for text_id in entries:
        missing = [loc for loc in table_io.existing_locales(cfg) if loc not in entries[text_id]]
        if missing:
            print(f"[ERROR] {text_id} is missing translations for: {', '.join(missing)}")
            failed = True
    return 1 if failed else 0


def cmd_status(args: argparse.Namespace, cfg: TextTableConfig) -> int:
    locales = args.locales or table_io.existing_locales(cfg)
    if not locales:
        print("No extra locale CSV files found.")
        return 0
    table = load_table(cfg)
    source_loc = cfg.source_locale
    failed = False
    for locale in locales:
        if locale not in cfg.extra_locales:
            print(f"[ERROR] Unknown extra locale '{locale}'")
            failed = True
            continue
        rep = locale_report(table, locale, cfg)
        total = sum(1 for i in table if is_translated_row(i, cfg))
        print(
            f"{locale}: {total - len(rep['missing'])}/{total} translated | "
            f"missing {len(rep['missing'])}, stale {len(rep['stale'])}, "
            f"orphan {len(rep['orphan'])}, errors {len(rep['errors'])}"
        )
        if args.list:
            rows = table_io.read_locale(locale, cfg)
            for text_id in rep["missing"]:
                print(f"  MISSING {text_id}: {table[text_id].get(source_loc, '')[:60]}")
            for text_id in rep["stale"]:
                print(
                    f"  STALE   {text_id}\n"
                    f"    was: {rows[text_id]['source']}\n"
                    f"    now: {table[text_id].get(source_loc, '')}"
                )
            for text_id in rep["orphan"]:
                print(f"  ORPHAN  {text_id}")
            for error in rep["errors"]:
                print(f"  ERROR   {error}")
        failed = failed or bool(rep["missing"] or rep["errors"])
    return 1 if failed else 0


def cmd_review(args: argparse.Namespace, cfg: TextTableConfig) -> int:
    locale = args.locale
    table = load_table(cfg, [locale])
    source_loc = cfg.source_locale
    lines: list[str] = []
    group = ""
    for entry in target_rows(table, cfg):
        text_id = entry["id"]
        if args.prefix and not text_id.startswith(tuple(args.prefix)):
            continue
        if entry["group"] != group:
            group = entry["group"]
            lines.append(f"\n===== {group} =====")
        limit = width_limit(table[text_id].get("note", ""))
        suffix = f" [max_width={limit}]" if limit is not None else ""
        lines.append(f"### {text_id}{suffix}")
        lines.append(f"{source_loc}: " + table_io.resolve(table, text_id, source_loc, cfg).replace("\n", "\\n"))
        translated = (
            table_io.resolve(table, text_id, locale, cfg).replace("\n", "\\n")
            if table[text_id].get(locale)
            else "(missing)"
        )
        lines.append(f"{locale}: {translated}")

    output = "\n".join(lines) + "\n"
    if args.out:
        out_path = pathlib.Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output, encoding="utf-8", newline="\n")
        print(f"Wrote {args.out} ({len(lines)} lines)")
    else:
        print(output)
    return 0


def cmd_accept(args: argparse.Namespace, cfg: TextTableConfig) -> int:
    table = table_io.read_all(cfg)
    rows = table_io.read_locale(args.locale, cfg)
    source_loc = cfg.source_locale
    for text_id in args.ids:
        if text_id not in rows or text_id not in table:
            print(f"[ERROR] {args.locale} does not contain '{text_id}'")
            return 1
        rows[text_id]["source"] = table[text_id].get(source_loc, "")
    table_io.write_locale(args.locale, rows, cfg)
    print(f"{args.locale}: accepted source text updates for {len(args.ids)} row(s)")
    return 0


def cmd_prune(args: argparse.Namespace, cfg: TextTableConfig) -> int:
    table = table_io.read_all(cfg)
    for locale in args.locales or table_io.existing_locales(cfg):
        rows = table_io.read_locale(locale, cfg)
        kept = {i: row for i, row in rows.items() if i in table}
        removed = len(rows) - len(kept)
        if removed:
            table_io.write_locale(locale, kept, cfg)
        print(f"{locale}: removed {removed} orphan row(s)")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    def add_cfg(p: argparse.ArgumentParser) -> None:
        p.add_argument("--config", type=pathlib.Path, default=None, help="Path to text_table.json")

    p_sheets = commands.add_parser("sheets", help="Generate Markdown translation sheets for missing/stale rows")
    add_cfg(p_sheets)
    p_sheets.add_argument("locale")
    p_sheets.add_argument("--out", required=True)
    p_sheets.add_argument("--limit", type=int, default=SHEET_LIMIT, help="Max characters per sheet")
    p_sheets.add_argument("--stale", action="store_true", help="Include stale and flagged rows")
    p_sheets.set_defaults(run=cmd_sheets)

    p_apply = commands.add_parser("apply", help="Apply {id: translation} JSON files into an extra locale CSV")
    add_cfg(p_apply)
    p_apply.add_argument("locale")
    p_apply.add_argument("files", nargs="+")
    p_apply.set_defaults(run=cmd_apply)

    p_add = commands.add_parser("add", help="Add {id: {locale: translation}} multi-locale JSON batch")
    add_cfg(p_add)
    p_add.add_argument("file")
    p_add.set_defaults(run=cmd_add)

    p_status = commands.add_parser("status", help="Report missing, stale, orphan, and invalid translations")
    add_cfg(p_status)
    p_status.add_argument("locales", nargs="*", default=[])
    p_status.add_argument("--list", action="store_true", help="List individual text IDs")
    p_status.set_defaults(run=cmd_status)

    p_review = commands.add_parser("review", help="Print or export resolved side-by-side review text")
    add_cfg(p_review)
    p_review.add_argument("locale")
    p_review.add_argument("--prefix", action="append")
    p_review.add_argument("--out")
    p_review.set_defaults(run=cmd_review)

    p_accept = commands.add_parser("accept", help="Mark source text changes as accepted without retranslating")
    add_cfg(p_accept)
    p_accept.add_argument("locale")
    p_accept.add_argument("ids", nargs="+")
    p_accept.set_defaults(run=cmd_accept)

    p_prune = commands.add_parser("prune", help="Remove orphan IDs no longer in base CSV tables")
    add_cfg(p_prune)
    p_prune.add_argument("locales", nargs="*", default=[])
    p_prune.set_defaults(run=cmd_prune)

    args = parser.parse_args(argv)
    cfg = load_config(args.config)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    return args.run(args, cfg)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
