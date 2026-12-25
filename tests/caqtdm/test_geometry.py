"""Structure and geometry of converted caQtDM screens.

Each test asserts the outcome on the converted IR. Qt rules are cited from the Qt form builder and
caQtDM's from its source (caQtDM_Lib.cpp).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.caqtdm import hover, ir_adapter
from pydmconverter.caqtdm.colors import css_colour, parse_stylesheet
from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.caqtdm.parser import QT_TAB_BAND, parse_caqtdm_ui
from pydmconverter.ir.emit import to_json, to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import geom as _geom, number as _num, string as _str


def _label(name: str, rect: str = "") -> str:
    return f'<widget class="caLabel" name="{name}">{rect}{_str("text", name)}</widget>'


def _write(tmp_path: Path, body: str, *, root: str = "QWidget", extra: str = "", stem: str = "screen") -> Path:
    path = tmp_path / f"{stem}.ui"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="{root}" name="Form">\n{_geom(0, 0, 600, 500)}\n{extra}\n{body}\n</widget>\n</ui>\n',
        encoding="utf-8",
    )
    return path


def _convert(path: Path) -> dict:
    ir = caqtdm_file_to_ir(path)
    assert to_json(ir) == to_json(caqtdm_file_to_ir(path)), "conversion is not byte-stable"
    wire = to_wire_dict(ir)
    assert validate_screen_json(wire) == []
    return wire


def _nodes(node: dict):
    yield node
    for child in node.get("children", []):
        yield from _nodes(child)


def _by_text(wire: dict, text: str) -> dict:
    return next(n for n in _nodes(wire["root"]) if n.get("props", {}).get("text") == text)


def _rect(node: dict) -> tuple:
    g = node["geometry"]
    return (g["x"], g["y"], g["width"], g["height"])


def _tabs(page_titles: list[str], *, cls: str = "QTabWidget", attr: str = "title", extra: str = "") -> str:
    pages = "".join(
        f'<widget class="QWidget" name="page{i}"><attribute name="{attr}"><string>{t}</string></attribute>'
        f"{_label(f'in{i}', _geom(5, 6, 50, 20))}</widget>"
        for i, t in enumerate(page_titles)
    )
    return f'<widget class="{cls}" name="tw">{_geom(10, 20, 300, 200)}{extra}{pages}</widget>'


# --------------------------------------------------------------------------
# Multi-page containers carry titles and the current page
# --------------------------------------------------------------------------
def test_tab_widget_carries_titles_and_current_index(tmp_path):
    """QTabWidget page titles come from ``<attribute name="title">``, ``activeTab`` from
    ``currentIndex``; the pages have no rect, so no "no geometry rect" warning."""
    wire = _convert(_write(tmp_path, _tabs(["One", "Two", "Three"], extra=_num("currentIndex", 2))))
    (tabs,) = wire["root"]["children"]
    assert tabs["type"] == "tabs"
    assert tabs["props"]["tabs"] == ["One", "Two", "Three"]
    assert tabs["props"]["activeTab"] == 2
    assert tabs["props"]["tabHeight"] == QT_TAB_BAND
    assert len(tabs["children"]) == 3
    assert not any("geometry rect" in w for n in _nodes(tabs) for w in n.get("warnings", []))


def test_tab_pages_sit_at_the_page_body_in_absolute_coordinates(tmp_path):
    """A page fills the tab widget below the header band; its children are offset by it."""
    wire = _convert(_write(tmp_path, _tabs(["One", "Two"])))
    (tabs,) = wire["root"]["children"]
    assert _rect(tabs["children"][0]) == (10, 20 + QT_TAB_BAND, 300, 200 - QT_TAB_BAND)
    assert _rect(_by_text(wire, "in0")) == (15, 26 + QT_TAB_BAND, 50, 20)


def test_current_index_out_of_range_is_clamped(tmp_path):
    wire = _convert(_write(tmp_path, _tabs(["One", "Two"], extra=_num("currentIndex", 9))))
    assert wire["root"]["children"][0]["props"]["activeTab"] == 1


def test_west_tabs_are_vertical_with_the_body_beside_them(tmp_path):
    extra = '<property name="tabPosition"><enum>QTabWidget::West</enum></property>'
    wire = _convert(_write(tmp_path, _tabs(["One"], extra=extra)))
    (tabs,) = wire["root"]["children"]
    assert tabs["props"]["tabDirection"] == "vertical"
    assert _rect(tabs["children"][0]) == (10 + QT_TAB_BAND, 20, 300 - QT_TAB_BAND, 200)


def test_toolbox_titles_come_from_label_and_it_warns_it_is_drawn_as_tabs(tmp_path):
    """A QToolBox page's title is its ``label`` attribute; its stacked buttons become tabs."""
    wire = _convert(_write(tmp_path, _tabs(["A", "B"], cls="QToolBox", attr="label", extra=_num("currentIndex", 1))))
    (tabs,) = wire["root"]["children"]
    assert tabs["props"]["tabs"] == ["A", "B"]
    assert tabs["props"]["activeTab"] == 1
    assert ir_adapter.TOOLBOX_WARNING.format(name="tw") in tabs["warnings"]
    # Designer saves a rect for a QToolBox page; the page is drawn at the body instead.
    assert _rect(tabs["children"][1]) == (10, 20 + QT_TAB_BAND, 300, 200 - QT_TAB_BAND)


