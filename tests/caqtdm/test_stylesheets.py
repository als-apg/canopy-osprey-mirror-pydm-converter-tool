"""Stylesheets, palettes, canvas clipping, window chrome and plain Qt lists.

Each test asserts what the operator sees, on the converted IR. The rules are cited from the caQtDM
source (commit bf3df34) and Qt's stylesheet cascade.
"""

from __future__ import annotations

import pytest

from pydmconverter.caqtdm import ir_adapter
from pydmconverter.caqtdm.colors import gradient_colour, parse_selector, selector_matches
from tests.caqtdm.test_geometry import _convert, _geom, _label, _nodes, _num, _rect, _str, _tabs, _write
from tests.caqtdm.ui_xml import enum as _enum

WINDOW_SHEET = (
    "caLineEdit { border-radius: 1px; background: lightyellow; color: black; }\n"
    "caTextEntry { color: rgb(127,0,63); background-color: cornsilk; border: 1px groove black; }"
)


def _named(wire: dict, name: str) -> dict:
    return next(n for n in _nodes(wire["root"]) if n.get("props", {}).get("text") == name)


def _widget(cls: str, name: str, rect: str, extra: str = "") -> str:
    return f'<widget class="{cls}" name="{name}">{rect}{extra}</widget>'


def _all_warnings(wire: dict) -> list[str]:
    return [w for n in _nodes(wire["root"]) for w in n.get("warnings", [])]


# --------------------------------------------------------------------------
# Class rules of the window stylesheet, by colour mode
# --------------------------------------------------------------------------
def test_window_class_rule_colours_a_default_mode_line_edit(tmp_path):
    """tests.ui L49-58: ``caLineEdit {background: lightyellow}``. caQtDM's Default mode takes the
    inherited stylesheet colours (calineedit.cpp:180-194); Static sets its own sheet from its colour
    properties, which beats every ancestor sheet (calineedit.cpp:252-275)."""
    body = _widget("caLineEdit", "dflt", _geom(10, 10, 80, 20), _str("channel", "A:B")) + _widget(
        "caLineEdit",
        "stat",
        _geom(10, 40, 80, 20),
        _str("channel", "A:C")
        + _enum("colorMode", "caLineEdit::Static")
        + '<property name="background"><color><red>0</red><green>0</green><blue>255</blue></color></property>',
    )
    wire = _convert(_write(tmp_path, body, extra=_str("styleSheet", WINDOW_SHEET)))
    dflt, stat = wire["root"]["children"]
    assert dflt["props"]["backgroundColor"] == "#ffffe0"
    assert dflt["props"]["foregroundColor"] == "#000000"
    assert stat["props"]["backgroundColor"] == "#0000ff"
    # border-radius is carried by nothing: listed on the window, never silent.
    assert any("caLineEdit {border-radius" in w for w in wire["root"]["warnings"])


def test_subclass_rule_reaches_text_entry_and_warns_the_border(tmp_path):
    """caTextEntry is a caLineEdit (catextentry.h:38): its own rule wins by specificity order."""
    body = _widget("caTextEntry", "te", _geom(10, 10, 80, 20), _str("channel", "A:B"))
    wire = _convert(_write(tmp_path, body, extra=_str("styleSheet", WINDOW_SHEET)))
    (te,) = wire["root"]["children"]
    assert te["props"]["backgroundColor"] == "#fff8dc"
    assert te["props"]["foregroundColor"] == "#7f003f"


def test_ancestor_push_button_rule_styles_default_buttons_only(tmp_path):
    """MAIN.ui L16342: caframe_21's ``QPushButton {background-color: rgba(0,255,0,255)}``. A
    caMessageButton is a QPushButton (epushbutton.h:35); in Default mode it clears its own sheet
    (camessagebutton.cpp:69-76) and the frame's rule shows, in Static its own sheet wins."""
    sheet = "QPushButton{ background-color: rgba(0, 255, 0, 255); color: rgb(0, 0, 0); border-radius: 1px;}"
    buttons = _widget(
        "caMessageButton",
        "dflt",
        _geom(5, 5, 60, 20),
        _str("channel", "A:B") + _enum("colorMode", "caMessageButton::Default"),
    ) + _widget("caMessageButton", "stat", _geom(5, 35, 60, 20), _str("channel", "A:B"))
    body = _widget("caFrame", "caframe_21", _geom(10, 10, 200, 100), _str("styleSheet", sheet) + buttons)
    wire = _convert(_write(tmp_path, body))
    (frame,) = wire["root"]["children"]
    dflt, stat = frame["children"][-2:]
    assert dflt["props"].get("backgroundColor") == "#00ff00"
    assert stat["props"].get("backgroundColor") != "#00ff00"
    # MAIN was silent: the frame now names what it could not carry.
    assert any(
        w.startswith("caframe_21: styleSheet rules not carried: QPushButton {border-radius}") for w in frame["warnings"]
    )


