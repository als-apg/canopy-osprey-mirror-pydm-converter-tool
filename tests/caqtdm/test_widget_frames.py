"""A caQtDM widget's ``.ui`` box frame is its outline, a line frame warns."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.ir.emit import to_wire_dict

_SRC = Path(__file__).resolve().parents[2] / "pydmconverter"


def _ui(widgets: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0"><class>F</class>'
        '<widget class="QWidget" name="F"><property name="geometry"><rect><x>0</x><y>0</y>'
        f"<width>400</width><height>300</height></rect></property>{widgets}</widget></ui>"
    )


def _numeric(shape: str, shadow: str = "Plain", line: int = 3) -> str:
    frame = f'<property name="frameShape"><enum>QFrame::Shape::{shape}</enum></property>' if shape else ""
    return (
        '<widget class="caNumeric" name="num"><property name="geometry"><rect><x>5</x><y>5</y>'
        "<width>100</width><height>30</height></rect></property>"
        f'{frame}<property name="frameShadow"><enum>QFrame::Shadow::{shadow}</enum></property>'
        f'<property name="lineWidth"><number>{line}</number></property>'
        '<property name="channel" stdset="0"><string>ACM:TEST:NUM</string></property></widget>'
    )


def _warnings(tmp_path: Path, widgets: str) -> list[str]:
    path = tmp_path / "s.ui"
    path.write_text(_ui(widgets), encoding="utf-8")
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    return [w for child in wire["root"]["children"] for w in child.get("warnings", [])] + list(wire.get("warnings", []))


def _num_node(tmp_path: Path, widgets: str) -> dict:
    path = tmp_path / "s.ui"
    path.write_text(_ui(widgets), encoding="utf-8")
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    return wire["root"]["children"][0]


def test_canumeric_styled_panel_frame_is_drawn_as_outline(tmp_path):
    """The .ui frame is the node's resting outline, not a warning."""
    assert not [w for w in _warnings(tmp_path, _numeric("StyledPanel")) if "not drawn" in w]
    props = _num_node(tmp_path, _numeric("StyledPanel"))["props"]
    assert props["outlineWidth"] == 1 and props["outlineColor"]


@pytest.mark.parametrize("shadow", ["Plain", "Raised", "Sunken"])
@pytest.mark.parametrize("line", [0, 1, 3])
def test_a_styled_panel_is_fusions_one_pixel_line_whatever_the_shadow_or_width(tmp_path, shadow, line):
    """QCommonStyle hands a StyledPanel to the style's PE_Frame (qcommonstyle.cpp:2396-2404), which Fusion draws as
    one 1 px rectangle in the window colour darker(140).lighter(108) (qfusionstyle.cpp:601-614): #b8b8b8."""
    props = _num_node(tmp_path, _numeric("StyledPanel", shadow, line))["props"]
    assert (props["outlineColor"], props["outlineWidth"], props.get("outlineStyle")) == ("#b8b8b8", 1, None)


@pytest.mark.parametrize(
    ("shape", "shadow", "line", "expected"),
    [
        # Plain: qDrawPlainRect in WindowText at lineWidth.
        ("Box", "Plain", 3, ("#000000", 3, None)),
        ("Panel", "Plain", 2, ("#000000", 2, None)),
        # Sunken: shaded above and left, lit below and right; the two-toned outline draws that look.
        ("Box", "Sunken", 2, ("#efefef", 2, "outset")),
        ("Panel", "Sunken", 1, ("#efefef", 1, "outset")),
        # Raised: lit above, which no outline draws; one solid line in the palette's dark shade.
        ("Box", "Raised", 2, ("#9f9f9f", 2, None)),
        ("Panel", "Raised", 3, ("#9f9f9f", 3, None)),
        # A WinPanel is 2 px whatever its lineWidth (qframe.cpp:205-216).
        ("WinPanel", "Plain", 5, ("#000000", 2, None)),
        ("WinPanel", "Sunken", 1, ("#efefef", 2, "outset")),
    ],
)
def test_a_box_frame_follows_qframes_drawing(tmp_path, shape, shadow, line, expected):
    props = _num_node(tmp_path, _numeric(shape, shadow, line))["props"]
    assert (props["outlineColor"], props["outlineWidth"], props.get("outlineStyle")) == expected


def test_a_box_frame_of_no_width_draws_nothing(tmp_path):
    props = _num_node(tmp_path, _numeric("Box", "Plain", 0))["props"]
    assert props["outlineWidth"] == 0