def test_stacked_widget_shows_only_its_current_page_without_header(tmp_path):
    """A QStackedWidget has no titles: empty names and a zero band, so the viewer draws only the
    current page and no header."""
    pages = "".join(
        f'<widget class="QWidget" name="p{i}">{_label(f"s{i}", _geom(1, 2, 30, 10))}</widget>' for i in range(3)
    )
    body = (
        f'<widget class="QStackedWidget" name="sw">{_geom(10, 20, 300, 200)}{_num("currentIndex", 1)}{pages}</widget>'
    )
    wire = _convert(_write(tmp_path, body))
    (tabs,) = wire["root"]["children"]
    assert tabs["props"]["tabs"] == ["", "", ""]
    assert tabs["props"]["activeTab"] == 1
    assert tabs["props"]["tabHeight"] == 0
    assert _rect(tabs["children"][0]) == (10, 20, 300, 200)
    assert _rect(_by_text(wire, "s1")) == (11, 22, 30, 10)


def test_tab_titles_take_the_enclosing_caframe_macros(tmp_path):
    """caQtDM substitutes macros into a QTabWidget's strings (its tab texts included)."""
    inner = _tabs(["Sector $(S)"])
    body = f'<widget class="caFrame" name="f">{_geom(0, 0, 400, 300)}{_str("macro", "S=7")}{inner}</widget>'
    wire = _convert(_write(tmp_path, body))
    tabs = next(n for n in _nodes(wire["root"]) if n["type"] == "tabs")
    assert tabs["props"]["tabs"] == ["Sector 7"]


# --------------------------------------------------------------------------
# Absolute canvas geometry
# --------------------------------------------------------------------------
def test_nested_children_get_absolute_canvas_geometry(tmp_path):
    """Every nested child is placed on the canvas, its ancestors' origins added."""
    body = (
        f'<widget class="QFrame" name="outer">{_geom(100, 50, 400, 300)}'
        f'<widget class="QWidget" name="mid">{_geom(20, 30, 200, 200)}{_label("deep", _geom(4, 5, 60, 20))}</widget>'
        f"{_label('shallow', _geom(7, 8, 60, 20))}</widget>"
    )
    wire = _convert(_write(tmp_path, body))
    (outer,) = wire["root"]["children"]
    assert _rect(outer) == (100, 50, 400, 300)
    assert _rect(outer["children"][0]) == (120, 80, 200, 200)
    assert _rect(_by_text(wire, "deep")) == (124, 85, 60, 20)
    assert _rect(_by_text(wire, "shallow")) == (107, 58, 60, 20)


