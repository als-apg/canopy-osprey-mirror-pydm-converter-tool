"""Lowerer for caQtDM ``caInclude``: a ``group`` holding one ``embedded-display`` per instance.

A ``caInclude`` shows its ``filename`` once per instance (the model is :mod:`pydmconverter.bob.template`):

- The ``macro`` property, with its whitespace removed, is split on ``;`` skipping empty parts
  (caqtdm_lib.cpp:2838 ``SKIP_EMPTY_PARTS``: a trailing ``;`` adds no instance); each item is one
  instance, and an item may carry an ``[x,y]`` position. The instance count is the larger of
  the number of items and ``numberOfItems``.
- A missing item takes the ``caFrame`` macro map in force for the ``caInclude`` when there is
  one, and otherwise repeats the previous instance's macros.
- A ``%(read file)`` macro list is not read: one instance, with a warning.
- ``stacking`` places the instances (caqtdm_lib.cpp:2947-2975, ``QGridLayout::addWidget(w, row,
  column)``): ``Row`` puts instance j in row j (one column, stacked downwards), ``Column`` in column
  j (one row), ``RowColumn`` fills a column of ``maximumLines`` rows before starting the next,
  ``ColumnRow`` a row of ``maximumColumns`` columns. ``Positions`` puts each at ``[x,y]`` times
  ``x``/``yCorrectionFactor`` plus half the frame margin. A position part that is not an integer
  names a channel caQtDM monitors; it counts as 0 here, with a warning. ``undef`` is 0.
- ``adjustSizeToContents`` (default true, cainclude.cpp:58) sizes the include from the included
  file, which the converter reads (its top-level geometry, relative to the screen's folder): a
  grid cell is the file's size and the include is ``cells x size + spacing + margin``
  (caqtdm_lib.cpp:3068-3073); a ``Positions`` instance keeps the file's size and the include is
  ``far edge + margin`` (caqtdm_lib.cpp:3088). Without it, or when the file cannot be read, the
  saved geometry less the frame margin (``Box`` 4 x line width, ``NoFrame`` 0, else 2 x line
  width; cainclude.cpp:877) and the spacing is divided over the cells; an unread file warns.
- The frame (``frameShape`` Box/Panel, ``frameShadow``, ``frameLineWidth`` default 1,
  ``frameColor`` default Qt::gray; cainclude.cpp:60-74, 222-248) is a ``frame`` node behind the
  instances, the include's size.
- ``autoFillBackground`` makes the include opaque: Qt fills it with its palette
  ``Window``, which it inherits from the nearest ancestor that sets one, and a stylesheet background
  on an ancestor reaches it the same way. The fill is the ``frame`` node's ``backgroundColor`` (a
  ``NoFrame`` frame when the include draws none); its colour is the nearest palette ``Window``, else
  the background the nearest ancestor paints (its own stylesheet rule, a page rule of the tab or
  stack widget it sits on, the window's), else Qt's default ``Window`` #efefef. The include stays
  above the siblings before it in the ``<zorder>``, as in Qt.
- The file name loses its extension and is rewritten to a converted screen name; a name the
  screen-reference check refuses shows no instances. ``.adl``/``.edl`` files warn that the
  sub-screen itself is not converted. A ``.prc`` file keeps its name (cainclude.cpp:361-366):
  it is the screen ``<stem>.prc.screen.json``, which :func:`prc_to_ui` and
  :func:`pydmconverter.react.write_prc_screens` build from caQtDM's prc format beside the
  converted screen, never its stem's ``.ui`` conversion. A prc include is never
  adjusted (cainclude.cpp:363, caqtdm_lib.cpp:3068 ``!prcFile``).

Instance geometry is computed relative to the include node; the adapter places it on the screen
like every other child.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any
from xml.sax.saxutils import escape

from pydmconverter.bob.actions import display_macros
from pydmconverter.bob.gates import FILE_REFERENCE_WARNING, screen_file
from pydmconverter.caqtdm.macros import normalize_text, parse_macro_definitions
from pydmconverter.caqtdm.parser import CaqtdmParseError, parse_caqtdm_ui
from pydmconverter.caqtdm.passes import number as _number
from pydmconverter.caqtdm.passes import opened_file
from pydmconverter.caqtdm.widgets.graphics import frame_qt_props
from pydmconverter.ir.source import SourceNode

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context
    from pydmconverter.caqtdm.parser import CaWidget

__all__ = [
    "CHANNEL_POSITION_WARNING",
    "DERIVED_POSITION_SIZE_WARNING",
    "DERIVED_SIZE_WARNING",
    "FILE_WARNING",
    "NO_FILE_WARNING",
    "PRC_FONT_WARNING",
    "PRC_NOTE",
    "PRC_SCREEN_SUFFIX",
    "READ_FILE_WARNING",
    "UNCONVERTED_SUBSCREEN_WARNING",
    "LOWERERS",
    "prc_screen_source",
    "prc_to_ui",
]

FILE_WARNING = "{widget}: include file {file!r} is not a file path; no instances shown"
NO_FILE_WARNING = "{widget}: caInclude has no filename; no instances shown"
PRC_NOTE = (
    "{widget}: include file {file!r} is a caQtDM .prc file; it shows the screen {screen!r} the converter "
    "builds from it beside this screen, and is not resized to its contents (caQtDM does not either)"
)
#: The suffix of a screen converted from a caQtDM ``.prc`` file: ``test.prc`` -> ``test.prc.screen.json``.
PRC_SCREEN_SUFFIX = ".prc.screen.json"
READ_FILE_WARNING = "{widget}: macro list {text!r} is read from a file at run time; one instance without those macros"
CHANNEL_POSITION_WARNING = (
    "{widget}: instance {index} position [{position}] names channels caQtDM monitors; placed at the origin"
)
DERIVED_SIZE_WARNING = (
    "{widget}: instance size derived from the caInclude's saved size over {cols} x {rows} cells; "
    "the included file is not read, so adjustSizeToContents is not applied"
)
DERIVED_POSITION_SIZE_WARNING = (
    "{widget}: instance size derived from the caInclude's saved size, up to its far edges; "
    "the included file is not read, so adjustSizeToContents is not applied"
)
UNCONVERTED_SUBSCREEN_WARNING = (
    "{widget}: include file {file!r} is a {kind} file; the sub-screen itself is not converted"
)

#: caInclude's frame defaults: Qt::gray, NoFrame, Plain, line width 1 (cainclude.cpp:60, 72-74).
FRAME_DEFAULT_COLOR = "#a0a0a4"
_POSITION_RE = re.compile(r"\[([^\]]*)\]")
_WHITESPACE_RE = re.compile(r"\s+")
_INTEGER_RE = re.compile(r"^[+-]?\d+$")


def _int(value: Any, default: int) -> int:
    number = _number(value, float(default))
    return int(number) if number == number and abs(number) != float("inf") else default


def _margin(widget: CaWidget) -> int:
    """caQtDM's frame margin (cainclude.cpp:877): Box 4 x lw, NoFrame 0, otherwise 2 x lw."""
    shape = widget.props.get("frameShape")
    line_width = max(0, _int(widget.props.get("frameLineWidth"), 1))
    if shape in (None, "NoFrame"):
        return 0
    if shape == "Box":
        return 4 * line_width
    return 2 * line_width


