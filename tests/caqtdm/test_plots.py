"""caQtDM plots -> Screen IR (inventory table).

caStripPlot: up to seven ``;``-separated channels (castripplot.h:86-161), period and units
(Millisecond, Second, Minute) as the time span, per-curve colour and Style (FillUnder as fill), and per
axis end ``minSource``/``maxSource`` from YaxisScalingMin_N/Max_N (Channel when silent) with
YaxisLimitsMin_N/Max_N (0..100 when silent) as the stated values. caCartesianPlot: up to six curves
(cacartesianplot.h:173), ``channels_N`` ``"X;Y"``, ``"X"`` or ``";Y"`` (lib:3158-3407), always an
xy-plot, Style_N, symbol_N and color_N as caQtDM draws them, X/YaxisLimits ``"min;max"`` with
exactly two numbers applied only with User scaling (cacartesianplot.cpp:958-971). Both carry
caQtDM's colours, grid and legend, their class defaults included. caCartesianPlot's trigger,
erase and count channels, its count, plot mode and axis group, and caStripPlot's XaxisEnabled are carried; the
forms the target cannot hold (a count that is one macro reference, a negative group, a strip plot's group) warn.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.caqtdm.ir_adapter import Context, caqtdm_file_to_ir
from pydmconverter.caqtdm.parser import CaWidget, parse_caqtdm_ui
from pydmconverter.caqtdm.widgets import plots
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.ir.source import SourceNode
from tests.caqtdm.ui_xml import (
    boolean as _bool,
    color as _color,
    double as _double,
    enum as _enum,
    geom as _geom,
    number as _number_prop,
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


def _widget(cls: str, props: str, name: str = "w") -> str:
    return f'<widget class="{cls}" name="{name}">{_geom(10, 20, 300, 200)}{props}</widget>'


def _only(tmp_path: Path, body: str) -> dict:
    wire = to_wire_dict(caqtdm_file_to_ir(_write(tmp_path, body)))
    assert validate_screen_json(wire) == []
    (child,) = wire["root"]["children"]
    return child


def _lower(tmp_path: Path, body: str) -> SourceNode:
    """Lower the screen's first widget directly, to see the SourceNode (dropped_props, warnings)."""
    screen = parse_caqtdm_ui(_write(tmp_path, body))
    widget: CaWidget = screen.root.children[0]
    node = plots.LOWERERS[widget.cls](widget, Context(screen=screen))
    assert node is not None
    return node


def _strip(tmp_path: Path, props: str) -> dict:
    return _only(tmp_path, _widget("caStripPlot", props))


def _cartesian(tmp_path: Path, props: str) -> dict:
    return _only(tmp_path, _widget("caCartesianPlot", props))


# --------------------------------------------------------------------------
# caStripPlot
# --------------------------------------------------------------------------
def test_strip_becomes_strip_chart_with_geometry_and_channels(tmp_path):
    node = _strip(tmp_path, _str("channels", "PV:A;PV:B"))
    assert node["type"] == "strip-chart"
    assert (node["geometry"]["x"], node["geometry"]["y"]) == (10, 20)
    assert [t["pv"] for t in node["props"]["traces"]] == ["PV:A", "PV:B"]
    assert [t["name"] for t in node["props"]["traces"]] == ["PV:A", "PV:B"]
    assert [t["axis"] for t in node["props"]["traces"]] == [0, 1]


def test_strip_skips_empty_channel_entries(tmp_path):
    node = _strip(tmp_path, _str("channels", " PV:A ;;PV:B;"))
    assert [t["pv"] for t in node["props"]["traces"]] == ["PV:A", "PV:B"]


def test_strip_carries_at_most_seven_channels(tmp_path):
    channels = ";".join(f"PV:{i}" for i in range(1, 10))
    node = _lower(tmp_path, _widget("caStripPlot", _str("channels", channels)))
    assert [t["pv"] for t in node.qt_props["traces"]] == [f"PV:{i}" for i in range(1, 8)]
    assert any("PV:8, PV:9 not carried" in w for w in node.warnings)


def test_strip_macro_channel_is_normalised(tmp_path):
    node = _strip(tmp_path, _str("channels", "$(P):A"))
    assert node["props"]["traces"][0]["pv"] == "${P}:A"


@pytest.mark.parametrize(
    ("period", "units", "seconds"),
    [(30.0, "Second", 30.0), (2.0, "Minute", 120.0), (500.0, "Millisecond", 0.5)],
)
def test_strip_period_and_units_give_the_time_span(tmp_path, period, units, seconds):
    props = _str("channels", "PV:A") + _double("period", period) + _enum("units", f"caStripPlot::{units}")
    assert _strip(tmp_path, props)["props"]["timeRange"] == pytest.approx(seconds)


def test_strip_default_time_span_is_sixty_seconds(tmp_path):
    assert _strip(tmp_path, _str("channels", "PV:A"))["props"]["timeRange"] == 60.0


def test_strip_non_positive_period_warns_and_shows_sixty_seconds(tmp_path):
    node = _lower(tmp_path, _widget("caStripPlot", _str("channels", "PV:A") + _double("period", 0.0)))
    assert node.qt_props["timeRange"] == 60.0
    assert any("not a positive time span" in w for w in node.warnings)


def test_strip_curve_colour_and_style(tmp_path):
    """castripplot.h curvStyle {Lines, FillUnder}: FillUnder fills under the curve, carried as fill."""
    props = (
        _str("channels", "PV:A;PV:B;PV:C")
        + _color("color_1", 255, 0, 0)
        + _enum("Style_1", "caStripPlot::Lines")
        + _enum("Style_2", "caStripPlot::FillUnder")
    )
    node = _lower(tmp_path, _widget("caStripPlot", props))
    first, second, third = node.qt_props["traces"]
    assert first["color"] == "#ff0000"
    # castripplot.cpp:174-180: a curve without color_N is caQtDM's colour for its index (red, yellow).
    assert (second["color"], third["color"]) == ("#ff0000", "#ffff00")
    assert [t["traceType"] for t in (first, second, third)] == ["line", "fill", "line"]
    assert not any("Style" in w for w in node.warnings)
    assert "Style_2" not in node.dropped_props
    assert not hasattr(plots, "STRIP_STYLE_WARNING")


def test_strip_user_limits_per_curve(tmp_path):
    """User ends are stated; equal stated limits are carried as they are, and the viewer falls back to 0..10 on
    the resulting range as caQtDM does (caqtdm_lib.cpp:6486-6495), not the converter."""
    props = (
        _str("channels", "PV:A;PV:B")
        + _enum("YaxisScalingMin_1", "caStripPlot::User")
        + _enum("YaxisScalingMax_1", "caStripPlot::User")
        + _double("YaxisLimitsMin_1", -5.0)
        + _double("YaxisLimitsMax_1", 5.0)
        + _enum("YaxisScalingMin_2", "caStripPlot::User")
        + _enum("YaxisScalingMax_2", "caStripPlot::User")
        + _double("YaxisLimitsMin_2", 3.0)
        + _double("YaxisLimitsMax_2", 3.0)
    )
    node = _lower(tmp_path, _widget("caStripPlot", props))
    first, second = node.qt_props["yAxes"]
    assert (first["minimum"], first["maximum"], first["autoscale"]) == (-5.0, 5.0, False)
    assert (second["minimum"], second["maximum"], second["autoscale"]) == (3.0, 3.0, False)
    assert [(a["minSource"], a["maxSource"]) for a in (first, second)] == [("stated", "stated")] * 2
    assert first["visible"] is True and second["visible"] is False
    assert not any("from the channel" in w for w in node.warnings)
    assert node.dropped_props == []


def test_strip_channel_scaling_is_a_channel_end_without_a_warning(tmp_path):
    """A silent YaxisScalingMin_N/Max_N is caQtDM's Channel: each end is the channel's display limit; the stated
    values are caQtDM's 0..100 (castripplot.cpp:158-159), shown until the channel connects."""
    node = _lower(tmp_path, _widget("caStripPlot", _str("channels", "PV:A")))
    (axis,) = node.qt_props["yAxes"]
    assert axis["autoscale"] is False
    assert (axis["minSource"], axis["maxSource"]) == ("channel", "channel")
    assert (axis["minimum"], axis["maximum"]) == (0.0, 100.0)
    assert not any("from the channel" in w for w in node.warnings)


def test_strip_mixed_axis_ends(tmp_path):
    """he_overview.ui axis 4: one end from the channel, the other stated; each end is its own."""
    props = (
        _str("channels", "PV:A;PV:B")
        + _enum("YaxisScalingMin_2", "caStripPlot::User")
        + _double("YaxisLimitsMin_2", -1.0)
        + _enum("YaxisScalingMax_1", "caStripPlot::User")
        + _double("YaxisLimitsMax_1", 7.0)
    )
    first, second = _strip(tmp_path, props)["props"]["yAxes"]
    assert (first["minSource"], first["maxSource"], first["minimum"], first["maximum"]) == ("channel", "stated", 0, 7)
    assert (second["minSource"], second["maxSource"], second["minimum"], second["maximum"]) == (
        "stated",
        "channel",
        -1,
        100,
    )


def test_strip_autoscale_mode_autoscales_without_warning(tmp_path):
    props = _str("channels", "PV:A") + _enum("YAxisScaling", "caStripPlot::autoScale")
    node = _lower(tmp_path, _widget("caStripPlot", props))
    assert node.qt_props["yAxes"][0]["autoscale"] is True
    assert not any("from the channel" in w for w in node.warnings)


