"""Shared configuration loader for Godot Text Table Python CLI tools.

Reads localization/text_table.json (the same JSON config file read by Godot's
TextTableConfig class) so runtime, editor dock, and CLI tools stay in sync.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import pathlib
from typing import Any

DEFAULT_CONFIG_REL = pathlib.Path("localization") / "text_table.json"


def find_project_root(start: pathlib.Path | None = None) -> pathlib.Path:
    """Walk upward from start (or this script's repo root) to find project.godot."""
    candidates = []
    if start is not None:
        resolved = start.resolve()
        candidates.append(resolved if resolved.is_dir() else resolved.parent)
    candidates.append(pathlib.Path.cwd().resolve())
    candidates.append(pathlib.Path(__file__).resolve().parents[2])

    for base in candidates:
        for directory in (base, *base.parents):
            if (directory / "project.godot").exists() or (directory / DEFAULT_CONFIG_REL).exists():
                return directory
    return pathlib.Path(__file__).resolve().parents[2]


def _resolve_path(root: pathlib.Path, raw: str) -> pathlib.Path:
    cleaned = raw.strip()
    if cleaned.startswith("res://"):
        cleaned = cleaned[len("res://"):]
    p = pathlib.Path(cleaned)
    return p if p.is_absolute() else (root / p)


@dataclass
class TextTableConfig:
    root: pathlib.Path
    text_dir: pathlib.Path
    locales_dir: pathlib.Path
    glossary_path: pathlib.Path | None
    workbook_path: pathlib.Path
    dialogue_dir: pathlib.Path | None
    history_dir: pathlib.Path
    source_locale: str = "en"
    inline_locales: list[str] = field(default_factory=lambda: ["en"])
    extra_locales: list[str] = field(default_factory=list)
    extra_fallback_locale: str = "en"
    locale_labels: dict[str, str] = field(default_factory=lambda: {"en": "English"})
    categories: dict[str, str] = field(default_factory=lambda: {"ui": "UI"})
    prefix_category: dict[str, str] = field(default_factory=lambda: {"ui": "ui"})
    reference_categories: list[str] = field(default_factory=list)
    glossary_categories: tuple[str, ...] = ("Place", "Mechanic", "Concept", "")
    glossary_skip_prefixes: tuple[str, ...] = ("dialogue.",)
    excluded_prefixes: tuple[str, ...] = ()
    excluded_ids: tuple[str, ...] = ()

    @property
    def header(self) -> list[str]:
        return ["id", *self.inline_locales, "note"]

    @property
    def locale_header(self) -> list[str]:
        return ["id", "source", "text"]

    @property
    def editable_fields(self) -> list[str]:
        return [*self.inline_locales, "note"]

    @property
    def non_source_inline_locales(self) -> list[str]:
        return [loc for loc in self.inline_locales if loc != self.source_locale]

    @property
    def glossary_header(self) -> list[str]:
        return ["term", "category", "definition", "avoid", "allow", *self.non_source_inline_locales, "note"]

    def locale_label(self, code: str) -> str:
        return self.locale_labels.get(code, code)

    def display_path(self, path: pathlib.Path) -> str:
        try:
            return path.resolve().relative_to(self.root.resolve()).as_posix()
        except ValueError:
            return str(path)


def load_config(config_path: pathlib.Path | str | None = None, root: pathlib.Path | None = None) -> TextTableConfig:
    """Load TextTableConfig from JSON file, falling back to sensible defaults."""
    cfg_file: pathlib.Path | None = None
    if config_path is not None:
        cfg_file = pathlib.Path(config_path).resolve()
        if root is None:
            root = find_project_root(cfg_file.parent)
            # If the explicit config sits inside an isolated test temp directory without project.godot,
            # use the parent of "localization/" (or the config's parent directory) as root.
            if not (cfg_file.is_relative_to(root) if hasattr(cfg_file, "is_relative_to") else str(cfg_file).startswith(str(root))):
                root = cfg_file.parent.parent if cfg_file.parent.name == "localization" else cfg_file.parent
            elif not (root / "project.godot").exists():
                root = cfg_file.parent.parent if cfg_file.parent.name == "localization" else cfg_file.parent
    else:
        root = root.resolve() if root is not None else find_project_root()
        candidate = root / DEFAULT_CONFIG_REL
        if candidate.exists():
            cfg_file = candidate

    raw: dict[str, Any] = {}
    if cfg_file is not None and cfg_file.exists():
        raw = json.loads(cfg_file.read_text(encoding="utf-8"))

    source_locale = str(raw.get("source_locale", "en")).strip() or "en"
    inline_locales = [str(x).strip() for x in raw.get("inline_locales", [source_locale]) if str(x).strip()]
    if source_locale not in inline_locales:
        inline_locales.insert(0, source_locale)

    extra_locales = [str(x).strip() for x in raw.get("extra_locales", []) if str(x).strip()]
    extra_fallback = str(raw.get("extra_fallback_locale", "")).strip() or source_locale

    text_dir = _resolve_path(root, str(raw.get("text_dir", "localization/text")))
    locales_raw = str(raw.get("locales_dir", "")).strip()
    locales_dir = _resolve_path(root, locales_raw) if locales_raw else (text_dir / "locales")

    glossary_raw = str(raw.get("glossary_path", "localization/glossary.csv")).strip()
    glossary_path = _resolve_path(root, glossary_raw) if glossary_raw else None

    workbook_raw = str(raw.get("workbook_path", "tools/text_table/text_table.xlsx")).strip()
    workbook_path = _resolve_path(root, workbook_raw)

    dialogue_raw = str(raw.get("dialogue_dir", "")).strip()
    dialogue_dir = _resolve_path(root, dialogue_raw) if dialogue_raw else None

    categories = {str(k): str(v) for k, v in raw.get("categories", {"ui": "UI"}).items()}
    prefix_category = {str(k): str(v) for k, v in raw.get("prefix_category", {k: k for k in categories}).items()}
    reference_categories = [str(x) for x in raw.get("reference_categories", [])]

    glossary_cats = tuple(str(x) for x in raw.get("glossary_categories", ["Place", "Mechanic", "Concept", ""]))
    if "" not in glossary_cats:
        glossary_cats = (*glossary_cats, "")

    return TextTableConfig(
        root=root,
        text_dir=text_dir,
        locales_dir=locales_dir,
        glossary_path=glossary_path,
        workbook_path=workbook_path,
        dialogue_dir=dialogue_dir,
        history_dir=root / ".godot" / "text_table",
        source_locale=source_locale,
        inline_locales=inline_locales,
        extra_locales=extra_locales,
        extra_fallback_locale=extra_fallback,
        locale_labels={str(k): str(v) for k, v in raw.get("locale_labels", {}).items()},
        categories=categories,
        prefix_category=prefix_category,
        reference_categories=reference_categories,
        glossary_categories=glossary_cats,
        glossary_skip_prefixes=tuple(str(x) for x in raw.get("glossary_skip_prefixes", ["dialogue."])),
        excluded_prefixes=tuple(str(x) for x in raw.get("excluded_prefixes", [])),
        excluded_ids=tuple(str(x) for x in raw.get("excluded_ids", [])),
    )