def test_own_sheet_beats_ancestor_whatever_the_specificity(tmp_path):
    """Qt: a widget's own style sheet is preferred over any inherited one."""
    label = _widget("QLabel", "lab", _geom(5, 5, 60, 20), _str("text", "lab") + _str("styleSheet", "color: red"))
    body = _widget("QWidget", "pane", _geom(0, 0, 100, 100), _str("styleSheet", "QLabel#lab { color: blue }") + label)
    wire = _convert(_write(tmp_path, body))
    assert _named(wire, "lab")["props"]["foregroundColor"] == "#ff0000"


def test_palette_window_text_colours_a_plain_label(tmp_path):
    """tests.ui L19126-19160: label_18's palette WindowText white; a QLabel paints its text in it."""
    palette = (
        '<property name="palette"><palette><active><colorrole role="WindowText"><brush brushstyle="SolidPattern">'
        '<color alpha="255"><red>255</red><green>255</green><blue>255</blue></color></brush></colorrole>'
        "</active></palette></property>"
    )
    body = _widget("QLabel", "label_18", _geom(5, 5, 100, 20), _str("text", "camessage:") + palette)
    wire = _convert(_write(tmp_path, body))
    assert _named(wire, "camessage:")["props"]["foregroundColor"] == "#ffffff"


def test_own_menu_sheet_colours_a_default_menu(tmp_path):
    """camenu_2's own ``caMenu {background-color: white; color: black}`` (Default mode)."""
    body = _widget(
        "caMenu",
        "camenu_2",
        _geom(5, 5, 100, 20),
        _str("channel", "A:B") + _str("styleSheet", "caMenu {background-color: white; color: black}"),
    )
    wire = _convert(_write(tmp_path, body))
    (menu,) = wire["root"]["children"]
    assert menu["props"]["backgroundColor"] == "#ffffff"


def test_plain_qframe_carries_its_sheet_fill_and_line_width(tmp_path):
    """frame_4 (tests.ui), QFrame with sheet background rgb(170,250,250), Panel Sunken
    lineWidth 3. Qt paints the sheet background under the frame edge (qframe.cpp drawFrame after the
    background): it is the frame's backgroundColor, with the 3 px width, and no fill child."""
    extra = (
        _str("styleSheet", "QFrame{background-color: rgb(170, 250, 250);}")
        + _enum("frameShape", "QFrame::Panel")
        + _enum("frameShadow", "QFrame::Sunken")
        + '<property name="lineWidth"><number>3</number></property>'
    )
    wire = _convert(_write(tmp_path, _widget("QFrame", "frame_4", _geom(5, 5, 100, 50), extra)))
    (frame,) = wire["root"]["children"]
    assert frame["type"] == "frame"
    assert frame["props"] == {"shape": "panel", "shadow": "sunken", "lineWidth": 3, "backgroundColor": "#aafafa"}
    assert frame.get("children", []) == []
    assert frame.get("warnings", []) == []


def test_selector_matching_follows_qt_types_and_combinators():
    chain = [("caMessageButton", "b"), ("caFrame", "f"), ("QWidget", "page")]
    assert selector_matches(parse_selector("QPushButton"), chain)
    assert selector_matches(parse_selector("QFrame > QPushButton"), chain)
    assert not selector_matches(parse_selector("QWidget#page > QPushButton"), chain)
    assert selector_matches(parse_selector("QWidget#page QPushButton"), chain)
    assert not selector_matches(parse_selector(".QPushButton"), chain)


# --------------------------------------------------------------------------
# The selected tab
# --------------------------------------------------------------------------
def test_tab_bar_rules_colour_the_selected_and_other_tabs(tmp_path):
    """tests.ui L24-45: ``QTabBar::tab`` and ``QTabBar::tab:selected`` gradients; the selected tab
    is the lightest, as in caQtDM, drawn as the gradient's mean colour with a warning."""
    sheet = (
        "QTabBar::tab { background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1, stop: 0 #E1E1E1, stop: 1.0 #D3D3D3); }\n"
        "QTabBar::tab:selected, QTabBar::tab:hover { background: qlineargradient(x1: 0, y1: 0, x2: 0, y2: 1,"
        " stop: 0 #fafafa, stop: 0.5 #e7e7e7, stop: 1.0 #fafafa); }"
    )
    wire = _convert(_write(tmp_path, _tabs(["One", "Two"]), extra=_str("styleSheet", sheet)))
    (tabs,) = wire["root"]["children"]
    assert tabs["props"]["selectedColor"] == gradient_colour(
        "qlineargradient(stop: 0 #fafafa, stop: 0.5 #e7e7e7, stop: 1.0 #fafafa)"
    )
    assert tabs["props"]["deselectedColor"] == "#dadada"
    assert any("QTabBar::tab:hover {background}" in w for w in wire["root"]["warnings"])


