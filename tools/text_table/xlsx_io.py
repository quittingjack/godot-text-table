"""Zero-dependency pure-Python OOXML (.xlsx) reader and writer using stdlib zipfile + XML.

Produces standards-compliant .xlsx workbooks that open cleanly in Microsoft Excel,
LibreOffice Calc, and Google Sheets without requiring openpyxl or any pip packages.
Reads .xlsx files written by this module, Excel, LibreOffice Calc, Google Sheets, or openpyxl.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import pathlib
import re
import xml.etree.ElementTree as ET
import zipfile

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_CP = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
NS_DC = "http://purl.org/dc/elements/1.1/"
NS_DCTERMS = "http://purl.org/dc/terms/"
NS_XSI = "http://www.w3.org/2001/XMLSchema-instance"
NS_XML = "http://www.w3.org/XML/1998/namespace"

# Style indices in xl/styles.xml
STYLE_DEFAULT = 0
STYLE_HEADER = 1
STYLE_EDITABLE_WRAP = 2
STYLE_LOCKED_WRAP = 3
STYLE_LOCKED = 4
STYLE_EDITABLE = 5

_INVALID_XML_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_CELL_REF_RE = re.compile(r"^([A-Za-z]+)(\d+)$")


@dataclass
class SheetSpec:
    name: str
    rows: list[list[str]]
    widths: list[float] = field(default_factory=list)
    editable_cols: set[int] = field(default_factory=set)
    wrap_cols: set[int] = field(default_factory=set)
    freeze_rows: int = 0
    freeze_cols: int = 0
    auto_filter: bool = False
    hidden: bool = False


@dataclass
class WorkbookData:
    sheets: dict[str, list[list[str]]]
    hidden_sheets: set[str]
    identifier: str = ""
    description: str = ""


def col_letter(col_idx: int) -> str:
    """Convert 1-based column index to Excel column letters (1 -> A, 27 -> AA)."""
    letters: list[str] = []
    n = col_idx
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters.append(chr(ord("A") + rem))
    return "".join(reversed(letters))


def col_index(letters: str) -> int:
    """Convert Excel column letters to 0-based column index (A -> 0, AA -> 26)."""
    idx = 0
    for ch in letters.upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _clean_xml_text(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    return _INVALID_XML_CHARS.sub("", normalized)


def _xml_escape(text: str) -> str:
    return (
        _clean_xml_text(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _content_types_xml(sheet_count: int) -> str:
    overrides = [
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>',
        '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>',
    ]
    for i in range(1, sheet_count + 1):
        overrides.append(
            f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        + "".join(overrides)
        + "</Types>"
    )


def _root_rels_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<Relationships xmlns="{NS_PKG_REL}">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>'
        "</Relationships>"
    )


def _core_props_xml(identifier: str, description: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<cp:coreProperties xmlns:cp="{NS_CP}" xmlns:dc="{NS_DC}" '
        f'xmlns:dcterms="{NS_DCTERMS}" xmlns:xsi="{NS_XSI}">'
        f"<dc:identifier>{_xml_escape(identifier)}</dc:identifier>"
        f"<dc:description>{_xml_escape(description)}</dc:description>"
        "<dc:creator>Godot Text Table</dc:creator>"
        "</cp:coreProperties>"
    )


def _app_props_xml() -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        "<Application>Godot Text Table</Application>"
        "</Properties>"
    )


def _styles_xml() -> str:
    # Note: OOXML requires fills 0 = none and 1 = gray125; custom fills start at index 2.
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<styleSheet xmlns="{NS_MAIN}">'
        '<fonts count="2">'
        '<font><sz val="11"/><color rgb="FF0F172A"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><color rgb="FF0F172A"/><name val="Calibri"/></font>'
        "</fonts>"
        '<fills count="5">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFDCE6F1"/><bgColor indexed="64"/></patternFill></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFFFF6D5"/><bgColor indexed="64"/></patternFill></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FFF1F5F9"/><bgColor indexed="64"/></patternFill></fill>'
        "</fills>"
        '<borders count="2">'
        "<border><left/><right/><top/><bottom/><diagonal/></border>"
        '<border>'
        '<left style="thin"><color rgb="FFCBD5E1"/></left>'
        '<right style="thin"><color rgb="FFCBD5E1"/></right>'
        '<top style="thin"><color rgb="FFCBD5E1"/></top>'
        '<bottom style="thin"><color rgb="FFCBD5E1"/></bottom>'
        "<diagonal/>"
        "</border>"
        "</borders>"
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="6">'
        # 0: Default
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        # 1: Header (bold, light blue-gray fill, thin border)
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1">'
        '<alignment vertical="center" wrapText="1"/></xf>'
        # 2: Editable wrap (yellow fill, wrap, top)
        '<xf numFmtId="0" fontId="0" fillId="3" borderId="1" xfId="0" applyFill="1" applyBorder="1" applyAlignment="1">'
        '<alignment vertical="top" wrapText="1"/></xf>'
        # 3: Locked wrap (light gray fill, wrap, top)
        '<xf numFmtId="0" fontId="0" fillId="4" borderId="1" xfId="0" applyFill="1" applyBorder="1" applyAlignment="1">'
        '<alignment vertical="top" wrapText="1"/></xf>'
        # 4: Locked no-wrap (light gray fill, top)
        '<xf numFmtId="0" fontId="0" fillId="4" borderId="1" xfId="0" applyFill="1" applyBorder="1" applyAlignment="1">'
        '<alignment vertical="top"/></xf>'
        # 5: Editable no-wrap (yellow fill, top)
        '<xf numFmtId="0" fontId="0" fillId="3" borderId="1" xfId="0" applyFill="1" applyBorder="1" applyAlignment="1">'
        '<alignment vertical="top"/></xf>'
        "</cellXfs>"
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        "</styleSheet>"
    )


def _workbook_xml(sheets: list[SheetSpec]) -> str:
    sheet_tags = []
    for i, spec in enumerate(sheets, start=1):
        state = ' state="hidden"' if spec.hidden else ""
        sheet_tags.append(
            f'<sheet name="{_xml_escape(spec.name)}" sheetId="{i}"{state} r:id="rId{i}"/>'
        )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<workbook xmlns="{NS_MAIN}" xmlns:r="{NS_REL}">'
        "<sheets>" + "".join(sheet_tags) + "</sheets>"
        "</workbook>"
    )


def _workbook_rels_xml(sheet_count: int) -> str:
    rels = []
    for i in range(1, sheet_count + 1):
        rels.append(
            f'<Relationship Id="rId{i}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{i}.xml"/>'
        )
    rels.append(
        f'<Relationship Id="rId{sheet_count + 1}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>'
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        f'<Relationships xmlns="{NS_PKG_REL}">' + "".join(rels) + "</Relationships>"
    )


def _worksheet_xml(spec: SheetSpec, selected: bool) -> str:
    parts = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n',
        f'<worksheet xmlns="{NS_MAIN}">',
    ]

    # sheetViews (with optional frozen panes)
    tab_attr = ' tabSelected="1"' if selected else ""
    parts.append(f'<sheetViews><sheetView{tab_attr} workbookViewId="0">')
    if spec.freeze_rows > 0 or spec.freeze_cols > 0:
        x_attr = f' xSplit="{spec.freeze_cols}"' if spec.freeze_cols > 0 else ""
        y_attr = f' ySplit="{spec.freeze_rows}"' if spec.freeze_rows > 0 else ""
        top_left = f"{col_letter(spec.freeze_cols + 1)}{spec.freeze_rows + 1}"
        active = "bottomRight" if (spec.freeze_cols > 0 and spec.freeze_rows > 0) else (
            "bottomLeft" if spec.freeze_rows > 0 else "topRight"
        )
        parts.append(
            f'<pane{x_attr}{y_attr} topLeftCell="{top_left}" activePane="{active}" state="frozen"/>'
        )
    parts.append("</sheetView></sheetViews>")

    # column widths
    if spec.widths:
        parts.append("<cols>")
        for i, width in enumerate(spec.widths, start=1):
            parts.append(f'<col min="{i}" max="{i}" width="{width:.2f}" customWidth="1"/>')
        parts.append("</cols>")

    # sheetData
    parts.append("<sheetData>")
    max_cols = 0
    for row_idx, row in enumerate(spec.rows, start=1):
        max_cols = max(max_cols, len(row))
        parts.append(f'<row r="{row_idx}">')
        for col_idx, raw_val in enumerate(row, start=1):
            ref = f"{col_letter(col_idx)}{row_idx}"
            if spec.hidden:
                style = STYLE_DEFAULT
            elif row_idx == 1:
                style = STYLE_HEADER
            else:
                is_edit = (col_idx - 1) in spec.editable_cols
                is_wrap = (col_idx - 1) in spec.wrap_cols
                if is_edit:
                    style = STYLE_EDITABLE_WRAP if is_wrap else STYLE_EDITABLE
                else:
                    style = STYLE_LOCKED_WRAP if is_wrap else STYLE_LOCKED
            text = _xml_escape("" if raw_val is None else str(raw_val))
            parts.append(
                f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'
            )
        parts.append("</row>")
    parts.append("</sheetData>")

    # autoFilter (must appear after sheetData per ECMA-376)
    if spec.auto_filter and spec.rows and max_cols > 0:
        last_ref = f"{col_letter(max_cols)}{len(spec.rows)}"
        parts.append(f'<autoFilter ref="A1:{last_ref}"/>')

    parts.append("</worksheet>")
    return "".join(parts)


def write_xlsx(path: pathlib.Path, sheets: list[SheetSpec], identifier: str = "", description: str = "") -> None:
    """Write a styled .xlsx workbook to path using only Python stdlib."""
    path.parent.mkdir(parents=True, exist_ok=True)
    first_visible_marked = False
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", _content_types_xml(len(sheets)))
        zf.writestr("_rels/.rels", _root_rels_xml())
        zf.writestr("docProps/core.xml", _core_props_xml(identifier, description))
        zf.writestr("docProps/app.xml", _app_props_xml())
        zf.writestr("xl/styles.xml", _styles_xml())
        zf.writestr("xl/workbook.xml", _workbook_xml(sheets))
        zf.writestr("xl/_rels/workbook.xml.rels", _workbook_rels_xml(len(sheets)))
        for i, spec in enumerate(sheets, start=1):
            selected = False
            if not spec.hidden and not first_visible_marked:
                selected = True
                first_visible_marked = True
            zf.writestr(f"xl/worksheets/sheet{i}.xml", _worksheet_xml(spec, selected))


def _parse_shared_strings(zf: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []
    root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    strings: list[str] = []
    for si in root.findall(f"{{{NS_MAIN}}}si"):
        chunks = [t.text or "" for t in si.iter(f"{{{NS_MAIN}}}t")]
        strings.append("".join(chunks))
    return strings


def _parse_worksheet(xml_bytes: bytes, shared_strings: list[str]) -> list[list[str]]:
    root = ET.fromstring(xml_bytes)
    sheet_data = root.find(f"{{{NS_MAIN}}}sheetData")
    if sheet_data is None:
        return []

    rows_by_num: dict[int, dict[int, str]] = {}
    max_row = 0
    max_col = -1
    next_row_num = 1

    for row_el in sheet_data.findall(f"{{{NS_MAIN}}}row"):
        r_attr = row_el.attrib.get("r")
        row_num = int(r_attr) if r_attr and r_attr.isdigit() else next_row_num
        next_row_num = row_num + 1
        row_cells = rows_by_num.setdefault(row_num, {})
        next_col_idx = 0

        for c_el in row_el.findall(f"{{{NS_MAIN}}}c"):
            ref = c_el.attrib.get("r", "")
            m = _CELL_REF_RE.match(ref)
            if m:
                c_idx = col_index(m.group(1))
                next_col_idx = c_idx + 1
            else:
                c_idx = next_col_idx
                next_col_idx += 1

            cell_type = c_el.attrib.get("t", "")
            value = ""
            if cell_type == "inlineStr":
                is_el = c_el.find(f"{{{NS_MAIN}}}is")
                if is_el is not None:
                    value = "".join(t.text or "" for t in is_el.iter(f"{{{NS_MAIN}}}t"))
            elif cell_type == "s":
                v_el = c_el.find(f"{{{NS_MAIN}}}v")
                if v_el is not None and v_el.text is not None:
                    idx = int(v_el.text.strip())
                    value = shared_strings[idx] if 0 <= idx < len(shared_strings) else ""
            elif cell_type == "b":
                v_el = c_el.find(f"{{{NS_MAIN}}}v")
                value = "TRUE" if (v_el is not None and v_el.text == "1") else "FALSE"
            else:
                v_el = c_el.find(f"{{{NS_MAIN}}}v")
                if v_el is not None and v_el.text is not None:
                    value = v_el.text

            value = value.replace("\r\n", "\n").replace("\r", "\n")
            row_cells[c_idx] = value
            if c_idx > max_col:
                max_col = c_idx
        if row_num > max_row:
            max_row = row_num

    if max_row == 0 or max_col < 0:
        return []

    table: list[list[str]] = []
    width = max_col + 1
    for r in range(1, max_row + 1):
        row_cells = rows_by_num.get(r, {})
        table.append([row_cells.get(c, "") for c in range(width)])
    return table


def _resolve_target(target: str) -> str:
    cleaned = target.lstrip("/")
    if cleaned.startswith("xl/"):
        return cleaned
    return f"xl/{cleaned}"


def read_xlsx(path: pathlib.Path) -> WorkbookData:
    """Read all sheets and core metadata from an .xlsx workbook."""
    with zipfile.ZipFile(path, "r") as zf:
        shared_strings = _parse_shared_strings(zf)

        identifier = ""
        description = ""
        if "docProps/core.xml" in zf.namelist():
            core = ET.fromstring(zf.read("docProps/core.xml"))
            id_el = core.find(f"{{{NS_DC}}}identifier")
            desc_el = core.find(f"{{{NS_DC}}}description")
            if id_el is not None and id_el.text:
                identifier = id_el.text.strip()
            if desc_el is not None and desc_el.text:
                description = desc_el.text.strip()

        rels_map: dict[str, str] = {}
        rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        for rel in rels_root.findall(f"{{{NS_PKG_REL}}}Relationship"):
            rels_map[rel.attrib["Id"]] = _resolve_target(rel.attrib["Target"])

        wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
        sheets_el = wb_root.find(f"{{{NS_MAIN}}}sheets")
        sheets: dict[str, list[list[str]]] = {}
        hidden_sheets: set[str] = set()
        if sheets_el is not None:
            for sheet_el in sheets_el.findall(f"{{{NS_MAIN}}}sheet"):
                name = sheet_el.attrib["name"]
                rid = sheet_el.attrib.get(f"{{{NS_REL}}}id", "")
                state = sheet_el.attrib.get("state", "visible")
                if state in ("hidden", "veryHidden"):
                    hidden_sheets.add(name)
                target = rels_map.get(rid, "")
                if target and target in zf.namelist():
                    sheets[name] = _parse_worksheet(zf.read(target), shared_strings)
                else:
                    sheets[name] = []

        # Fallback: recover workbook ID from hidden _meta sheet if a spreadsheet editor stripped core.xml
        if not identifier and "_meta" in sheets:
            for row in sheets["_meta"][1:]:
                if len(row) >= 2 and row[0] == "workbook_id" and row[1]:
                    identifier = row[1].strip()
                    break

        return WorkbookData(
            sheets=sheets,
            hidden_sheets=hidden_sheets,
            identifier=identifier,
            description=description,
        )
