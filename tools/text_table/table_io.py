"""Canonical CSV I/O and {id} reference resolution matching Godot's TextTable.

Format rules (byte-identical to addons/text_table/runtime/text_table.gd):
- Header: id,<inline_locales...>,note
- Encoding: UTF-8 without BOM, LF line endings
- Quoting: RFC 4180 minimal quoting (only quote fields containing comma, quote, CR, or LF)
- Row order: sorted alphabetically by id
- Extra locale files (locales/<lang>.csv): id,source,text, paired with a .csv.import
  setting importer="keep" so Godot does not auto-import them as built-in Translations.
"""
from __future__ import annotations

import csv
import io
import pathlib
import re

if __package__:
    from .config import TextTableConfig, load_config
else:
    from config import TextTableConfig, load_config

KEEP_IMPORT = '[remap]\n\nimporter="keep"\n'
ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+$")
REFERENCE = re.compile(r"\{([a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+)\}")
SLOT = re.compile(r"<([a-z][a-z0-9_]*)>")
MAX_REFERENCE_DEPTH = 8


def is_text_id(value: str) -> bool:
    return ID_PATTERN.match(value) is not None


def category_of(text_id: str, cfg: TextTableConfig | None = None) -> str:
    cfg = cfg or load_config()
    prefix = text_id.split(".", 1)[0]
    if prefix in cfg.prefix_category:
        return cfg.prefix_category[prefix]
    if prefix in cfg.categories:
        return prefix
    return ""


def file_path(category: str, cfg: TextTableConfig | None = None) -> pathlib.Path:
    cfg = cfg or load_config()
    return cfg.text_dir / f"{category}.csv"


def ensure_keep_import(csv_path: pathlib.Path) -> None:
    import_path = csv_path.with_name(csv_path.name + ".import")
    if not import_path.exists():
        with io.open(import_path, "w", encoding="utf-8", newline="") as f:
            f.write(KEEP_IMPORT)


def read_category(path: pathlib.Path, cfg: TextTableConfig | None = None) -> list[dict]:
    cfg = cfg or load_config()
    header = cfg.header
    with io.open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    if not rows or rows[0] != header:
        raise ValueError(f"{path.name}: header must be {','.join(header)}")
    result = []
    for line_no, fields in enumerate(rows[1:], start=2):
        if len(fields) == 1 and fields[0] == "":
            continue
        if len(fields) != len(header):
            raise ValueError(f"{path.name} line {line_no}: expected {len(header)} columns, got {len(fields)}")
        result.append(dict(zip(header, fields)))
    return result


def read_all(cfg: TextTableConfig | None = None) -> dict[str, dict]:
    """Read all category CSVs into a dict keyed by id (each row includes 'category')."""
    cfg = cfg or load_config()
    table: dict[str, dict] = {}
    categories = list(cfg.categories)
    if not categories and cfg.text_dir.exists():
        categories = sorted(p.stem for p in cfg.text_dir.glob("*.csv"))
    for category in categories:
        path = file_path(category, cfg)
        if not path.exists():
            continue
        for row in read_category(path, cfg):
            if row["id"] in table:
                raise ValueError(f"Duplicate text ID: {row['id']}")
            table[row["id"]] = {**row, "category": category}
    return table


def serialize(rows: list[dict], cfg: TextTableConfig | None = None) -> str:
    cfg = cfg or load_config()
    header = cfg.header
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(header)
    for row in sorted(rows, key=lambda r: r["id"]):
        writer.writerow([row.get(column, "") for column in header])
    return buffer.getvalue()


def write_all(table: dict[str, dict], cfg: TextTableConfig | None = None) -> list[pathlib.Path]:
    """Write rows back to category CSVs; untouched files are not rewritten. Returns changed paths."""
    cfg = cfg or load_config()
    by_category: dict[str, list[dict]] = {category: [] for category in cfg.categories}
    for text_id, row in table.items():
        category = row.get("category") or category_of(text_id, cfg)
        if not category:
            prefix = text_id.split(".", 1)[0]
            raise ValueError(f"Text ID '{text_id}' has unregistered prefix '{prefix}'")
        by_category.setdefault(category, []).append({**row, "id": text_id})

    changed: list[pathlib.Path] = []
    cfg.text_dir.mkdir(parents=True, exist_ok=True)
    for category, rows in by_category.items():
        path = file_path(category, cfg)
        if not rows and not path.exists():
            continue
        content = serialize(rows, cfg)
        if path.exists() and path.read_text(encoding="utf-8") == content:
            ensure_keep_import(path)
            continue
        with io.open(path, "w", encoding="utf-8", newline="") as f:
            f.write(content)
        ensure_keep_import(path)
        changed.append(path)
    return changed