# --------------------------------------------------------------------------
# Canvas and clipping
# --------------------------------------------------------------------------
def test_canvas_is_the_window_and_a_clipped_child_is_dropped(tmp_path):
    """carelateddisplay_15 lies outside its 191 px frame, so Qt never shows it; the canvas
    is the .ui window (600x500 here), never grown by a child."""
    inner = _widget("caLabel", "gone", _geom(250, 5, 40, 20), _str("text", "gone")) + _widget(
        "caLabel", "half", _geom(180, 5, 40, 20), _str("text", "half")
    )
    body = _widget("caFrame", "frame", _geom(300, 10, 191, 100), inner)
    wire = _convert(_write(tmp_path, body))
    assert (wire["root"]["geometry"]["width"], wire["root"]["geometry"]["height"]) == (600, 500)
    texts = [n.get("props", {}).get("text") for n in _nodes(wire["root"])]
    assert "gone" not in texts
    assert ir_adapter.CLIPPED_WARNING.format(name="gone") in _all_warnings(wire)
    assert ir_adapter.OVERHANG_WARNING.format(name="half") in _named(wire, "half")["warnings"]


# --------------------------------------------------------------------------
# Menu bar and status bar
# --------------------------------------------------------------------------
def test_menu_bar_warns_per_menu_with_its_actions(tmp_path):
    """tests.ui L20171-20205: menu 'file' with exit / execute shell / print, and a status bar."""
    chrome = (
        '<widget class="QWidget" name="centralwidget"/>'
        '<widget class="QMenuBar" name="menubar"><widget class="QMenu" name="menuFile">'
        f'{_str("title", "file")}<addaction name="actionExit"/><addaction name="actionPrint"/></widget>'
        '<addaction name="menuFile"/></widget><widget class="QStatusBar" name="statusbar"/>'
        f'<action name="actionExit">{_str("text", "exit")}</action><action name="actionPrint">{_str("text", "print")}</action>'
    )
    wire = _convert(_write(tmp_path, chrome, root="QMainWindow"))
    warnings = wire["root"]["warnings"]
    assert ir_adapter.MENU_WARNING.format(name="menubar", title="file", actions="exit, print") in warnings
    assert ir_adapter.STATUSBAR_WARNING.format(name="statusbar") in warnings


# --------------------------------------------------------------------------
# QComboBox items, QListWidget alignment
# --------------------------------------------------------------------------
def test_combobox_items_are_offered(tmp_path):
    """MAIN w-440/441: QComboBox ``<item>`` texts are the dropdown's items, not "Select..."."""
    items = "".join(f"<item>{_str('text', t)}</item>" for t in ("one", "two"))
    wire = _convert(_write(tmp_path, _widget("QComboBox", "comboBox", _geom(5, 5, 100, 20), items)))
    (combo,) = wire["root"]["children"]
    assert combo["type"] == "pv-enum-combobox"
    assert combo["props"]["customItems"] == ["one", "two"]
    assert ir_adapter.COMBO_ITEMS_WARNING.format(name="comboBox") in combo["warnings"]


def test_list_widget_text_starts_at_the_left(tmp_path):
    items = "".join(f"<item>{_str('text', t)}</item>" for t in ("a", "b"))
    wire = _convert(_write(tmp_path, _widget("QListWidget", "listWidget", _geom(5, 5, 100, 60), items)))
    (lst,) = wire["root"]["children"]
    assert lst["props"]["align"] == "left"


# --------------------------------------------------------------------------
# Central widget, scroll content, Qt default palette, text views
# --------------------------------------------------------------------------
def _main_window(tmp_path, central: str, body: str, sheet: str = ""):
    extra = _str("styleSheet", sheet) if sheet else ""
    return _write(
        tmp_path, f'<widget class="QWidget" name="{central}">{body}</widget>', root="QMainWindow", extra=extra
    )


