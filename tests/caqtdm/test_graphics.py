"""caQtDM graphics and containers -> Screen IR (inventory table).

caGraphics forms (cagraphics.cpp:336-439: Dash is Qt DotLine, BigDash is Qt DashLine; fill is
the foreground when fillstyle is Filled; Triangle and Line inset by lineSize/2), caPolyLine
xyPairs in local pixels (capolyline.cpp:227-290), caImage filename, imageCalc as frameChannel and
delayMilliseconds as framePeriodMs (caimage.h:43-48), caFrame as a container whose macro reaches its
descendants (lib:3124-3156), caDoubleTabWidget as tabs. tiltAngle is contentRotation (an arc's is
consumed); an arrowMode with no place in the target is listed as dropped.
"""

from __future__ import annotations

import html
from pathlib import Path

import pytest

from pydmconverter.caqtdm.ir_adapter import Context, caqtdm_file_to_ir
from pydmconverter.caqtdm import parser
from pydmconverter.caqtdm.parser import CaWidget, parse_caqtdm_ui
from pydmconverter.caqtdm.widgets import graphics, text
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.ir.source import SourceNode
from tests.caqtdm.ui_xml import (
    color as _color,
    double as _double,
    enum as _enum,
    geom as _geom,
    number as _num,
    string as _str,
)


def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "screen.ui"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 400, 300)}\n{body}\n</widget>\n</ui>\n',
        encoding="utf-8",
    )
    return path


def _widget(cls: str, props: str, geom: str = _geom(10, 10, 100, 40), name: str = "w", inner: str = "") -> str:
    # Fixtures rule: the colour classes say colorMode Static, so the colours step leaves them be.
    mode = _enum("colorMode", f"{cls}::Static") if cls in ("caGraphics", "caPolyLine") else ""
    return f'<widget class="{cls}" name="{name}">{geom}{mode}{props}{inner}</widget>'


def _convert(path: Path) -> dict:
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    assert validate_screen_json(wire) == []
    return wire


def _only(wire: dict) -> dict:
    (child,) = wire["root"]["children"]
    return child


def _lower(tmp_path: Path, body: str) -> SourceNode:
    """Lower the screen's first widget directly, to see the SourceNode (dropped_props, warnings)."""
    screen = parse_caqtdm_ui(_write(tmp_path, body))
    widget: CaWidget = screen.root.children[0]
    node = graphics.LOWERERS[widget.cls](widget, Context(screen=screen))
    assert node is not None
    return node


# --------------------------------------------------------------------------
# caGraphics
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("form", "type_"),
    [("Rectangle", "rectangle"), ("Circle", "ellipse"), ("Arc", "arc"), ("Triangle", "polygon"), ("Line", "line")],
)
def test_graphics_forms_choose_the_type(tmp_path, form, type_):
    body = _widget("caGraphics", _enum("form", f"caGraphics::{form}"))
    assert _only(_convert(_write(tmp_path, body)))["type"] == type_


def test_graphics_default_form_is_rectangle(tmp_path):
    assert _only(_convert(_write(tmp_path, _widget("caGraphics", ""))))["type"] == "rectangle"


def test_graphics_pen_and_fill(tmp_path):
    props = (
        _enum("form", "caGraphics::Rectangle")
        + _color("lineColor", 255, 0, 0)
        + _color("foreground", 0, 0, 255)
        + _num("lineSize", 3)
        + _enum("fillstyle", "caGraphics::Filled")
        + _enum("linestyle", "caGraphics::BigDash")
    )
    node = _only(_convert(_write(tmp_path, _widget("caGraphics", props))))["props"]
    assert node["lineColor"] == "#ff0000"
    assert node["fillColor"] == "#0000ff"
    assert node["lineWidth"] == 3
    assert node["fill"] is True
    assert node["lineStyle"] == "dashed"


@pytest.mark.parametrize("form", ["Rectangle", "Circle", "Arc", "Triangle", "Line", "Arrow"])
def test_graphics_without_colours_draws_black(tmp_path, form):
    """caGraphics defaults ``thisLineColor = thisForeColor = Qt::black`` (cagraphics.cpp:46-47);
    with no lineColor in the .ui the outline is black, not the viewer's grey."""
    props = _enum("form", f"caGraphics::{form}") + _enum("fillstyle", "caGraphics::Filled")
    node = _only(_convert(_write(tmp_path, _widget("caGraphics", props))))["props"]
    assert node["lineColor"] == "#000000"
    if form not in ("Line", "Arrow"):
        assert node["fillColor"] == "#000000"


def test_polyline_without_colour_draws_black(tmp_path):
    """caPolyLine defaults ``thisLineColor = Qt::black`` (capolyline.cpp:40)."""
    body = _widget("caPolyLine", _str("xyPairs", "1,1;9,9"))
    assert _only(_convert(_write(tmp_path, body)))["props"]["lineColor"] == "#000000"


