"""caQtDM ``.ui`` XML -> a :class:`CaScreen` tree. No caQtDM semantics live here.

A caQtDM screen is a Qt Designer ``.ui`` file whose widgets are caQtDM plugin classes.
This module only reads the XML: each ``<widget>`` becomes a :class:`CaWidget` holding
its scalar properties, and the ``<connections>`` block is returned as written. Meaning
(channels, macros, calcs, colour modes) is given by the lowerers.

Property values follow the ``.ui`` front-end's reading (``pydmconverter.ui.ir_adapter``),
whose XML helpers are reused, with three caQtDM-specific rules:

- Enum values are reduced to their last ``::`` segment. Designer writes caQtDM enums in
  two spellings, ``caLineEdit::Static`` and ``caLineEdit::colMode::Static`` (semantics
  note, section 4); both become ``Static``.
- Colours (``<color alpha="N"><red/><green/><blue/></color>``, QColor serialisation; a
  missing ``alpha`` is 255) become ``#rrggbb``, or ``#rrggbbaa`` when not opaque.
- A ``<font>`` becomes ``fontSize`` in pixels by the ``.ui`` front-end's rule.

Widgets placed through a ``<layout>`` (at any nesting) get ``in_layout=True`` and a geometry
computed from the layout's rect (:func:`layout_rects`): Qt places them at run time, so the
``.ui`` holds no rect for them. The pages of a multi-page container (``QTabWidget``,
``QToolBox``, ``QStackedWidget``, ``caDoubleTabWidget``) get the container's page body
(:func:`page_band`), whatever rect Designer saved for them. A ``caDoubleTabWidget`` drawn with its
two bars (:func:`double_tab_row_titles`) also gives up the row bar's width at the left.

A container's ``<zorder>`` list orders its children: Qt's form builder creates the children
in declaration order and then raises each listed one in list order (QFormBuilder /
``QAbstractFormBuilder::create``, ``zOrder`` loop), so the unlisted children stay below, in
declaration order, and the listed ones follow, lowest first. A multi-page container's pages
keep declaration order: that is their page index.

``<attribute>`` elements (a page's ``title``, a ``QToolBox`` page's ``label``) are kept in
:attr:`CaWidget.attributes`.
"""

from __future__ import annotations

import math
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any

from pydmconverter.caqtdm.classes import CAQTDM_CLASSES
from pydmconverter.caqtdm.fonts import QT_DEFAULT_FONT_PX, text_em
from pydmconverter.colors import rgba_to_hex
from pydmconverter.ui.ir_adapter import _SKIP, _font_pixels, _rect, _scalar_property


@dataclass(eq=False)
class CaWidget:
    """One ``<widget>`` of a caQtDM ``.ui`` file."""

    cls: str
    name: str
    props: dict[str, Any]
    geometry: tuple[int, int, int, int] | None
    in_layout: bool
    element: ET.Element
    children: list[CaWidget] = field(default_factory=list)
    attributes: dict[str, Any] = field(default_factory=dict)
    # The ``palette`` property's active colour roles (``WindowText`` -> ``#rrggbb``), see :func:`_palette`.
    palette: dict[str, str] = field(default_factory=dict)

    @property
    def label(self) -> str:
        """What messages call the widget: its object name, else its class."""
        return self.name or self.cls


@dataclass
class CaConnection:
    """One ``<connection>`` of the ``<connections>`` block, uninterpreted."""

    sender: str
    signal: str
    receiver: str
    slot: str


@dataclass
class CaScreen:
    root: CaWidget
    connections: list[CaConnection]


class CaqtdmParseError(ValueError):
    """The source is not well-formed ``.ui`` XML (or has no root ``<widget>``)."""


def _load_root(source: str | os.PathLike | bytes) -> ET.Element:
    """Parse *source* (bytes, XML text, or a path) to the ``<ui>`` element.

    Raises :class:`CaqtdmParseError` for malformed XML; ``OSError`` for an unreadable path.
    """
    try:
        if isinstance(source, bytes):
            return ET.fromstring(source)
        if isinstance(source, str) and source.lstrip().startswith("<"):
            return ET.fromstring(source)
        return ET.parse(os.fspath(source)).getroot()
    except ET.ParseError as exc:
        raise CaqtdmParseError(f"malformed .ui XML: {exc}") from exc


