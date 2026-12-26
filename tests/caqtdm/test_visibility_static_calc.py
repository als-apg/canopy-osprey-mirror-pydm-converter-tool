"""A caFrame in StaticV mode keeps its visibilityCalc unused: it gets no ``visible`` rule.

caFrame starts in StaticV (caframe.cpp:34 ``setVisibility(StaticV)``), so a frame whose ``.ui`` names
no ``visibility`` is StaticV. caQtDM never reads a StaticV frame's calc: ``if(frameWidget->getVisibility()
== caFrame::StaticV) return 0;`` (caqtdm_lib.cpp:9441), and ``case x::StaticV: return true`` (:145). So
a calc on such a frame, here a ``%/WORD|WORD/`` match of the kind CameraExpert.ui's ``caframe_5``
carries, must neither hide the frame nor be warned about as not carried.
"""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from pydmconverter.caqtdm import visibility
from pydmconverter.caqtdm.ir_adapter import Context, caqtdm_file_to_ir
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json

CALC = "%/PYLON|PCO|PCOHS/"


def _frame(mode_property: str) -> str:
    return (
        '<widget class="caFrame" name="frame">'
        '<property name="geometry"><rect><x>10</x><y>10</y><width>150</width><height>60</height></rect></property>'
        f"{mode_property}"
        f'<property name="visibilityCalc"><string>{escape(CALC)}</string></property>'
        '<property name="channel"><string>SR:camera:QUERY</string></property>'
        "</widget>"
    )


def _convert(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: str) -> tuple[dict, Context]:
    seen: dict[str, Context] = {}
    original = visibility.run

    def spy(ctx: Context) -> None:
        seen["ctx"] = ctx
        original(ctx)

    monkeypatch.setattr(visibility, "run", spy)
    path = tmp_path / "screen.ui"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        '<widget class="QWidget" name="Form">'
        '<property name="geometry"><rect><x>0</x><y>0</y><width>400</width><height>300</height></rect></property>\n'
        f"{body}\n</widget>\n</ui>\n",
        encoding="utf-8",
    )
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    assert validate_screen_json(wire) == []
    return wire, seen["ctx"]


@pytest.mark.parametrize(
    "mode_property",
    [
        pytest.param("", id="no-visibility-property"),
        pytest.param('<property name="visibility"><enum>caFrame::StaticV</enum></property>', id="StaticV"),
    ],
)
def test_static_frame_with_a_calc_gets_no_rule(tmp_path, monkeypatch, mode_property):
    wire, ctx = _convert(tmp_path, monkeypatch, _frame(mode_property))
    frame = wire["root"]["children"][-1]
    assert frame["type"] == "frame"
    assert [rule for rule in frame.get("rules", []) if rule.get("targetProperty") == "visible"] == []
    assert not any("visibilityCalc" in str(warning) for warning in frame.get("warnings", []))
    assert ctx.uncarried_hide == set()


def test_the_same_frame_in_calc_mode_gets_the_rule(tmp_path, monkeypatch):
    """The contrast: the mode, not the calc, decides; in Calc mode the calc becomes the rule."""
    body = _frame('<property name="visibility"><enum>caFrame::Calc</enum></property>')
    wire, _ = _convert(tmp_path, monkeypatch, body)
    frame = wire["root"]["children"][-1]
    (rule,) = [rule for rule in frame.get("rules", []) if rule.get("targetProperty") == "visible"]
    (condition,) = rule["conditions"]
    assert condition["expression"] == "label({0}) == 'PYLON' or label({0}) == 'PCO' or label({0}) == 'PCOHS'"