def test_polyline_without_points_is_hidden_with_a_warning(tmp_path):
    """capolyline.cpp:279 paints only ``if(nbPoints > 0)``; a caPolyLine with no xyPairs
    (wmsignal_toolbox_resize capolyline) shows nothing, so the node is hidden, not a phantom line."""
    node = _only(_convert(_write(tmp_path, _widget("caPolyLine", "", name="capolyline"))))
    assert node["props"]["visible"] is False
    assert not node["props"].get("points")
    assert graphics.NO_POINTS_WARNING.format(widget="capolyline") in node["warnings"]


@pytest.mark.parametrize(("style", "expected"), [("Solid", "solid"), ("Dash", "dotted"), ("BigDash", "dashed")])
def test_graphics_line_style_follows_qt_pen(tmp_path, style, expected):
    body = _widget("caGraphics", _enum("linestyle", f"caGraphics::{style}"))
    assert _only(_convert(_write(tmp_path, body)))["props"]["lineStyle"] == expected


def test_graphics_outline_does_not_fill(tmp_path):
    body = _widget("caGraphics", _enum("fillstyle", "caGraphics::Outline") + _color("foreground", 1, 2, 3))
    assert _only(_convert(_write(tmp_path, body)))["props"]["fill"] is False


def test_graphics_arc_angles(tmp_path):
    props = _enum("form", "caGraphics::Arc") + _num("startAngle", 30) + _num("spanAngle", 120)
    node = _only(_convert(_write(tmp_path, _widget("caGraphics", props))))
    assert node["props"]["startAngle"] == 30
    assert node["props"]["spanAngle"] == 120


def test_graphics_arc_has_no_place_for_a_dashed_line(tmp_path):
    props = _enum("form", "caGraphics::Arc") + _enum("linestyle", "caGraphics::Dash")
    assert _lower(tmp_path, _widget("caGraphics", props)).dropped_props == ["linestyle"]


def test_graphics_triangle_points_inset_by_half_the_line(tmp_path):
    props = _enum("form", "caGraphics::Triangle") + _num("lineSize", 2)
    node = _only(_convert(_write(tmp_path, _widget("caGraphics", props, _geom(0, 0, 100, 40)))))
    assert node["props"]["points"] == [{"x": 1.0, "y": 39.0}, {"x": 50.0, "y": 1.0}, {"x": 99.0, "y": 39.0}]
    assert node["props"]["closed"] is True


def test_graphics_line_is_horizontal_through_the_centre(tmp_path):
    props = _enum("form", "caGraphics::Line") + _num("lineSize", 2)
    node = _only(_convert(_write(tmp_path, _widget("caGraphics", props, _geom(0, 0, 100, 40)))))
    assert node["props"]["points"] == [{"x": 1.0, "y": 20.0}, {"x": 99.0, "y": 20.0}]
    assert not node["props"].get("arrowStart")
    assert not node["props"].get("arrowEnd")


@pytest.mark.parametrize(("mode", "start"), [("Single", False), ("Double", True)])
def test_graphics_arrow_is_a_line_with_heads(tmp_path, mode, start):
    props = _enum("form", "caGraphics::Arrow") + _enum("arrowMode", f"caGraphics::{mode}") + _num("arrowSize", 8)
    node = _only(_convert(_write(tmp_path, _widget("caGraphics", props, _geom(0, 0, 100, 40)))))
    assert node["type"] == "line"
    assert node["props"]["points"] == [{"x": 0.0, "y": 20.0}, {"x": 100.0, "y": 20.0}]
    assert node["props"]["arrowEnd"] is True
    assert bool(node["props"].get("arrowStart")) is start
    assert _lower(tmp_path, _widget("caGraphics", props, _geom(0, 0, 100, 40))).dropped_props == ["arrowSize"]


def test_graphics_arrow_mode_without_an_arrow_is_dropped_and_listed(tmp_path):
    props = _enum("form", "caGraphics::Rectangle") + _enum("arrowMode", "caGraphics::Double")
    node = _lower(tmp_path, _widget("caGraphics", props))
    assert node.dropped_props == ["arrowMode"]
    assert any("arrowMode" in w for w in node.warnings)


@pytest.mark.parametrize(
    ("form", "type_"),
    [("Rectangle", "rectangle"), ("Circle", "ellipse"), ("Triangle", "polygon"), ("Line", "line"), ("Arrow", "line")],
)
def test_graphics_tilt_becomes_content_rotation(tmp_path, form, type_):
    """cagraphics.cpp rotateObject turns the outline clockwise by tiltAngle inside the box."""
    props = _enum("form", f"caGraphics::{form}") + _double("tiltAngle", 45.0)
    node = _only(_convert(_write(tmp_path, _widget("caGraphics", props))))
    assert node["type"] == type_
    assert node["props"]["contentRotation"] == 45
    assert node.get("warnings", []) == []
    assert node.get("droppedProps", []) == []


@pytest.mark.parametrize(("tilt", "rotation"), [(-90.0, 270), (450.0, 90), (12.5, 12.5)])
def test_graphics_tilt_is_taken_modulo_a_turn(tmp_path, tilt, rotation):
    node = _lower(tmp_path, _widget("caGraphics", _double("tiltAngle", tilt)))
    assert node.qt_props[graphics.CONTENT_ROTATION] == rotation
    assert node.dropped_props == []