def test_canumeric_without_frame_says_nothing(tmp_path):
    assert not [w for w in _warnings(tmp_path, _numeric("NoFrame")) if "not drawn" in w]
    assert not [w for w in _warnings(tmp_path, _numeric("")) if "not drawn" in w]
    assert "outlineWidth" not in _num_node(tmp_path, _numeric("NoFrame"))["props"]


def test_line_shape_frame_still_warns(tmp_path):
    """An HLine/VLine frame is no box: no outline draws it, so it warns in the text views' wording."""
    from pydmconverter.caqtdm.ir_adapter import TEXT_FRAME_WARNING

    prefix = TEXT_FRAME_WARNING.split("{name}")[1].split("{cls}")[0]
    found = [w for w in _warnings(tmp_path, _numeric("HLine", "Raised", 2)) if prefix in w]
    assert len(found) == 1 and "caNumeric" in found[0] and "HLine" in found[0] and "2 px" in found[0]


@pytest.mark.parametrize("path", ["widgets/graphics.py", "widgets/include.py", "ir_adapter.py"])
def test_dead_shade_text_is_gone(path):
    text = (_SRC / "caqtdm" / path).read_text(encoding="utf-8")
    assert "not carried, as the colour is not #rrggbb" not in text
    assert "FRAME_SHADE_WARNING" not in text and "_STALE_SHADE" not in text


def test_frame_registry_maps_the_caframe_keys():
    data = json.loads((_SRC / "ir" / "data" / "widget-registry" / "frame.json").read_text(encoding="utf-8"))
    targets = {key: entry["to"] for key, entry in data["qtPropMap"].items() if key.startswith("caFrame")}
    assert targets == {
        "caFrameLineWidth": "lineWidth",
        "caFrameMidLineWidth": "midLineWidth",
        "caFrameForeground": "lineColor",
        "caFrameBackground": "backgroundColor",
    }


def test_frame_loss_and_shape_warnings_are_gone():
    text = (_SRC / "caqtdm" / "ir_adapter.py").read_text(encoding="utf-8")
    assert "FRAME_LOSS_WARNING" not in text and "FRAME_SHAPE_WARNING" not in text
    assert "TEXT_FRAME_WARNING" in text


def _framed(cls: str, extra: str) -> str:
    return (
        f'<widget class="{cls}" name="w"><property name="geometry"><rect><x>5</x><y>5</y>'
        "<width>100</width><height>30</height></rect></property>"
        '<property name="frameShape"><enum>QFrame::Box</enum></property>'
        f'<property name="lineWidth"><number>2</number></property>{extra}</widget>'
    )


_LABEL = '<property name="text"><string>hi</string></property>'
_MULTI = '<property name="channel"><string>ACM:TEST:STR</string></property>'


@pytest.mark.parametrize(
    ("cls", "extra", "expected"),
    [
        # caLabel sets `border: Npx solid` in every colour mode but Default (calabel.cpp:60-71), and a sheet border
        # replaces the QFrame frame (qstylesheetstyle.cpp:4481-4491): Static draws no .ui frame, even at border 0.
        ("caLabel", _LABEL, {}),
        ("caLabel", _LABEL + '<property name="colorMode"><enum>caLabel::Alarm</enum></property>', {}),
        # Its own border is the outline it draws.
        (
            "caLabel",
            _LABEL + '<property name="borderWidth" stdset="0"><number>3</number></property>',
            {"outlineColor": "#000000", "outlineWidth": 3},
        ),
        # In Default it clears its sheet, so Qt draws the .ui frame.
        (
            "caLabel",
            _LABEL + '<property name="colorMode"><enum>caLabel::Default</enum></property>',
            {"outlineColor": "#000000", "outlineWidth": 2},
        ),
        # caMultiLineString always sets a solid sheet border (camultilinestring.cpp:120-121): no .ui frame.
        ("caMultiLineString", _MULTI, {}),
        (
            "caMultiLineString",
            _MULTI
            + '<property name="framePresent"><bool>true</bool></property>'
            + '<property name="frameLineWidth"><number>2</number></property>',
            {"outlineColor": "#a0a0a4", "outlineWidth": 2},
        ),
    ],
)
def test_a_stylesheet_border_replaces_the_ui_frame(tmp_path, cls, extra, expected):
    """A class whose caQtDM stylesheet sets a border draws that border and never the .ui QFrame frame: the node
    states its own outline or none, and no frame warning (a box frame beside an own outline is no loss)."""
    node = _num_node(tmp_path, _framed(cls, extra))
    assert {k: v for k, v in node["props"].items() if k.startswith("outline")} == expected
    assert not [w for w in node.get("warnings", []) if "not drawn" in w]
