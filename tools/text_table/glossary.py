"""Terminology glossary (localization/glossary.csv) reader, writer, and consistency checker.

Columns: term,category,definition,avoid,allow,<other_inline_locales...>,note
- Multiple items in 'avoid' and 'allow' are separated by ';' (semicolon).
- Source-language strings outside glossary_skip_prefixes (default: dialogue.*) are checked
  against 'avoid' terms after stripping 'allow' exceptions.
"""
from __future__ import annotations

import csv
import io
import re

if __package__:
    from .config import TextTableConfig, load_config
    from . import table_io
else:
    from config import TextTableConfig, load_config
    import table_io

SEPARATOR = ";"


def read(cfg: TextTableConfig | None = None) -> list[dict]:
    cfg = cfg or load_config()
    if cfg.glossary_path is None or not cfg.glossary_path.exists():
        return []
    header = cfg.glossary_header
    with io.open(cfg.glossary_path, encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    if not rows or rows[0] != header:
        raise ValueError(f"{cfg.glossary_path.name}: header must be {','.join(header)}")
    result = []
    for line_no, fields in enumerate(rows[1:], start=2):
        if len(fields) == 1 and fields[0] == "":
            continue
        if len(fields) != len(header):
            raise ValueError(
                f"{cfg.glossary_path.name} line {line_no}: expected {len(header)} columns, got {len(fields)}"
            )
        result.append(dict(zip(header, fields)))
    return result


def serialize(rows: list[dict], cfg: TextTableConfig | None = None) -> str:
    cfg = cfg or load_config()
    header = cfg.glossary_header
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(header)
    for row in rows:
        writer.writerow([row.get(field, "") for field in header])
    return out.getvalue()


def write(rows: list[dict], cfg: TextTableConfig | None = None) -> None:
    cfg = cfg or load_config()
    if cfg.glossary_path is None:
        return
    cfg.glossary_path.parent.mkdir(parents=True, exist_ok=True)
    with io.open(cfg.glossary_path, "w", encoding="utf-8", newline="") as f:
        f.write(serialize(rows, cfg))
    table_io.ensure_keep_import(cfg.glossary_path)


def words(value: str) -> list[str]:
    return [w.strip() for w in value.split(SEPARATOR) if w.strip()]


def _term_pattern(phrase: str) -> re.Pattern[str]:
    escaped = re.escape(phrase)
    if phrase and phrase[0].isascii() and phrase[0].isalnum():
        escaped = r"(?<![A-Za-z0-9_])" + escaped
    if phrase and phrase[-1].isascii() and phrase[-1].isalnum():
        escaped = escaped + r"(?![A-Za-z0-9_])"
    return re.compile(escaped, re.IGNORECASE)


def problems(rows: list[dict], cfg: TextTableConfig | None = None) -> list[str]:
    """Validate glossary table structure itself (duplicate terms, invalid categories, unused allow)."""
    cfg = cfg or load_config()
    errors: list[str] = []
    seen: set[str] = set()
    allowed_cats = cfg.glossary_categories
    non_empty_cats = [c for c in allowed_cats if c]
    for row in rows:
        term = row.get("term", "").strip()
        if not term:
            errors.append("Glossary row has an empty term.")
        elif term.lower() in seen:
            errors.append(f"Duplicate glossary term: '{term}'")
        seen.add(term.lower())
        category = row.get("category", "")
        if category not in allowed_cats:
            choices = ", ".join(non_empty_cats) if non_empty_cats else "(empty)"
            errors.append(f"{term}: invalid category '{category}' (allowed: {choices}, or blank)")
        avoids = words(row.get("avoid", ""))
        for allowed in words(row.get("allow", "")):
            if not any(_term_pattern(avoid).search(allowed) for avoid in avoids):
                errors.append(f"{term}: exception '{allowed}' does not contain any avoided term")
    return errors


def violations(rows: list[dict], text: str) -> list[tuple[str, list[str]]]:
    """Return [(avoided_phrase, [preferred_terms...])] found in text after removing allow exceptions.

    When a shorter avoided phrase is a substring of a longer matched phrase, only the longer one
    is reported.
    """
    found: dict[str, list[str]] = {}
    for row in rows:
        stripped = text
        for allowed in words(row.get("allow", "")):
            stripped = _term_pattern(allowed).sub("", stripped)
        for avoid in words(row.get("avoid", "")):
            if _term_pattern(avoid).search(stripped):
                found.setdefault(avoid, []).append(row["term"])
    return sorted(
        (avoid, terms)
        for avoid, terms in found.items()
        if not any(avoid != other and avoid.lower() in other.lower() for other in found)
    )


def format_violations(text_id: str, hits: list[tuple[str, list[str]]]) -> list[str]:
    return [
        f"{text_id}: avoided term '{avoid}' — use {' or '.join(repr(t) for t in terms)} instead (glossary)"
        for avoid, terms in hits
    ]


def checks(text_id: str, cfg: TextTableConfig | None = None) -> bool:
    """Return True if text_id should be checked against glossary rules."""
    cfg = cfg or load_config()
    return not any(text_id.startswith(prefix) for prefix in cfg.glossary_skip_prefixes)