def test_central_widget_of_any_name_is_the_window_body_and_its_rule_the_background(tmp_path):
    """12 corpus files (camera.ui, object_quad.ui, the prc screen) name it ``centralWidget``. Qt's
    central widget is the QMainWindow's plain child, whatever its name (QMainWindow::
    setCentralWidget); its ``QWidget#centralWidget {background}`` rule is the window background."""
    body = _widget("QLabel", "lab", _geom(5, 6, 50, 20), _str("text", "hello"))
    path = _main_window(tmp_path, "centralWidget", body, "QWidget#centralWidget {background: rgb(218,218,218);}")
    wire = _convert(path)
    label = _named(wire, "hello")
    assert wire["root"]["children"] == [label]
    assert wire["root"]["props"]["backgroundColor"] == "#dadada"
    assert not any("centralWidget" in w for w in _all_warnings(wire))


def test_scroll_area_children_below_the_viewport_are_kept(tmp_path):
    """tests.ui scrollArea_3: the content widget (155x172) is taller than the scroll area
    (179x86). QScrollArea scrolls its widget under the viewport (qscrollarea.cpp,
    QScrollAreaPrivate::updateWidgetPosition), so the children below the viewport are reachable:
    they are kept, the content keeps its own rect, and no "Qt clips" warning is raised."""
    content = _widget(
        "QWidget",
        "scrollAreaWidgetContents_3",
        _geom(0, 0, 155, 172),
        _widget("caSpinbox", "top", _geom(9, 9, 137, 34), _str("channel", "A:B"))
        + _widget("caSpinbox", "below", _geom(9, 129, 137, 34), _str("channel", "A:C")),
    )
    body = _widget("QScrollArea", "scrollArea_3", _geom(100, 30, 179, 86), content)
    wire = _convert(_write(tmp_path, body))
    area = wire["root"]["children"][0]
    assert area["type"] == "scroll-area"
    inner = area["children"][0]
    assert _rect(inner) == (100, 30, 155, 172)
    assert [_rect(n) for n in inner["children"]] == [(109, 39, 137, 34), (109, 159, 137, 34)]
    assert not any("clips" in w for w in _all_warnings(wire))


def test_a_child_outside_a_plain_container_is_still_clipped(tmp_path):
    """Clipping is unchanged outside a scroll area: a plain QWidget clips its children."""
    inner = _widget("QWidget", "box", _geom(0, 0, 100, 50), _label("gone", _geom(10, 80, 40, 20)))
    wire = _convert(_write(tmp_path, inner))
    assert not any(n.get("props", {}).get("text") == "gone" for n in _nodes(wire["root"]))
    assert any("gone lies wholly outside" in w for w in _all_warnings(wire))


def test_plain_push_button_takes_qt_default_grey(tmp_path):
    """caQtDM sets no application palette (caQtDM.cpp:557-575), so a plain QPushButton
    paints palette Button #efefef with ButtonText black (QFusionStyle::standardPalette), not the
    viewer's own blue. A stylesheet colour still wins; a flat button paints no fill."""
    body = (
        _widget("QPushButton", "exit", _geom(10, 10, 80, 25), _str("text", "Exit"))
        + _widget(
            "QPushButton",
            "styled",
            _geom(10, 40, 80, 25),
            _str("text", "Styled") + _str("styleSheet", "background-color: rgb(255,0,0);"),
        )
        + _widget(
            "QPushButton",
            "flat",
            _geom(10, 70, 80, 25),
            _str("text", "Flat") + '<property name="flat"><bool>true</bool></property>',
        )
    )
    wire = _convert(_write(tmp_path, body))
    exit_, styled, flat = (
        next(n for n in _nodes(wire["root"]) if n.get("props", {}).get("label") == text)
        for text in ("Exit", "Styled", "Flat")
    )
    assert exit_["props"]["backgroundColor"] == "#efefef"
    assert exit_["props"]["foregroundColor"] == "#000000"
    assert styled["props"]["backgroundColor"] == "#ff0000"
    assert styled["props"]["foregroundColor"] == "#000000"
    assert "backgroundColor" not in flat["props"]