def test_include_instances_are_absolute(tmp_path):
    """An include's instances, made relative to it by the lowerer, end absolute too."""
    body = (
        f'<widget class="QWidget" name="holder">{_geom(40, 30, 300, 200)}'
        f'<widget class="caInclude" name="inc">{_geom(10, 20, 100, 50)}{_str("filename", "sub.ui")}</widget></widget>'
    )
    wire = _convert(_write(tmp_path, body))
    display = next(n for n in _nodes(wire["root"]) if n["type"] == "embedded-display")
    assert display["geometry"]["x"] >= 50 and display["geometry"]["y"] >= 50


# --------------------------------------------------------------------------
# <zorder>
# --------------------------------------------------------------------------
def test_zorder_orders_children_lowest_first(tmp_path):
    """Qt's form builder raises each ``<zorder>`` name in list order after creating the
    children (QAbstractFormBuilder::create), so the IR child order follows the list."""
    body = (
        f'<widget class="QWidget" name="box">{_geom(0, 0, 300, 200)}'
        f"{_label('a', _geom(0, 0, 10, 10))}{_label('b', _geom(0, 0, 10, 10))}{_label('bg', _geom(0, 0, 300, 200))}"
        "<zorder>bg</zorder><zorder>a</zorder><zorder>b</zorder></widget>"
    )
    wire = _convert(_write(tmp_path, body))
    assert [c["props"]["text"] for c in wire["root"]["children"][0]["children"]] == ["bg", "a", "b"]


def test_zorder_unlisted_children_stay_below_in_declaration_order(tmp_path):
    body = (
        f'<widget class="QWidget" name="box">{_geom(0, 0, 300, 200)}'
        f"{_label('x', _geom(0, 0, 10, 10))}{_label('top', _geom(0, 0, 10, 10))}{_label('y', _geom(0, 0, 10, 10))}"
        "<zorder>top</zorder></widget>"
    )
    wire = _convert(_write(tmp_path, body))
    assert [c["props"]["text"] for c in wire["root"]["children"][0]["children"]] == ["x", "y", "top"]


def test_zorder_never_reorders_tab_pages(tmp_path):
    """A page's index is its declaration order (``currentIndex`` counts in it)."""
    body = _tabs(["One", "Two"]).replace("</widget>\n", "").rstrip()
    body = body[: -len("</widget>")] + "<zorder>page1</zorder><zorder>page0</zorder></widget>"
    wire = _convert(_write(tmp_path, body))
    assert wire["root"]["children"][0]["props"]["tabs"] == ["One", "Two"]


# --------------------------------------------------------------------------
# Widgets inside Qt layouts
# --------------------------------------------------------------------------
def _layout(cls: str, items: str, props: str = "") -> str:
    return f'<widget class="QWidget" name="box">{_geom(10, 10, 212, 118)}<layout class="{cls}" name="lay">{props}{items}</layout></widget>'


def test_hbox_layout_splits_the_box_equally_along_x(tmp_path):
    """212 wide less 2 x 9 margin = 194, two items 6 apart: 94 each; height 118 - 18 = 100."""
    items = f"<item>{_label('l')}</item><item>{_label('r')}</item>"
    wire = _convert(_write(tmp_path, _layout("QHBoxLayout", items)))
    assert _rect(_by_text(wire, "l")) == (19, 19, 94, 100)
    assert _rect(_by_text(wire, "r")) == (119, 19, 94, 100)
    approx = ir_adapter.LAYOUT_APPROX_WARNING.format(name="l")
    assert approx in _by_text(wire, "l")["warnings"]


def test_layout_margins_and_spacing_are_respected(tmp_path):
    props = _num("leftMargin", 0) + _num("topMargin", 0) + _num("rightMargin", 0) + _num("bottomMargin", 0)
    props += _num("spacing", 10)
    items = f"<item>{_label('t')}</item><item>{_label('b')}</item>"
    wire = _convert(_write(tmp_path, _layout("QVBoxLayout", items, props)))
    assert _rect(_by_text(wire, "t")) == (10, 10, 212, 54)
    assert _rect(_by_text(wire, "b")) == (10, 74, 212, 54)


