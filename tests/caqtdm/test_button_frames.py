"""Push-button frames: every caQtDM push button gets the frame Qt draws around it (colors.button_frames).

On the light caQtDM canvas (#efefef, Qt's Window) a push button in Qt's Button colour (#efefef) is drawn
only by its frame. The converter writes that frame as the IR's resting outline: 1 px in the button
colour's QPalette::Dark shade (``darker(200)``), so a coloured button keeps a fitting edge. A flat button
draws none, and a button whose .ui stylesheet sets its own border keeps it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.caqtdm import colors
from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import boolean as _bool, color as _color, enum as _enum, geom as _geom, string as _str

OUTLINE = ("outlineColor", "outlineWidth", "outlineStyle")


def _sheet(text: str) -> str:
    return f'<property name="styleSheet"><string notr="true">{text}</string></property>'


def _widget(cls: str, props: str, name: str = "w") -> str:
    return f'<widget class="{cls}" name="{name}">{_geom(10, 10, 100, 24)}{props}</widget>'


def _convert(tmp_path: Path, body: str) -> dict:
    path = tmp_path / "screen.ui"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 400, 300)}\n{body}\n</widget>\n</ui>\n',
        encoding="utf-8",
    )
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    assert validate_screen_json(wire) == []
    return wire


def _child(tmp_path: Path, body: str) -> dict:
    (child,) = _convert(tmp_path, body)["root"]["children"]
    return child


def _outline(node: dict) -> dict:
    return {key: node["props"][key] for key in OUTLINE if key in node["props"]}


# --- the shade -------------------------------------------------------------------------------------


def test_the_frame_is_qt_dark_of_the_button_colour():
    """QPalette::Dark of a button colour is button.darker(200): #efefef -> #777777."""
    assert colors.qt_shade("#efefef", colors.BUTTON_FRAME_SHADE) == "#777777"
    assert colors.BUTTON_FRAME_WIDTH == 1


# --- plain button ----------------------------------------------------------------------------------


def test_plain_push_button_gets_a_one_px_edge_in_the_dark_of_qt_button_grey(tmp_path):
    node = _child(tmp_path, _widget("QPushButton", _str("text", "Exit")))
    assert node["type"] == "regular-button"
    assert node["props"]["backgroundColor"] == "#efefef"
    assert _outline(node) == {"outlineColor": "#777777", "outlineWidth": 1}


# --- coloured button -------------------------------------------------------------------------------


def test_coloured_button_takes_a_darker_shade_of_its_own_colour(tmp_path):
    """A Static caMessageButton in green: its raised 3 px edge is green's darker(150) (camessagebutton.cpp:82-87,
    111), never the grey of a plain button."""
    node = _child(
        tmp_path,
        _widget(
            "caMessageButton", _str("channel", "X:CMD") + _str("pressMessage", "1") + _color("background", 0, 255, 0)
        ),
    )
    assert node["props"]["backgroundColor"] == "#00ff00"
    assert _outline(node) == {
        "outlineColor": colors.qt_shade("#00ff00", colors.OUTSET_FRAME_SHADE),
        "outlineWidth": 3,
        "outlineStyle": "outset",
    }
    assert node["props"]["outlineColor"] == "#00aa00"


def test_stylesheet_coloured_plain_button_shades_the_sheet_colour(tmp_path):
    node = _child(tmp_path, _widget("QPushButton", _str("text", "Go") + _sheet("background-color: rgb(255, 0, 0);")))
    assert node["props"]["backgroundColor"] == "#ff0000"
    assert _outline(node) == {"outlineColor": "#7f0000", "outlineWidth": 1}


@pytest.mark.parametrize(
    ("cls", "props"),
    [
        (
            "caMessageButton",
            _str("channel", "X:CMD") + _str("pressMessage", "1") + _enum("colorMode", "caMessageButton::Default"),
        ),
        # No colour in the .ui: caScriptButton never calls setColors, so no sheet of its own
        # (cascriptbutton.cpp:28-60, 83-118) and Qt's Fusion frame.
        ("caScriptButton", _str("scriptCommand", "run.sh")),
    ],
)
def test_a_caqtdm_push_button_without_its_own_sheet_gets_the_qt_edge(tmp_path, cls, props):
    node = _child(tmp_path, _widget(cls, props))
    colour = node["props"].get("backgroundColor", "#efefef")
    assert _outline(node) == {"outlineColor": colors.qt_shade(colour, ("darker", 200)), "outlineWidth": 1}