@pytest.mark.parametrize("tilt", [0.0, 360.0, -720.0])
def test_graphics_whole_turn_tilt_is_silent(tmp_path, tilt):
    node = _lower(tmp_path, _widget("caGraphics", _double("tiltAngle", tilt)))
    assert graphics.CONTENT_ROTATION not in node.qt_props
    assert node.dropped_props == []
    assert node.warnings == []


def test_graphics_arc_tilt_is_consumed_silently(tmp_path):
    """caQtDM does not turn an arc, so its tilt changes nothing: no field, no warning, not dropped."""
    props = _enum("form", "caGraphics::Arc") + _double("tiltAngle", 30.0)
    node = _lower(tmp_path, _widget("caGraphics", props))
    assert graphics.CONTENT_ROTATION not in node.qt_props
    assert node.dropped_props == []
    assert node.warnings == []
    wire = _only(_convert(_write(tmp_path, _widget("caGraphics", props))))
    assert wire["type"] == "arc" and "contentRotation" not in wire["props"]


def test_graphics_leaves_channel_and_visibility_for_later_steps(tmp_path):
    props = _str("channel", "DEV:A") + _enum("visibility", "caGraphics::StaticV") + _str("toolTip", "tip")
    node = _lower(tmp_path, _widget("caGraphics", props))
    assert node.dropped_props == ["toolTip"]
    assert "channel" not in node.qt_props


# --------------------------------------------------------------------------
# caPolyLine
# --------------------------------------------------------------------------
def test_polyline_points_in_local_pixels(tmp_path):
    props = _str("xyPairs", "0,0;50,20;100,0") + _num("lineSize", 2) + _color("lineColor", 0, 255, 0)
    node = _only(_convert(_write(tmp_path, _widget("caPolyLine", props))))
    assert node["type"] == "line"
    assert node["props"]["points"] == [{"x": 0.0, "y": 0.0}, {"x": 50.0, "y": 20.0}, {"x": 100.0, "y": 0.0}]
    assert node["props"]["lineWidth"] == 2
    assert node["props"]["lineColor"] == "#00ff00"


def test_polyline_polygon_closes_and_fills(tmp_path):
    props = (
        _str("xyPairs", "0,0;10,10;0,10")
        + _enum("polystyle", "caPolyLine::Polygon")
        + _enum("fillstyle", "caPolyLine::Filled")
        + _color("foreground", 9, 9, 9)
    )
    node = _only(_convert(_write(tmp_path, _widget("caPolyLine", props))))
    assert node["type"] == "polygon"
    assert node["props"]["closed"] is True
    assert node["props"]["fill"] is True
    assert node["props"]["fillColor"] == "#090909"


def test_polyline_bad_pair_is_skipped_with_a_warning(tmp_path):
    node = _lower(tmp_path, _widget("caPolyLine", _str("xyPairs", "0,0;oops;5,5")))
    assert node.qt_props["points"] == [{"x": 0.0, "y": 0.0}, {"x": 5.0, "y": 5.0}]
    assert any("'oops'" in w for w in node.warnings)


def test_polyline_open_line_cannot_fill(tmp_path):
    node = _lower(
        tmp_path, _widget("caPolyLine", _str("xyPairs", "0,0;5,5") + _enum("fillstyle", "caPolyLine::Filled"))
    )
    assert node.dropped_props == ["fillstyle"]


# --------------------------------------------------------------------------
# caImage
# --------------------------------------------------------------------------
def test_image_static_file(tmp_path):
    node = _only(_convert(_write(tmp_path, _widget("caImage", _str("filename", "pics/valve.png")))))
    assert node["type"] == "image-view"
    assert node["props"]["src"] == "pics/valve.png"
    assert node.get("warnings", []) == []


def _gif(frames: int, loop: int | None = None) -> bytes:
    """A minimal GIF89a of ``frames`` 1x1 frames, with a NETSCAPE2.0 loop count when given."""
    data = b"GIF89a" + bytes([1, 0, 1, 0, 0x80, 0, 0]) + b"\x00\x00\x00\xff\xff\xff"
    if loop is not None:
        data += b"\x21\xff\x0bNETSCAPE2.0\x03\x01" + loop.to_bytes(2, "little") + b"\x00"
    frame = b"\x21\xf9\x04\x00\x0a\x00\x00\x00" + b"\x2c" + bytes(4) + bytes([1, 0, 1, 0, 0]) + b"\x02\x02\x44\x01\x00"
    return data + frame * frames + b"\x3b"


def _image_body(name: str, filename: str, calc: str | None = None, channel: str | None = None, extra: str = "") -> str:
    props = _str("filename", filename) + _num("delayMilliseconds", 1000)
    if calc is not None:
        props += _str("imageCalc", calc)
    if channel is not None:
        props += _str("channel", channel)
    return _widget("caImage", props + extra, name=name)