def test_grid_layout_places_by_row_and_column(tmp_path):
    props = _num("margin", 0) + _num("spacing", 0)
    items = (
        f'<item row="0" column="0">{_label("a")}</item><item row="0" column="1">{_label("b")}</item>'
        f'<item row="1" column="0" colspan="2">{_label("c")}</item>'
    )
    wire = _convert(_write(tmp_path, _layout("QGridLayout", items, props)))
    assert _rect(_by_text(wire, "a")) == (10, 10, 106, 59)
    assert _rect(_by_text(wire, "b")) == (116, 10, 106, 59)
    assert _rect(_by_text(wire, "c")) == (10, 69, 212, 59)


def test_fixed_spacer_and_maximum_size_keep_their_extent(tmp_path):
    props = _num("margin", 0) + _num("spacing", 0)
    spacer = (
        '<spacer name="s"><property name="orientation"><enum>Qt::Horizontal</enum></property>'
        '<property name="sizeType"><enum>QSizePolicy::Fixed</enum></property>'
        '<property name="sizeHint" stdset="0"><size><width>12</width><height>20</height></size></property></spacer>'
    )
    capped = (
        '<widget class="caLabel" name="cap"><property name="maximumSize"><size><width>50</width>'
        f"<height>16777215</height></size></property>{_str('text', 'cap')}</widget>"
    )
    items = f"<item>{spacer}</item><item>{capped}</item><item>{_label('rest')}</item>"
    wire = _convert(_write(tmp_path, _layout("QHBoxLayout", items, props)))
    assert _rect(_by_text(wire, "cap")) == (22, 10, 50, 118)
    assert _rect(_by_text(wire, "rest")) == (72, 10, 150, 118)


def test_nested_layout_and_delegated_widget_get_geometry(tmp_path):
    """A nested layout fills its cell with no margin of its own; a plain Qt widget delegated to the
    .ui front-end gets the computed rect instead of (0,0,0,0)."""
    props = _num("margin", 0) + _num("spacing", 0)
    inner = (
        f'<layout class="QHBoxLayout" name="inner"><item>{_label("n1")}</item>'
        '<item><widget class="QLabel" name="ql"><property name="text"><string>ql</string></property></widget></item></layout>'
    )
    items = f"<item>{_label('top')}</item><item>{inner}</item>"
    wire = _convert(_write(tmp_path, _layout("QVBoxLayout", items, props)))
    assert _rect(_by_text(wire, "n1")) == (10, 69, 106, 59)
    ql = _by_text(wire, "ql")
    assert _rect(ql) == (116, 69, 106, 59)
    assert not any("has no geometry rect" in w for w in ql.get("warnings", []))
    assert ir_adapter.LAYOUT_APPROX_WARNING.format(name="ql") in ql["warnings"]


def test_central_widget_layout_fills_the_window(tmp_path):
    body = (
        '<widget class="QWidget" name="centralwidget"><layout class="QVBoxLayout" name="v">'
        f"{_num('margin', 0)}<item>{_label('only')}</item></layout></widget>"
    )
    wire = _convert(_write(tmp_path, body, root="QMainWindow"))
    assert _rect(_by_text(wire, "only")) == (0, 0, 600, 500)


# --------------------------------------------------------------------------
# Stylesheet backgrounds
# --------------------------------------------------------------------------
def test_central_widget_rule_on_the_window_is_the_screen_background(tmp_path):
    """``QWidget#centralwidget {background: rgb(58, 94, 171);}`` (tests.ui L17)."""
    sheet = "QWidget#centralwidget {background: rgb(58, 94, 171);}\n QTabBar::tab { padding: 5px; }"
    body = f'<widget class="QWidget" name="centralwidget">{_label("x", _geom(0, 0, 10, 10))}</widget>'
    ir = caqtdm_file_to_ir(_write(tmp_path, body, root="QMainWindow", extra=_str("styleSheet", sheet)))
    wire = to_wire_dict(ir)
    assert wire["root"]["props"]["backgroundColor"] == "#3a5eab"
    warning = ir_adapter.STYLESHEET_WARNING.format(name="Form", rules="QTabBar::tab {padding}")
    assert warning in wire["root"]["warnings"]