def _color_hex(prop: ET.Element) -> str | None:
    """A ``<color>`` property -> ``#rrggbb`` / ``#rrggbbaa``; ``None`` when not a colour."""
    color = prop.find("color")
    if color is None:
        return None

    def part(tag: str) -> int:
        el = color.find(tag)
        try:
            return int((el.text or "0").strip()) if el is not None else 0
        except ValueError:
            return 0

    try:
        alpha = int(color.get("alpha", "255"))
    except ValueError:
        alpha = 255
    return rgba_to_hex((part("red"), part("green"), part("blue"), alpha))


def _palette(elem: ET.Element) -> dict[str, str]:
    """The ``palette`` property's ``<active>`` colour roles -> ``{role: hex}`` (Qt's ``QPalette``
    serialisation; a role with a non-solid brush, e.g. a gradient, is left out)."""
    found: dict[str, str] = {}
    for prop in elem.findall("property"):
        if prop.get("name") != "palette":
            continue
        for role in prop.findall("./palette/active/colorrole"):
            brush = role.find("brush")
            if brush is None or brush.get("brushstyle", "SolidPattern") != "SolidPattern":
                continue
            colour = _color_hex(brush)
            name = role.get("role")
            if name and colour is not None:
                found[name] = colour
    return found


def _enum_tail(text: str) -> str:
    return text.split("::")[-1].strip()


def _read_props(elem: ET.Element) -> tuple[dict[str, Any], tuple[int, int, int, int] | None]:
    props: dict[str, Any] = {}
    geometry: tuple[int, int, int, int] | None = None
    for prop in elem.findall("property"):
        name = prop.get("name")
        if not name:
            continue
        if name == "geometry":
            geometry = _rect(prop)
            continue
        if name == "font":
            px = _font_pixels(prop)
            if px is not None:
                props["fontSize"] = px
            continue
        colour = _color_hex(prop)
        if colour is not None:
            props[name] = colour
            continue
        value = _scalar_property(prop)
        if value is _SKIP:
            continue
        kind = prop[0].tag
        if kind == "enum" and isinstance(value, str):
            value = _enum_tail(value)
        props[name] = value
    return props, geometry


# Multi-page containers: their child widgets are pages, one shown at a time.
MULTI_PAGE_CLASSES = frozenset({"QTabWidget", "QToolBox", "QStackedWidget", "caDoubleTabWidget"})
# The header band the IR ``tabs`` node draws above (or beside) the page body. Qt's tab bar
# is about 24 px high at the default font; the viewer's own default (used for a
# ``caDoubleTabWidget``, whose lowering sets no ``tabHeight``) is 30. A stacked widget has
# no header.
QT_TAB_BAND = 24
VIEWER_TAB_BAND = 30
# Qt's default layout margin of a widget's top-level layout (QStyle PM_Layout*Margin) and
# spacing (PM_LayoutHorizontalSpacing); a nested layout has no margin of its own.
_LAYOUT_MARGIN = 9
_LAYOUT_SPACING = 6
_QWIDGETSIZE_MAX = 16777215


def page_band(cls: str, props: dict[str, Any]) -> tuple[int, bool]:
    """The header band of a multi-page container and whether it is vertical (tabs West/East)."""
    if cls == "QStackedWidget":
        return 0, False
    if cls == "caDoubleTabWidget":
        return VIEWER_TAB_BAND, False
    vertical = props.get("tabPosition") in ("West", "East")
    size = props.get("fontSize")
    band = QT_TAB_BAND
    if isinstance(size, (int, float)) and not isinstance(size, bool):
        band = max(QT_TAB_BAND, round(size * 1.4) + 6)
    return band, vertical