def _file(widget: CaWidget, label: str, warnings: list[str], ctx: Context) -> tuple[str, str | None]:
    """The file text (``.ui`` form, or the ``.prc`` name) and the converted screen it names
    (``None`` when refused or missing). An ``.adl`` / ``.edl`` name opens the ``.ui`` of its stem
    when no such file exists beside the screen (caqtdm_lib.cpp:2752-2761), so only a file that is
    there (or may be: no folder known, a macro in the name) is warned as not converted."""
    raw = widget.props.get("filename")
    raw = raw.strip() if isinstance(raw, str) else ""
    if not raw:
        warnings.append(NO_FILE_WARNING.format(widget=label))
        return raw, None
    text, found = normalize_text(raw)
    warnings.extend(found)
    opened, kind = opened_file(text)
    if kind is not None and _may_exist(text.replace("\\", "/"), ctx):
        warnings.append(UNCONVERTED_SUBSCREEN_WARNING.format(widget=label, file=raw, kind=kind))
    file = screen_file(opened)
    if file is None:
        warnings.append(FILE_WARNING.format(widget=label, file=raw))
    elif opened.endswith(".prc"):
        warnings.append(PRC_NOTE.format(widget=label, file=raw, screen=file))
    return opened, file


def _items(widget: CaWidget, label: str, warnings: list[str]) -> tuple[list[tuple[str | None, str]], bool]:
    """Each macro item's position text (``None`` when it has none) and macro definitions, and
    whether the list is read from a file (then there is exactly one instance)."""
    raw = widget.props.get("macro")
    raw = raw if isinstance(raw, str) else ""
    if "%(read" in raw:
        warnings.append(READ_FILE_WARNING.format(widget=label, text=raw.strip()))
        return [], True
    cleaned = _WHITESPACE_RE.sub("", raw)
    if not cleaned:
        return [], False
    items: list[tuple[str | None, str]] = []
    for item in cleaned.split(";"):
        if not item:  # SKIP_EMPTY_PARTS (caqtdm_lib.cpp:2838)
            continue
        match = _POSITION_RE.search(item)
        position = match.group(1) if match else None
        body = (item[: match.start()] + item[match.end() :]) if match else item
        items.append((position, body))
    return items, False


def _position(text: str | None, index: int, label: str, warnings: list[str]) -> tuple[int, int]:
    if text is None:
        return 0, 0
    parts = text.split(",")
    values: list[int] = []
    channels = False
    for part in (parts + ["", ""])[:2]:
        if _INTEGER_RE.match(part):
            values.append(int(part))
        else:
            values.append(0)
            channels = channels or part.lower() not in ("undef", "")
    if channels or len(parts) != 2:
        warnings.append(CHANNEL_POSITION_WARNING.format(widget=label, index=index, position=text))
    return values[0], values[1]