def test_row_stacked_related_display_frames_each_cell(tmp_path):
    """caRowColMenu draws one push button per entry: each cell node gets the edge, the group none. The
    edge is the cell's own sheet border, 2 px outset in thisBorderColor, the background darker(150)
    (carowcolmenu.cpp:53, 228, 381-390)."""
    node = _child(
        tmp_path,
        _widget(
            "caRelatedDisplay",
            _str("labels", "A;B") + _str("files", "a.ui;b.ui") + _enum("stackingMode", "Row"),
        ),
    )
    assert node["type"] == "group"
    assert _outline(node) == {}
    cells = node["children"]
    assert len(cells) == 2
    for cell in cells:
        # Qt::gray #a0a0a4, darker(150)
        assert _outline(cell) == _outset(2, "#a0a0a4")


# --- caRowColMenu and caScriptButton draw their own outset border ------------------------------------
# caRowColMenu (caRelatedDisplay, caShellCommand) always puts a sheet on its buttons (updateColors from
# populateCells, carowcolmenu.cpp:180, 315-400): 2 px outset on a Row/Column push button and on a Menu
# button of several entries, ``borderSize`` on the button of a Menu of one entry, 3 px, or 0 in Hidden
# stacking (carowcolmenu.cpp:144-148). caScriptButton's sheet is 3 px outset once the .ui sets a colour
# (cascriptbutton.cpp:83-118). The border colour is the background darker(150) (carowcolmenu.cpp:228,
# cascriptbutton.cpp:109).

_MENU = _enum("stackingMode", "caRowColMenu::Menu")
_ROW = _enum("stackingMode", "caRowColMenu::Row")
_COLUMN = _enum("stackingMode", "caRowColMenu::Column")
_GREEN = _color("background", 0, 200, 0)


def _outset(width: int, colour: str = "#00c800") -> dict:
    return {
        "outlineColor": colors.qt_shade(colour, ("darker", 150)),
        "outlineWidth": width,
        "outlineStyle": "outset",
    }


@pytest.mark.parametrize(
    ("cls", "props", "width"),
    [
        # one entry, Row: a push button with the 2 px sheet (carowcolmenu.cpp:381-390)
        ("caRelatedDisplay", _str("labels", "A") + _str("files", "a.ui") + _str("args", "") + _ROW, 2),
        ("caRelatedDisplay", _str("labels", "A") + _str("files", "a.ui") + _str("args", "") + _COLUMN, 2),
        # a Menu of one entry: borderSize 3 (carowcolmenu.cpp:146-148, 366-367)
        ("caRelatedDisplay", _str("label", "-More") + _str("files", "more.ui") + _str("args", "") + _MENU, 3),
        # a Menu of several entries: the 2 px sheet (carowcolmenu.cpp:320-333)
        ("caRelatedDisplay", _str("labels", "A;B") + _str("files", "a.ui;b.ui") + _MENU, 2),
        # caShellCommand stacks as Menu (cashellcommand.cpp:31): one command 3 px, several 2 px
        ("caShellCommand", _str("label", "-Run") + _str("files", "ls") + _str("args", "") + _str("labels", "a"), 3),
        (
            "caShellCommand",
            _str("label", "Run") + _str("files", "ls;pwd") + _str("args", ";") + _str("labels", "a;b"),
            2,
        ),
        ("caShellCommand", _str("files", "ls") + _str("args", "") + _str("labels", "a") + _ROW, 2),
        # caScriptButton with a colour: 3 px (cascriptbutton.cpp:92)
        ("caScriptButton", _str("scriptCommand", "run.sh"), 3),
    ],
)
def test_carowcolmenu_and_script_buttons_get_their_own_outset_border(tmp_path, cls, props, width):
    node = _child(tmp_path, _widget(cls, props + _GREEN))
    assert node["props"]["backgroundColor"] == "#00c800"
    assert _outline(node) == _outset(width)


def test_row_cells_of_a_coloured_related_display_take_two_px(tmp_path):
    node = _child(
        tmp_path, _widget("caRelatedDisplay", _str("labels", "A;B") + _str("files", "a.ui;b.ui") + _ROW + _GREEN)
    )
    assert [_outline(cell) for cell in node["children"]] == [_outset(2), _outset(2)]