# tests.ui: the caImage (V) set (imageCalc A on vacTest) and caImage_24 (imageCalc A on ACM:COUNT:1).
_CALC_IMAGES = [
    ("caImage_29", "hbypass.gif", "vacTest"),
    ("caImage_2", "pu.gif", "vacTest"),
    ("caImage_31", "vbypass.gif", "vacTest"),
    ("caImage_32", "turbo.gif", "vacTest"),
    ("caImage_33", "kryo.gif", "vacTest"),
    ("caImage_34", "pump.gif", "vacTest"),
    ("caImage_3", "hvalve.gif", "vacTest"),
    ("caImage_35", "hvm.gif", "vacTest"),
    ("caImage_10", "vvalve.gif", "vacTest"),
    ("caImage_24", "turbo.gif", "ACM:COUNT:1"),
]


def _formula(wire: dict, pv: str) -> dict:
    assert pv.startswith("formula://"), pv
    return next(f for f in wire["formulas"] if f["name"] == pv[len("formula://") :])


@pytest.mark.parametrize(("name", "filename", "channel"), _CALC_IMAGES)
def test_image_calc_gif_picks_its_frame_by_a_formula_channel(tmp_path, name, filename, channel):
    """imageCalc picks the GIF's frame from the channel (caqtdm_lib.cpp:6544-6591,
    ``setFrame((int)(result + .5))``): it is ``frameChannel``, a formula over channel A. With a
    calc the frame timer never runs, so there is no framePeriodMs."""
    (tmp_path / filename).write_bytes(_gif(5))
    wire = _convert(_write(tmp_path, _image_body(name, filename, "A", channel)))
    node = _only(wire)
    assert node["type"] == "image-view"
    assert node["props"]["src"] == filename
    assert "framePeriodMs" not in node["props"]
    formula = _formula(wire, node["props"]["frameChannel"])
    assert formula["expression"] == "{0}"
    assert formula["bindings"] == {"0": channel}
    assert node.get("warnings", []) == []
    assert node.get("droppedProps", []) == []


def test_image_calc_gif_that_cannot_be_read_gets_the_frame_channel_too(tmp_path):
    """A GIF not found beside the screen may have many frames: the calc is carried."""
    wire = _convert(_write(tmp_path, _image_body("img", "gone.gif", "A", "DEV:STATE")))
    node = _only(wire)
    assert node["type"] == "image-view"
    assert _formula(wire, node["props"]["frameChannel"])["bindings"] == {"0": "DEV:STATE"}


def test_image_calc_slots_are_renumbered_onto_the_channels_that_fill_them(tmp_path):
    """The calc reads A..D; a slot with no channel reads 0, as in caQtDM, and is no binding."""
    extra = _str("channelC", "DEV:C")
    wire = _convert(_write(tmp_path, _image_body("img", "gone.gif", "A+B*2+C", "DEV:A", extra)))
    formula = _formula(wire, _only(wire)["props"]["frameChannel"])
    assert formula["bindings"] == {"0": "DEV:A", "1": "DEV:C"}
    assert formula["expression"] == "{0} + 0 * 2 + {1}"


def test_image_calc_over_a_computed_soft_channel_inlines_its_formula(tmp_path):
    """An operand that is a caCalc's computed value is composed in, as softpv composes caCalcs."""
    calc = (
        f'<widget class="caCalc" name="c">{_geom(0, 0, 0, 0)}{_str("variable", "sum")}'
        f"{_str('calc', 'A+1')}{_str('channel', 'SR:a')}</widget>"
    )
    wire = _convert(_write(tmp_path, calc + _image_body("img", "gone.gif", "A*2", "sum")))
    (node,) = [child for child in wire["root"]["children"] if child["type"] == "image-view"]
    formula = _formula(wire, node["props"]["frameChannel"])
    assert formula["expression"] == "({0} + 1) * 2"
    assert formula["bindings"] == {"0": "SR:a"}


@pytest.mark.parametrize("calc", ["A%2", "J", "%P"])
def test_image_calc_that_cannot_be_carried_shows_the_first_frame(tmp_path, calc):
    """An untranslatable calc gives an image-view with framePeriodMs 0 and a warning naming
    the calc; it is not an IR-field-missing loss."""
    wire = _convert(_write(tmp_path, _image_body("img", "gone.gif", calc, "DEV:STATE")))
    node = _only(wire)
    assert node["type"] == "image-view"
    assert node["props"]["framePeriodMs"] == 0
    assert "frameChannel" not in node["props"]
    (warning,) = node["warnings"]
    assert warning.startswith(f"img: imageCalc {calc!r} cannot be carried (")
    assert "IR field missing" not in warning
    assert wire.get("formulas", []) == []


