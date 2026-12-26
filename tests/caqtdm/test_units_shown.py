"""Whether a caQtDM readout or entry shows the channel's units: the IR always says so.

caQtDM source at commit bf3df34 (caQtDM_QtControls/src):

- caLineEdit: ``unitsEnabled`` (calineedit.h:63), false unless the .ui sets it (calineedit.cpp:79
  ``setUnitsEnabled(false)``); the units are appended only when it is set (calineedit.cpp:579-586).
- caTextEntry is a caLineEdit (catextentry.cpp:30) and inherits that default; the property is not designable
  (catextentry.h:41).
- caLineDraw: ``unitsEnabled`` (calinedraw.h:62), false unless set (calinedraw.cpp:76); appended at :1018-1020.
- caMultiLineString has no units property and never shows units.

So the converter states ``showUnits`` on every such node, from the .ui when it sets ``unitsEnabled`` and false
when it does not; a viewer's own default never decides it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json

_GEOMETRY = '<property name="geometry"><rect><x>10</x><y>10</y><width>120</width><height>20</height></rect></property>'
_CHANNEL = '<property name="channel"><string>SR:quad:CURRENT</string></property>'


def _units(value: bool | None) -> str:
    if value is None:
        return ""
    return f'<property name="unitsEnabled"><bool>{"true" if value else "false"}</bool></property>'


def _node(tmp_path: Path, cls: str, units: bool | None) -> dict:
    ui = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        '<widget class="QWidget" name="Form">'
        '<property name="geometry"><rect><x>0</x><y>0</y><width>400</width><height>300</height></rect></property>'
        f'<widget class="{cls}" name="w">{_GEOMETRY}{_CHANNEL}{_units(units)}</widget>'
        "</widget>\n</ui>\n"
    )
    path = tmp_path / "screen.ui"
    path.write_text(ui, encoding="utf-8")
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    return node


@pytest.mark.parametrize("cls", ["caLineEdit", "caLineDraw", "caTextEntry"])
@pytest.mark.parametrize(("units", "shown"), [(None, False), (True, True), (False, False)])
def test_show_units_states_the_ui_choice(tmp_path, cls, units, shown):
    node = _node(tmp_path, cls, units)
    assert node["type"] == ("pv-text-input" if cls == "caTextEntry" else "pv-label")
    assert node["props"].get("showUnits") is shown, node["props"]


def test_multi_line_string_never_shows_units(tmp_path):
    node = _node(tmp_path, "caMultiLineString", None)
    assert node["props"].get("showUnits") is False, node["props"]