def _grid(stacking: str, count: int, widget: CaWidget) -> tuple[int, int, bool, int]:
    """(columns, rows, fill rows first, wrap) for the grid stacking modes."""
    if stacking == "Column":
        return count, 1, True, 0
    if stacking == "RowColumn":
        wrap = _int(widget.props.get("maximumLines"), 0)
        if wrap <= 0 or wrap >= count:
            return 1, count, False, 0
        return (count + wrap - 1) // wrap, wrap, False, wrap
    if stacking == "ColumnRow":
        wrap = _int(widget.props.get("maximumColumns"), 0)
        if wrap <= 0 or wrap >= count:
            return count, 1, True, 0
        return wrap, (count + wrap - 1) // wrap, True, wrap
    return 1, count, False, 0  # Row: instance j in row j (addWidget(w, j, 0))


def _span(total: float, parts: int, gap: float, margin: float) -> int:
    return max(1, round((total - margin - gap * (parts - 1)) / parts))


def _may_exist(text: str, ctx: Context) -> bool:
    """Whether the file ``text`` names may exist beside the screen: it does, or no folder is known,
    or a macro is left in the name."""
    source_dir = getattr(ctx, "source_dir", None)
    if source_dir is None or "${" in text or "$(" in text:
        return True
    return (Path(text) if text.startswith("/") else Path(source_dir) / text).is_file()


def _included_size(text: str, ctx: Context) -> tuple[int, int] | None:
    """The top-level size of the ``.ui`` file ``text`` names, relative to the screen's folder, or
    ``None`` when it cannot be read (no folder known, a macro left in the name, no such file)."""
    source_dir = getattr(ctx, "source_dir", None)
    if source_dir is None or not text or "${" in text or "$(" in text:
        return None
    path = Path(text) if text.startswith("/") else Path(source_dir) / text
    if not path.is_file():
        return None
    try:
        geometry = parse_caqtdm_ui(path).root.geometry
    except (CaqtdmParseError, OSError, ValueError):
        return None
    if geometry is None or geometry[2] <= 0 or geometry[3] <= 0:
        return None
    return geometry[2], geometry[3]


QT_DEFAULT_WINDOW = "#efefef"  # QPalette Window of Qt 5's default (Fusion) palette


def _fill_colour(widget: CaWidget, ctx: Context) -> str:
    """The colour Qt fills an ``autoFillBackground`` include with (its palette ``Window``).

    The nearest palette ``Window`` (the widget's own, then each ancestor's: Qt propagates a set role
    down), else the nearest background an ancestor paints from a stylesheet (its own rule, a page
    rule of a tab or stack widget, the window's rule for its central widget), else Qt's default.
    """
    from pydmconverter.caqtdm.colors import rule_background, sheet_rules
    from pydmconverter.caqtdm.parser import MULTI_PAGE_CLASSES

    lineage: list[CaWidget] = []
    current: CaWidget | None = widget
    while current is not None:
        lineage.append(current)
        current = ctx.parent.get(id(current))
    for item in lineage:
        if "Window" in item.palette:
            return item.palette["Window"]
    for index, item in enumerate(lineage[1:], 1):
        below = lineage[index - 1]
        names = {"", "*", "QWidget", item.cls}
        if item.name:
            names |= {f"#{item.name}", f"QWidget#{item.name}", f"{item.cls}#{item.name}"}
        for selectors, declarations in reversed(sheet_rules(item)):
            colour = rule_background(declarations)
            if colour is None:
                continue
            for selector in selectors:
                parts = selector.replace(">", " ").split()
                if selector in names and item.cls == "QWidget":
                    return colour  # a plain QWidget paints its own stylesheet background
                if item.cls in MULTI_PAGE_CLASSES and len(parts) > 1 and parts[-1] == "QWidget":
                    return colour  # the page rule of a tab or stack widget
                if (
                    index == len(lineage) - 1
                    and below.name
                    and selector in {f"#{below.name}", f"QWidget#{below.name}", f"{below.cls}#{below.name}"}
                ):
                    return colour  # the window's rule for its central widget
    return QT_DEFAULT_WINDOW