def double_tab_items(value: Any, *, trim: bool = True) -> list[str]:
    """A ``caDoubleTabWidget`` ``itemsHorizontal`` / ``itemsVertical`` list: ``;``-separated, no blank items,
    each trimmed unless ``trim`` is false (caQtDM's ``setItemsVer`` keeps the spaces, cadoubletabwidget.h:90)."""
    if isinstance(value, list):
        parts = [str(item) for item in value]
    elif isinstance(value, str):
        parts = value.split(";")
    else:
        return []
    return [part.strip() if trim else part for part in parts if part.strip()]


_PAGE_NAME_RE = re.compile(r"^[^_]*_(\d+)_(\d+)$")


def double_tab_cells(names: list[str]) -> tuple[list[int], list[tuple[int, int]], int] | None:
    """The pages named ``names`` as a dense row-major grid, or None.

    caQtDM reads each page's (row, column) from its object name ``Page_<row>_<col>``
    (cadoubletabwidget.cpp:153-166). Returns (the page indices in row-major order, the (row,
    column) of each in that order, the number of columns) when every name parses and the pages
    fill every cell of the rows x columns grid exactly once; None when a name does not parse, two
    pages share a cell, or a cell is empty (a sparse grid).
    """
    cells: dict[tuple[int, int], int] = {}
    for index, name in enumerate(names):
        match = _PAGE_NAME_RE.match(name or "")
        if match is None:
            return None
        cell = (int(match.group(1)), int(match.group(2)))
        if cell in cells:
            return None
        cells[cell] = index
    if not cells:
        return None
    rows = max(row for row, _ in cells) + 1
    columns = max(column for _, column in cells) + 1
    if len(cells) != rows * columns:
        return None
    order = sorted(cells)
    return [cells[cell] for cell in order], order, columns


def double_tab_row_titles(props: dict[str, Any], page_names: list[str]) -> list[str] | None:
    """The row bar's titles when a ``caDoubleTabWidget`` is drawn with its two bars, else None.

    The two bars are drawn (``pageGrid.rowBar``) when both item lists are set and the pages fill a
    dense grid (:func:`double_tab_cells`). Row tab r shows ``itemsVertical``'s item r, the first row's
    included (cadoubletabwidget.cpp:59-62; the node's ``pageGrid.rowTitles``), "" past the list's end. The
    item keeps its spaces: it is the row button's text, drawn left-aligned (cadoubletabwidget.cpp:294, :415),
    so they show and widen the bar (:func:`row_bar_width`).
    """
    horizontal = double_tab_items(props.get("itemsHorizontal"))
    vertical = double_tab_items(props.get("itemsVertical"), trim=False)
    grid = double_tab_cells(page_names)
    if not horizontal or not vertical or grid is None:
        return None
    rows = len(grid[1]) // grid[2]
    return [vertical[row] if row < len(vertical) else "" for row in range(rows)]


# The row buttons (cadoubletabwidget.cpp setFont, as the viewer draws them): a 2 px border on each
# side and the text at the left with no padding.
_ROW_BUTTON_CHROME = 2 * 2
# caDoubleTabWidget's grid layout (cadoubletabwidget.cpp:59-63): the bars and the page body in Qt's
# margins and spacing, the body a 1 px panel (QStackedWidget, QFrame::Panel) and the page index line
# (a QLineEdit) under it.
_DOUBLE_TAB_PANEL = 1
_DOUBLE_TAB_INDEX_HEIGHT = 22


def row_bar_width(props: dict[str, Any], titles: list[str]) -> int:
    """The width of the viewer's row bar: its longest title at the container's font, plus the button chrome."""
    size = props.get("fontSize")
    px = size if isinstance(size, (int, float)) and not isinstance(size, bool) and size > 0 else QT_DEFAULT_FONT_PX
    return math.ceil(max((text_em(title) for title in titles), default=0.0) * px) + _ROW_BUTTON_CHROME