@pytest.mark.parametrize(
    ("calc", "reason"),
    [
        ("%/^ON$/", "it needs a regex function the Formula Engine does not have"),
        # object_halo.ui caImage_0: a calc holding a macro is not expanded at run time.
        ("A<0.9*$(SPAVAL)", "it holds a macro; calcs are not expanded at run time"),
    ],
)
def test_image_calc_named_gap_is_not_the_fallback(tmp_path, calc, reason):
    """A %/regex/ or macro-bearing imageCalc names its own gap, not the
    untranslatable fallback; the image still shows its first frame."""
    wire = _convert(_write(tmp_path, _image_body("img", "gone.gif", html.escape(calc), "DEV:STATE")))
    node = _only(wire)
    assert node["type"] == "image-view" and "frameChannel" not in node["props"]
    (warning,) = node["warnings"]
    assert warning == graphics.IMAGE_CALC_GAP_WARNING.format(widget="img", calc=calc, reason=reason)
    assert "cannot be carried (" not in warning


def test_image_calc_with_a_shared_function_is_carried(tmp_path):
    """SIN is in the grammar both evaluators share, so the fallback disappears for it."""
    wire = _convert(_write(tmp_path, _image_body("img", "gone.gif", "SIN(A)>0", "DEV:STATE")))
    node = _only(wire)
    assert node["props"]["frameChannel"].startswith("formula://")
    assert not node.get("warnings")


def test_image_calc_image_takes_its_visibility(tmp_path):
    """No longer a placeholder: the visibility step gives the image its visible rule."""
    extra = _enum("visibility", "caImage::IfNotZero")
    node = _only(_convert(_write(tmp_path, _image_body("img", "gone.gif", "A", "DEV:STATE", extra))))
    assert node["type"] == "image-view"
    assert [rule for rule in node.get("rules", []) if rule.get("targetProperty") == "visible"]
    assert node.get("warnings", []) == []


@pytest.mark.parametrize(("filename", "content"), [("valve.png", b"\x89PNG"), ("one.gif", _gif(1))])
def test_image_calc_on_a_one_frame_picture_shows_it(tmp_path, filename, content):
    """caqtdm_lib.cpp:6542-6543: with one frame (``getFrameCount() <= 1``) caQtDM ignores the calc
    and shows the picture, as the image-view does: no loss, no warning."""
    (tmp_path / filename).write_bytes(content)
    node = _only(_convert(_write(tmp_path, _image_body("img", filename, "A", "DEV:STATE"))))
    assert node["type"] == "image-view"
    assert node["props"]["src"] == filename
    assert "frameChannel" not in node["props"] and "framePeriodMs" not in node["props"]
    assert node.get("warnings", []) == []
    assert node.get("droppedProps", []) == []


@pytest.mark.parametrize("loop", [None, 0, 2])
def test_image_gif_cycles_every_delay_milliseconds(tmp_path, loop):
    """Without imageCalc caQtDM cycles the frames every delayMilliseconds (caqtdm_lib.cpp:1779-1783,
    caimage.cpp:119-139), whatever the file's loop count: that is framePeriodMs."""
    (tmp_path / "anim.gif").write_bytes(_gif(4, loop))
    node = _only(_convert(_write(tmp_path, _image_body("img", "anim.gif"))))
    assert node["type"] == "image-view"
    assert node["props"]["framePeriodMs"] == 1000
    assert node.get("warnings", []) == []
    assert node.get("droppedProps", []) == []


def test_image_gif_not_read_cycles_at_the_default_period(tmp_path):
    """caimage.cpp:44: the timer's default period is 500 ms."""
    node = _lower(tmp_path, _widget("caImage", _str("filename", "earth.gif")))
    assert node.qt_props[graphics.FRAME_PERIOD] == 500
    assert node.warnings == []
    assert node.dropped_props == []


def test_image_gif_with_no_delay_shows_the_first_frame(tmp_path):
    """delayMilliseconds 0 starts no timer (caimage.cpp:133-139): caQtDM shows frame 0."""
    (tmp_path / "a.gif").write_bytes(_gif(3, 0))
    body = _widget("caImage", _str("filename", "a.gif") + _num("delayMilliseconds", 0), name="img")
    node = _only(_convert(_write(tmp_path, body)))
    assert node["props"]["framePeriodMs"] == 0
    assert node.get("warnings", []) == []


def test_image_one_frame_gif_without_calc_has_no_period(tmp_path):
    (tmp_path / "still.gif").write_bytes(_gif(1))
    node = _only(_convert(_write(tmp_path, _widget("caImage", _str("filename", "still.gif"), name="img"))))
    assert "framePeriodMs" not in node["props"]
    assert node.get("warnings", []) == []


@pytest.mark.parametrize(("frames", "loop"), [(5, None), (12, 0), (2, 7), (1, None)])
def test_gif_animation_reads_frames_and_loop_count(tmp_path, frames, loop):
    path = tmp_path / "x.gif"
    path.write_bytes(_gif(frames, loop))
    assert graphics.gif_animation(path) == (frames, loop)
    path.write_bytes(b"\x89PNG not a gif")
    assert graphics.gif_animation(path) is None
    assert graphics.gif_animation(tmp_path / "missing.gif") is None