def _frame_node(
    widget: CaWidget,
    size: tuple[int, int],
    fill: str | None = None,
    drawn: bool = True,
) -> SourceNode | None:
    """The include's frame (cainclude.cpp:222-248) and fill, a ``frame`` node the include's size."""
    shape = widget.props.get("frameShape")
    shape = str(shape).split("::")[-1] if shape is not None else "NoFrame"
    # With no filename caQtDM returns before it sets the frame (cainclude.cpp:204-207), so
    # nothing but the background fill is drawn.
    if shape == "NoFrame" or not drawn:
        if fill is None:
            return None
        return SourceNode(
            qt_class="QFrame",
            registry_id="frame",
            qt_props=frame_qt_props(shape="NoFrame", line_width=0, background=fill),
            geometry=(0, 0, size[0], size[1]),
            raw_class=widget.cls,
        )
    shadow = widget.props.get("frameShadow")
    shadow = str(shadow).split("::")[-1] if shadow is not None else "Plain"
    colour = widget.props.get("frameColor")
    explicit = isinstance(colour, str) and bool(colour)
    props = frame_qt_props(
        shape="Box" if shape == "Box" else "Panel",  # any other shape is a Panel (cainclude.cpp:235)
        shadow=shadow,
        line_width=max(0, _int(widget.props.get("frameLineWidth"), 1)),
        foreground=colour if explicit else FRAME_DEFAULT_COLOR,
        background=fill,
    )
    return SourceNode(
        qt_class="QFrame",
        registry_id="frame",
        qt_props=props,
        geometry=(0, 0, size[0], size[1]),
        raw_class=widget.cls,
    )