def _page_rect(
    cls: str, props: dict[str, Any], geometry: tuple[int, int, int, int], elem: ET.Element | None = None
) -> tuple[int, int, int, int]:
    band, vertical = page_band(cls, props)
    width, height = geometry[2], geometry[3]
    if vertical:
        return (band, 0, max(0, width - band), height)
    if cls == "caDoubleTabWidget" and elem is not None:
        names = [child.get("name", "") for child in elem if child.tag == "widget"]
        titles = double_tab_row_titles(props, names)
        if titles is not None:
            return _double_tab_page_rect(width, height, band, row_bar_width(props, titles))
    return (0, band, width, max(0, height - band))


def _double_tab_page_rect(width: int, height: int, band: int, row_bar: int) -> tuple[int, int, int, int]:
    """The page of a caDoubleTabWidget drawn with two bars: inside the body's panel line, right of the
    row bar, below the column bar and above the index line, all in the layout's margins and spacing."""
    left = _LAYOUT_MARGIN + row_bar + _LAYOUT_SPACING + _DOUBLE_TAB_PANEL
    top = _LAYOUT_MARGIN + band + _LAYOUT_SPACING + _DOUBLE_TAB_PANEL
    right = _DOUBLE_TAB_PANEL + _LAYOUT_MARGIN
    bottom = _DOUBLE_TAB_PANEL + _LAYOUT_SPACING + _DOUBLE_TAB_INDEX_HEIGHT + _LAYOUT_MARGIN
    left = min(width, left)
    top = min(height, top)
    return (left, top, max(0, width - left - right), max(0, height - top - bottom))


def _attributes(elem: ET.Element) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for attr in elem.findall("attribute"):
        name = attr.get("name")
        if not name:
            continue
        value = _scalar_property(attr)
        if value is not _SKIP:
            found[name] = value
    return found


def _build(
    elem: ET.Element, in_layout: bool, placed: tuple[int, int, int, int] | None = None, *, page: bool = False
) -> CaWidget:
    """One ``<widget>`` and its subtree; ``placed`` is the rect a layout or page gives it."""
    props, geometry = _read_props(elem)
    if placed is not None and (geometry is None or page):
        geometry = placed
    widget = CaWidget(
        cls=elem.get("class", ""),
        name=elem.get("name", ""),
        props=props,
        geometry=geometry,
        in_layout=in_layout,
        element=elem,
        attributes=_attributes(elem),
        palette=_palette(elem),
    )
    multi_page = widget.cls in MULTI_PAGE_CLASSES
    page_rect = _page_rect(widget.cls, props, geometry, elem) if multi_page and geometry is not None else None
    # A QMainWindow's central widget has no rect: it fills the window (window chrome aside).
    body = (0, 0, geometry[2], geometry[3]) if widget.cls == "QMainWindow" and geometry is not None else None
    for child in elem:
        if child.tag == "widget":
            if page_rect is not None:
                widget.children.append(_build(child, False, page_rect, page=True))
            elif body is not None and child.get("class") == "QWidget":
                widget.children.append(_build(child, False, body))
            else:
                widget.children.append(_build(child, False))
        elif child.tag == "layout":
            box = (0, 0, geometry[2], geometry[3]) if geometry is not None else None
            widget.children.extend(_build_layout(child, box, top=True))
    if not multi_page:
        widget.children = _zordered(widget.children, [(z.text or "").strip() for z in elem.findall("zorder")])
    return widget


def _zordered(children: list[CaWidget], order: list[str]) -> list[CaWidget]:
    """Unlisted children first (declaration order), then the listed ones in ``<zorder>`` order."""
    rank = {}
    for name in order:
        if name and name not in rank:
            rank[name] = len(rank)
    if not rank:
        return children
    unlisted = [c for c in children if c.name not in rank]
    listed = sorted((c for c in children if c.name in rank), key=lambda c: rank[c.name])
    return unlisted + listed


def _int_prop(elem: ET.Element, name: str) -> int | None:
    for prop in elem.findall("property"):
        if prop.get("name") == name:
            value = _scalar_property(prop)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return int(value)
    return None


def _size_prop(elem: ET.Element, name: str) -> tuple[int, int] | None:
    """A ``<size>`` property (``minimumSize``, ``maximumSize``, a spacer's ``sizeHint``)."""
    for prop in elem.findall("property"):
        if prop.get("name") == name:
            size = prop.find("size")
            if size is None:
                return None
            try:
                return (int(size.findtext("width") or 0), int(size.findtext("height") or 0))
            except ValueError:
                return None
    return None