def test_strip_title_legend_grid_colours_and_log(tmp_path):
    props = (
        _str("channels", "PV:A")
        + _str("Title", "Beam $(S)")
        + _str("TitleY", "mA")
        + _bool("LegendEnabled", False)
        + _bool("Grid", True)
        + _enum("YAxisType", "caStripPlot::log10")
        + _color("Foreground", 0, 0, 0)
        + _color("Background", 255, 255, 255)
    )
    p = _strip(tmp_path, props)["props"]
    assert p["title"] == "Beam ${S}"
    assert p["yAxes"][0]["title"] == "mA"
    assert p["yAxes"][0]["logScale"] is True
    assert p["showLegend"] is False
    assert p["showGrid"] is True
    assert (p["foregroundColor"], p["backgroundColor"]) == ("#000000", "#ffffff")


def test_strip_uncarried_props_are_dropped_and_listed(tmp_path):
    props = (
        _str("channels", "PV:A")
        + _enum("refreshRate", "caStripPlot::High")
        + _enum("XaxisType", "caStripPlot::TimeScale")
        + _str("TitleX", "time")
    )
    node = _lower(tmp_path, _widget("caStripPlot", props))
    # XaxisType is carried as timeAxis.
    assert node.dropped_props == ["refreshRate"]


def test_strip_caqtdm_spellings_carry_grid_and_colours(tmp_path):
    """caQtDM spells them foreground / background / grid (castripplot.h:165-169).
    caStripPlot_1 (tests.ui L19573): foreground #dadada, background white, scaleColor black.
    castripplot.cpp:1451-1478: background is the canvas, scaleColor the ticks, labels and titles,
    foreground the band around the canvas behind the scales. So the chart's background is white,
    its text black and its surround the band's #dadada, with no warning about the band."""
    props = (
        _str("channels", "PV:A")
        + _bool("grid", True)
        + _color("foreground", 218, 218, 218)
        + _color("background", 255, 255, 255)
        + _color("scaleColor", 0, 0, 0)
    )
    node = _strip(tmp_path, props)
    p = node["props"]
    assert p["showGrid"] is True and p["yAxes"][0]["grid"] is True
    assert (p["foregroundColor"], p["backgroundColor"]) == ("#000000", "#ffffff")
    assert p["surroundColor"] == "#dadada"
    assert not [w for w in node.get("warnings", []) if "foreground" in w or "band" in w]


def test_strip_default_colours_are_caqtdm_black_canvas(tmp_path):
    """castripplot.cpp:168-172: background (the canvas) black, scaleColor black, foreground
    (133,190,232), gridColor gray. With none set, the chart is black, not transparent, its surround is caQtDM's
    default band colour and its grid gray."""
    p = _strip(tmp_path, _str("channels", "PV:A"))
    assert (p["props"]["backgroundColor"], p["props"]["foregroundColor"]) == ("#000000", "#000000")
    assert p["props"]["surroundColor"] == "#85bee8"
    assert p["props"]["gridColor"] == "#a0a0a4"
    assert not [w for w in p.get("warnings", []) if "#85bee8" in w]


def test_strip_grid_colour(tmp_path):
    props = _str("channels", "PV:A") + _color("gridColor", 1, 2, 3)
    node = _lower(tmp_path, _widget("caStripPlot", props))
    assert node.qt_props["caGridColor"] == "#010203"
    assert "gridColor" not in node.dropped_props


def test_strip_silent_ui_carries_caqtdm_class_defaults(tmp_path):
    """castripplot.cpp:158-159, 171-172, 184: a .ui that sets none of them gets caQtDM's legend on, grid on in
    gray, channel ends with 0..100 stated, and a linear axis."""
    p = _strip(tmp_path, _str("channels", "PV:A"))["props"]
    assert p["showLegend"] is True
    assert p["showGrid"] is True and p["gridColor"] == "#a0a0a4"
    (axis,) = p["yAxes"]
    assert axis["grid"] is True and axis["logScale"] is False and axis["autoscale"] is False
    assert (axis["minSource"], axis["maxSource"], axis["minimum"], axis["maximum"]) == ("channel", "channel", 0, 100)
    assert "xTitle" not in p
    # A TimeScale axis cut into caQtDM's 6 ticks (castripplot.cpp:77, 80).
    assert (p["timeAxis"], p["xTicks"]) == ("clock", 6) and "elapsedUnit" not in p


def test_strip_foreground_becomes_the_surround_colour(tmp_path):
    """caStripPlot foreground paints the band where the scales and titles sit
    (setForeground -> setPalette(QPalette(c)), castripplot.cpp:1458-1463). castripplot_2
    (signals_1, w-044): black canvas and black scale text on a (133,190,232) band, which the
    strip chart now carries as surroundColor, so the scale text stays readable."""
    props = _str("channels", "PV:A") + _color("foreground", 133, 190, 232)
    p = _strip(tmp_path, props)
    assert p["props"]["surroundColor"] == "#85bee8"
    assert p["props"]["backgroundColor"] == "#000000"
    assert not [w for w in p.get("warnings", []) if "foreground" in w]
    assert not hasattr(plots, "STRIP_BAND_WARNING")
    assert not hasattr(plots, "STRIP_BAND_UNREADABLE")
    assert "STRIP_BAND_WARNING" not in plots.__all__


def test_strip_lowered_node_carries_surround_qt_prop(tmp_path):
    props = _str("channels", "PV:A") + _color("Foreground", 1, 2, 3)
    node = _lower(tmp_path, _widget("caStripPlot", props))
    assert node.qt_props["caSurroundColor"] == "#010203"
    assert "Foreground" not in node.dropped_props


def test_strip_x_title_is_the_time_axis_title(tmp_path):
    """caStripPlot_1 (tests.ui L19573) TitleX "[time]" titles the time axis."""
    node = _strip(tmp_path, _str("channels", "PV:A") + _str("TitleX", "[time] $(U)"))
    assert node["props"]["xTitle"] == "[time] ${U}"
    assert not any("TitleX" in w for w in node.get("warnings", []))
    assert not hasattr(plots, "LOOK_WARNING")


def test_strip_trace_name_drops_the_json_monitor_suffix(tmp_path):
    entry = 'ACM:COUNT:1.{"caqtdm_monitor":{"maxdisplayrate":20}}'
    node = _lower(tmp_path, _widget("caStripPlot", _str("channels", entry.replace('"', "&quot;"))))
    (trace,) = node.qt_props["traces"]
    assert trace["name"] == "ACM:COUNT:1"


def test_strip_without_channels_is_schema_valid(tmp_path):
    node = _strip(tmp_path, "")
    assert node["props"].get("traces", []) == []  # an empty list is not emitted


# --------------------------------------------------------------------------
# caCartesianPlot: channel forms and target choice
# --------------------------------------------------------------------------
def test_cartesian_x_and_y_becomes_xy_plot(tmp_path):
    node = _cartesian(tmp_path, _str("channels_1", "PV:X;PV:Y"))
    assert node["type"] == "xy-plot"
    (curve,) = node["props"]["curves"]
    assert (curve["x_channel"], curve["y_channel"], curve["name"]) == ("PV:X", "PV:Y", "PV:X / PV:Y")


def test_cartesian_curves_on_one_y_keep_one_legend_entry_each(tmp_path):
    """caCartesianPlot_0: two curves on one Y channel. caQtDM's legend entry is "X / Y"
    (updateLegendsPV, cacartesianplot.cpp:198-216), so the two names differ and the legend
    shows two entries."""
    props = _str("channels_1", "PV:X;PV:Y") + _str("channels_2", "PV:X2;PV:Y") + _bool("LegendEnabled", True)
    node = _cartesian(tmp_path, props)
    assert [c["name"] for c in node["props"]["curves"]] == ["PV:X / PV:Y", "PV:X2 / PV:Y"]
    assert node["props"]["showLegend"] is True


def test_cartesian_one_sided_curves_keep_caqtdm_legend_text(tmp_path):
    """setPV splits ";Y" into ["", "Y"] (cacartesianplot.h:410) and updateLegendsPV writes the two entries joined by
    " / " (cacartesianplot.cpp:207-212): a Y-only curve's legend reads " / Y", an X-only one's "X / "."""
    props = _str("channels_1", ";fxy1") + _str("channels_2", "PV:X;")
    assert [c["name"] for c in _cartesian(tmp_path, props)["props"]["curves"]] == [" / fxy1", "PV:X / "]


def test_cartesian_y_only_becomes_an_xy_plot_against_the_index(tmp_path):
    """One cartesian plot: a plot whose curves name only Y is an xy-plot; a curve keeps no x_channel and
    plots against its index."""
    node = _cartesian(tmp_path, _str("channels_1", ";PV:WAVE") + _str("channels_2", ";PV:WAVE2"))
    assert node["type"] == "xy-plot"
    assert [c["y_channel"] for c in node["props"]["curves"]] == ["PV:WAVE", "PV:WAVE2"]
    assert all("x_channel" not in c for c in node["props"]["curves"])
    assert "xAxis" in node["props"]


def test_cartesian_x_only_is_an_x_channel_with_a_warning(tmp_path):
    node = _lower(tmp_path, _widget("caCartesianPlot", _str("channels_1", "PV:X")))
    assert node.registry_id == "xy-plot"
    (curve,) = node.qt_props["curves"]
    assert curve["x_channel"] == "PV:X" and "y_channel" not in curve
    assert any("plots X 'PV:X' against its index" in w for w in node.warnings)