def _places(
    widget: CaWidget,
    count: int,
    items: list[tuple[str | None, str]],
    size: tuple[int, int] | None,
    adjust: bool,
    label: str,
    warnings: list[str],
) -> tuple[list[tuple[int, int, int, int]], float, float]:
    """Each instance's box inside the include, and the include's width and height.

    ``size`` is the included screen's size (``None`` when unknown); ``adjust`` is caQtDM's
    ``adjustSizeToContents``, which sizes the include to its instances.
    """
    geometry = widget.geometry or (0, 0, 0, 0)
    stacking = widget.props.get("stacking")
    stacking = str(stacking).split("::")[-1] if stacking is not None else "Row"
    margin = _margin(widget)
    hgap = max(0, _int(widget.props.get("horizontalSpacing"), 0))
    vgap = max(0, _int(widget.props.get("verticalSpacing"), 0))
    width, height = float(geometry[2]), float(geometry[3])
    places: list[tuple[int, int, int, int]] = []
    if stacking == "Positions":
        xfactor = _number(widget.props.get("xCorrectionFactor"), 1.0)
        yfactor = _number(widget.props.get("yCorrectionFactor"), 1.0)
        far_x = far_y = 0
        for i in range(count):
            position = items[i][0] if i < len(items) else None
            px, py = _position(position, i + 1, label, warnings)
            x, y = round(px * xfactor), round(py * yfactor)
            left, top = x + margin // 2, y + margin // 2
            if size is not None:
                far_x, far_y = max(far_x, x + size[0]), max(far_y, y + size[1])
                w, h = size
                if not adjust:  # clipped by the include's saved box
                    w, h = min(w, round(width - left)), min(h, round(height - top))
                places.append((left, top, max(1, w), max(1, h)))
            else:
                places.append(
                    (left, top, max(1, round(width - margin / 2 - left)), max(1, round(height - margin / 2 - top)))
                )
        if size is not None and adjust:
            width, height = float(far_x + margin), float(far_y + margin)
        elif size is None:
            warnings.append(DERIVED_POSITION_SIZE_WARNING.format(widget=label))
    else:
        cols, rows, rows_first, wrap = _grid(stacking, count, widget)
        if size is not None and adjust:
            w, h = size
            width = float(cols * w + (cols - 1) * hgap + margin)
            height = float(rows * h + (rows - 1) * vgap + margin)
        else:
            w, h = _span(width, cols, hgap, margin), _span(height, rows, vgap, margin)
            if size is None and adjust:
                warnings.append(DERIVED_SIZE_WARNING.format(widget=label, cols=cols, rows=rows))
        for i in range(count):
            if wrap:
                major, minor = divmod(i, wrap)
            else:
                major, minor = 0, i
            col, row = (minor, major) if rows_first else (major, minor)
            places.append((margin // 2 + col * (w + hgap), margin // 2 + row * (h + vgap), w, h))
    return places, width, height


def _lower_include(widget: CaWidget, ctx: Context) -> SourceNode:
    label = widget.label
    warnings: list[str] = []
    geometry = widget.geometry or (0, 0, 0, 0)
    group = SourceNode(
        qt_class=None,
        registry_id="group",
        qt_props={"layoutMode": "absolute"},
        geometry=geometry,
        raw_class=widget.cls,
        warnings=warnings,
    )
    raw_file, file = _file(widget, label, warnings, ctx)
    items, read_file = _items(widget, label, warnings)
    count = 1 if read_file else max(len(items), _int(widget.props.get("numberOfItems"), 1), 1)
    frame_map = ctx.frame_macros.get(id(widget), {})

    prc = raw_file.endswith(".prc")
    adjust = widget.props.get("adjustSizeToContents") is not False and not prc
    size = _included_size(raw_file, ctx) if file is not None and not prc else None
    places, width, height = _places(widget, count, items, size, adjust, label, warnings)

    if (round(width), round(height)) != (geometry[2], geometry[3]):
        group.geometry = (geometry[0], geometry[1], round(width), round(height))
    fill = _fill_colour(widget, ctx) if widget.props.get("autoFillBackground") is True else None
    frame = _frame_node(widget, (round(width), round(height)), fill, drawn=bool(raw_file))
    if frame is not None:
        group.children.append(frame)

    if file is None:
        return group

    previous: dict[str, str] = {}
    for i in range(count):
        body = items[i][1] if i < len(items) else ""
        if body:
            macros = {name: normalize_text(value)[0] for name, value in parse_macro_definitions(body).items()}
        elif frame_map:
            macros = {name: normalize_text(value)[0] for name, value in frame_map.items()}
        else:
            macros = previous
        previous = macros
        values, formed = display_macros(macros, raw_file, label, warnings.append)
        # A refused instance keeps its place, so the others stay where caQtDM puts them.
        if not formed:
            what = f"include instance {i + 1}"
            warnings.append(FILE_REFERENCE_WARNING.format(widget=label, what=what, reference=raw_file))
            continue
        group.children.append(
            SourceNode(
                qt_class="PyDMEmbeddedDisplay",
                qt_props={"filename": file, **({"macros": dict(values)} if values else {})},
                registry_id="embedded-display",
                geometry=places[i],
                raw_class=widget.cls,
            )
        )
    return group


# --------------------------------------------------------------------------
# caQtDM .prc files
# --------------------------------------------------------------------------
PRC_UNSUPPORTED_WARNING = "{file}: line {line}: {what} is not converted; its cell stays empty"
PRC_OPTION_WARNING = "{file}: line {line}: option {option} of {kind} is not carried"
PRC_DIRECTIVE_WARNING = "{file}: line {line}: directive {directive} is not carried"
PRC_FONT_WARNING = (
    "{file}: the prc font {family} {size} pt is monospaced; its family is not carried, so the labels and "
    "readouts show the screen's proportional font at the same size"
)

# PrcMetrics::compact() (parseprcfile.cpp:41-58), the default layout.
_PRC_FONT = "Lucida Sans Typewriter"  # parseprcfile.cpp:39
_PRC_FONT_PT = 10
_PRC_ROW = 18
_PRC_SPACING = 2
_PRC_LINE_EDIT = 70
_PRC_MARGIN = 12  # parseprcfile.cpp:531: minW += 24, minH += 24 for the layout margins
# A character of the monospaced 10 pt prc font at 96 dpi (0.6 em of 13.3 px).
_PRC_CHAR = 8
_PRC_MACRO_RE = re.compile(r"\$\(([A-Za-z_][\w]*)\)|\$\{([A-Za-z_][\w]*)\}")
_PRC_FORMAT_RE = re.compile(r"^%?(\d+)?(?:\.(\d+))?([defgsxo])?$")
_PRC_CARRIED_OPTIONS = frozenset(
    {"-span", "-comsize", "-comjust", "-fg", "-comfg", "-bg", "-text", "-notext", "-minwidth", "-cegu"}
)
_PRC_VALUE_OPTIONS = frozenset(
    {
        "-span",
        "-comsize",
        "-comjust",
        "-comfg",
        "-fg",
        "-bg",
        "-sepbg",
        "-height",
        "-linewidth",
        "-sepsize",
        "-minwidth",
        "-width",
        "-text",
        "-label",
        "-command",
        "-comlab",
        "-visi",
        "-ledstate",
        "-cegu",
        "-calc",
        "-printvar",
        "-useitems",
    }
)
_PRC_KINDS = frozenset(
    {
        "comment",
        "separator",
        "formread",
        "setrdbk",
        "mactrl",
        "wheelswitch",
        "led",
        "binary",
        "text",
        "entry",
        "menubutton",
        "choicebutton",
        "slider",
        "bar",
        "compare",
        "messagebutton",
    }
)
_PRC_FORMAT_TYPES = {
    "f": "decimal",
    "d": "decimal",
    "e": "exponential",
    "g": "exponential",
    "x": "hexadecimal",
    "o": "octal",
    "s": "string",
}


def prc_screen_source(screen: str) -> str | None:
    """The ``.prc`` file a ``<stem>.prc.screen.json`` name stands for, else ``None``."""
    return screen[: -len(".screen.json")] if screen.endswith(PRC_SCREEN_SUFFIX) else None


def _prc_tokens(line: str) -> list[tuple[str, bool]]:
    """PrcTokenizer::tokenize (prctokenizer.cpp:39-87): blanks split; '...', "..." and {...} quote."""
    tokens: list[tuple[str, bool]] = []
    current, quoted, have, quote, depth = "", False, False, "", 0
    for c in line:
        if quote:
            if c == quote:
                quote = ""
            else:
                current += c
            continue
        if depth:
            if c == "{":
                depth += 1
                current += c
            elif c == "}":
                depth -= 1
                if depth:
                    current += c
            else:
                current += c
            continue
        if c in "'\"":
            quote, quoted, have = c, True, True
        elif c == "{":
            depth, quoted, have = 1, True, True
        elif c in " \t":
            if have:
                tokens.append((current, quoted))
                current, quoted, have = "", False, False
        else:
            current += c
            have = True
    if have:
        tokens.append((current, quoted))
    return tokens


def _qt_colour(text: str) -> tuple[int, int, int] | None:
    match = re.fullmatch(r"#([0-9a-fA-F]{6})", text.strip())
    if match is None:
        return None
    value = int(match.group(1), 16)
    return value >> 16, (value >> 8) & 255, value & 255


def _prc_item(tokens: list[tuple[str, bool]], name: str, number: int, warnings: list[str]) -> dict[str, Any]:
    """ParsePrcFile::parseItemLine (parseprcfile.cpp:236-340) for the parts this converter carries."""
    kind = tokens[1][0].lower()
    item: dict[str, Any] = {
        "channel": tokens[0][0],
        "kind": kind,
        "span": 1,
        "fg": (0, 0, 0),
        "bg": (200, 200, 200),
        "text": None,
        "notext": False,
        "comsize": 0,
        "comjust": "",
        "minwidth": 0,
        "cegu": "",
        "format": None,
    }
    if kind not in _PRC_KINDS:
        warnings.append(PRC_UNSUPPORTED_WARNING.format(file=name, line=number, what=f"widget type {tokens[1][0]!r}"))
        item["kind"] = "unknown"
        return item
    comment_like = kind in ("comment", "separator")
    parts: list[str] = []
    i = 2
    while i < len(tokens):
        text, quoted = tokens[i]
        if not quoted and text.startswith("-") and len(text) > 1 and not text[1].isdigit():
            value = ""
            if text in _PRC_VALUE_OPTIONS and i + 1 < len(tokens):
                i += 1
                value = tokens[i][0]
            elif text == "-OPR" and i + 2 < len(tokens):
                i += 2
            if text == "-span":
                item["span"] = max(1, _int(value, 1))
            elif text == "-comsize":
                item["comsize"] = _int(value, 0)
            elif text == "-comjust":
                item["comjust"] = value.lower()
            elif text in ("-fg", "-comfg", "-bg"):
                colour = _qt_colour(value)
                if colour is not None:
                    item["bg" if text == "-bg" else "fg"] = colour
            elif text == "-text":
                item["text"] = value
            elif text == "-notext":
                item["text"], item["notext"] = "", True
            elif text == "-minwidth":
                item["minwidth"] = _int(value, 0)
            elif text == "-cegu":
                item["cegu"] = value
            elif comment_like and text not in _PRC_VALUE_OPTIONS:
                parts.append(text)
            if text not in _PRC_CARRIED_OPTIONS and not (comment_like and text not in _PRC_VALUE_OPTIONS):
                warnings.append(PRC_OPTION_WARNING.format(file=name, line=number, option=text, kind=kind))
        elif not quoted and not comment_like and item["format"] is None and _PRC_FORMAT_RE.match(text) and text != "%":
            item["format"] = _PRC_FORMAT_RE.match(text).groups()
        elif comment_like:
            parts.append(text)
        i += 1
    if comment_like:
        text = " ".join(parts)
        item["text"] = text[len(item["channel"]) :].strip() if text.startswith(item["channel"]) else text
    if kind not in ("comment", "formread"):
        warnings.append(PRC_UNSUPPORTED_WARNING.format(file=name, line=number, what=f"widget type {kind!r}"))
        item["kind"] = "unknown"
    return item


def _prc_width(text: str, macro_sets: list[dict[str, str]] | None = None) -> int:
    """The text's width; with ``macro_sets``, the widest of the text as written and with each set
    substituted (caQtDM substitutes the include's macros into the label, and its grid
    layout widens the column to the substituted text, so "$(A):SOL:1" shows as "QUAD1:SOL:1")."""
    widths = [len(text)]
    for macros in macro_sets or []:
        widths.append(len(_PRC_MACRO_RE.sub(lambda m: macros.get(m.group(1) or m.group(2), m.group(0)), text)))
    return _PRC_CHAR * max(widths)


def _prc_colour(name: str, rgb: tuple[int, int, int], alpha: int = 255) -> str:
    r, g, b = rgb
    return (
        f'<property name="{name}"><color alpha="{alpha}"><red>{r}</red><green>{g}</green><blue>{b}</blue>'
        "</color></property>"
    )


def _prc_widget(cls: str, name: str, rect: tuple[int, int, int, int], props: str) -> str:
    x, y, w, h = rect
    return (
        f'<widget class="{cls}" name="{name}"><property name="geometry"><rect><x>{x}</x><y>{y}</y>'
        f"<width>{w}</width><height>{h}</height></rect></property>{props}</widget>"
    )


def _prc_font(item: dict[str, Any]) -> str:
    size = item["comsize"] if item["comsize"] > 0 else _PRC_FONT_PT
    return f'<property name="font"><font><family>{_PRC_FONT}</family><pointsize>{size}</pointsize></font></property>'


def _prc_label(item: dict[str, Any], name: str, rect: tuple[int, int, int, int], text: str, transparent: bool) -> str:
    """ParsePrcFile::writeLabelWidget (parseprcfile.cpp:691-716)."""
    align = {"center": "Qt::AlignCenter", "right": "Qt::AlignRight|Qt::AlignTrailing|Qt::AlignVCenter"}.get(
        item["comjust"], "Qt::AlignLeading|Qt::AlignLeft|Qt::AlignVCenter"
    )
    props = (
        f'<property name="text"><string>{escape(text)}</string></property>'
        f'<property name="alignment"><set>{align}</set></property>'
        + (_prc_colour("background", (200, 200, 200), 0) if transparent else _prc_colour("background", item["bg"]))
        + _prc_colour("foreground", item["fg"])
        + _prc_font(item)
        + '<property name="fontScaleMode"><enum>ESimpleLabel::None</enum></property>'
    )
    return _prc_widget("caLabel", name, rect, props)


def _prc_line_edit(item: dict[str, Any], name: str, rect: tuple[int, int, int, int]) -> str:
    """ParsePrcFile::writeLineEditWidget (parseprcfile.cpp:731-761), with applyFormat (:719-729)."""
    props = ""
    if item["format"] is not None:
        _, precision, conv = item["format"]
        if conv in _PRC_FORMAT_TYPES:
            props += f'<property name="formatType"><enum>caLineEdit::{_PRC_FORMAT_TYPES[conv]}</enum></property>'
        if precision is not None and conv != "s":
            props += '<property name="precisionMode"><enum>caLineEdit::User</enum></property>'
            props += f'<property name="precision"><number>{int(precision)}</number></property>'
    props += (
        '<property name="alignment"><set>Qt::AlignRight|Qt::AlignTrailing|Qt::AlignVCenter</set></property>'
        f'<property name="channel"><string>{escape(item["channel"])}</string></property>'
        '<property name="colorMode"><enum>caLineEdit::Alarm_Default</enum></property>'
        '<property name="alarmHandling"><enum>caLineEdit::onBackground</enum></property>'
        f'<property name="unitsEnabled"><bool>{"false" if item["cegu"] else "true"}</bool></property>' + _prc_font(item)
    )
    return _prc_widget("caLineEdit", name, rect, props)


def _prc_rows(
    text: str, name: str, warnings: list[str]
) -> tuple[int, str, tuple[int, int, int], list[list[dict[str, Any]]]]:
    """The ``#!grid`` column count, ``#!title``, ``#!qtbg`` colour and the item rows of a prc file."""
    grid, title, background = 1, "", (218, 218, 218)
    rows: list[list[dict[str, Any]]] = []
    column = 0
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.replace("\t", " ").strip()
        if not line:
            continue
        tokens = _prc_tokens(line)
        if line.startswith("#!"):
            directive = tokens[0][0] if tokens else line
            arg = tokens[1][0] if len(tokens) > 1 else ""
            if directive == "#!grid":
                grid = _int(arg, 0) if _int(arg, 0) > 0 else grid
            elif directive == "#!title":
                title = arg
            elif directive == "#!qtbg" and _qt_colour(arg) is not None:
                background = _qt_colour(arg)  # type: ignore[assignment]
            elif directive not in ("#!setup", "#!printvar"):
                warnings.append(PRC_DIRECTIVE_WARNING.format(file=name, line=number, directive=directive))
            continue
        if line.startswith("#") or len(tokens) < 2 or (tokens[0][0] == "channel" and tokens[1][0] == "name"):
            continue
        item = _prc_item(tokens, name, number, warnings)
        if column == 0 or not rows:  # ParsePrcFile::placeItem (parseprcfile.cpp:380-388)
            rows.append([])
        rows[-1].append(item)
        column += item["span"]
        if column > grid - 1:
            column = 0
    return grid, title, background, rows


def _prc_columns(
    rows: list[list[dict[str, Any]]], grid: int, macro_sets: list[dict[str, str]] | None
) -> tuple[list[int], list[int], int]:
    """computePageMinimum (parseprcfile.cpp:466-505): a label and a content width per super column, and the
    total width."""
    label_w, content_w, wide = [0] * grid, [0] * grid, 0
    for row in rows:
        sc = 0
        for item in row:
            if sc >= grid:
                break
            end = min(sc + item["span"], grid)
            if item["kind"] == "comment":
                wide = max(wide, _prc_width(item["text"] or "", macro_sets))
            elif item["kind"] == "formread":
                if not item["notext"]:
                    label_w[sc] = max(
                        label_w[sc],
                        _prc_width(item["text"] if item["text"] is not None else item["channel"], macro_sets),
                    )
                need = item["minwidth"] or _PRC_LINE_EDIT
                if item["cegu"]:
                    need += _PRC_SPACING + _prc_width(item["cegu"])
                for k in range(sc, end):
                    content_w[k] = max(content_w[k], need // (end - sc))
            sc += item["span"]
    total = _PRC_SPACING * (2 * grid - 1) + sum(label_w) + sum(content_w)
    if wide > total:
        content_w[-1] += wide - total
        total = wide
    return label_w, content_w, total


def prc_to_ui(text: str, name: str, macro_sets: list[dict[str, str]] | None = None) -> tuple[str, list[str]]:
    """A caQtDM ``.ui`` document laid out as caQtDM's prc parser lays out ``text``, and the warnings.

    caQtDM turns a ``.prc`` file into a ``.ui`` document with its parser (caQtDM_Parsers/prcParserSrc,
    parseprcfile.cpp) and loads that. This is the same generation with fixed geometry (the compact
    metrics, parseprcfile.cpp:41-58): ``#!grid n`` super columns of a label and a content cell;
    ``comment`` lines (a caLabel over the spanned cells) and ``formRead`` lines (the channel name and a
    caLineEdit with its format and ``-cegu`` unit) are carried, with ``-span``, ``-fg``/``-bg``,
    ``-comsize``, ``-comjust``, ``-text``/``-notext`` and ``-minwidth``; ``#!title`` and ``#!qtbg``.
    Every other widget type, option and directive warns (its cell stays empty). Text widths are
    estimated for the monospaced prc font; a label holding a macro is as wide as its widest text
    under ``macro_sets`` (the macros of the includes that show the file).
    """
    warnings: list[str] = []
    grid, title, background, rows = _prc_rows(text, name, warnings)
    label_w, content_w, total = _prc_columns(rows, grid, macro_sets)
    xs: list[int] = []
    x = _PRC_MARGIN
    for k in range(grid):
        xs.append(x)
        x += label_w[k] + _PRC_SPACING
        xs.append(x)
        x += content_w[k] + _PRC_SPACING

    def cell_right(col: int) -> int:  # right edge of grid column ``col`` (label 2k, content 2k+1)
        k, content = divmod(col, 2)
        return xs[col] + (content_w[k] if content else label_w[k])

    widgets: list[str] = []
    y = _PRC_MARGIN
    for r, row in enumerate(rows):
        sc = 0
        for i, item in enumerate(row):
            if sc >= grid:
                break
            end = min(sc + item["span"], grid)
            stem = f"prc_{r + 1}_{i + 1}"
            if item["kind"] == "comment":
                rect = (xs[2 * sc], y, cell_right(2 * end - 1) - xs[2 * sc], _PRC_ROW)
                widgets.append(_prc_label(item, stem, rect, item["text"] or "", transparent=False))
            elif item["kind"] == "formread":
                if not item["notext"]:
                    label = item["text"] if item["text"] is not None else item["channel"]
                    widgets.append(
                        _prc_label(item, f"{stem}_label", (xs[2 * sc], y, label_w[sc], _PRC_ROW), label, True)
                    )
                left, right = xs[2 * sc + 1], cell_right(2 * end - 1)
                unit = _prc_width(item["cegu"]) if item["cegu"] else 0
                edit_right = right - (unit + _PRC_SPACING if unit else 0)
                widgets.append(_prc_line_edit(item, f"{stem}_value", (left, y, max(1, edit_right - left), _PRC_ROW)))
                if unit:
                    widgets.append(
                        _prc_label(
                            item, f"{stem}_unit", (edit_right + _PRC_SPACING, y, unit, _PRC_ROW), item["cegu"], True
                        )
                    )
            sc += item["span"]
        y += _PRC_ROW + _PRC_SPACING
    width, height = total + 2 * _PRC_MARGIN, (y - _PRC_MARGIN) + 2 * _PRC_MARGIN
    sheet = (
        f"QWidget#centralWidget {{background: #{background[0]:02x}{background[1]:02x}{background[2]:02x}; }}\n"
        "caLineEdit {border-radius: 1px;background: white; color: black;}\n"
    )
    if widgets:  # ParsePrcFile::writeLabelWidget / writeLineEditWidget: w.fontProperty(prcFontFamily, fs)
        warnings.append(PRC_FONT_WARNING.format(file=name, family=_PRC_FONT, size=_PRC_FONT_PT))
    title_prop = f'<property name="windowTitle"><string>{escape(title)}</string></property>' if title else ""
    document = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>MainWindow</class>\n'
        '<widget class="QMainWindow" name="MainWindow"><property name="geometry"><rect><x>0</x><y>0</y>'
        f"<width>{width}</width><height>{height}</height></rect></property>{title_prop}"
        f'<property name="styleSheet"><string>{escape(sheet)}</string></property>'
        f'<widget class="QWidget" name="centralWidget">{"".join(widgets)}</widget></widget>\n</ui>\n'
    )
    return document, warnings


LOWERERS: dict[str, Callable[[CaWidget, Context], SourceNode | None]] = {"caInclude": _lower_include}