def _fixed_extent(item: ET.Element, axis: int) -> int | None:
    """The extent along ``axis`` (0 x, 1 y) an item keeps whatever room it gets, else ``None``.

    A ``Fixed`` spacer keeps its ``sizeHint``; a widget keeps a ``maximumSize`` below Qt's
    unbounded maximum. Everything else shares the remaining room equally.
    """
    if item.tag == "spacer":
        policy = next((p for p in item.findall("property") if p.get("name") == "sizeType"), None)
        hint = _size_prop(item, "sizeHint")
        if policy is not None and hint is not None and (policy.findtext("enum") or "").endswith("Fixed"):
            return hint[axis]
        return None
    if item.tag == "widget":
        maximum = _size_prop(item, "maximumSize")
        if maximum is not None and maximum[axis] < _QWIDGETSIZE_MAX:
            return maximum[axis]
    return None


def _margins(layout: ET.Element, top: bool) -> tuple[int, int, int, int]:
    default = _LAYOUT_MARGIN if top else 0
    margin = _int_prop(layout, "margin")
    base = margin if margin is not None else default
    sides = []
    for name in ("leftMargin", "topMargin", "rightMargin", "bottomMargin"):
        value = _int_prop(layout, name)
        sides.append(value if value is not None else base)
    return (sides[0], sides[1], sides[2], sides[3])


def _split(total: float, gap: float, extents: list[int | None]) -> list[tuple[float, float]]:
    """(offset, size) per item along one axis: fixed items keep theirs, the rest share equally."""
    if not extents:
        return []
    room = max(0.0, total - gap * (len(extents) - 1))
    fixed = sum(min(e, room) for e in extents if e is not None)
    free = [e for e in extents if e is None]
    share = max(0.0, room - fixed) / len(free) if free else 0.0
    spans, offset = [], 0.0
    for extent in extents:
        size = min(extent, room) if extent is not None else share
        spans.append((offset, size))
        offset += size + gap
    return spans


def layout_rects(
    layout: ET.Element, box: tuple[int, int, int, int], *, top: bool, inherited: int | None = None
) -> list[tuple[ET.Element, tuple[int, int, int, int]]]:
    """The approximate rect, in ``box``'s coordinates, of each ``<item>``'s content of ``layout``.

    ``QHBoxLayout``/``QVBoxLayout`` split the box (less the margins) along their direction, the
    ``spacing`` between items; ``QGridLayout``/``QFormLayout`` split it into equal rows and
    columns by each item's ``row``/``column`` (and spans). Size hints, stretch factors and size
    policies are not modelled, except a fixed extent (:func:`_fixed_extent`). A nested layout
    without its own ``spacing`` takes its parent layout's (``inherited``), as QLayout does.
    """
    left, top_m, right, bottom = _margins(layout, top)
    x0, y0 = box[0] + left, box[1] + top_m
    width, height = max(0, box[2] - left - right), max(0, box[3] - top_m - bottom)
    spacing = _int_prop(layout, "spacing")
    if spacing is None:
        spacing = _LAYOUT_SPACING if inherited is None else inherited
    items = [(item, content) for item in layout.findall("item") for content in item[:1]]
    cls = layout.get("class", "")
    rects: list[tuple[ET.Element, tuple[int, int, int, int]]] = []
    if cls in ("QHBoxLayout", "QVBoxLayout"):
        axis = 0 if cls == "QHBoxLayout" else 1
        total = width if axis == 0 else height
        spans = _split(total, spacing, [_fixed_extent(content, axis) for _, content in items])
        for (_, content), (offset, size) in zip(items, spans):
            if axis == 0:
                rect = (x0 + offset, y0, size, height)
            else:
                rect = (x0, y0 + offset, width, size)
            rects.append((content, tuple(round(v) for v in rect)))  # type: ignore[misc]
        return rects
    hgap = _int_prop(layout, "horizontalSpacing")
    vgap = _int_prop(layout, "verticalSpacing")
    hgap = spacing if hgap is None else hgap
    vgap = spacing if vgap is None else vgap

    def cell(item: ET.Element, key: str, default: int) -> int:
        try:
            return max(0, int(item.get(key, default)))
        except ValueError:
            return default

    placed = []
    for index, (item, content) in enumerate(items):
        row, col = cell(item, "row", index), cell(item, "column", 0)
        placed.append((content, row, col, max(1, cell(item, "rowspan", 1)), max(1, cell(item, "colspan", 1))))
    rows = max((r + rs for _, r, _, rs, _ in placed), default=1)
    cols = max((c + cs for _, _, c, _, cs in placed), default=1)
    cw = max(0.0, (width - hgap * (cols - 1)) / cols)
    ch = max(0.0, (height - vgap * (rows - 1)) / rows)
    for content, row, col, rs, cs in placed:
        rect = (x0 + col * (cw + hgap), y0 + row * (ch + vgap), cs * cw + (cs - 1) * hgap, rs * ch + (rs - 1) * vgap)
        rects.append((content, tuple(round(v) for v in rect)))  # type: ignore[misc]
    return rects