def test_cartesian_x_with_trailing_separator_is_x_only(tmp_path):
    node = _lower(tmp_path, _widget("caCartesianPlot", _str("channels_1", "PV:X;")))
    (curve,) = node.qt_props["curves"]
    assert curve["x_channel"] == "PV:X" and "y_channel" not in curve


def test_cartesian_more_than_two_entries_uses_the_first_two(tmp_path):
    node = _lower(tmp_path, _widget("caCartesianPlot", _str("channels_1", "PV:X;PV:Y;PV:Z")))
    (curve,) = node.qt_props["curves"]
    assert (curve["x_channel"], curve["y_channel"]) == ("PV:X", "PV:Y")
    assert any("more than two entries" in w for w in node.warnings)


def test_cartesian_reads_six_curves_and_skips_empty_ones(tmp_path):
    props = "".join(_str(f"channels_{i}", f";PV:{i}") for i in (1, 3, 6)) + _str("channels_2", ";")
    node = _cartesian(tmp_path, props)
    assert [c["y_channel"] for c in node["props"]["curves"]] == ["PV:1", "PV:3", "PV:6"]


def test_cartesian_mixed_forms_choose_xy_plot(tmp_path):
    node = _cartesian(tmp_path, _str("channels_1", ";PV:W") + _str("channels_2", "PV:X;PV:Y"))
    assert node["type"] == "xy-plot"


# --------------------------------------------------------------------------
# caCartesianPlot: curve appearance
# --------------------------------------------------------------------------
def test_cartesian_curve_colour_style_and_symbol(tmp_path):
    """Rect draws an ellipse in caQtDM (myMarker, cacartesianplot.cpp:704-705), so it is carried as a circle. At
    200 px high the thick pen is qRound(200/70) = 3 px and the symbol qRound(200/50) = 4 px."""
    props = (
        _str("channels_1", "PV:X;PV:Y")
        + _color("color_1", 0, 128, 255)
        + _enum("Style_1", "caCartesianPlot::Lines")
        + _enum("symbol_1", "caCartesianPlot::Rect")
    )
    (curve,) = _cartesian(tmp_path, props)["props"]["curves"]
    assert curve["color"] == "#0080ff"
    assert (curve["traceType"], curve["lineWidth"]) == ("line", 3)
    assert (curve["symbol"], curve["symbolSize"]) == ("circle", 4)


def test_strip_curves_without_a_colour_take_caqtdm_defaults(tmp_path):
    """castripplot.cpp:174-180: white, red, yellow, cyan, magenta, green, blue by index."""
    node = _lower(tmp_path, _widget("caStripPlot", _str("channels", ";".join(f"PV:{i}" for i in range(7)))))
    assert [t["color"] for t in node.qt_props["traces"]] == list(plots.STRIP_CURVE_COLOURS)
    assert plots.STRIP_CURVE_COLOURS == ("#ffffff", "#ff0000", "#ffff00", "#00ffff", "#ff00ff", "#00ff00", "#0000ff")


def test_cartesian_curves_without_a_colour_take_caqtdm_defaults(tmp_path):
    """cacartesianplot.cpp:150-155: white, red, yellow, blue, green, magenta by curve index; a stated colour wins."""
    props = "".join(_str(f"channels_{i}", f"PV:X{i};PV:Y{i}") for i in range(1, 7)) + _color("color_3", 1, 2, 3)
    curves = _cartesian(tmp_path, props)["props"]["curves"]
    assert [c["color"] for c in curves] == ["#ffffff", "#ff0000", "#010203", "#0000ff", "#00ff00", "#ff00ff"]
    (only,) = _cartesian(tmp_path, _str("channels_4", "PV:X;PV:Y"))["props"]["curves"]
    assert only["color"] == "#0000ff"  # the colour of curve 4, not of the first curve drawn


@pytest.mark.parametrize(
    ("style", "trace_type", "width"),
    [
        ("Lines", "line", 3),
        ("ThinLines", "line", 1),
        ("Sticks", "sticks", 3),
        ("HorSticks", "horizontalSticks", 3),
        ("Steps", "step", 3),
        ("FillUnder", "fill", 2),
        ("NoCurve", "none", 3),
        ("Bogus", "line", 3),
    ],
)
def test_cartesian_styles(tmp_path, style, trace_type, width):
    """cacartesianplot.cpp:738-759, 808-858: each Style as its traceType with caQtDM's pen width at the .ui
    height (200 px): thick max(2, qRound(200/70)) = 3, ThinLines 1 px, FillUnder's outline 2 px; any other value
    draws Lines. A curve without a symbol has none and no symbolSize."""
    props = _str("channels_1", "PV:X;PV:Y") + _enum("Style_1", f"caCartesianPlot::{style}")
    node = _lower(tmp_path, _widget("caCartesianPlot", props))
    (curve,) = node.qt_props["curves"]
    assert (curve["traceType"], curve["lineWidth"], curve["symbol"]) == (trace_type, width, "none")
    assert "symbolSize" not in curve
    assert node.warnings == []
    assert "Style_1" not in node.dropped_props


@pytest.mark.parametrize(("style", "size"), [("Dots", 1), ("FatDots", 3)])
def test_cartesian_point_styles_draw_square_dots(tmp_path, style, size):
    """Dots draws a 1 px point, FatDots a square dot of the thick pen's width (default square cap)."""
    props = _str("channels_1", "PV:X;PV:Y") + _enum("Style_1", f"caCartesianPlot::{style}")
    (curve,) = _cartesian(tmp_path, props)["props"]["curves"]
    assert (curve["traceType"], curve["symbol"], curve["symbolSize"], curve["lineWidth"]) == (
        "none",
        "square",
        size,
        size,
    )


def test_cartesian_point_style_keeps_its_own_symbol(tmp_path):
    props = (
        _str("channels_1", "PV:X;PV:Y")
        + _enum("Style_1", "caCartesianPlot::FatDots")
        + _enum("symbol_1", "caCartesianPlot::Diamond")
    )
    (curve,) = _cartesian(tmp_path, props)["props"]["curves"]
    assert (curve["traceType"], curve["symbol"], curve["symbolSize"]) == ("none", "diamond", 4)


@pytest.mark.parametrize(
    ("symbol", "name"),
    [
        ("NoSymbol", "none"),
        ("Ellipse", "circle"),
        ("Rect", "circle"),
        ("Diamond", "diamond"),
        ("Triangle", "triangle"),
        ("DTriangle", "triangleDown"),
        ("UTriangle", "triangle"),
        ("LTriangle", "triangleLeft"),
        ("RTriangle", "triangleRight"),
        ("Cross", "cross"),
        ("XCross", "x"),
        ("HLine", "hline"),
        ("VLine", "vline"),
        ("Star1", "star1"),
        ("Star2", "star2"),
        ("Hexagon", "hexagon"),
        ("Bogus", "none"),
    ],
)
def test_cartesian_symbols(tmp_path, symbol, name):
    """myMarker (cacartesianplot.cpp:698-736): every symbol as the shape caQtDM draws; unknown is NoSymbol."""
    props = _str("channels_1", "PV:X;PV:Y") + _enum("symbol_1", f"caCartesianPlot::{symbol}")
    node = _lower(tmp_path, _widget("caCartesianPlot", props))
    (curve,) = node.qt_props["curves"]
    assert curve["symbol"] == name
    assert ("symbolSize" in curve) == (name != "none")
    assert node.warnings == []


def test_cartesian_sizes_follow_height_and_resize_factor(tmp_path):
    """setColor / setSymbol (cacartesianplot.cpp:825-826, 885): the pen and symbol grow with the height times
    symbolResizeFactor, never below 2; qRound rounds halves up."""
    body = (
        '<widget class="caCartesianPlot" name="w">'
        + _geom(0, 0, 300, 350)
        + _str("channels_1", "PV:X;PV:Y")
        + _enum("symbol_1", "caCartesianPlot::Ellipse")
        + _double("symbolResizeFactor", 1.5)
        + "</widget>"
    )
    node = _lower(tmp_path, body)
    (curve,) = node.qt_props["curves"]
    assert (curve["lineWidth"], curve["symbolSize"]) == (8, 11)  # qRound(7.5) = 8, qRound(10.5) = 11
    assert "symbolResizeFactor" not in node.dropped_props
    small = (
        '<widget class="caCartesianPlot" name="w">'
        + _geom(0, 0, 300, 40)
        + _str("channels_1", "PV:X;PV:Y")
        + _enum("symbol_1", "caCartesianPlot::Ellipse")
        + "</widget>"
    )
    (curve,) = _lower(tmp_path, small).qt_props["curves"]
    assert (curve["lineWidth"], curve["symbolSize"]) == (2, 2)


def test_cartesian_style_and_symbol_warnings_are_gone():
    for name in ("STYLE_WARNING", "SYMBOL_WARNING", "LEGEND_WARNING", "CANVAS_WARNING", "FRAME_COLOUR_WARNING"):
        assert not hasattr(plots, name), name
        assert name not in plots.__all__


# --------------------------------------------------------------------------
# caCartesianPlot: axis limits
# --------------------------------------------------------------------------
def _limits(axis: str, scaling: str, text: str) -> str:
    return _enum(f"{axis}axisScaling", f"caCartesianPlot::{scaling}") + _str(f"{axis}axisLimits", text)


