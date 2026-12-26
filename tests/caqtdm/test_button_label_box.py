"""A caQtDM push button fits its text to the area inside its border, not to its whole box.

EPushButton passes FontScalingWidget the size of ``QStyle::SE_PushButtonContents`` (epushbutton.cpp:89-98),
which fits the text to it (fontscalingwidget.cpp:173-200). With a style sheet that box is the rect less the
sheet's margin, border and padding (qstylesheetstyle.cpp:6100-6103, 1090-1123); with no sheet the Fusion style
leaves the rect less PM_DefaultFrameWidth, 1 px (qcommonstyle.cpp:2417-2425, qfusionstyle.cpp:3103-3104). The
converter fits the start font to that area (pages-guarded-sender "Page 1": 23 px for its whole 120x30 box, 18 px
for the 114x24 inside its 3 px border).
"""

from __future__ import annotations

from pathlib import Path


from pydmconverter.caqtdm.fonts import fitted_font_px
from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import enum as _enum, string as _str

W, H = 120, 30


def _geom(w: int, h: int) -> str:
    return f'<property name="geometry"><rect><x>10</x><y>10</y><width>{w}</width><height>{h}</height></rect></property>'


def _convert(tmp_path: Path, cls: str, props: str, w: int = W, h: int = H) -> dict:
    path = tmp_path / "screen.ui"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">{_geom(400, 300)}'
        f'<widget class="{cls}" name="w">{_geom(w, h)}{props}</widget></widget>\n</ui>\n',
        encoding="utf-8",
    )
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    return node


def _inside(inset: int, text: str, w: int = W, h: int = H) -> int:
    """The font caQtDM fits to the area ``inset`` px inside a ``w`` x ``h`` button."""
    px = fitted_font_px(None, w - 2 * inset, h - 2 * inset, text)
    assert px is not None
    return px


# --- caMessageButton -------------------------------------------------------------------------------


def test_message_button_fits_inside_its_3px_border(tmp_path):
    """A caMessageButton outside Default draws a 3 px outset sheet border with no padding
    (camessagebutton.cpp:82-87); the label fits inside it."""
    node = _convert(tmp_path, "caMessageButton", _str("channel", "X:CMD") + _str("label", "Page 1"))
    assert node["props"]["fontSize"] == _inside(3, "Page 1")
    assert node["props"]["fontSize"] < fitted_font_px(None, W, H, "Page 1")


def test_default_message_button_fits_inside_the_fusion_frame(tmp_path):
    """In Default colour mode a caMessageButton clears its sheet (camessagebutton.cpp:69-76): the Fusion button
    leaves its 1 px frame width (qcommonstyle.cpp:2417-2425, qfusionstyle.cpp:3103-3104)."""
    props = _str("channel", "X:CMD") + _str("label", "Page 1") + _enum("colorMode", "caMessageButton::Default")
    node = _convert(tmp_path, "caMessageButton", props)
    assert node["props"]["fontSize"] == _inside(1, "Page 1")


# --- caRelatedDisplay and caShellCommand (caRowColMenu) --------------------------------------------


def test_related_display_row_button_fits_inside_its_2px_border(tmp_path):
    """Row/Column stacking: push buttons with a 2 px sheet border (carowcolmenu.cpp:381-390)."""
    node = _convert(tmp_path, "caRelatedDisplay", _str("labels", "Open") + _str("files", "a.ui"))
    assert node["props"]["fontSize"] == _inside(2, "Open")


def test_related_display_row_cells_fit_inside_their_2px_border(tmp_path):
    props = _str("labels", "One;Two") + _str("files", "a.ui;b.ui") + _str("args", ";")
    node = _convert(tmp_path, "caRelatedDisplay", props, w=120, h=60)
    cells = node["children"]
    assert len(cells) == 2
    for cell in cells:
        g = cell["geometry"]
        label = cell["props"]["label"]
        assert cell["props"]["fontSize"] == _inside(2, label, g["width"], g["height"])


def test_one_entry_menu_fits_inside_its_3px_border(tmp_path):
    """Menu stacking with one entry: one image button with a ``borderSize`` 3 px sheet border
    (carowcolmenu.cpp:146-148, 366-367). A leading "-" hides the pixmap (carowcolmenu.cpp:255-310)."""
    props = (
        _str("label", "-Open")
        + _str("labels", "x")
        + _str("files", "a.ui")
        + _enum("stackingMode", "caRowColMenu::Menu")
    )
    node = _convert(tmp_path, "caRelatedDisplay", props)
    assert node["props"]["fontSize"] == _inside(3, "Open")


def test_many_entry_menu_fits_inside_its_2px_border(tmp_path):
    """Menu stacking with several entries: one menu button with a 2 px sheet border (carowcolmenu.cpp:320-333)."""
    props = (
        _str("label", "-Open")
        + _str("labels", "x;y")
        + _str("files", "a.ui;b.ui")
        + _str("args", ";")
        + _enum("stackingMode", "caRowColMenu::Menu")
    )
    node = _convert(tmp_path, "caRelatedDisplay", props)
    assert node["props"]["fontSize"] == _inside(2, "Open")


def test_one_command_shell_menu_fits_inside_its_3px_border(tmp_path):
    """caShellCommand stacks as a Menu (cashellcommand.cpp:31): one command, the 3 px border."""
    props = _str("label", "-Run") + _str("labels", "x") + _str("files", "a.sh") + _str("args", "")
    node = _convert(tmp_path, "caShellCommand", props)
    assert node["props"]["fontSize"] == _inside(3, "Run")


def test_many_command_shell_menu_fits_inside_its_2px_border(tmp_path):
    props = _str("label", "-Run") + _str("labels", "x;y") + _str("files", "a.sh;b.sh") + _str("args", ";")
    node = _convert(tmp_path, "caShellCommand", props)
    assert node["props"]["fontSize"] == _inside(2, "Run")


def test_row_shell_command_fits_inside_its_2px_border(tmp_path):
    props = (
        _str("labels", "Run") + _str("files", "a.sh") + _str("args", "") + _enum("stackingMode", "caRowColMenu::Row")
    )
    node = _convert(tmp_path, "caShellCommand", props)
    assert node["props"]["fontSize"] == _inside(2, "Run")


# --- caScriptButton ---------------------------------------------------------------------------------


def test_coloured_script_button_fits_inside_its_3px_border(tmp_path):
    """A .ui colour puts caScriptButton's 3 px outset sheet, with no padding, on it (cascriptbutton.cpp:83-118)."""
    colour = '<property name="background"><color><red>0</red><green>200</green><blue>0</blue></color></property>'
    node = _convert(tmp_path, "caScriptButton", _str("label", "Go") + _str("scriptCommand", "a.sh") + colour)
    assert node["props"]["fontSize"] == _inside(3, "Go")


def test_script_button_without_a_colour_fits_inside_the_fusion_frame(tmp_path):
    """With no .ui colour caScriptButton never calls setColors (cascriptbutton.cpp:28-60): no sheet, the
    1 px Fusion frame (qfusionstyle.cpp:3103-3104)."""
    node = _convert(tmp_path, "caScriptButton", _str("label", "Go") + _str("scriptCommand", "a.sh"))
    assert node["props"]["fontSize"] == _inside(1, "Go")