def _build_layout(
    layout: ET.Element, box: tuple[int, int, int, int] | None, *, top: bool, inherited: int | None = None
) -> list[CaWidget]:
    """The widgets ``layout`` places, each given its approximate rect when ``box`` is known."""
    found: list[CaWidget] = []
    if box is None:
        placements = [(content, None) for item in layout.findall("item") for content in item[:1]]
    else:
        placements = layout_rects(layout, box, top=top, inherited=inherited)
    spacing = _int_prop(layout, "spacing")
    spacing = inherited if spacing is None else spacing
    for content, rect in placements:
        if content.tag == "widget":
            found.append(_build(content, True, rect))
        elif content.tag == "layout":
            found.extend(_build_layout(content, rect, top=False, inherited=spacing))
    return found


def _connections(root: ET.Element) -> list[CaConnection]:
    block = root.find("connections")
    if block is None:
        return []

    def text(conn: ET.Element, tag: str) -> str:
        el = conn.find(tag)
        return (el.text or "").strip() if el is not None else ""

    return [
        CaConnection(text(c, "sender"), text(c, "signal"), text(c, "receiver"), text(c, "slot"))
        for c in block.findall("connection")
    ]


def parse_caqtdm_ui(source: str | os.PathLike | bytes) -> CaScreen:
    """Parse a caQtDM ``.ui`` file (a path, or its bytes/text) into a :class:`CaScreen`.

    Raises :class:`CaqtdmParseError` for malformed XML or a file with no root ``<widget>``.
    """
    root = _load_root(source)
    root_widget = root.find("widget")
    if root_widget is None:
        raise CaqtdmParseError("no root <widget> element in .ui file")
    return CaScreen(root=_build(root_widget, False), connections=_connections(root))


def is_caqtdm_ui(source: str | os.PathLike | bytes) -> bool:
    """True when the ``.ui`` file is a caQtDM screen; False for unparsable input.

    A caQtDM screen is a file holding any caQtDM widget class, or a ``QMainWindow`` form with no
    PyDM widget class. caQtDM opens a ``QMainWindow`` form as its window, and Qt
    lays the central widget over the window's client rect. PyDM cannot open one:
    ``Display.load_ui_from_file`` loads the form into a ``QWidget`` with ``uic.loadUi``, which
    refuses a ``QMainWindow`` top level. So such a file is never a PyDM display, and the
    ``.ui`` front-end's output for PyDM screens is unchanged.
    """
    try:
        root = _load_root(source)
    except (CaqtdmParseError, OSError, ValueError, TypeError):
        return False
    classes = [w.get("class") or "" for w in root.iter("widget")]
    if any(cls in CAQTDM_CLASSES for cls in classes):
        return True
    top = root.find("widget")
    return top is not None and top.get("class") == "QMainWindow" and not any(cls.startswith("PyDM") for cls in classes)