def test_cartesian_user_limits_set_the_axes(tmp_path):
    props = _str("channels_1", "PV:X;PV:Y") + _limits("X", "User", "0;100") + _limits("Y", "User", "-1.5;2.5")
    p = _cartesian(tmp_path, props)["props"]
    assert (p["xAxis"]["minRange"], p["xAxis"]["maxRange"], p["xAxis"]["autoRange"]) == (0.0, 100.0, False)
    (y,) = p["yAxes"]
    assert (y["minRange"], y["maxRange"], y["autoRange"]) == (-1.5, 2.5, False)


def test_cartesian_auto_scaling_ignores_the_limits(tmp_path):
    props = _str("channels_1", "PV:X;PV:Y") + _limits("Y", "Auto", "0;5")
    node = _lower(tmp_path, _widget("caCartesianPlot", props))
    assert node.qt_props["yAxes"][0]["autoRange"] is True
    assert node.qt_props["xAxis"]["autoRange"] is True
    assert node.dropped_props == []


@pytest.mark.parametrize("text", ["5", "1;2;3", "a;5", "", "1;"])
def test_cartesian_limits_that_are_not_two_numbers_autoscale_with_a_warning(tmp_path, text):
    props = _str("channels_1", "PV:X;PV:Y") + _limits("Y", "User", text)
    node = _lower(tmp_path, _widget("caCartesianPlot", props))
    assert node.qt_props["yAxes"][0]["autoRange"] is True
    assert any("are not two numbers" in w for w in node.warnings)


def test_cartesian_channel_scaling_is_carried_without_a_warning(tmp_path):
    """Channel-scaled limits are carried, so AXIS_CHANNEL_WARNING is gone."""
    props = _str("channels_1", "PV:X;PV:Y") + _limits("Y", "Channel", "LO:PV;HI:PV")
    node = _lower(tmp_path, _widget("caCartesianPlot", props))
    y = node.qt_props["yAxes"][0]
    assert (y["rangeFromChannel"], y["autoRange"]) == (True, False)
    assert (y["minChannel"], y["maxChannel"]) == ("LO:PV", "HI:PV")
    assert node.warnings == []
    assert not hasattr(plots, "AXIS_CHANNEL_WARNING") and not hasattr(plots, "AXIS_TYPE_WARNING")


def test_y_only_plot_carries_the_x_title_and_user_limits(tmp_path):
    """caCartesianPlot_1 (tests.ui L17068): Y-only curve, TitleX "[kv]", User X limits 0;10, white
    background. As an xy-plot it carries the x title, the limits and the canvas colour, with no warning."""
    props = (
        _str("channels_1", ";PV:W")
        + _str("TitleX", "[kv]")
        + _limits("X", "User", "0;10")
        + _limits("Y", "User", "0;1")
        + _color("background", 255, 255, 255)
    )
    node = _cartesian(tmp_path, props)
    assert node["type"] == "xy-plot"
    p = node["props"]
    assert p["xAxis"]["label"] == "[kv]"
    assert (p["xAxis"]["minRange"], p["xAxis"]["maxRange"], p["xAxis"]["autoRange"]) == (0.0, 10.0, False)
    assert (p["yAxes"][0]["minRange"], p["yAxes"][0]["maxRange"]) == (0.0, 1.0)
    assert p["backgroundColor"] == "#ffffff"
    assert node.get("warnings", []) == []


def test_xy_plot_carries_x_title_limits_and_colours(tmp_path):
    """cacartesianplot.cpp:771-792: background the canvas, scaleColor the axes (foregroundColor), foreground the
    band around the canvas (surroundColor), gridColor the grid."""
    props = _str("channels_1", "PV:X;PV:Y") + _str("TitleX", "[kv]") + _limits("X", "User", "0;10")
    props += (
        _color("background", 255, 255, 255)
        + _color("scaleColor", 1, 2, 3)
        + _color("foreground", 4, 5, 6)
        + _color("gridColor", 7, 8, 9)
    )
    node = _lower(tmp_path, _widget("caCartesianPlot", props))
    x = node.qt_props["xAxis"]
    assert x["label"] == "[kv]"
    assert (x["minRange"], x["maxRange"], x["autoRange"]) == (0.0, 10.0, False)
    assert (node.qt_props["backgroundColor"], node.qt_props["foregroundColor"]) == ("#ffffff", "#010203")
    assert (node.qt_props["caSurroundColor"], node.qt_props["caGridColor"]) == ("#040506", "#070809")
    assert node.qt_class == "PyDMScatterPlot"
    assert node.warnings == []
    assert not {"background", "scaleColor", "foreground", "gridColor", "TitleX"} & set(node.dropped_props)


def test_cartesian_silent_ui_carries_caqtdm_class_defaults(tmp_path):
    """cacartesianplot.cpp:68-72, 157: canvas black, band white, scale black, grid on in gray, legend off."""
    p = _cartesian(tmp_path, _str("channels_1", ";PV:W"))["props"]
    assert (p["backgroundColor"], p["surroundColor"], p["foregroundColor"]) == ("#000000", "#ffffff", "#000000")
    assert p["gridColor"] == "#a0a0a4"
    assert p["xAxis"]["grid"] is True and p["yAxes"][0]["grid"] is True
    assert p["showLegend"] is False
    # A linear, autoscaled X axis cut into caQtDM's 5 ticks (cacartesianplot.cpp:56, 160-163).
    assert p["xAxis"]["ticks"] == 5 and p["xAxis"]["autoRange"] is True and "timeScale" not in p["xAxis"]
    assert not {"rangeFromChannel", "minChannel", "maxChannel", "ticks"} & set(p["yAxes"][0])


def test_cartesian_legend_and_grid_off(tmp_path):
    props = _str("channels_1", ";PV:W") + _bool("LegendEnabled", True) + _bool("grid", False)
    node = _lower(tmp_path, _widget("caCartesianPlot", props))
    assert node.qt_props["showLegend"] is True
    assert node.qt_props["xAxis"]["grid"] is False and node.qt_props["yAxes"][0]["grid"] is False
    assert node.warnings == []


def test_cartesian_x_axis_type_caqtdm_spelling(tmp_path):
    # cacartesianplot.h:147 spells it XaxisType; a time X axis is carried as timeScale.
    props = _str("channels_1", "PV:X;PV:Y") + _enum("XaxisType", "caCartesianPlot::time")
    node = _lower(tmp_path, _widget("caCartesianPlot", props))
    assert node.qt_props["xAxis"]["timeScale"] is True
    assert node.warnings == []
    assert "XaxisType" not in node.dropped_props


def test_cartesian_log_axis_and_titles(tmp_path):
    props = (
        _str("channels_1", "PV:X;PV:Y")
        + _str("Title", "Orbit")
        + _str("TitleX", "s")
        + _str("TitleY", "mm")
        + _enum("YAxisType", "caCartesianPlot::log10")
        + _enum("XAxisType", "caCartesianPlot::time")
    )
    node = _lower(tmp_path, _widget("caCartesianPlot", props))
    assert node.qt_props["title"] == "Orbit"
    assert node.qt_props["xAxis"]["label"] == "s" and node.qt_props["xAxis"]["logMode"] is False
    assert node.qt_props["yAxes"][0]["label"] == "mm" and node.qt_props["yAxes"][0]["logMode"] is True
    assert node.qt_props["xAxis"]["timeScale"] is True
    assert node.warnings == []


# --------------------------------------------------------------------------
# The plot axes
# --------------------------------------------------------------------------
def _number_tag(name: str, value: int) -> str:
    return f'<property name="{name}" stdset="0"><number>{value}</number></property>'


@pytest.mark.parametrize(
    ("xaxis", "time_axis"),
    [
        (None, "clock"),
        ("caStripPlot::xAxisType::TimeScale", "clock"),
        ("caStripPlot::xAxisType::TimeScaleFix", "clockFixed"),
        ("caStripPlot::ValueScale", "elapsed"),
        ("ValueScale", "elapsed"),
    ],
)
def test_strip_x_axis_type_is_the_time_axis(tmp_path, xaxis, time_axis):
    """castripplot.h:194, castripplot.cpp:77: TimeScale (the default), TimeScaleFix and ValueScale, also in the
    bare ``<enum>ValueScale</enum>`` spelling parserEDM writes."""
    props = _str("channels", "PV:A") + (_enum("XaxisType", xaxis) if xaxis else "")
    node = _lower(tmp_path, _widget("caStripPlot", props))
    assert node.qt_props["caTimeAxis"] == time_axis
    assert "XaxisType" not in node.dropped_props
    p = _strip(tmp_path, props)["props"]
    assert p["timeAxis"] == time_axis
    assert ("elapsedUnit" in p) is (time_axis == "elapsed")


@pytest.mark.parametrize(("units", "unit"), [(None, "second"), ("Millisecond", "millisecond"), ("Minute", "minute")])
def test_strip_value_scale_counts_in_the_units(tmp_path, units, unit):
    """castripplot.cpp:419-423, 877-887: a ValueScale axis runs -period..0 in the .ui's unit (Second when silent);
    timeRange stays in seconds."""
    props = _str("channels", "PV:A") + _enum("XaxisType", "ValueScale") + _double("period", 2)
    props += _enum("units", f"caStripPlot::units::{units}") if units else ""
    p = _strip(tmp_path, props)["props"]
    assert p["elapsedUnit"] == unit
    assert p["timeRange"] == 2 * {"second": 1, "millisecond": 0.001, "minute": 60}[unit]