def test_radio_button_label_on_a_navy_page_is_qt_window_text_black(tmp_path):
    """tests.ui signals_1: ``QTabWidget::tab > QWidget > QWidget {background: navy}`` paints
    the page, but a QRadioButton draws its label in palette WindowText (QCommonStyle,
    CE_RadioButtonLabel), which no rule sets: black, as caQtDM shows it. A palette WindowText
    set on the page reaches it instead."""
    radio = _widget("QRadioButton", "radioButton_3", _geom(10, 10, 130, 22), _str("text", "start/stop clock"))
    sheet = "QTabWidget::tab > QWidget >QWidget {background: rgb(0,0,120);}"
    tabs = (
        f'<widget class="QTabWidget" name="tw">{_geom(0, 0, 400, 300)}{_str("styleSheet", sheet)}'
        f'<widget class="QWidget" name="tab_33"><attribute name="title"><string>s1</string></attribute>{radio}</widget>'
        "</widget>"
    )
    wire = _convert(_write(tmp_path, tabs))
    node = next(n for n in _nodes(wire["root"]) if n["type"] == "pv-radio-group")
    assert node["props"]["foregroundColor"] == "#000000"
    assert "backgroundColor" not in node["props"]  # a radio button paints no background


def test_radio_button_with_auto_fill_paints_the_qt_window_colour(tmp_path):
    """A QRadioButton with autoFillBackground has its rect filled with palette Window before it paints
    (QWidget autoFillBackground): Qt's #efefef unless the .ui palette sets one."""
    fill = '<property name="autoFillBackground"><bool>true</bool></property>'
    radio = _widget("QRadioButton", "radio", _geom(10, 10, 130, 22), _str("text", "start/stop clock") + fill)
    node = next(n for n in _nodes(_convert(_write(tmp_path, radio))["root"]) if n["type"] == "pv-radio-group")
    assert node["props"]["backgroundColor"] == "#efefef"
    assert node["props"]["foregroundColor"] == "#000000"


def test_combo_box_warns_the_item_qt_shows(tmp_path):
    """A plain QComboBox shows ``item[currentIndex]``; pv-enum-combobox has no current-item
    prop, so the warning names the text the operator does not see."""
    items = "".join(f'<item><property name="text"><string>{t}</string></property></item>' for t in ("Mono", "RGB1"))
    body = _widget("QComboBox", "comboBox", _geom(10, 10, 100, 25), _num("currentIndex", 1) + items)
    wire = _convert(_write(tmp_path, body))
    node = next(n for n in _nodes(wire["root"]) if n["type"] == "pv-enum-combobox")
    assert node["props"]["customItems"] == ["Mono", "RGB1"]
    assert any("Qt shows the item 'RGB1' (currentIndex 1)" in w for w in node["warnings"])


def test_text_views_sit_at_the_top_and_draw_their_frame(tmp_path):
    """QTextEdit, QTextBrowser and QListWidget draw their text from the top inside a
    StyledPanel/Sunken frame (QAbstractScrollArea). text-label states the top alignment
    (``verticalAlign``) and the frame as its resting outline, so a view with text sits at the top
    and a framed one is outlined without a warning; a NoFrame view gets no outline, and an empty one
    states no alignment."""
    body = (
        _widget("QTextEdit", "help", _geom(10, 10, 200, 80), _str("plainText", "some help"))
        + _widget(
            "QTextEdit",
            "bare",
            _geom(10, 100, 200, 80),
            _str("plainText", "no frame") + _enum("frameShape", "QFrame::NoFrame"),
        )
        + _widget("QTextEdit", "empty", _geom(10, 200, 200, 80))
    )
    wire = _convert(_write(tmp_path, body))
    views = [n for n in _nodes(wire["root"]) if n["type"] == "text-label"]
    help_, bare, empty = sorted(views, key=lambda n: n["geometry"]["y"])
    assert help_["props"]["verticalAlign"] == "top"
    assert bare["props"]["verticalAlign"] == "top"
    assert "verticalAlign" not in empty["props"]
    warnings = _all_warnings(wire)
    assert not any("draws its text from the top" in w for w in warnings)
    assert not any("frame" in w and "is not drawn" in w for w in warnings)
    assert help_["props"]["outlineWidth"] == 1 and help_["props"]["outlineColor"]
    assert "outlineWidth" not in bare["props"]


# --------------------------------------------------------------------------
# Warnings true against the contract viewer; Default fill
# --------------------------------------------------------------------------
def _items(*texts: str) -> str:
    return "".join(f'<item><property name="text"><string>{t}</string></property></item>' for t in texts)


def _palette_role(role: str, red: int, green: int, blue: int) -> str:
    return (
        f'<property name="palette"><palette><active><colorrole role="{role}"><brush brushstyle="SolidPattern">'
        f'<color alpha="255"><red>{red}</red><green>{green}</green><blue>{blue}</blue></color></brush>'
        "</colorrole></active></palette></property>"
    )