def locale_path(locale: str, cfg: TextTableConfig | None = None) -> pathlib.Path:
    cfg = cfg or load_config()
    return cfg.locales_dir / f"{locale}.csv"


def existing_locales(cfg: TextTableConfig | None = None) -> list[str]:
    cfg = cfg or load_config()
    return [locale for locale in cfg.extra_locales if locale_path(locale, cfg).exists()]


def read_locale(locale: str, cfg: TextTableConfig | None = None) -> dict[str, dict]:
    """Read an extra locale CSV into {id: {'source': ..., 'text': ...}}."""
    cfg = cfg or load_config()
    path = locale_path(locale, cfg)
    if not path.exists():
        return {}
    header = cfg.locale_header
    with io.open(path, encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    if not rows or rows[0] != header:
        raise ValueError(f"{path.name}: header must be {','.join(header)}")
    result: dict[str, dict] = {}
    for line_no, fields in enumerate(rows[1:], start=2):
        if len(fields) == 1 and fields[0] == "":
            continue
        if len(fields) != len(header):
            raise ValueError(f"{path.name} line {line_no}: expected {len(header)} columns, got {len(fields)}")
        result[fields[0]] = {"source": fields[1], "text": fields[2]}
    return result


def write_locale(locale: str, rows: dict[str, dict], cfg: TextTableConfig | None = None) -> pathlib.Path:
    """Write an extra locale CSV sorted by id, creating its .csv.import keep file if needed."""
    cfg = cfg or load_config()
    path = locale_path(locale, cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(cfg.locale_header)
    for text_id in sorted(rows):
        writer.writerow([text_id, rows[text_id]["source"], rows[text_id]["text"]])
    with io.open(path, "w", encoding="utf-8", newline="") as f:
        f.write(buffer.getvalue())
    ensure_keep_import(path)
    return path


def resolve(table: dict[str, dict], text_id: str, locale: str | None = None,
            cfg: TextTableConfig | None = None, _depth: int = 0,
            _visiting: frozenset[str] = frozenset()) -> str:
    """Expand {id} references per locale with whole-sentence fallback and cycle protection."""
    cfg = cfg or load_config()
    source_loc = cfg.source_locale
    target_loc = source_loc if locale is None else locale
    if text_id not in table:
        return text_id
    row = table[text_id]
    if target_loc != source_loc and not row.get(target_loc, ""):
        fallback = cfg.extra_fallback_locale if target_loc in cfg.extra_locales else source_loc
        target_loc = fallback if row.get(fallback, "") else source_loc
    text = row.get(target_loc, "")
    if _depth >= MAX_REFERENCE_DEPTH or text_id in _visiting or "{" not in text:
        return text
    visiting = _visiting | {text_id}

    def replace(match: re.Match) -> str:
        ref = match.group(1)
        if ref in table and ref not in visiting:
            return resolve(table, ref, target_loc, cfg, _depth + 1, visiting)
        return match.group(0)

    return REFERENCE.sub(replace, text)


def reference_cycles(table: dict[str, dict], cfg: TextTableConfig | None = None) -> list[list[str]]:
    """Detect circular {id} references in the source locale."""
    cfg = cfg or load_config()
    source_loc = cfg.source_locale
    cycles: list[list[str]] = []
    state: dict[str, int] = {}

    def visit(text_id: str, stack: list[str]) -> None:
        state[text_id] = 1
        for ref in REFERENCE.findall(table[text_id].get(source_loc, "")):
            if ref not in table:
                continue
            if state.get(ref) == 1:
                cycles.append(stack[stack.index(ref):] + [ref] if ref in stack else [text_id, ref])
            elif state.get(ref) is None:
                visit(ref, stack + [ref])
        state[text_id] = 2

    for text_id in table:
        if text_id not in state:
            visit(text_id, [text_id])
    return cycles