@pytest.mark.parametrize(("ticks", "expected"), [(None, 6), (3, 3), (0, 1), (-4, 1)])
def test_strip_x_ticks(tmp_path, ticks, expected):
    """castripplot.cpp:80, 402: numberOfXticks, 6 when silent, at least 1."""
    props = _str("channels", "PV:A") + ("" if ticks is None else _number_tag("numberOfXticks", ticks))
    node = _lower(tmp_path, _widget("caStripPlot", props))
    assert node.qt_props["caXTicks"] == expected
    assert "numberOfXticks" not in node.dropped_props
    assert _strip(tmp_path, props)["props"]["xTicks"] == expected


@pytest.mark.parametrize(("ticks", "expected"), [(None, 5), (8, 8), (0, 1), (-2, 1)])
def test_cartesian_x_ticks(tmp_path, ticks, expected):
    """cacartesianplot.cpp:56, cacartesianplot.h:369: numberOfXticks, 5 when silent, at least 1; only X."""
    props = _str("channels_1", "PV:X;PV:Y") + ("" if ticks is None else _number_tag("numberOfXticks", ticks))
    node = _lower(tmp_path, _widget("caCartesianPlot", props))
    assert node.qt_props["xAxis"]["ticks"] == expected
    assert "ticks" not in node.qt_props["yAxes"][0]
    assert "numberOfXticks" not in node.dropped_props


def test_cartesian_log_x_axis_keeps_its_ticks_and_no_time_scale(tmp_path):
    props = _str("channels_1", "PV:X;PV:Y") + _enum("XaxisType", "caCartesianPlot::axisType::log10")
    x = _cartesian(tmp_path, props)["props"]["xAxis"]
    assert x["logMode"] is True and "timeScale" not in x and x["ticks"] == 5


def test_cartesian_time_y_axis_is_drawn_linear_without_a_warning(tmp_path):
    """cacartesianplot.cpp:1119-1121: caQtDM forces a time Y axis linear."""
    props = _str("channels_1", "PV:X;PV:Y") + _enum("YAxisType", "caCartesianPlot::time")
    node = _lower(tmp_path, _widget("caCartesianPlot", props))
    y = node.qt_props["yAxes"][0]
    assert y["logMode"] is False and "timeScale" not in y
    assert node.warnings == []
    assert "YAxisType" not in node.dropped_props


def _axis(tmp_path, channels: str | None, props: str, axis: str = "Y") -> dict:
    body = (_str("channels_1", channels) if channels is not None else "") + _str("channels_2", "PV:X2;PV:Y2")
    p = _cartesian(tmp_path, body + props)["props"]
    return p["xAxis"] if axis == "X" else p["yAxes"][0]


def test_channel_axis_with_stated_limits_takes_the_channel_range_at_connect(tmp_path):
    """lib:3316-3319, 6338-6360: two numbers are shown until curve 1 connects, then its display limits."""
    y = _axis(tmp_path, "PV:X;PV:Y", _limits("Y", "Channel", "-2;8"))
    assert (y["rangeFromChannel"], y["autoRange"], y["minRange"], y["maxRange"]) == (True, False, -2.0, 8.0)
    assert "minChannel" not in y


def test_channel_axis_with_silent_limits_starts_at_zero_to_one(tmp_path):
    """cacartesianplot.cpp:164-165: XaxisLimits/YaxisLimits default to "0;1"."""
    props = _enum("YaxisScaling", "caCartesianPlot::Channel")
    y = _axis(tmp_path, "PV:X;PV:Y", props)
    assert (y["rangeFromChannel"], y["autoRange"], y["minRange"], y["maxRange"]) == (True, False, 0.0, 1.0)


def test_channel_axis_with_equal_limits_starts_at_zero_to_ten(tmp_path):
    """setScaleY (cacartesianplot.cpp:1022-1049): equal bounds show 0..10."""
    y = _axis(tmp_path, "PV:X;PV:Y", _limits("Y", "Channel", "3;3"))
    assert (y["minRange"], y["maxRange"]) == (0.0, 10.0)


def test_channel_axis_with_two_limit_channels(tmp_path):
    """lib:3323-3341: two channel names (a mixed pair too) are monitored, one end each; there is no range to show
    before the first connect, so the axis autoscales until then (no minRange/maxRange)."""
    y = _axis(tmp_path, "PV:X;PV:Y", _limits("Y", "Channel", "$(P):LO;5"))
    assert (y["rangeFromChannel"], y["autoRange"]) == (True, False)
    assert (y["minChannel"], y["maxChannel"]) == ("${P}:LO", "5")
    assert "minRange" not in y and "maxRange" not in y


def test_channel_x_axis_with_limit_channels_keeps_the_pinned_range(tmp_path):
    """cacartesianplot.cpp:1086-1105: a .ui that sets XaxisType or numberOfXticks pins X at 0..1000 (an hour of
    milliseconds on a time axis), and two channel names leave it there until the connect."""
    limits = _limits("X", "Channel", "LO;HI")
    x = _axis(tmp_path, "PV:X;PV:Y", limits + _number_tag("numberOfXticks", 4), axis="X")
    assert (x["minRange"], x["maxRange"], x["autoRange"]) == (0.0, 1000.0, False)
    x = _axis(tmp_path, "PV:X;PV:Y", limits + _enum("XaxisType", "caCartesianPlot::time"), axis="X")
    assert (x["minRange"], x["maxRange"], x["timeScale"]) == (0.0, 3600000.0, True)
    x = _axis(tmp_path, "PV:X;PV:Y", limits + _enum("XaxisType", "caCartesianPlot::log10"), axis="X")
    assert "minRange" not in x


@pytest.mark.parametrize("text", ["", "5", "1;"])
def test_channel_axis_with_no_limits_form_autoscales_until_connect(tmp_path, text):
    """An empty or one-field limits text sets nothing at setup; the axis stays autoscaled (lib:3313)."""
    y = _axis(tmp_path, "PV:X;PV:Y", _limits("Y", "Channel", text))
    assert (y["rangeFromChannel"], y["autoRange"]) == (True, False)
    assert "minRange" not in y and "minChannel" not in y


def test_channel_axis_without_a_channel_in_slot_one_keeps_its_stated_range(tmp_path):
    """lib:6341: only curve 1 (channels_1) rescales an axis; with channels_1 empty the stated range stays, and a
    pair of limit channels still moves its ends."""
    y = _axis(tmp_path, None, _limits("Y", "Channel", "-1;1"))
    assert (y["autoRange"], y["minRange"], y["maxRange"]) == (False, -1.0, 1.0)
    assert "rangeFromChannel" not in y
    y = _axis(tmp_path, "PV:X", _limits("Y", "Channel", "LO;HI"))
    assert "rangeFromChannel" not in y and y["autoRange"] is True
    assert (y["minChannel"], y["maxChannel"]) == ("LO", "HI")


@pytest.mark.parametrize(("channels", "axis"), [(";PV:Y", "X"), ("PV:X;", "Y")])
def test_channel_axis_setup_autoscale_form(tmp_path, channels, axis):
    """lib:3321-3322, 3362-3363: two numbers and a channels_1 slot with no channel for the axis switch it to
    plain autoscale at setup."""
    a = _axis(tmp_path, channels, _limits(axis, "Channel", "0;5"), axis=axis)
    assert a["autoRange"] is True
    assert not {"rangeFromChannel", "minChannel", "maxChannel"} & set(a)


def test_channel_x_axis_uses_the_x_channel_of_slot_one(tmp_path):
    x = _axis(tmp_path, "PV:X;PV:Y", _limits("X", "Channel", "0;100"), axis="X")
    assert (x["rangeFromChannel"], x["minRange"], x["maxRange"]) == (True, 0.0, 100.0)
    x = _axis(tmp_path, "PV:X", _limits("X", "Channel", "0;100"), axis="X")
    assert x["rangeFromChannel"] is True


def test_plot_axes_construct_golden_holds_every_form():
    """The plots-axes construct: two limit channels, Channel axes with and without stated limits, the setup
    autoscale form, a stated range kept when channels_1 is empty, a time axis and ValueScale, with no warning."""
    import json

    from tests.caqtdm.test_ir_adapter import FIXTURES

    wire = json.loads((FIXTURES / "plots-axes.screen.json").read_text(encoding="utf-8"))
    nodes = {node["props"].get("title", node["id"]): node for node in wire["root"]["children"]}
    assert all(not node.get("warnings") for node in nodes.values())
    limit = nodes["Channel X 0..50, Y from two limit channels"]["props"]
    assert (limit["xAxis"]["rangeFromChannel"], limit["xAxis"]["maxRange"], limit["xAxis"]["ticks"]) == (True, 50, 4)
    assert (limit["yAxes"][0]["minChannel"], limit["yAxes"][0]["maxChannel"]) == ("${P}:YLO", "${P}:YHI")
    silent = nodes["Channel Y, no stated limits; Channel X, silent limits"]["props"]
    assert (silent["xAxis"]["minRange"], silent["xAxis"]["maxRange"]) == (0, 1)
    assert silent["yAxes"][0]["rangeFromChannel"] is True and "minRange" not in silent["yAxes"][0]
    assert nodes["Channel X 0;10 with channels_1 ;Y: autoscale"]["props"]["xAxis"]["autoRange"] is True
    empty = nodes["channels_1 empty: stated Y -1..1, X limit channels"]["props"]
    assert "rangeFromChannel" not in empty["yAxes"][0] and empty["yAxes"][0]["minRange"] == -1
    assert (empty["xAxis"]["maxRange"], empty["xAxis"]["minChannel"]) == (1000, "${P}:XLO")
    time = nodes["Time X axis, time Y drawn linear"]["props"]
    assert time["xAxis"]["timeScale"] is True and time["yAxes"][0]["logMode"] is False
    strips = [node["props"] for node in wire["root"]["children"] if node["type"] == "strip-chart"]
    assert [(p["timeAxis"], p.get("elapsedUnit"), p["xTicks"]) for p in strips] == [
        ("elapsed", "minute", 4),
        ("clockFixed", None, 1),
    ]