def test_combo_box_on_its_first_item_carries_no_current_item_warning(tmp_path):
    """tests.ui caCamera comboBox/comboBox_2 (currentIndex unset, i.e. 0). Qt shows
    item[currentIndex] (QComboBox). The contract viewer opens a drop-down with stated items and
    no channel on its first item (it has no
    ``currentIndex``), so an index-0 box shows what Qt shows and says nothing about it; a box on
    another item names both the item Qt shows and the first item the viewer shows."""
    body = _widget("QComboBox", "comboBox", _geom(10, 10, 100, 25), _items("Mono", "RGB1")) + _widget(
        "QComboBox", "comboBox_2", _geom(10, 50, 100, 25), _num("currentIndex", 1) + _items("packNo", "packYes")
    )
    wire = _convert(_write(tmp_path, body))
    combos = [n for n in _nodes(wire["root"]) if n["type"] == "pv-enum-combobox"]
    first, second = combos  # document order
    assert "currentIndex" not in first["props"] and "currentIndex" not in second["props"]
    assert not any("Qt shows the item" in w for w in first.get("warnings", []))
    assert not any("empty prompt" in w for w in _all_warnings(wire))
    assert any(
        "Qt shows the item 'packYes' (currentIndex 1)" in w and "shows its first item 'packNo'" in w
        for w in second["warnings"]
    )


def test_text_browser_with_a_source_file_sits_at_the_top(tmp_path):
    """tests.ui:19374-19388 textBrowser: its text comes from the ``source`` file
    (``<url>``), which QTextBrowser draws from the top of its viewport (QTextEdit). The node shows
    the file's text centred vertically, so it carries the vertical-alignment warning, as a
    QTextEdit with text does."""
    (tmp_path / "acmText.txt").write_text("text in a file\nread by\nQt.", encoding="utf-8")
    source = '<property name="source"><url><string>file:///afs/psi.ch/user/x/acmText.txt</string></url></property>'
    body = _widget("QTextBrowser", "textBrowser", _geom(10, 10, 256, 141), source)
    wire = _convert(_write(tmp_path, body))
    node = next(n for n in _nodes(wire["root"]) if "read by" in str(n.get("props", {}).get("text", "")))
    assert node["props"]["verticalAlign"] == "top"
    assert not any("draws its text from the top" in w for w in node.get("warnings", []))


def test_text_browser_without_text_warns_no_alignment(tmp_path):
    """tests.ui:19389-19409 textBrowser_2 (http searchPaths, no source): an empty box, nothing to align."""
    body = _widget("QTextBrowser", "textBrowser_2", _geom(10, 10, 256, 141))
    wire = _convert(_write(tmp_path, body))
    assert not any(w.startswith("textBrowser_2: a QTextBrowser draws") for w in _all_warnings(wire))


def test_tool_box_warns_the_edge_the_tabs_node_draws(tmp_path):
    """tests.ui:3113-3124 toolBox (no frameShape: QFrame's NoFrame). Qt draws no frame round
    the pages; the contract viewer draws a tabs node's body with a 1 px white edge, and the IR
    has no frame prop (``frameShape`` is withdrawn), so the node warns and emits none."""
    page = (
        '<widget class="QWidget" name="page"><attribute name="label"><string>Page 1</string></attribute></widget>'
        '<widget class="QWidget" name="page_2"><attribute name="label"><string>Page 2</string></attribute></widget>'
    )
    body = f'<widget class="QToolBox" name="toolBox">{_geom(60, 20, 431, 251)}{_num("currentIndex", 0)}{page}</widget>'
    wire = _convert(_write(tmp_path, body))
    node = next(n for n in _nodes(wire["root"]) if n["type"] == "tabs")
    assert "frameShape" not in node["props"]
    assert any(
        w == "toolBox: Qt draws no frame round the QToolBox pages; the tabs node has no frame prop and draws "
        "a 1 px white edge round them"
        for w in node["warnings"]
    )