@pytest.mark.parametrize("name", ["https://host/x.png", "C:/x.png", "$(F)"])
def test_image_file_name_must_be_a_file_reference(tmp_path, name):
    node = _lower(tmp_path, _widget("caImage", _str("filename", name)))
    assert "filename" not in node.qt_props
    assert any("is not a file path; dropped" in w for w in node.warnings)


def test_image_macro_file_name_becomes_ir_macro(tmp_path):
    node = _only(_convert(_write(tmp_path, _widget("caImage", _str("filename", "../$(DIR)/a.png")))))
    assert node["props"]["src"] == "../${DIR}/a.png"


def test_image_tilt_becomes_content_rotation(tmp_path):
    """caimage.cpp renderFrame turns the picture clockwise by tiltAngle inside the box."""
    node = _only(_convert(_write(tmp_path, _widget("caImage", _str("filename", "a.png") + _double("tiltAngle", 90.0)))))
    assert node["props"]["contentRotation"] == 90
    assert node.get("droppedProps", []) == []
    assert node.get("warnings", []) == []


# --------------------------------------------------------------------------
# caFrame
# --------------------------------------------------------------------------
def test_frame_is_a_container_with_its_children(tmp_path):
    inner = _widget("caGraphics", "", _geom(5, 5, 20, 20), name="shape")
    body = _widget(
        "caFrame", _str("macro", "A=1") + _enum("frameShape", "QFrame::Box"), _geom(10, 10, 200, 100), "f", inner
    )
    frame = _only(_convert(_write(tmp_path, body)))
    assert frame["type"] == "frame"
    assert frame["props"]["shape"] == "box"
    assert [c["type"] for c in frame["children"]] == ["rectangle"]
    assert _lower(tmp_path, body).dropped_props == []


def test_frame_carries_the_line_width_and_colour(tmp_path):
    """Caframe (tests.ui L2765): Panel / Raised, lineWidth 15, background
    rgb(160,0,164), backgroundMode Outline. caFrame::setBackground (caframe.cpp:40-55) makes the
    background the palette's WindowText (a plain line's colour) and its lighter()/darker() the 3D
    shades. The IR frame carries the width and the edge colour, so nothing is warned."""
    props = (
        _enum("frameShape", "QFrame::Shape::Panel")
        + _enum("frameShadow", "QFrame::Shadow::Raised")
        + _num("lineWidth", 15)
        + _color("background", 160, 0, 164)
        + _enum("backgroundMode", "caFrame::BackgroundMode::Outline")
    )
    body = _widget("caFrame", props, _geom(10, 10, 200, 100), "caframe")
    frame = _only(_convert(_write(tmp_path, body)))
    assert frame["props"] == {"shape": "panel", "shadow": "raised", "lineWidth": 15, "lineColor": "#a000a4"}
    assert frame.get("warnings", []) == []
    assert frame.get("droppedProps", []) == []


def test_frame_keeps_a_translucent_colour(tmp_path):
    """A colour with alpha is carried with its alpha, and not warned."""
    props = (
        _enum("frameShape", "QFrame::Shape::Box")
        + _enum("frameShadow", "QFrame::Shadow::Sunken")
        + '<property name="background"><color alpha="128">'
        + "<red>148</red><green>148</green><blue>148</blue></color></property>"
    )
    frame = _only(_convert(_write(tmp_path, _widget("caFrame", props, _geom(10, 10, 200, 100), "fr"))))
    assert frame["props"]["lineColor"] == "#94949480"
    assert frame.get("warnings", []) == []


def test_frame_filled_background_is_the_frame_background(tmp_path):
    """caframe.cpp:53: ``setAutoFillBackground(backgroundMode == Filled)`` - the background fills. The
    IR frame's backgroundColor carries the fill, so no rectangle child is added. An unset frameShape is
    Qt's NoFrame (stated: the spec's default is panel), so no edge colour is set."""
    props = _color("background", 1, 2, 3) + _enum("backgroundMode", "caFrame::Filled")
    frame = _only(_convert(_write(tmp_path, _widget("caFrame", props, _geom(10, 10, 200, 100), "f"))))
    assert frame["props"] == {"shape": "no-frame", "shadow": "plain", "backgroundColor": "#010203"}
    assert frame.get("children", []) == []
    assert frame.get("warnings", []) == []


def test_frame_default_colour_is_qt_gray(tmp_path):
    """caframe.cpp:32 ``thisBackColor = Qt::gray`` (#a0a0a4) colours the line when the .ui sets none."""
    props = _enum("frameShape", "QFrame::Box") + _num("lineWidth", 1) + _num("midLineWidth", 3)
    frame = _only(_convert(_write(tmp_path, _widget("caFrame", props, _geom(10, 10, 200, 100), "f"))))
    assert graphics.CAFRAME_DEFAULT_BACKGROUND == "#a0a0a4"
    assert frame["props"] == {
        "shape": "box",
        "shadow": "plain",
        "lineWidth": 1,
        "midLineWidth": 3,
        "lineColor": "#a0a0a4",
    }
    assert frame.get("warnings", []) == []