# --------------------------------------------------------------------------
# caCartesianPlot acquisition and caStripPlot XaxisEnabled
# --------------------------------------------------------------------------
def test_cartesian_trigger_erase_and_count_channels_are_carried(tmp_path):
    props = (
        _str("channels_1", "PV:X;PV:Y")
        + _str("triggerChannel", "$(P):TRIG")
        + _str("eraseChannel", "PV:ERASE")
        + _enum("eraseMode", "caCartesianPlot::ifzero")
        + _str("countNumOrChannel", "PV:COUNT")
        + _enum("plotMode", "caCartesianPlot::PlotLastNPoints")
    )
    p = _cartesian(tmp_path, props)["props"]
    assert (p["triggerChannel"], p["eraseChannel"], p["eraseMode"]) == ("${P}:TRIG", "PV:ERASE", "ifZero")
    assert (p["countChannel"], p["plotMode"]) == ("PV:COUNT", "lastCount")
    assert "count" not in p
    node = _lower(tmp_path, _widget("caCartesianPlot", props))
    assert node.dropped_props == [] and node.warnings == []


def test_cartesian_channel_scheme_is_stripped(tmp_path):
    p = _cartesian(tmp_path, _str("triggerChannel", "ca://PV:TRIG") + _str("countNumOrChannel", "ca://PV:N"))["props"]
    assert (p["triggerChannel"], p["countChannel"]) == ("PV:TRIG", "PV:N")


@pytest.mark.parametrize("text", ["", "   "])
def test_cartesian_blank_channels_are_not_monitored(tmp_path, text):
    props = _str("triggerChannel", text) + _str("eraseChannel", text) + _str("countNumOrChannel", text)
    p = _cartesian(tmp_path, props + _enum("eraseMode", "caCartesianPlot::ifzero"))["props"]
    keys = ("triggerChannel", "eraseChannel", "eraseMode", "count", "countChannel", "plotMode")
    assert not set(keys) & set(p)


@pytest.mark.parametrize(
    "mode,expected",
    [
        ("caCartesianPlot::ifnotzero", "ifNotZero"),
        ("caCartesianPlot::eraMode::ifnotzero", "ifNotZero"),
        ("caCartesianPlot::eraMode::ifzero", "ifZero"),
    ],
)
def test_cartesian_stated_erase_mode_beside_an_erase_channel(tmp_path, mode, expected):
    p = _cartesian(tmp_path, _str("eraseChannel", "PV:E") + _enum("eraseMode", mode))["props"]
    assert p["eraseMode"] == expected


def test_cartesian_silent_erase_mode_is_left_out(tmp_path):
    """Absent reads as ifNotZero, the enum's first value (cacartesianplot.h:217-218)."""
    p = _cartesian(tmp_path, _str("eraseChannel", "PV:E"))["props"]
    assert p["eraseChannel"] == "PV:E" and "eraseMode" not in p


def test_cartesian_erase_mode_without_an_erase_channel_is_not_emitted(tmp_path):
    """Without an erase channel eraseMode acts on nothing (lib:6403-6410): by design, no field, no warning."""
    props = _enum("eraseMode", "caCartesianPlot::ifzero")
    assert "eraseMode" not in _cartesian(tmp_path, props)["props"]
    node = _lower(tmp_path, _widget("caCartesianPlot", props))
    assert node.dropped_props == [] and node.warnings == []


@pytest.mark.parametrize("text,count", [("200", 200), ("1", 1), (" 7 ", 7), ("+3", 3)])
def test_cartesian_whole_number_count_is_the_count(tmp_path, text, count):
    p = _cartesian(tmp_path, _str("channels_1", ";PV:WAVE") + _str("countNumOrChannel", text))["props"]
    assert p["count"] == count and "countChannel" not in p


@pytest.mark.parametrize("text", ["0", "-5", " 0 "])
def test_cartesian_zero_or_negative_count_is_no_cap(tmp_path, text):
    """0 or less is caQtDM's no cap: nothing emitted, no warning, and no plotMode is invented."""
    props = _str("channels_1", ";PV:WAVE") + _str("countNumOrChannel", text)
    p = _cartesian(tmp_path, props)["props"]
    assert not {"count", "countChannel", "plotMode"} & set(p)
    assert _lower(tmp_path, _widget("caCartesianPlot", props)).warnings == []


@pytest.mark.parametrize("text", ["$(NAME):WIDTH", "1.5", "2e3", "99999999999", "PV:N"])
def test_cartesian_other_count_text_is_the_count_channel(tmp_path, text):
    """Text QString::toInt rejects (a fraction, an exponent, a number past int) is a channel to caQtDM."""
    p = _cartesian(tmp_path, _str("countNumOrChannel", text))["props"]
    assert "count" not in p and p["countChannel"] and p["plotMode"] == "stopAtCount"


@pytest.mark.parametrize("text", ["$(N)", " ${N} "])
def test_cartesian_count_of_one_macro_reference_warns_and_is_not_emitted(tmp_path, text):
    props = _str("countNumOrChannel", text)
    p = _cartesian(tmp_path, props)["props"]
    assert not {"count", "countChannel", "plotMode"} & set(p)
    node = _lower(tmp_path, _widget("caCartesianPlot", props))
    assert node.warnings == [plots.COUNT_MACRO_WARNING.format(widget="w", value=text.strip())]
    assert node.dropped_props == []


@pytest.mark.parametrize(
    "count,mode,expected",
    [
        (_str("countNumOrChannel", "50"), None, "stopAtCount"),
        (_str("countNumOrChannel", "PV:N"), None, "stopAtCount"),
        (_str("countNumOrChannel", "50"), "caCartesianPlot::PlotNPointsAndStop", "stopAtCount"),
        (_str("countNumOrChannel", "50"), "caCartesianPlot::plMode::PlotLastNPoints", "lastCount"),
        ("", "caCartesianPlot::PlotLastNPoints", "lastCount"),
        ("", "caCartesianPlot::PlotNPointsAndStop", "stopAtCount"),
        ("", None, None),
    ],
)
def test_cartesian_plot_mode(tmp_path, count, mode, expected):
    """A stated plotMode is emitted; a silent one beside a count is stopAtCount, the value caQtDM's never
    initialised member is read as (the enum's first value, what Qt Designer shows); nothing else is invented."""
    props = count + (_enum("plotMode", mode) if mode else "")
    assert _cartesian(tmp_path, props)["props"].get("plotMode") == expected


@pytest.mark.parametrize("group,expected", [(1, 1), (4, 4), (0, None)])
def test_cartesian_axis_sync_group_is_the_align_group(tmp_path, group, expected):
    props = _number_tag("XaxisSyncGroup", group)
    assert _cartesian(tmp_path, props)["props"].get("alignGroup") == expected
    node = _lower(tmp_path, _widget("caCartesianPlot", props))
    assert node.dropped_props == [] and node.warnings == []


def test_cartesian_negative_axis_sync_group_warns_and_is_not_emitted(tmp_path):
    props = _number_tag("XaxisSyncGroup", -2)
    assert "alignGroup" not in _cartesian(tmp_path, props)["props"]
    node = _lower(tmp_path, _widget("caCartesianPlot", props))
    assert node.warnings == [plots.ALIGN_GROUP_WARNING.format(widget="w", value=-2)]


def test_cartesian_silent_ui_carries_no_acquisition_field(tmp_path):
    p = _cartesian(tmp_path, _str("channels_1", "PV:X;PV:Y"))["props"]
    keys = {"triggerChannel", "eraseChannel", "eraseMode", "count", "countChannel", "plotMode", "alignGroup"}
    assert not keys & set(p)


@pytest.mark.parametrize("enabled", [True, False])
def test_strip_x_axis_enabled_is_show_x_axis(tmp_path, enabled):
    props = _str("channels", "PV:A") + _bool("XaxisEnabled", enabled)
    assert _strip(tmp_path, props)["props"]["showXAxis"] is enabled
    assert _lower(tmp_path, _widget("caStripPlot", props)).dropped_props == []


def test_strip_silent_x_axis_is_not_stated(tmp_path):
    assert "showXAxis" not in _strip(tmp_path, _str("channels", "PV:A"))["props"]


@pytest.mark.parametrize("group", [3, -1])
def test_strip_axis_sync_group_warns(tmp_path, group):
    props = _str("channels", "PV:A") + _number_tag("XaxisSyncGroup", group)
    node = _lower(tmp_path, _widget("caStripPlot", props))
    assert node.warnings == [plots.STRIP_SYNC_GROUP_WARNING.format(widget="w", value=group)]
    assert node.dropped_props == []
    assert "alignGroup" not in _strip(tmp_path, props)["props"]