def test_default_mode_readouts_take_palette_base_not_a_grey_fallback(tmp_path):
    """In Default mode caLineDraw and caMultiLineString paint palette Base and
    Text (calinedraw.cpp:769-775, camultilinestring.cpp:253-260; caLineEdit the same through
    calineedit.cpp:180-190). caQtDM sets no application palette (caQtDM.cpp:557-575), so Base is
    Qt's default white, not #e0e0e0; a palette Base set on an ancestor reaches the readout; and a
    window stylesheet rule still wins (tests.ui L49-58)."""
    body = (
        _widget("caLineDraw", "caLineDrawnew_9", _geom(10, 10, 100, 25), _str("channel", "SR:A"))
        + _widget("caMultiLineString", "camultilinestring_3", _geom(10, 40, 100, 60), _str("channel", "SR:B"))
        + f'<widget class="QFrame" name="panel">{_geom(200, 10, 200, 200)}{_palette_role("Base", 255, 248, 220)}'
        + _widget("caLineDraw", "inner", _geom(10, 10, 100, 25), _str("channel", "SR:C"))
        + "</widget>"
    )
    wire = _convert(_write(tmp_path, body))
    readouts = [n for n in _nodes(wire["root"]) if n["type"] == "pv-label"]
    assert len(readouts) == 3
    fills = sorted(n["props"]["backgroundColor"] for n in readouts)
    assert fills == ["#fff8dc", "#ffffff", "#ffffff"], fills  # the inner one takes the frame's Base
    assert all(n["props"]["foregroundColor"] == "#000000" for n in readouts)
    assert "#e0e0e0" not in str(wire)

    sheeted = _convert(
        _write(
            tmp_path,
            _widget("caLineEdit", "w7", _geom(10, 10, 100, 25), _str("channel", "SR:D")),
            extra=_str("styleSheet", WINDOW_SHEET),
        )
    )
    edit = next(n for n in _nodes(sheeted["root"]) if n["type"] == "pv-label")
    assert edit["props"]["backgroundColor"] == "#ffffe0"  # lightyellow from the window sheet


def test_default_mode_choice_takes_palette_button(tmp_path):
    """caChoice in Default mode draws plain QPushButtons with no colour of its own
    (cachoice.cpp:231-240), so they paint palette Button/ButtonText, Qt's default #efefef/#000000."""
    wire = _convert(
        _write(tmp_path, _widget("caChoice", "cachoice_1", _geom(10, 10, 200, 60), _str("channel", "SR:E")))
    )
    node = next(n for n in _nodes(wire["root"]) if n["props"].get("backgroundColor"))
    assert node["props"]["backgroundColor"] == "#efefef"


# --------------------------------------------------------------------------
# Frames carry their widths, edge colour and fill; tooltips; caTable
# --------------------------------------------------------------------------
_AUTO_FILL = '<property name="autoFillBackground"><bool>true</bool></property>'


def _frame_node(tmp_path, cls: str, extra: str, rect=(10, 10, 200, 100), name: str = "fr") -> dict:
    wire = _convert(_write(tmp_path, _widget(cls, name, _geom(*rect), extra)))
    return next(n for n in _nodes(wire["root"]) if n["type"] == "frame")


def test_include_10_autofill_is_the_frame_background(tmp_path):
    """tests.ui caInclude_10, L2531-2533: autoFillBackground true, Box, frameLineWidth 4, on a tab page
    whose sheet paints wheat. Qt fills an autoFillBackground widget with its palette Window
    (QWidget::autoFillBackground) and the page's sheet background reaches it, so caQtDM draws it
    opaque wheat over what lies beneath: the frame's backgroundColor, with its 4 px edge."""
    include = (
        '<widget class="caInclude" name="caInclude_10">'
        + _geom(40, 30, 300, 120)
        + _AUTO_FILL
        + _enum("frameShape", "Box")
        + _num("frameLineWidth", 4)
        + _str("filename", "recursive_bad.ui")
        + "</widget>"
    )
    sheet = _str("styleSheet", "QTabWidget::tab > QWidget >QWidget {background: wheat;}")
    body = (
        f'<widget class="QTabWidget" name="tabs">{_geom(0, 0, 590, 490)}{sheet}'
        f'<widget class="QWidget" name="page"><attribute name="title"><string>p</string></attribute>{include}</widget>'
        "</widget>"
    )
    wire = _convert(_write(tmp_path, body))
    group = next(n for n in _nodes(wire["root"]) if n["type"] == "group")
    frame = group["children"][0]
    assert frame["type"] == "frame"
    assert frame["props"]["backgroundColor"].lower().startswith("#f5deb3")
    assert frame["props"]["lineWidth"] == 4
    assert not any(c["type"] == "rectangle" for c in frame.get("children", []))
    assert _rect(frame) == _rect(group)
    assert frame.get("warnings", []) == []


def test_caframe_stylesheet_background_is_the_frame_background(tmp_path):
    """An opaque sheet background on a caFrame (Qt paints it whatever autoFill says) is the frame's
    backgroundColor, under the children; no rectangle is added."""
    extra = _str("styleSheet", "background-color: rgb(0, 0, 255);") + _enum("frameShape", "QFrame::NoFrame")
    frame = _frame_node(tmp_path, "caFrame", extra + _label("inside", _geom(5, 5, 50, 20)))
    assert frame["props"]["backgroundColor"] == "#0000ff"
    assert frame["props"]["shape"] == "no-frame"
    assert [c["type"] for c in frame["children"]] == ["text-label"]