def test_frame_qt_props_helper_omits_unset_values():
    """The shared helper (a plain QFrame uses it too): only what is given, under the frame entry's keys."""
    assert graphics.frame_qt_props() == {}
    assert graphics.frame_qt_props(shape="QFrame::Panel", line_width="3", background="#aafafa") == {
        "frameShape": "QFrame::Panel",
        graphics.FRAME_LINE_WIDTH: 3,
        graphics.FRAME_BACKGROUND: "#aafafa",
    }


def test_frame_macro_reaches_a_caqtdm_grandchild_channel(tmp_path, monkeypatch):
    """caFrame > QFrame > caLineEdit: the frame's macro is in the grandchild's channel address."""

    def readout(widget: CaWidget, ctx: Context) -> SourceNode:
        warnings: list[str] = []
        address = ctx.channel(widget.props.get("channel", ""), warnings)
        return SourceNode(
            qt_class="PyDMLabel",
            registry_id="pv-label",
            qt_props={"channel": address},
            geometry=widget.geometry or (0, 0, 0, 0),
            raw_class=widget.cls,
            warnings=warnings,
        )

    monkeypatch.setitem(text.LOWERERS, "caLineEdit", readout)
    grandchild = _widget("caLineEdit", _str("channel", "$(P):CURRENT"), _geom(2, 2, 60, 20), "readout")
    middle = f'<widget class="QFrame" name="mid">{_geom(5, 5, 100, 50)}{grandchild}</widget>'
    body = _widget("caFrame", _str("macro", "P=SR01"), _geom(10, 10, 200, 100), "f", middle)
    wire = _convert(_write(tmp_path, body))
    frame = _only(wire)
    assert frame["type"] == "frame"
    (mid,) = frame["children"]
    (label,) = mid["children"]
    assert label["type"] == "pv-label"
    assert label["props"]["pv"] == "SR01:CURRENT"
    assert [m["name"] for m in wire.get("macros", [])] == []


# --------------------------------------------------------------------------
# caDoubleTabWidget
# --------------------------------------------------------------------------
def _page(name: str) -> str:
    return f'<widget class="QWidget" name="{name}"/>'


def test_double_tabs_combine_both_bars(tmp_path):
    props = _str("itemsHorizontal", "A;B") + _str("itemsVertical", "one;two")
    pages = "".join(_page(f"p{i}") for i in range(4))
    body = _widget("caDoubleTabWidget", props, _geom(0, 0, 300, 200), "tabs", pages)
    node = _only(_convert(_write(tmp_path, body)))
    assert node["type"] == "tabs"
    assert node["props"]["tabs"] == ["one / A", "one / B", "two / A", "two / B"]
    assert len(node["children"]) == 4
    assert any("one tab bar" in w for w in node.get("warnings", []))


def _grid_pages(rows: int, columns: int) -> str:
    return "".join(_page(f"Page_{r}_{c}") for r in range(rows) for c in range(columns))


def test_double_tabs_on_a_dense_grid_draw_two_bars(tmp_path):
    """cadoubletabwidget.cpp:59-62 draws a column bar and a row bar: ``pageGrid.rowBar``. The IR titles column c
    by page (0, c) and row r by page (r, 0), so those pages carry the item their tab shows."""
    props = _str("itemsHorizontal", "a;b;c") + _str("itemsVertical", "  0  ;  1  ")
    body = _widget("caDoubleTabWidget", props, _geom(0, 0, 300, 200), "tabs", _grid_pages(2, 3))
    node = _only(_convert(_write(tmp_path, body)))
    assert node["props"]["pageGrid"] == {"columns": 3, "rowBar": True, "rowTitles": ["  0  ", "  1  "]}
    assert node["props"]["tabs"] == ["a", "b", "c", "1", "1 / b", "1 / c"]
    assert node.get("warnings", []) == []
    assert not hasattr(graphics, "ROW_TITLE_WARNING")
    validate_screen_json(_convert(_write(tmp_path, body)))


def test_double_tabs_row_titles_cover_every_row(tmp_path):
    """One title per grid row; a row past itemsVertical's end gets an empty title, as caQtDM's tab would."""
    props = _str("itemsHorizontal", "a;b") + _str("itemsVertical", "x;$(R)")
    body = _widget("caDoubleTabWidget", props, _geom(0, 0, 300, 200), "tabs", _grid_pages(3, 2))
    node = _only(_convert(_write(tmp_path, body)))
    assert node["props"]["pageGrid"]["rowTitles"] == ["x", "${R}", ""]


def test_double_tabs_row_title_is_silent_when_the_first_items_agree(tmp_path):
    props = _str("itemsHorizontal", "Main;Expert") + _str("itemsVertical", "Main;Linac")
    body = _widget("caDoubleTabWidget", props, _geom(0, 0, 300, 200), "tabs", _grid_pages(2, 2))
    node = _only(_convert(_write(tmp_path, body)))
    assert node["props"]["pageGrid"]["rowBar"] is True
    assert node["props"]["pageGrid"]["rowTitles"] == ["Main", "Linac"]
    assert node["props"]["tabs"] == ["Main", "Expert", "Linac", "Linac / Expert"]
    assert node.get("warnings", []) == []