def test_page_rule_on_tab_widget_is_the_tabs_background(tmp_path):
    """``QTabWidget::tab > QWidget >QWidget {background: rgb(0,0,120);}`` (tests.ui L120)
    colours the pages: the ``tabs`` node's body background."""
    extra = _str("styleSheet", "QTabWidget::tab &gt; QWidget &gt;QWidget {background: rgb(0,0,120);}")
    wire = _convert(_write(tmp_path, _tabs(["One"], extra=extra)))
    (tabs,) = wire["root"]["children"]
    assert tabs["props"]["backgroundColor"] == "#000078"
    assert not any("styleSheet" in w for w in tabs.get("warnings", []))


def test_container_own_background_becomes_a_rectangle_below_its_children(tmp_path):
    sheet = _str("styleSheet", "background: wheat; color: red;")
    body = f'<widget class="QWidget" name="pane">{_geom(30, 40, 100, 80)}{sheet}{_label("on", _geom(1, 1, 10, 10))}</widget>'
    wire = _convert(_write(tmp_path, body))
    (pane,) = wire["root"]["children"]
    first = pane["children"][0]
    assert first["type"] == "rectangle"
    assert first["props"]["fillColor"] == "#f5deb3"
    assert _rect(first) == (30, 40, 100, 80)
    assert pane["children"][1]["props"]["text"] == "on"
    assert ir_adapter.STYLESHEET_WARNING.format(name="pane", rules="<own> {color}") in pane["warnings"]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("rgb(58, 94, 171)", "#3a5eab"),
        ("wheat", "#f5deb3"),
        ("#ABCDEF", "#abcdef"),
        ("rgba(0,0,0,128)", "#00000080"),
        ("qlineargradient(x1: 0)", None),
    ],
)
def test_css_colour(value, expected):
    assert css_colour(value) == expected


def test_parse_stylesheet_strips_comments_and_keeps_bare_declarations():
    rules = parse_stylesheet("background: red; /* note */ QWidget#a, #b { background-color: blue }")
    assert rules == [([""], {"background": "red"}), (["QWidget#a", "#b"], {"background-color": "blue"})]


# --------------------------------------------------------------------------
# CaqtdmPopupUI
# --------------------------------------------------------------------------
def test_popup_ui_on_a_label_without_a_channel_is_warned(tmp_path):
    """caQtDM opens a hover popup only over a widget with a monitor (caqtdm_lib.cpp:3944-3958); a
    caLabel without a channel shows none, and the popup is named in a warning, never silently dropped."""
    popup = '<property name="caqtdmPopupUI" stdset="0"><string>popup.ui; DEVICE=ACM:COUNT:1</string></property>'
    body = f'<widget class="caLabel" name="pop">{_geom(0, 0, 50, 20)}{_str("text", "pop")}{popup}</widget>'
    wire = _convert(_write(tmp_path, body))
    message = hover.POPUP_NO_CHANNEL_WARNING.format(name="pop", value="popup.ui; DEVICE=ACM:COUNT:1")
    assert message in _by_text(wire, "pop")["warnings"]


# --------------------------------------------------------------------------
# Screen title
# --------------------------------------------------------------------------
def test_title_property_wins_over_window_title(tmp_path):
    """caQtDM_Lib.cpp:729-736 titles the window with the ``Title`` property."""
    extra = _str("windowTitle", "MainWindow") + '<property name="Title" stdset="0"><string>BPM view</string></property>'
    wire = _convert(_write(tmp_path, "", root="QMainWindow", extra=extra))
    assert wire["metadata"]["title"] == "BPM view"


def test_title_defaults_to_the_file_stem_never_mainwindow(tmp_path):
    """caQtDM_Lib.cpp:725 titles the window with the file name."""
    wire = _convert(
        _write(tmp_path, "", root="QMainWindow", extra=_str("windowTitle", "MainWindow"), stem="bpm_single")
    )
    assert wire["metadata"]["title"] == "bpm_single"


def test_parser_keeps_page_attributes(tmp_path):
    screen = parse_caqtdm_ui(_write(tmp_path, _tabs(["One"])))
    assert screen.root.children[0].children[0].attributes == {"title": "One"}