def test_strip_axis_sync_group_zero_is_no_group(tmp_path):
    node = _lower(tmp_path, _widget("caStripPlot", _str("channels", "PV:A") + _number_tag("XaxisSyncGroup", 0)))
    assert node.warnings == [] and node.dropped_props == []


def test_uncarried_channel_warning_is_gone():
    assert not hasattr(plots, "UNCARRIED_CHANNEL_WARNING")


def _fixture_nodes(name: str) -> dict[str, dict]:
    import json

    from tests.caqtdm.test_ir_adapter import FIXTURES

    wire = json.loads((FIXTURES / f"{name}.screen.json").read_text(encoding="utf-8"))
    return {node["props"].get("title", node["id"]): node for node in wire["root"]["children"]}


def test_plot_acquisition_construct_golden_holds_every_form():
    """The plots-trigger-erase construct: one XaxisSyncGroup across the screen and an included
    one with different Y-label widths, a scalar X/Y plot under each plotMode and a silent one, an array curve
    with a count smaller than its array, an ifZero erase channel, a trigger with a count channel, and a strip
    plot without its time axis; no warning."""
    nodes = _fixture_nodes("plots-trigger-erase")
    assert all(not node.get("warnings") for node in nodes.values())
    assert nodes["Align group 1: narrow Y labels"]["props"]["alignGroup"] == 1
    import json

    from tests.caqtdm.test_ir_adapter import FIXTURES

    def walk(node):
        yield node
        for child in node.get("children", []):
            yield from walk(child)

    wire = json.loads((FIXTURES / "plots-trigger-erase.screen.json").read_text(encoding="utf-8"))
    (include,) = [node for node in walk(wire["root"]) if node["type"] == "embedded-display"]
    assert include["props"]["file"] == "plots-trigger-erase-sub.screen.json"
    (wide,) = _fixture_nodes("plots-trigger-erase-sub").values()
    assert (wide["props"]["alignGroup"], wide["props"]["yAxes"][0]["minRange"]) == (1, -100000)
    modes = {
        "Scalar X/Y, count 20, PlotNPointsAndStop": "stopAtCount",
        "Scalar X/Y, count 20, PlotLastNPoints": "lastCount",
        "Scalar X/Y, count 20, plotMode silent": "stopAtCount",
    }
    for title, mode in modes.items():
        props = nodes[title]["props"]
        assert (props["count"], props["plotMode"], props["curves"][0]["x_channel"]) == (20, mode, "${P}:SX"), title
    assert nodes["Array curve, count 20 of a longer array"]["props"]["count"] == 20
    erase = nodes["Erase channel, ifzero"]["props"]
    assert (erase["eraseChannel"], erase["eraseMode"], erase["plotMode"]) == ("${P}:ERASE", "ifZero", "lastCount")
    trigger = nodes["Trigger channel, count channel"]["props"]
    assert (trigger["triggerChannel"], trigger["countChannel"]) == ("${P}:TRIG", "${P}:COUNT")
    assert nodes["Strip plot, XaxisEnabled false"]["props"]["showXAxis"] is False


def test_plot_acquisition_forms_golden_holds_the_warned_forms():
    """plots-acquisition: a macro channel as the count, a count of one macro reference and a negative group
    (warned), no cap with a stray eraseMode and group 0, a stated plotMode without a count, a strip group."""
    nodes = list(_fixture_nodes("plots-acquisition").values())
    channel, macro, no_cap, negative, strip = (node["props"] for node in nodes)
    assert (channel["countChannel"], channel["eraseMode"], channel["plotMode"]) == (
        "${NAME}:WIDTH",
        "ifNotZero",
        "stopAtCount",
    )
    assert not {"count", "countChannel", "plotMode", "alignGroup"} & set(macro)
    assert [w.split(":")[1].split()[0] for w in nodes[1]["warnings"]] == ["countNumOrChannel", "XaxisSyncGroup"]
    assert not {"count", "eraseMode", "plotMode", "alignGroup"} & set(no_cap)
    assert negative["plotMode"] == "lastCount" and "count" not in negative
    assert strip["showXAxis"] is True and "XaxisSyncGroup" in nodes[4]["warnings"][0]


def test_cartesian_without_curves_is_schema_valid(tmp_path):
    node = _cartesian(tmp_path, "")
    assert node["type"] == "xy-plot"
    assert node["props"].get("curves", []) == []  # an empty list is not emitted


# --------------------------------------------------------------------------
# caWaterfallPlot: a waterfall-plot; a prop equal to its default is omitted
# --------------------------------------------------------------------------
def _waterfall(tmp_path: Path, props: str) -> dict:
    return _only(tmp_path, _widget("caWaterfallPlot", props))


def _waterfall_warnings(node: dict) -> list[str]:
    return [w if isinstance(w, str) else w.get("message", str(w)) for w in node.get("warnings", [])]


def test_waterfall_with_no_props_states_only_its_geometry(tmp_path):
    """Every absent prop is caQtDM's constructor default (cawaterfallplot.cpp:44-112), which is the widget's
    absent value: nothing is stated, and the period-mode demo curve is warned (ND-16)."""
    node = _waterfall(tmp_path, "")
    assert node["type"] == "waterfall-plot"
    assert node["geometry"] == {"x": 10, "y": 20, "width": 300, "height": 200}
    assert {k: v for k, v in node["props"].items() if k != "hoverShowsChannels"} == {}
    assert plots.WATERFALL_DEMO_WARNING.format(widget="w") in _waterfall_warnings(node)


def test_waterfall_channel_is_the_pv(tmp_path):
    node = _waterfall(tmp_path, _str("channel", "WF:ARRAY"))
    assert node["props"]["pv"] == "WF:ARRAY"


def test_waterfall_macro_channel_is_normalised(tmp_path):
    node = _waterfall(tmp_path, _str("channel", "$(P):WAVE"))
    assert node["props"]["pv"] == "${P}:WAVE"


@pytest.mark.parametrize(("text", "expected"), [("256", 256), (" 12 ", 12), ("+7", 7)])
def test_waterfall_whole_number_count_is_the_count(tmp_path, text, expected):
    """hasCountNumber (cpp:178-184): a number is the count, not a channel (lib:3423)."""
    node = _waterfall(tmp_path, _str("countNumOrChannel", text))
    assert node["props"]["count"] == expected
    assert "countChannel" not in node["props"]


def test_waterfall_zero_count_is_the_default_and_omitted(tmp_path):
    node = _waterfall(tmp_path, _str("countNumOrChannel", "0"))
    assert "count" not in node["props"] and "countChannel" not in node["props"]


def test_waterfall_negative_count_warns_and_is_omitted(tmp_path):
    node = _waterfall(tmp_path, _str("countNumOrChannel", "-3"))
    assert "count" not in node["props"] and "countChannel" not in node["props"]
    assert plots.WATERFALL_COUNT_WARNING.format(widget="w", value="-3") in _waterfall_warnings(node)


def test_waterfall_count_text_is_the_count_channel(tmp_path):
    """Text that is not a number is the count channel (lib:3423-3435)."""
    node = _waterfall(tmp_path, _str("countNumOrChannel", "$(P):NELM"))
    assert node["props"]["countChannel"] == "${P}:NELM"
    assert "count" not in node["props"]


def test_waterfall_blank_count_is_nothing(tmp_path):
    node = _waterfall(tmp_path, _str("countNumOrChannel", "  "))
    assert "count" not in node["props"] and "countChannel" not in node["props"]


@pytest.mark.parametrize(("traces", "expected"), [(300, 300), (5, 5), (0, 0)])
def test_waterfall_number_of_traces_is_rows(tmp_path, traces, expected):
    node = _waterfall(tmp_path, _number_prop("NumberOfTraces", traces))
    assert node["props"]["rows"] == expected


def test_waterfall_default_rows_are_omitted(tmp_path):
    node = _waterfall(tmp_path, _number_prop("NumberOfTraces", 200))
    assert "rows" not in node["props"]


def test_waterfall_negative_rows_warn_and_are_omitted(tmp_path):
    node = _waterfall(tmp_path, _number_prop("NumberOfTraces", -1))
    assert "rows" not in node["props"]
    assert plots.WATERFALL_ROWS_WARNING.format(widget="w", value=-1) in _waterfall_warnings(node)


def test_waterfall_monitor_units_give_update_mode_monitor_and_no_demo_warning(tmp_path):
    node = _waterfall(tmp_path, _enum("units", "caWaterfallPlot::Monitor") + _double("period", 500.0))
    assert node["props"]["updateMode"] == "monitor"
    assert "periodMs" not in node["props"]
    assert not any("demo curve" in w for w in _waterfall_warnings(node))


@pytest.mark.parametrize(
    ("units", "period", "expected"),
    [
        ("Millisecond", 500.0, 500),
        ("Second", 1.5, 1500),
        ("Minute", 0.5, 30000),
        ("Millisecond", 20.0, 100),  # defineTimerUpdate floors the interval at 100 ms
        ("Second", 0.05, 100),
        ("Millisecond", 250.7, 250),  # caQtDM's (int) cast truncates
    ],
)
def test_waterfall_timer_units_give_period_ms(tmp_path, units, period, expected):
    node = _waterfall(tmp_path, _enum("units", f"caWaterfallPlot::{units}") + _double("period", period))
    assert "updateMode" not in node["props"]  # period, the default
    assert node["props"]["periodMs"] == expected
    assert plots.WATERFALL_DEMO_WARNING.format(widget="w") in _waterfall_warnings(node)