@pytest.mark.parametrize(
    ("qt", "shape"),
    [
        ("QFrame::Box", "box"),
        ("QFrame::Panel", "panel"),
        ("QFrame::StyledPanel", "styled-panel"),
        ("QFrame::WinPanel", "win-panel"),
        ("QFrame::HLine", "horizontal-line"),
        ("QFrame::VLine", "vertical-line"),
        ("QFrame::NoFrame", "no-frame"),
        (None, "no-frame"),
    ],
)
def test_frame_shape_is_carried(tmp_path, qt, shape):
    """frame.json declares every Qt shape, StyledPanel (QStyle::PE_Frame) and WinPanel (qDrawWinPanel)
    included. QFrame's default shape is NoFrame (qframe.cpp QFrame::QFrame), so an unset shape is
    stated. A plain QFrame states no edge colour (it draws in the palette's text colour)."""
    extra = _enum("frameShape", qt) if qt else ""
    frame = _frame_node(tmp_path, "QFrame", extra)
    assert frame["props"]["shape"] == shape
    assert "lineColor" not in frame["props"]
    assert frame.get("warnings", []) == []


def test_zero_width_panel_draws_no_edge(tmp_path):
    """qDrawShadePanel / qDrawPlainRect with lineWidth 0 draw nothing; the viewer would draw 1 px."""
    frame = _frame_node(tmp_path, "QFrame", _enum("frameShape", "QFrame::Panel") + _num("lineWidth", 0))
    assert frame["props"]["shape"] == "no-frame"
    assert frame.get("warnings", []) == []


def test_sunken_line_carries_its_width_and_mid_line_width(tmp_path):
    """A sunken HLine of lineWidth 2, midLineWidth 1 is two 2 px strokes 1 px apart in Qt
    (qDrawShadeLine); both widths are carried."""
    extra = (
        _enum("frameShape", "QFrame::HLine")
        + _enum("frameShadow", "QFrame::Sunken")
        + _num("lineWidth", 2)
        + _num("midLineWidth", 1)
    )
    frame = _frame_node(tmp_path, "QFrame", extra, rect=(0, 0, 200, 10))
    assert frame["props"] == {"shape": "horizontal-line", "shadow": "sunken", "lineWidth": 2, "midLineWidth": 1}
    assert frame.get("warnings", []) == []


def test_line_frame_fill_is_its_background(tmp_path):
    """A sheet background on a horizontal line frame fills its box in Qt; it is the backgroundColor."""
    extra = _str("styleSheet", "background-color: rgb(0, 0, 255);") + _enum("frameShape", "QFrame::HLine")
    frame = _frame_node(tmp_path, "QFrame", extra, rect=(0, 0, 200, 10))
    assert frame["props"]["backgroundColor"] == "#0000ff"
    assert frame.get("children", []) == [] and frame.get("warnings", []) == []


def test_tooltip_no_longer_warns(tmp_path):
    """Qt shows a widget's toolTip on hover (QWidget::toolTip; tests.ui L17933 "automatically
    incremented by clock"); the spec's hoverText carries it, so no node warns of it (test_hover.py)."""
    tip = _str("toolTip", "automatically incremented by clock")
    body = (
        '<widget class="caLineEdit" name="clock">'
        + _geom(10, 10, 100, 20)
        + tip
        + _str("channel", "A:B")
        + "</widget>"
        + '<widget class="QPushButton" name="plain">'
        + _geom(10, 40, 100, 20)
        + _str("toolTip", "first tab")
        + _str("text", "go")
        + "</widget>"
        + _label("quiet", _geom(10, 70, 100, 20))
    )
    warnings = _all_warnings(_convert(_write(tmp_path, body)))
    tips = [w for w in warnings if "toolTip" in w]
    assert tips == []


def test_catable_sheet_warning_names_the_table(tmp_path):
    """tests.ui catable, w-405: caTable is a pv-table, which shows no background; its
    sheet warning names the pv-table (it once said "a None", then the not-converted placeholder)."""
    body = (
        '<widget class="caTable" name="catable">'
        + _geom(10, 10, 200, 100)
        + _str("styleSheet", "caTable {background: yellow;}")
        + "</widget>"
    )
    warnings = [w for w in _all_warnings(_convert(_write(tmp_path, body))) if "cannot show" in w]
    assert warnings == ["catable: styleSheet rule caTable sets background, which a pv-table cannot show; dropped"]
    assert not any("a None" in w for w in warnings)