@pytest.mark.parametrize("items", [_str("itemsHorizontal", "A;B"), _str("itemsVertical", "one;two"), ""])
def test_double_tabs_with_one_item_list_keep_one_bar(tmp_path, items):
    body = _widget("caDoubleTabWidget", items, _geom(0, 0, 300, 200), "tabs", _grid_pages(1, 2))
    node = _only(_convert(_write(tmp_path, body)))
    assert node["props"]["pageGrid"] == {"columns": 2}


def test_double_tabs_pages_sit_right_of_the_row_bar(tmp_path):
    """On two bars the page lies in caQtDM's grid layout (cadoubletabwidget.cpp:59-63): 9 px margins, 6 px
    spacing, inside the body's 1 px panel line, right of the row bar, below the column bar and above the
    22 px index line."""
    props = _str("itemsHorizontal", "a;b") + _str("itemsVertical", "row;longer row")
    path = _write(tmp_path, _widget("caDoubleTabWidget", props, _geom(0, 0, 300, 200), "tabs", _grid_pages(2, 2)))
    (tabs,) = parse_caqtdm_ui(path).root.children
    bar = parser.row_bar_width(tabs.props, ["row", "longer row"])
    assert 4 < bar < 300
    left = 9 + bar + 6 + 1
    top = 9 + parser.VIEWER_TAB_BAND + 6 + 1
    assert {page.geometry for page in tabs.children} == {(left, top, 300 - left - 10, 200 - top - 1 - 6 - 22 - 9)}


def test_double_tabs_row_bar_is_sized_by_the_row_titles(tmp_path):
    """The row bar shows itemsVertical, the first row included (pageGrid.rowTitles), so its width is that of
    the longest row title, never of the first column's name."""
    props = _str("itemsHorizontal", "a much longer column name;b") + _str("itemsVertical", "r0;r1")
    path = _write(tmp_path, _widget("caDoubleTabWidget", props, _geom(0, 0, 400, 200), "tabs", _grid_pages(2, 2)))
    (tabs,) = parse_caqtdm_ui(path).root.children
    assert parser.double_tab_row_titles(tabs.props, [p.name for p in tabs.children]) == ["r0", "r1"]
    left = 9 + parser.row_bar_width(tabs.props, ["r0", "r1"]) + 6 + 1
    assert {page.geometry[0] for page in tabs.children} == {left}


def test_double_tabs_row_titles_keep_their_spaces_and_size_the_bar(tmp_path):
    """caQtDM splits itemsVertical on ";" without trimming (cadoubletabwidget.h:90) and gives each row button its
    item as text, left-aligned (cadoubletabwidget.cpp:294, :415): the spaces are drawn and widen the button, so
    the row titles keep them and the page lies right of a bar that wide."""
    props = _str("itemsHorizontal", "a;b;c") + _str("itemsVertical", "  0  ;  1  ;  2  ")
    body = _widget("caDoubleTabWidget", props, _geom(0, 0, 250, 250), "tabs", _grid_pages(3, 3))
    path = _write(tmp_path, body)
    (tabs,) = parse_caqtdm_ui(path).root.children
    titles = ["  0  ", "  1  ", "  2  "]
    assert parser.double_tab_row_titles(tabs.props, [p.name for p in tabs.children]) == titles
    bar = parser.row_bar_width(tabs.props, titles)
    assert bar > parser.row_bar_width(tabs.props, ["0", "1", "2"])
    assert {page.geometry[0] for page in tabs.children} == {9 + bar + 6 + 1}
    node = _only(_convert(path))
    assert node["props"]["pageGrid"]["rowTitles"] == titles


def test_double_tabs_pages_of_one_bar_keep_the_full_width(tmp_path):
    path = _write(
        tmp_path,
        _widget("caDoubleTabWidget", _str("itemsHorizontal", "a;b"), _geom(0, 0, 300, 200), "tabs", _grid_pages(1, 2)),
    )
    (tabs,) = parse_caqtdm_ui(path).root.children
    assert {page.geometry for page in tabs.children} == {(0, parser.VIEWER_TAB_BAND, 300, 170)}


def test_double_tabs_one_bar_keeps_its_names(tmp_path):
    body = _widget("caDoubleTabWidget", _str("itemsHorizontal", "A;B;C"), _geom(0, 0, 300, 200), "tabs", _page("p0"))
    node = _only(_convert(_write(tmp_path, body)))
    assert node["props"]["tabs"] == ["A"]


def test_double_tabs_unnamed_pages_are_numbered(tmp_path):
    pages = "".join(_page(f"p{i}") for i in range(2))
    body = _widget("caDoubleTabWidget", "", _geom(0, 0, 300, 200), "tabs", pages)
    assert _only(_convert(_write(tmp_path, body)))["props"]["tabs"] == ["Tab 1", "Tab 2"]