@pytest.mark.parametrize(
    "props",
    [
        "",  # Millisecond 200, the constructor's
        '<property name="period"><double>200.0</double></property>',
        '<property name="units"><enum>caWaterfallPlot::Second</enum></property>'
        '<property name="period"><double>0.2</double></property>',
    ],
)
def test_waterfall_default_period_is_omitted(tmp_path, props):
    node = _waterfall(tmp_path, props)
    assert "periodMs" not in node["props"] and "updateMode" not in node["props"]


def test_waterfall_unit_without_period_uses_the_default_period(tmp_path):
    """units Second with no period: the constructor's 200 is read as seconds (setUnits keeps thisPeriod)."""
    node = _waterfall(tmp_path, _enum("units", "caWaterfallPlot::Second"))
    assert node["props"]["periodMs"] == 200000


def test_waterfall_intensity_limits(tmp_path):
    node = _waterfall(tmp_path, _double("IntensityMin", -2.5) + _double("IntensityMax", 1.05))
    assert node["props"]["intensityMin"] == -2.5
    assert node["props"]["intensityMax"] == 1.05


def test_waterfall_default_intensity_limits_are_omitted(tmp_path):
    node = _waterfall(tmp_path, _double("IntensityMin", 0.0) + _double("IntensityMax", 1000.0))
    assert "intensityMin" not in node["props"] and "intensityMax" not in node["props"]


@pytest.mark.parametrize(
    ("scaling_min", "scaling_max", "expected"),
    [
        ("User", "User", "none"),
        ("Channel", "User", "min"),
        ("User", "Channel", "max"),
        ("Channel", "Channel", None),  # both, the default
    ],
)
def test_waterfall_intensity_scaling_gives_intensity_from_pv(tmp_path, scaling_min, scaling_max, expected):
    """lib:6440-6460: a Channel end takes the channel's display limit."""
    node = _waterfall(
        tmp_path,
        _enum("IntensityScalingMin", f"caWaterfallPlot::{scaling_min}")
        + _enum("IntensityScalingMax", f"caWaterfallPlot::{scaling_max}"),
    )
    assert node["props"].get("intensityFromPV") == expected


@pytest.mark.parametrize(
    ("qt", "ir"),
    [("grey", "grey"), ("spectrum_hot", "hot"), ("spectrum_heat", "heat"), ("spectrum_jet", "jet")],
)
def test_waterfall_colour_maps(tmp_path, qt, ir):
    node = _waterfall(tmp_path, _enum("ColorMap", f"caWaterfallPlot::{qt}"))
    assert node["props"]["colorMap"] == ir
    assert "customColors" not in node["props"]


def test_waterfall_wavelength_map_is_the_default_and_omitted(tmp_path):
    node = _waterfall(tmp_path, _enum("ColorMap", "caWaterfallPlot::spectrum_wavelength"))
    assert "colorMap" not in node["props"]


def test_waterfall_custom_map_carries_its_colours(tmp_path):
    node = _waterfall(
        tmp_path,
        _enum("ColorMap", "caWaterfallPlot::spectrum_custom")
        + _str("customColorMap", "3;5;7;9")
        + _bool("discreteCustomColorMap", True),
    )
    assert node["props"]["colorMap"] == "custom"
    assert node["props"]["customColors"] == ["3", "5", "7", "9"]
    assert node["props"]["discreteCustomColors"] is True


def test_waterfall_custom_map_with_two_colours_falls_back_to_wavelength(tmp_path):
    """cawaterfallplot.cpp:470-475: two or fewer custom colours give the wavelength map."""
    node = _waterfall(
        tmp_path,
        _enum("ColorMap", "caWaterfallPlot::spectrum_custom")
        + _str("customColorMap", "3;5")
        + _bool("discreteCustomColorMap", True),
    )
    for prop in ("colorMap", "customColors", "discreteCustomColors"):
        assert prop not in node["props"]


def test_waterfall_custom_colours_without_the_custom_map_are_not_stated(tmp_path):
    node = _waterfall(tmp_path, _str("customColorMap", "3;5;7"))
    assert "customColors" not in node["props"] and "colorMap" not in node["props"]


def test_waterfall_titles(tmp_path):
    node = _waterfall(tmp_path, _str("Title", "Fill") + _str("TitleX", "Bucket") + _str("TitleY", "$(P) rows"))
    assert node["props"]["title"] == "Fill"
    assert node["props"]["xTitle"] == "Bucket"
    assert node["props"]["yTitle"] == "${P} rows"


def test_waterfall_empty_titles_are_omitted(tmp_path):
    node = _waterfall(tmp_path, _str("Title", "") + _str("TitleX", "") + _str("TitleY", ""))
    for prop in ("title", "xTitle", "yTitle"):
        assert prop not in node["props"]


@pytest.mark.parametrize(
    ("qt", "ir"), [("grid", "showGrid"), ("XaxisEnabled", "showXAxis"), ("YaxisEnabled", "showYAxis")]
)
def test_waterfall_grid_and_axes_off(tmp_path, qt, ir):
    node = _waterfall(tmp_path, _bool(qt, False))
    assert node["props"][ir] is False


@pytest.mark.parametrize(
    ("qt", "ir"), [("grid", "showGrid"), ("XaxisEnabled", "showXAxis"), ("YaxisEnabled", "showYAxis")]
)
def test_waterfall_grid_and_axes_on_are_the_default_and_omitted(tmp_path, qt, ir):
    node = _waterfall(tmp_path, _bool(qt, True))
    assert ir not in node["props"]


def test_waterfall_drops_what_it_does_not_carry(tmp_path):
    node = _lower(
        tmp_path,
        _widget("caWaterfallPlot", _str("channel", "WF") + _str("styleSheet", "x") + _bool("grid", False)),
    )
    assert node.registry_id == "waterfall-plot"
    assert node.dropped_props == ["styleSheet"]


# caQtDM_Tests/waterfall.ui at bf3df34: its three plots, transcribed property for property.
_WATERFALL_UI = (
    _widget(
        "caWaterfallPlot",
        _str("Title", "FillPattern")
        + _str("TitleX", "Bucket")
        + _str("TitleY", "Fill")
        + _str("channel", "ACORF-FILL:UnsortComp")
        + _enum("units", "caWaterfallPlot::Monitor")
        + _number_prop("NumberOfTraces", 300)
        + _double("IntensityMax", 1.05)
        + _double("IntensityMin", 0.0)
        + _enum("IntensityScalingMax", "caWaterfallPlot::User")
        + _enum("IntensityScalingMin", "caWaterfallPlot::User"),
        name="cawaterfallplot",
    )
    + _widget(
        "caWaterfallPlot",
        _str("Title", "FillPattern")
        + _str("TitleX", "Bucket")
        + _str("TitleY", "Fill (150 s)")
        + _str("channel", "ACORF-FILL:UnsortComp")
        + _enum("units", "caWaterfallPlot::Millisecond")
        + _double("period", 500.0)
        + _number_prop("NumberOfTraces", 300)
        + _double("IntensityMax", 1.05)
        + _double("IntensityMin", 0.0)
        + _enum("IntensityScalingMax", "caWaterfallPlot::User")
        + _enum("IntensityScalingMin", "caWaterfallPlot::User"),
        name="cawaterfallplot_2",
    )
    + _widget(
        "caWaterfallPlot",
        _str("Title", "FillPattern")
        + _str("TitleX", "Bucket")
        + _str("TitleY", "Fill")
        + _str("channel", "MMAC3:STR:2")
        + _enum("units", "caWaterfallPlot::Monitor")
        + _number_prop("NumberOfTraces", 300)
        + _double("IntensityMax", 20.0)
        + _double("IntensityMin", 0.0)
        + _enum("IntensityScalingMax", "caWaterfallPlot::User")
        + _enum("IntensityScalingMin", "caWaterfallPlot::User"),
        name="cawaterfallplot_3",
    )
)


def test_waterfall_ui_plots(tmp_path):
    wire = to_wire_dict(caqtdm_file_to_ir(_write(tmp_path, _WATERFALL_UI)))
    assert validate_screen_json(wire) == []
    nodes = [n for n in wire["root"]["children"] if n["type"] == "waterfall-plot"]
    props = [{k: v for k, v in n["props"].items() if k != "hoverShowsChannels"} for n in nodes]
    common = {"rows": 300, "intensityFromPV": "none", "title": "FillPattern", "xTitle": "Bucket"}
    assert props == [
        {**common, "pv": "ACORF-FILL:UnsortComp", "updateMode": "monitor", "intensityMax": 1.05, "yTitle": "Fill"},
        {**common, "pv": "ACORF-FILL:UnsortComp", "periodMs": 500, "intensityMax": 1.05, "yTitle": "Fill (150 s)"},
        {**common, "pv": "MMAC3:STR:2", "updateMode": "monitor", "intensityMax": 20, "yTitle": "Fill"},
    ]
    demo = [plots.WATERFALL_DEMO_WARNING.format(widget=n) for n in ("cawaterfallplot_2",)]
    assert [w for n in nodes for w in _waterfall_warnings(n) if "demo curve" in w] == demo