def test_hidden_shell_command_draws_no_edge(tmp_path):
    """Hidden stacking is one invisible button with borderSize 0 (carowcolmenu.cpp:144-146)."""
    node = _child(
        tmp_path, _widget("caShellCommand", _str("files", "ls") + _enum("stackingMode", "caRowColMenu::Hidden"))
    )
    assert _outline(node) == {}


# --- flat ------------------------------------------------------------------------------------------


def test_flat_push_button_draws_no_edge(tmp_path):
    node = _child(tmp_path, _widget("QPushButton", _str("text", "Flat") + _bool("flat", True)))
    assert _outline(node) == {}


def test_hidden_related_display_draws_no_edge(tmp_path):
    """stackingMode Hidden is an invisible clickable area (carowcolmenu.cpp:144-146)."""
    node = _child(
        tmp_path, _widget("caRelatedDisplay", _str("files", "a.ui") + _enum("stackingMode", "caRowColMenu::Hidden"))
    )
    assert _outline(node) == {}


def test_check_box_and_menu_are_not_push_buttons(tmp_path):
    toggle = _child(tmp_path, _widget("caToggleButton", _str("channel", "X:PWR")))
    menu = _child(tmp_path, _widget("caMenu", _str("channel", "X:MODE")))
    assert _outline(toggle) == {}
    assert _outline(menu) == {}


# --- the stylesheet's own border wins --------------------------------------------------------------


def test_stylesheet_border_wins(tmp_path):
    node = _child(tmp_path, _widget("QPushButton", _str("text", "Go") + _sheet("border: 2px solid rgb(0, 0, 255);")))
    assert _outline(node) == {"outlineColor": "#0000ff", "outlineWidth": 2}
    assert not any("border" in w and "styleSheet" in w for w in node.get("warnings", []))


def test_stylesheet_border_longhands_win(tmp_path):
    node = _child(
        tmp_path,
        _widget(
            "QPushButton",
            _str("text", "Go") + _sheet("border-width: 3px; border-style: outset; border-color: rgb(155, 155, 155);"),
        ),
    )
    assert _outline(node) == {"outlineColor": "#9b9b9b", "outlineWidth": 3}


def test_stylesheet_border_without_colour_takes_the_text_colour(tmp_path):
    node = _child(tmp_path, _widget("QPushButton", _str("text", "Go") + _sheet("color: red; border: 1px solid;")))
    assert _outline(node) == {"outlineColor": "#ff0000", "outlineWidth": 1}


@pytest.mark.parametrize("sheet", ["border: none;", "border: 0;", "border-style: none;", "border-color: red;"])
def test_stylesheet_border_that_draws_nothing_wins_too(tmp_path, sheet):
    """Qt draws a stylesheet border only with a style and a width; a sheet that sets either alone, or
    none, replaces the native frame with nothing."""
    node = _child(tmp_path, _widget("QPushButton", _str("text", "Go") + _sheet(sheet)))
    assert _outline(node) == {"outlineWidth": 0}


def test_ancestor_stylesheet_border_reaches_the_button(tmp_path):
    body = (
        '<widget class="QFrame" name="box">'
        + _geom(0, 0, 200, 100)
        + _sheet("QPushButton { border: 2px solid black; }")
        + _widget("QPushButton", _str("text", "Go"), name="go")
        + "</widget>"
    )
    wire = _convert(tmp_path, body)

    def walk(node):
        yield node
        for child in node.get("children", []):
            yield from walk(child)

    (button,) = [n for n in walk(wire["root"]) if n["type"] == "regular-button"]
    assert _outline(button) == {"outlineColor": "#000000", "outlineWidth": 2}


def test_static_message_button_ignores_a_saved_stylesheet_border(tmp_path):
    """Outside colorMode Default a caMessageButton puts its own sheet on itself (camessagebutton.cpp:79-100),
    so the .ui's saved sheet border never draws: the button keeps its own 3 px outset edge."""
    node = _child(
        tmp_path,
        _widget(
            "caMessageButton",
            _str("channel", "X:CMD") + _str("pressMessage", "1") + _sheet("border: 5px solid rgb(0, 0, 255);"),
        ),
    )
    assert node["props"]["outlineWidth"] == 3
    assert node["props"]["outlineStyle"] == "outset"
    assert node["props"]["outlineColor"] == colors.qt_shade(node["props"]["backgroundColor"], ("darker", 150))
