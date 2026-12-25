"""Lowerers for caQtDM plot widgets: caStripPlot, caCartesianPlot, caWaterfallPlot.

The rules come from the caQtDM source, cited per class (commit bf3df34):

* ``caStripPlot`` (castripplot.h:86-170) plots up to seven ``;``-separated ``channels``
  against time over ``period`` in ``units`` (Millisecond, Second, Minute); it becomes a
  ``strip-chart`` with that span in seconds. Each curve keeps its ``color_N`` (caQtDM's default for its
  index when the ``.ui`` sets none, :data:`STRIP_CURVE_COLOURS`) and its
  ``Style_N`` (FillUnder as ``traceType: fill``). caQtDM scales every curve into its own range
  and shows the first curve's scale, so each trace gets its own value axis and only the first is
  shown. Each end of that range is ``minSource``/``maxSource``: ``channel`` (the channel's display
  limit, ``YaxisScalingMin_N``/``YaxisScalingMax_N`` Channel, also when silent) or ``stated``
  (User), with ``YaxisLimitsMin_N``/``YaxisLimitsMax_N`` (default 0..100, castripplot.cpp:158-159) as
  the stated values; caQtDM's 0..10 fallback for equal limits is applied by the viewer on the
  resulting range (caqtdm_lib.cpp:6486-6495). ``YAxisScaling`` autoScale and selectiveAutoScale
  become an autoscaled axis. ``TitleX`` is the time axis's ``xTitle``. ``XaxisType`` is ``timeAxis``
  (TimeScale ``clock``, TimeScaleFix ``clockFixed``, ValueScale ``elapsed`` with ``units`` as ``elapsedUnit``)
  and ``numberOfXticks`` is ``xTicks`` (6 when silent, at least 1, castripplot.cpp:80, 402). ``XaxisEnabled``
  is ``showXAxis`` (castripplot.cpp:182, 1354-1358). ``XaxisSyncGroup`` (lib:909-922, 11066-11097) has no field
  in the target: a group other than 0 is warned by name.
* ``caCartesianPlot`` (cacartesianplot.h:74-208) has up to six curves; ``channels_N`` is
  ``"X;Y"``, ``"X"`` or ``";Y"`` (lib:3158-3407; more than two entries keep the first two).
  Every caCartesianPlot becomes an ``xy-plot``; a curve that names only Y has no ``x_channel`` and
  plots against its index. Per curve ``color_N`` (the index's default, :data:`CARTESIAN_CURVE_COLOURS`,
  when the ``.ui`` sets none), ``Style_N`` (as ``traceType`` with its pen
  width) and ``symbol_N`` (as ``symbol`` with its size) are carried as caQtDM draws them
  (cacartesianplot.cpp:698-890). ``XaxisLimits``/``YaxisLimits`` are ``"min;max"`` with exactly
  two numbers (cacartesianplot.cpp:958-971) under User scaling; Auto autoscales. Channel scaling
  takes curve 1's display limits at its first connect when ``channels_1`` holds the axis's channel
  (``rangeFromChannel``), with two channel names as limits ``minChannel``/``maxChannel``
  (lib:3310-3386, 6338-6370; see :func:`_channel_axis`). The X axis type ``time`` is ``timeScale``;
  a Y axis of type ``time`` is drawn linear, as caQtDM draws it (cacartesianplot.cpp:1119-1121);
  ``numberOfXticks`` is the X axis's ``ticks`` (5 when silent, at least 1, cacartesianplot.h:369).

A caCartesianPlot's acquisition (see :func:`_cartesian_acquisition`): ``triggerChannel`` and
``eraseChannel`` are ``triggerChannel`` / ``eraseChannel`` (lib:3262-3302), ``eraseMode`` beside an erase channel
``eraseMode``; ``countNumOrChannel`` is ``count`` or ``countChannel`` as ``hasCountNumber`` classifies the text as
written (lib:3275-3277, cacartesianplot.cpp:293-299); ``plotMode`` is ``plotMode``, ``stopAtCount`` when silent
beside a count; ``XaxisSyncGroup`` 1 or more is ``alignGroup`` (lib:893-906, 11032-11063). Everything else the
target has no place for is listed as dropped. caQtDM's colours are ``background`` the canvas, ``foreground`` the
band around it, ``scaleColor`` the axes and ``gridColor`` the dashed grid; both plots carry them
as ``backgroundColor``, ``surroundColor``, ``foregroundColor`` and ``gridColor``, caQtDM's class
defaults included (castripplot.cpp:168-172, cacartesianplot.cpp:68-72). Where the ``.ui`` is
silent the plots also carry caQtDM's grid (on) and legend (on for the strip plot, off for the
cartesian plot). A cartesian curve's legend entry is ``"X / Y"`` as caQtDM's, ``" / Y"`` for a Y-only curve. caQtDM
spells the colours and the grid ``foreground``/``background``/``grid`` (castripplot.h:165-169,
cacartesianplot.h:130-134) and the X axis type ``XaxisType`` (castripplot.h:97,
cacartesianplot.h:147); a strip channel's JSON monitor suffix (``PV.{"caqtdm_monitor":…}``)
stays out of the trace name.

``caWaterfallPlot`` (caQtDM bf3df34 ``ctl/cawaterfallplot.h:202-230``, ``cawaterfallplot.cpp:39-118``,
setup lib:3410-3450) becomes a ``waterfall-plot``. A prop equal to caQtDM's constructor default is
omitted, so the widget's own default applies:

- ``channel`` gives ``pv`` and ``countNumOrChannel`` either ``count`` (a whole number, as ``hasCountNumber``
  reads it; 0 the default) or ``countChannel`` (any other text), each channel through :meth:`Context.channel`;
- ``NumberOfTraces`` gives ``rows`` (default 200, ``nbRows``);
- ``units`` Monitor gives ``updateMode: monitor``; Millisecond (the default), Second and Minute give the period
  in milliseconds as ``periodMs``, floored at 100 as ``defineTimerUpdate`` floors it (default 200);
- ``IntensityMin`` / ``IntensityMax`` (defaults 0 / 1000) give ``intensityMin`` / ``intensityMax``;
  ``IntensityScalingMin`` / ``IntensityScalingMax`` (``Channel`` on both ends by default) give
  ``intensityFromPV`` (``both`` the default, ``min``, ``max`` or ``none``, lib:6440-6460);
- ``ColorMap`` gives ``colorMap`` (``spectrum_wavelength`` the default; ``grey``, ``spectrum_hot`` -> ``hot``,
  ...); ``spectrum_custom`` with more than two ``customColorMap`` entries gives ``custom`` with
  ``customColors`` (split on ``;``, ``cawaterfallplot.h:273``) and ``discreteCustomColorMap`` true
  ``discreteCustomColors``; with two or fewer caQtDM falls back to the wavelength map (cpp:470-475), and so
  does the converted plot;
- ``Title`` / ``TitleX`` / ``TitleY`` give ``title`` / ``xTitle`` / ``yTitle``; ``grid`` false gives ``showGrid:
  false`` (the grid is attached and shown at construction, cpp:84-86); ``XaxisEnabled`` / ``YaxisEnabled``
  false give ``showXAxis`` / ``showYAxis`` false.

Not carried, warned (ND-16): the demo curve a per-period caWaterfallPlot draws until its first array arrives
(``TimeOut``, cpp:370-404); the converted plot draws nothing before then.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from pydmconverter.bob.stripchart import DEFAULT_SPAN_S
from pydmconverter.caqtdm import softpv
from pydmconverter.caqtdm.macros import normalize_text
from pydmconverter.ir.source import SourceNode
from pydmconverter.ir.transforms import strip_protocol

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context
    from pydmconverter.caqtdm.parser import CaWidget

__all__ = [
    "ALIGN_GROUP_WARNING",
    "CHANNEL_ENTRIES_WARNING",
    "COUNT_MACRO_WARNING",
    "LIMITS_WARNING",
    "STRIP_DEFAULTS",
    "CARTESIAN_DEFAULTS",
    "LOWERERS",
    "MAX_CARTESIAN_CURVES",
    "MAX_STRIP_CHANNELS",
    "PERIOD_WARNING",
    "STRIP_CHANNELS_WARNING",
    "STRIP_SYNC_GROUP_WARNING",
    "WATERFALL_COUNT_WARNING",
    "WATERFALL_DEMO_WARNING",
    "WATERFALL_ROWS_WARNING",
    "WATERFALL_TYPE",
    "X_ONLY_WARNING",
]

MAX_STRIP_CHANNELS = 7
MAX_CARTESIAN_CURVES = 6

STRIP_CHANNELS_WARNING = "{widget}: more than {limit} channels; {extra} not carried"
PERIOD_WARNING = "{widget}: period {period!r} {units} is not a positive time span; 60 seconds shown"
CHANNEL_ENTRIES_WARNING = "{widget}: channels_{index} {text!r} has more than two entries; the first two are used"
X_ONLY_WARNING = "{widget}: curve {index} plots X {channel!r} against its index; the target has no index axis for Y"
LIMITS_WARNING = "{widget}: {axis} limits {text!r} are not two numbers 'min;max'; the axis autoscales"
COUNT_MACRO_WARNING = (
    "{widget}: countNumOrChannel {value!r} is one macro reference, which caQtDM reads as a point count once expanded; "
    "not carried, every curve plots all its points"
)
ALIGN_GROUP_WARNING = (
    "{widget}: XaxisSyncGroup {value} is a negative group; not carried, the plot's Y axis width is not matched to "
    "its group's"
)
STRIP_SYNC_GROUP_WARNING = (
    "{widget}: XaxisSyncGroup {value} is not carried; the strip chart's Y axis width is not matched to its group's"
)

# caQtDM's plot colours when the .ui sets none (castripplot.cpp:168-172, cacartesianplot.cpp:68-72); Qt::gray is
# #a0a0a4.
STRIP_DEFAULTS = {"background": "#000000", "foreground": "#85bee8", "scaleColor": "#000000", "gridColor": "#a0a0a4"}
CARTESIAN_DEFAULTS = {"background": "#000000", "foreground": "#ffffff", "scaleColor": "#000000", "gridColor": "#a0a0a4"}
# Each curve's colour when the .ui sets no ``color_N`` (Designer writes none left at its default): caStripPlot's
# white, red, yellow, cyan, magenta, green, blue (castripplot.cpp:174-180), caCartesianPlot's white, red,
# yellow, blue, green, magenta (cacartesianplot.cpp:150-155).
STRIP_CURVE_COLOURS = ("#ffffff", "#ff0000", "#ffff00", "#00ffff", "#ff00ff", "#00ff00", "#0000ff")
CARTESIAN_CURVE_COLOURS = ("#ffffff", "#ff0000", "#ffff00", "#0000ff", "#00ff00", "#ff00ff")
# Read by the later steps (visibility, soft channels), so never listed as dropped here.
_LATER_STEPS = frozenset({"visibility", "visibilityCalc"})
# caQtDM units -> seconds per unit (castripplot.h).
_UNIT_SECONDS = {"Millisecond": 0.001, "Second": 1.0, "Minute": 60.0}
# caCartesianPlot eraseMode / plotMode -> eraseMode / plotMode (cacartesianplot.h:211-218); the .ui writes the value
# name with or without the enum's own name (``caCartesianPlot::eraMode::ifzero``).
_ERASE_MODES = {"ifnotzero": "ifNotZero", "ifzero": "ifZero"}
_PLOT_MODES = {"PlotNPointsAndStop": "stopAtCount", "PlotLastNPoints": "lastCount"}
# A countNumOrChannel that is one macro reference and nothing else, ``$(N)`` or ``${N}``.
_MACRO_ONLY = re.compile(r"^\s*\$(\([^()$]*\)|\{[^{}$]*\})\s*$")
# QString::toInt's range: integer text outside it is not a number to caQtDM.
_QT_INT_RANGE = (-(2**31), 2**31 - 1)
# caCartesianPlot symbol_N -> the shape caQtDM's myMarker draws (cacartesianplot.cpp:698-736): Rect draws an
# ellipse, Triangle and UTriangle both point up, anything else draws no symbol.
_SYMBOLS = {
    "NoSymbol": "none",
    "Ellipse": "circle",
    "Rect": "circle",
    "Diamond": "diamond",
    "Triangle": "triangle",
    "DTriangle": "triangleDown",
    "UTriangle": "triangle",
    "LTriangle": "triangleLeft",
    "RTriangle": "triangleRight",
    "Cross": "cross",
    "XCross": "x",
    "HLine": "hline",
    "VLine": "vline",
    "Star1": "star1",
    "Star2": "star2",
    "Hexagon": "hexagon",
}
# caCartesianPlot Style_N -> traceType (myStyle / setStyle, cacartesianplot.cpp:738-759, 841-858); any other
# value draws Lines.
_TRACE_TYPES = {
    "NoCurve": "none",
    "Lines": "line",
    "ThinLines": "line",
    "Sticks": "sticks",
    "HorSticks": "horizontalSticks",
    "Steps": "step",
    "Dots": "none",
    "FatDots": "none",
    "FillUnder": "fill",
}
# The styles caQtDM draws with a cosmetic 1 px pen (setColor, cacartesianplot.cpp:820-823).
_THIN_STYLES = frozenset({"ThinLines", "Dots"})
# caStripPlot XaxisType -> timeAxis (castripplot.h:194; TimeScale is the default, castripplot.cpp:77) and units ->
# elapsedUnit, which ValueScale labels count in (castripplot.cpp:419-423, 877-887).
_STRIP_TIME_AXES = {"ValueScale": "elapsed", "TimeScale": "clock", "TimeScaleFix": "clockFixed"}
_ELAPSED_UNITS = {"Millisecond": "millisecond", "Second": "second", "Minute": "minute"}
# numberOfXticks when the .ui is silent: castripplot.cpp:80, cacartesianplot.cpp:56.
STRIP_X_TICKS = 6
CARTESIAN_X_TICKS = 5
# The range a caCartesianPlot X axis is pinned at once the .ui sets XaxisType or numberOfXticks (setXaxisType,
# cacartesianplot.cpp:1086-1087, 1102-1105): 0..1000, or an hour in milliseconds on a time axis.
_PINNED_X_RANGE = {"linear": (0.0, 1000.0), "time": (0.0, 3600000.0)}
# caStripPlot YaxisScalingMin_N / YaxisScalingMax_N -> minSource / maxSource; Channel is caQtDM's default.
_STRIP_SOURCES = {"Channel": "channel", "User": "stated"}


def _number(value: Any) -> float | None:
    """A finite float from a property value or text, else ``None``."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(str(value).strip()) if not isinstance(value, (int, float)) else float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _text(widget: CaWidget, key: str, warnings: list[str]) -> str:
    text, found = normalize_text(str(widget.props.get(key, "") or ""))
    warnings.extend(found)
    return text


def _dropped(widget: CaWidget, used: set[str]) -> list[str]:
    """caQtDM properties neither carried nor left for a later step, in source order."""
    return [key for key in widget.props if key not in used and key not in _LATER_STEPS]


def _colour(widget: CaWidget, key: str, used: set[str]) -> str | None:
    value = widget.props.get(key)
    if isinstance(value, str) and value.startswith("#"):
        used.add(key)
        return value
    return None


def _first(widget: CaWidget, *keys: str) -> str | None:
    """The first of ``keys`` the widget sets (caQtDM's spelling first, then a legacy one)."""
    return next((key for key in keys if key in widget.props), None)


def _grid(widget: CaWidget) -> bool:
    """``grid`` (or ``Grid``); both plots turn the grid on by default (castripplot.cpp:171, cacartesianplot.cpp:71)."""
    key = _first(widget, "grid", "Grid")
    return bool(widget.props[key]) if key else True


def _plot_colour(widget: CaWidget, keys: tuple[str, ...], default: str, used: set[str]) -> str:
    """The first of ``keys`` the widget sets as a colour, else caQtDM's ``default``."""
    source = _first(widget, *keys)
    colour = _colour(widget, source, used) if source else None
    return colour if colour is not None else default


def _x_ticks(widget: CaWidget, default: int, used: set[str]) -> int:
    """``numberOfXticks``, caQtDM's ``default`` when silent; both setters clamp it to at least 1
    (castripplot.cpp:402, cacartesianplot.h:369)."""
    if "numberOfXticks" not in widget.props:
        return default
    used.add("numberOfXticks")
    number = _number(widget.props["numberOfXticks"])
    return default if number is None else max(1, int(number))


def _qt_round(value: float) -> int:
    """``qRound`` of a non-negative value: halves round up."""
    return int(math.floor(value + 0.5))


# A channel's JSON filter suffix, ``PV.{"caqtdm_monitor":{...}}`` (lib channel options).
_JSON_SUFFIX = re.compile(r"\.\{.*\}\s*$")


# --------------------------------------------------------------------------
# caStripPlot
# --------------------------------------------------------------------------
def _time_range(widget: CaWidget, warnings: list[str], used: set[str]) -> float:
    used.update({"period", "units"})
    units = str(widget.props.get("units", "Second"))
    period = _number(widget.props.get("period", 60))
    if period is None or period <= 0 or units not in _UNIT_SECONDS:
        warnings.append(PERIOD_WARNING.format(widget=widget.label, period=widget.props.get("period"), units=units))
        return DEFAULT_SPAN_S
    return period * _UNIT_SECONDS[units]


def _strip_axis(widget: CaWidget, index: int, autoscale: bool, used: set[str]) -> dict[str, Any]:
    """Curve ``index``'s value axis: its stated range and where each end comes from.

    caQtDM sets a Channel end from the channel's display limit at connect and, when the resulting limits are
    equal, shows 0..10 (caqtdm_lib.cpp:6486-6495); the viewer applies that rule from ``minSource``/``maxSource``,
    so equal stated limits are carried as they are."""
    props = widget.props
    keys = (
        f"YaxisScalingMin_{index}",
        f"YaxisScalingMax_{index}",
        f"YaxisLimitsMin_{index}",
        f"YaxisLimitsMax_{index}",
    )
    used.update(key for key in keys if key in props)
    low, high = _number(props.get(keys[2], 0.0)), _number(props.get(keys[3], 100.0))
    return {
        "title": "",
        "autoscale": autoscale,
        "logScale": str(props.get("YAxisType", "linear")) == "log10",
        "minimum": 0.0 if low is None else low,
        "maximum": 100.0 if high is None else high,
        "grid": _grid(widget),
        "visible": index == 1 and bool(props.get("YaxisEnabled", True)),
        "minSource": _STRIP_SOURCES.get(str(props.get(keys[0], "Channel")), "channel"),
        "maxSource": _STRIP_SOURCES.get(str(props.get(keys[1], "Channel")), "channel"),
    }


def _strip_traces(
    widget: CaWidget, entries: list[str], autoscale: bool, ctx: Context, warnings: list[str], used: set[str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """One trace and one value axis per channel entry."""
    props = widget.props
    traces: list[dict[str, Any]] = []
    axes: list[dict[str, Any]] = []
    for index, entry in enumerate(entries, start=1):
        label, found = normalize_text(_JSON_SUFFIX.sub("", entry))
        warnings.extend(found)
        # castripplot.h curvStyle {Lines, FillUnder}: FillUnder fills under the curve in its colour.
        style = props.get(f"Style_{index}")
        if style is not None:
            used.add(f"Style_{index}")
        trace: dict[str, Any] = {
            "pv": ctx.channel(entry, warnings),
            "name": label,
            "axis": index - 1,
            "traceType": "fill" if str(style) == "FillUnder" else "line",
            "lineWidth": 1,
        }
        color = _colour(widget, f"color_{index}", used)
        if color is None and index <= len(STRIP_CURVE_COLOURS):
            color = STRIP_CURVE_COLOURS[index - 1]
        if color is not None:
            trace["color"] = color
        traces.append(trace)
        axes.append(_strip_axis(widget, index, autoscale, used))
    return traces, axes


def _lower_strip(widget: CaWidget, ctx: Context) -> SourceNode:
    warnings: list[str] = []
    used: set[str] = {"channels"}
    props = widget.props
    name = widget.label
    qt_props: dict[str, Any] = {"timeRange": _time_range(widget, warnings, used)}
    # castripplot.cpp:378-423: the time axis's labels and ticks. ValueScale counts in the .ui's unit; an unknown
    # unit is shown as 60 seconds (PERIOD_WARNING), so it counts in seconds.
    if "XaxisType" in props:
        used.add("XaxisType")
    time_axis = _STRIP_TIME_AXES.get(str(props.get("XaxisType", "TimeScale")), "clock")
    qt_props["caTimeAxis"] = time_axis
    if time_axis == "elapsed":
        qt_props["caElapsedUnit"] = _ELAPSED_UNITS.get(str(props.get("units", "Second")), "second")
    qt_props["caXTicks"] = _x_ticks(widget, STRIP_X_TICKS, used)

    title = _text(widget, "Title", warnings)
    if "Title" in props:
        used.add("Title")
        qt_props["title"] = title
    x_title = _text(widget, "TitleX", warnings)
    if "TitleX" in props:
        used.add("TitleX")
        qt_props["caXTitle"] = x_title

    entries = [entry.strip() for entry in str(props.get("channels", "") or "").split(";")]
    entries = [entry for entry in entries if entry]
    if len(entries) > MAX_STRIP_CHANNELS:
        extra = ", ".join(entries[MAX_STRIP_CHANNELS:])
        warnings.append(STRIP_CHANNELS_WARNING.format(widget=name, limit=MAX_STRIP_CHANNELS, extra=extra))
        entries = entries[:MAX_STRIP_CHANNELS]

    for key in ("YAxisScaling", "YAxisType", "grid", "Grid", "YaxisEnabled", "LegendEnabled"):
        if key in props:
            used.add(key)
    # castripplot.cpp:182, 1354-1358: XaxisEnabled false hides the time axis, its labels and its title.
    if isinstance(props.get("XaxisEnabled"), bool):
        used.add("XaxisEnabled")
        qt_props["caShowXAxis"] = props["XaxisEnabled"]
    # lib:909-922, 11066-11097: strip plots of one group share their Y axis width; the target has no field for it.
    if "XaxisSyncGroup" in props:
        used.add("XaxisSyncGroup")
        group = _number(props["XaxisSyncGroup"])
        if group is not None and int(group) != 0:
            warnings.append(STRIP_SYNC_GROUP_WARNING.format(widget=name, value=int(group)))
    autoscale = str(props.get("YAxisScaling", "fixedScale")) in ("autoScale", "selectiveAutoScale")

    traces, axes = _strip_traces(widget, entries, autoscale, ctx, warnings, used)
    if axes:
        axes[0]["title"] = _text(widget, "TitleY", warnings)
        if "TitleY" in props:
            used.add("TitleY")

    qt_props["traces"] = traces
    qt_props["yAxes"] = axes or [
        {
            "title": "",
            "autoscale": True,
            "logScale": False,
            "minimum": 0.0,
            "maximum": 10.0,
            "grid": False,
            "visible": True,
        }
    ]
    # castripplot.cpp:171-172, 184: the grid (gray) and the legend are on unless the .ui turns them off.
    qt_props["showLegend"] = bool(props.get("LegendEnabled", True))
    qt_props["showGrid"] = _grid(widget)
    # castripplot.cpp:1451-1478: ``background`` is the canvas, ``scaleColor`` the ticks, tick labels
    # and titles, ``foreground`` the plot's own palette: the band around the canvas where the
    # scales and titles sit (setPalette(QPalette(c))), ``gridColor`` the dashed grid (castripplot.cpp:1418).
    # Defaults black, black, (133,190,232) and gray (castripplot.cpp:168-172).
    canvas = _plot_colour(widget, ("background", "Background"), STRIP_DEFAULTS["background"], used)
    scale = _plot_colour(widget, ("scaleColor",), STRIP_DEFAULTS["scaleColor"], used)
    qt_props["backgroundColor"], qt_props["foregroundColor"] = canvas, scale
    surround = _plot_colour(widget, ("foreground", "Foreground"), STRIP_DEFAULTS["foreground"], used)
    qt_props["caSurroundColor"] = surround
    qt_props["caGridColor"] = _plot_colour(widget, ("gridColor",), STRIP_DEFAULTS["gridColor"], used)

    return SourceNode(
        qt_class=None,
        qt_props=qt_props,
        registry_id="strip-chart",
        geometry=widget.geometry or (0, 0, 0, 0),
        raw_class=widget.cls,
        warnings=warnings,
        dropped_props=_dropped(widget, used),
    )


# --------------------------------------------------------------------------
# caCartesianPlot
# --------------------------------------------------------------------------
def _split_channels(widget: CaWidget, index: int, warnings: list[str]) -> tuple[str, str] | None:
    """``channels_N`` -> (X text, Y text); ``"X"`` is X only, ``";Y"`` Y only; ``None`` when empty."""
    text = str(widget.props.get(f"channels_{index}", "") or "").strip()
    if not text:
        return None
    parts = [part.strip() for part in text.split(";")]
    if len(parts) > 2:
        warnings.append(CHANNEL_ENTRIES_WARNING.format(widget=widget.label, index=index, text=text))
    x_text = parts[0]
    y_text = parts[1] if len(parts) > 1 else ""
    if not x_text and not y_text:
        return None
    return x_text, y_text


def _style(widget: CaWidget, index: int, curve: dict[str, Any], used: set[str]) -> None:
    """``Style_N`` and ``symbol_N`` -> traceType, lineWidth, symbol and symbolSize, as caQtDM draws them.

    The pens and symbols scale with the plot's height and ``symbolResizeFactor``, as setColor and setSymbol
    size them once the plot is set up and connected (cacartesianplot.cpp:808-832, 880-890): a thick pen is
    ``max(2, qRound(height * factor / 70))``, a symbol ``max(2, qRound(height * factor / 50))``. ThinLines and
    Dots draw a 1 px pen and FillUnder outlines its fill with a 2 px pen (in scaleColor, ``foregroundColor``).
    Dots and FatDots draw a square dot of the pen's width at each point, carried as a square symbol when the
    curve has no symbol of its own."""
    props = widget.props
    height = (widget.geometry or (0, 0, 0, 0))[3]
    factor = _number(props.get("symbolResizeFactor"))
    if "symbolResizeFactor" in props:
        used.add("symbolResizeFactor")
    factor = 1.0 if factor is None else factor
    thick = max(2, _qt_round(height * factor / 70.0))
    symbol_size = max(2, _qt_round(height * factor / 50.0))

    style = str(props.get(f"Style_{index}", "Lines"))
    if f"Style_{index}" in props:
        used.add(f"Style_{index}")
    symbol = "none"
    if f"symbol_{index}" in props:
        used.add(f"symbol_{index}")
        symbol = _SYMBOLS.get(str(props[f"symbol_{index}"]), "none")

    curve["traceType"] = _TRACE_TYPES.get(style, "line")
    curve["lineStyle"] = 1
    curve["lineWidth"] = 1 if style in _THIN_STYLES else 2 if style == "FillUnder" else thick
    if symbol != "none":
        curve["symbol"] = symbol
        curve["symbolSize"] = symbol_size
    elif style in ("Dots", "FatDots"):
        curve["symbol"] = "square"
        curve["symbolSize"] = curve["lineWidth"]
    else:
        curve["symbol"] = "none"


def _user_limits(widget: CaWidget, axis: str, warnings: list[str]) -> tuple[float, float] | None:
    """User scaling: ``<axis>axisLimits`` as (min, max), or ``None`` (autoscale, warned) when it is not two
    numbers."""
    text = str(widget.props.get(f"{axis}axisLimits", "") or "")
    parts = [_number(part) for part in text.split(";")]
    if len(parts) != 2 or None in parts:
        warnings.append(LIMITS_WARNING.format(widget=widget.label, axis=axis, text=text))
        return None
    low, high = parts
    return low, high  # type: ignore[return-value]


def _channel_axis(
    widget: CaWidget, axis: str, kind: str, ctx: Context, warnings: list[str], fields: dict[str, Any]
) -> None:
    """A Channel-scaled axis, as caQtDM sets it up (lib:3310-3386) and connects it (lib:6338-6370).

    The limits text (``"0;1"`` when the ``.ui`` is silent, cacartesianplot.cpp:164-165) is two numbers, shown
    until the first connect (equal numbers show 0..10, ``setScaleX``/``setScaleY``), or two channels whose values
    move one end each (``minChannel``/``maxChannel``); any other text sets nothing. Without numbers the axis keeps
    its state after ``.ui`` load: autoscaled, except an X axis whose ``.ui`` sets ``XaxisType`` or
    ``numberOfXticks``, which ``setXaxisType`` pinned at 0..1000 (an hour on a time axis, cacartesianplot.cpp:1086,
    1105). When ``channels_1`` holds the axis's channel, curve 1's display limits replace that range at its first
    connect (``rangeFromChannel``; that curve is ``curves[0]``). Two numbers beside a ``channels_1`` written ``;Y``
    (for X) or ``X;`` (for Y) switch the axis to plain autoscale at setup (lib:3321-3322, 3362-3363)."""
    props = widget.props
    index = 0 if axis == "X" else 1
    slot = str(props.get("channels_1", "") or "").split(";")
    holds_channel = len(slot) > index and bool(slot[index].strip())

    text = str(props.get(f"{axis}axisLimits", "0;1") or "")
    parts = text.split(";")
    named = len(parts) == 2 and all(part.strip() for part in parts)
    numbers = [_number(part) for part in parts] if named else []
    stated: tuple[float, float] | None = None
    if named and None not in numbers:
        if len(slot) == 2 and not slot[index].strip():
            fields.update(minRange=0.0, maxRange=100.0, autoRange=True)
            return
        low, high = numbers
        stated = (0.0, 10.0) if low == high else (low, high)  # type: ignore[assignment]
    elif axis == "X" and kind in _PINNED_X_RANGE and _first(widget, "XaxisType", "XAxisType", "numberOfXticks"):
        stated = _PINNED_X_RANGE[kind]

    if holds_channel:
        fields["rangeFromChannel"] = True
        fields["autoRange"] = False
        if stated is not None:
            fields["minRange"], fields["maxRange"] = stated
    elif stated is not None:
        fields.update(minRange=stated[0], maxRange=stated[1], autoRange=False)
    else:
        fields.update(minRange=0.0, maxRange=100.0, autoRange=True)
    if named and None in numbers:
        fields["minChannel"] = ctx.channel(parts[0], warnings)
        fields["maxChannel"] = ctx.channel(parts[1], warnings)


def _cartesian_axis(
    widget: CaWidget, axis: str, name: str, ctx: Context, warnings: list[str], used: set[str]
) -> dict[str, Any]:
    props = widget.props
    title_key = f"Title{axis}"
    type_key = _first(widget, f"{axis}axisType", f"{axis}AxisType") or f"{axis}AxisType"
    scaling_key, limits_key = f"{axis}axisScaling", f"{axis}axisLimits"
    label = _text(widget, title_key, warnings)
    used.update(key for key in (title_key, type_key, scaling_key, limits_key) if key in props)
    # A Y axis of type time is drawn linear (setYaxisType, cacartesianplot.cpp:1119-1121).
    kind = str(props.get(type_key, "linear"))
    if kind not in ("log10", "time") or (axis == "Y" and kind == "time"):
        kind = "linear"
    fields: dict[str, Any] = {"name": name, "label": label}
    scaling = str(props.get(scaling_key, "Auto"))
    if scaling == "Channel":
        _channel_axis(widget, axis, kind, ctx, warnings, fields)
    else:
        limits = _user_limits(widget, axis, warnings) if scaling == "User" else None
        fields["minRange"] = limits[0] if limits else 0.0
        fields["maxRange"] = limits[1] if limits else 100.0
        fields["autoRange"] = limits is None
    fields["logMode"] = kind == "log10"
    fields["grid"] = _grid(widget)
    fields["visible"] = bool(props.get(f"{axis}axisEnabled", True))
    if axis == "X":
        # cacartesianplot.cpp:1059-1105: a time axis reads ms since the epoch; a linear or time axis is cut into
        # numberOfXticks equal steps (a log axis ignores it).
        if kind == "time":
            fields["timeScale"] = True
        fields["ticks"] = _x_ticks(widget, CARTESIAN_X_TICKS, used)
    return fields


def _carry_vector(ctx: Context, curve: dict[str, Any], axis: str) -> None:
    """A curve channel that is a vector caCalc's soft variable carries its members (``yElementChannels`` or
    ``xElementChannels``), as a soft caWaveTable carries ``elementChannels``: the viewer composes the array.
    caQtDM reads an X or a Y channel through the same monitor (caqtdm_lib.cpp:3205-3240), so either may be one."""
    members = softpv.vector_members(ctx, curve.get(f"{axis}_channel"))
    if members is not None:
        curve[f"{axis}ElementChannels"] = [strip_protocol(member) if member else None for member in members]


def _cartesian_curves(widget: CaWidget, ctx: Context, warnings: list[str], used: set[str]) -> list[dict[str, Any]]:
    """One curve per non-empty ``channels_N``: its channels, legend name, colour and style."""
    props = widget.props
    name = widget.label
    curves: list[dict[str, Any]] = []
    for index in range(1, MAX_CARTESIAN_CURVES + 1):
        key = f"channels_{index}"
        if key in props:
            used.add(key)
        pair = _split_channels(widget, index, warnings)
        if pair is None:
            continue
        x_text, y_text = pair
        # The legend entry is "X / Y" (updateLegendsPV, cacartesianplot.cpp:198-216), so two curves on one Y channel
        # keep two entries. The pair is the ";"-split list (setPV, cacartesianplot.h:410), so a Y-only curve reads
        # " / Y" and an X-only "X / ", as caQtDM writes them.
        paired = ";" in str(props.get(key, ""))
        label, found = normalize_text(f"{x_text} / {y_text}" if paired else x_text)
        warnings.extend(found)
        curve: dict[str, Any] = {"name": label}
        if x_text:
            curve["x_channel"] = ctx.channel(x_text, warnings)
            _carry_vector(ctx, curve, "x")
        if y_text:
            curve["y_channel"] = ctx.channel(y_text, warnings)
            _carry_vector(ctx, curve, "y")
        else:
            warnings.append(X_ONLY_WARNING.format(widget=name, index=index, channel=x_text))
        color = _colour(widget, f"color_{index}", used)
        curve["color"] = color if color is not None else CARTESIAN_CURVE_COLOURS[index - 1]
        _style(widget, index, curve, used)
        curve["yAxisName"] = "y0"
        curves.append(curve)
    return curves


def _cartesian_count(widget: CaWidget, ctx: Context, qt_props: dict[str, Any], warnings: list[str]) -> bool:
    """``countNumOrChannel`` as caQtDM classifies the text as written, before macro expansion: integer text
    (``QString::toInt``, ``hasCountNumber``, cacartesianplot.cpp:293-299) of at least 1 is ``count``, 0 or less no
    cap; any other text is the count channel (lib:3275-3287). Text that is one macro reference and nothing else is
    a channel to that test but a number in ``setCountPV`` once expanded (cacartesianplot.cpp:280-291), which the
    target cannot carry: warned, not emitted. Returns whether a count or count channel was emitted."""
    value = widget.props.get("countNumOrChannel")
    if value is None or isinstance(value, bool) or not str(value).strip():
        return False
    text = str(value)
    if _INT_TEXT.match(text) and _QT_INT_RANGE[0] <= int(text) <= _QT_INT_RANGE[1]:
        if int(text) < 1:
            return False
        qt_props["caCount"] = int(text)
        return True
    if _MACRO_ONLY.match(text):
        warnings.append(COUNT_MACRO_WARNING.format(widget=widget.label, value=text.strip()))
        return False
    qt_props["caCountChannel"] = ctx.channel(text, warnings)
    return True


def _cartesian_acquisition(
    widget: CaWidget, ctx: Context, qt_props: dict[str, Any], warnings: list[str], used: set[str]
) -> None:
    """The trigger, erase and count channels, the count and plot mode, the axis group.

    A channel is monitored when its text is not blank (lib:3262-3302). ``eraseMode`` acts only on an erase channel
    (lib:6403-6410), so without one it is not emitted; a silent one is left out, which reads as ``ifNotZero``, the
    enum's first value. caQtDM never initialises ``plotMode`` (cacartesianplot.h:467-468), so beside a count a
    silent one is ``stopAtCount``, the enum's first value and what Qt Designer shows. ``XaxisSyncGroup`` 0 is no
    group (lib:899); a negative group, which caQtDM groups like any other, cannot be carried and is warned.
    """
    props = widget.props
    name = widget.label
    for key in ("triggerChannel", "eraseChannel", "countNumOrChannel", "eraseMode", "plotMode", "XaxisSyncGroup"):
        if key in props:
            used.add(key)
    for key, qt_key in (("triggerChannel", "caTriggerChannel"), ("eraseChannel", "caEraseChannel")):
        text = props.get(key)
        if isinstance(text, str) and text.strip():
            qt_props[qt_key] = ctx.channel(text, warnings)
    erase_mode = _ERASE_MODES.get(_enum_name(widget, "eraseMode"))
    if "caEraseChannel" in qt_props and erase_mode is not None:
        qt_props["caEraseMode"] = erase_mode
    counted = _cartesian_count(widget, ctx, qt_props, warnings)
    plot_mode = _PLOT_MODES.get(_enum_name(widget, "plotMode"))
    if plot_mode is not None:
        qt_props["caPlotMode"] = plot_mode
    elif counted:
        qt_props["caPlotMode"] = "stopAtCount"
    if "XaxisSyncGroup" in props:
        group = _number(props["XaxisSyncGroup"])
        if group is not None and int(group) >= 1:
            qt_props["caAlignGroup"] = int(group)
        elif group is not None and int(group) < 0:
            warnings.append(ALIGN_GROUP_WARNING.format(widget=name, value=int(group)))


def _lower_cartesian(widget: CaWidget, ctx: Context) -> SourceNode:
    warnings: list[str] = []
    used: set[str] = set()
    props = widget.props

    curves = _cartesian_curves(widget, ctx, warnings, used)

    # Every caCartesianPlot is an xy-plot; a curve without an X channel plots against its index.
    qt_props: dict[str, Any] = {"curves": curves}
    _cartesian_acquisition(widget, ctx, qt_props, warnings, used)
    if "Title" in props:
        used.add("Title")
        qt_props["title"] = _text(widget, "Title", warnings)
    used.update(key for key in ("grid", "Grid", "XaxisEnabled", "YaxisEnabled", "LegendEnabled") if key in props)
    qt_props["xAxis"] = _cartesian_axis(widget, "X", "x", ctx, warnings, used)
    qt_props["yAxes"] = [_cartesian_axis(widget, "Y", "y0", ctx, warnings, used)]
    # cacartesianplot.cpp:157: the legend is off unless the .ui turns it on.
    qt_props["showLegend"] = bool(props.get("LegendEnabled", False))
    # cacartesianplot.cpp:771-792: ``background`` is the canvas (default black), ``foreground`` the band around
    # it behind the scales (default white), ``scaleColor`` the axes, legend text and a FillUnder curve's outline
    # (default black), ``gridColor`` the dashed grid (default gray, cacartesianplot.cpp:72, 764).
    qt_props["backgroundColor"] = _plot_colour(
        widget, ("background", "Background"), CARTESIAN_DEFAULTS["background"], used
    )
    qt_props["foregroundColor"] = _plot_colour(widget, ("scaleColor",), CARTESIAN_DEFAULTS["scaleColor"], used)
    qt_props["caSurroundColor"] = _plot_colour(
        widget, ("foreground", "Foreground"), CARTESIAN_DEFAULTS["foreground"], used
    )
    qt_props["caGridColor"] = _plot_colour(widget, ("gridColor",), CARTESIAN_DEFAULTS["gridColor"], used)

    return SourceNode(
        qt_class="PyDMScatterPlot",
        qt_props=qt_props,
        registry_id="xy-plot",
        geometry=widget.geometry or (0, 0, 0, 0),
        raw_class=widget.cls,
        warnings=warnings,
        dropped_props=_dropped(widget, used),
    )


# --------------------------------------------------------------------------
# caWaterfallPlot
# --------------------------------------------------------------------------
WATERFALL_TYPE = "waterfall-plot"
WATERFALL_DEMO_WARNING = (
    "{widget}: caQtDM's demo curve, drawn until the first array arrives, is not carried; nothing is drawn before then"
)
WATERFALL_COUNT_WARNING = "{widget}: countNumOrChannel {value!r} is a negative count; the array's length is drawn"
WATERFALL_ROWS_WARNING = "{widget}: NumberOfTraces {value!r} is negative; caQtDM's 200 rows are kept"

# The spec's defaults: caQtDM's constructor (cawaterfallplot.cpp:44-112, .h:339).
_WATERFALL_ROWS = 200
_WATERFALL_PERIOD_MS = 200
_WATERFALL_MIN_PERIOD_MS = 100
_WATERFALL_INTENSITY = (0.0, 1000.0)
_WATERFALL_UNIT_MS = {"Millisecond": 1.0, "Second": 1000.0, "Minute": 60000.0}
_WATERFALL_MAPS = {
    "grey": "grey",
    "spectrum_hot": "hot",
    "spectrum_heat": "heat",
    "spectrum_jet": "jet",
    "spectrum_custom": "custom",
}
# (IntensityScalingMin is Channel, IntensityScalingMax is Channel) -> intensityFromPV; both is the default.
_WATERFALL_FROM_PV = {(True, False): "min", (False, True): "max", (False, False): "none"}
_INT_TEXT = re.compile(r"^\s*[+-]?\d+\s*$")


def _enum_name(widget: CaWidget, key: str) -> str:
    """An enum's value name: ``caWaterfallPlot::Monitor`` ends in it."""
    value = widget.props.get(key)
    return value.split("::")[-1].strip() if isinstance(value, str) else ""


def _waterfall_count(widget: CaWidget, ctx: Context, qt_props: dict[str, Any], warnings: list[str]) -> None:
    """``countNumOrChannel``: a whole number is the count (``hasCountNumber``, cpp:165-184), other text the count
    channel (lib:3423-3435)."""
    value = widget.props.get("countNumOrChannel")
    if value is None or isinstance(value, bool):
        return
    text = str(value)
    if _INT_TEXT.match(text):
        count = int(text)
        if count < 0:
            warnings.append(WATERFALL_COUNT_WARNING.format(widget=widget.label, value=text.strip()))
        elif count != 0:
            qt_props["caCount"] = count
    elif text.strip():
        qt_props["caCountChannel"] = ctx.channel(text, warnings)


def _waterfall_timing(widget: CaWidget, qt_props: dict[str, Any]) -> None:
    """``units`` and ``period``: Monitor is a row per update; a time unit is a row per period, in milliseconds
    and at least 100 (``defineTimerUpdate``, cpp:351-368)."""
    units = _enum_name(widget, "units") or "Millisecond"
    if units == "Monitor":
        qt_props["caUpdateMode"] = "monitor"
        return
    period = _number(widget.props.get("period"))
    if period is None:
        period = float(_WATERFALL_PERIOD_MS)
    # caQtDM's (int) cast truncates; an unknown unit counts as milliseconds, as caQtDM counts it.
    interval = max(int(period * _WATERFALL_UNIT_MS.get(units, 1.0)), _WATERFALL_MIN_PERIOD_MS)
    if interval != _WATERFALL_PERIOD_MS:
        qt_props["caPeriodMs"] = interval


def _waterfall_intensity(widget: CaWidget, qt_props: dict[str, Any]) -> None:
    for key, prop, default in (
        ("IntensityMin", "caIntensityMin", _WATERFALL_INTENSITY[0]),
        ("IntensityMax", "caIntensityMax", _WATERFALL_INTENSITY[1]),
    ):
        number = _number(widget.props.get(key))
        if number is not None and number != default:
            qt_props[prop] = int(number) if number.is_integer() else number
    from_pv = _WATERFALL_FROM_PV.get(
        (
            _enum_name(widget, "IntensityScalingMin") != "User",
            _enum_name(widget, "IntensityScalingMax") != "User",
        )
    )
    if from_pv:
        qt_props["caIntensityFromPV"] = from_pv


def _waterfall_colours(widget: CaWidget, qt_props: dict[str, Any]) -> None:
    color_map = _WATERFALL_MAPS.get(_enum_name(widget, "ColorMap"))
    custom = widget.props.get("customColorMap")
    entries = custom.split(";") if isinstance(custom, str) else []
    if color_map == "custom" and len(entries) <= 2:
        return  # cawaterfallplot.cpp:470-475: too few colours, the wavelength map
    if color_map:
        qt_props["caColorMap"] = color_map
    if color_map == "custom":
        qt_props["caCustomColors"] = entries
        if widget.props.get("discreteCustomColorMap") is True:
            qt_props["caDiscreteCustomColors"] = True


def _lower_waterfall(widget: CaWidget, ctx: Context) -> SourceNode:
    props = widget.props
    warnings: list[str] = []
    qt_props: dict[str, Any] = {}
    used = {
        "channel",
        "countNumOrChannel",
        "NumberOfTraces",
        "units",
        "period",
        "IntensityMin",
        "IntensityMax",
        "IntensityScalingMin",
        "IntensityScalingMax",
        "ColorMap",
        "customColorMap",
        "discreteCustomColorMap",
        "Title",
        "TitleX",
        "TitleY",
        "grid",
        "XaxisEnabled",
        "YaxisEnabled",
    }

    channel = props.get("channel")
    if isinstance(channel, str) and channel.strip():
        qt_props["channel"] = ctx.channel(channel, warnings)
    _waterfall_count(widget, ctx, qt_props, warnings)

    rows = props.get("NumberOfTraces")
    if isinstance(rows, int) and not isinstance(rows, bool):
        if rows < 0:
            warnings.append(WATERFALL_ROWS_WARNING.format(widget=widget.label, value=rows))
        elif rows != _WATERFALL_ROWS:
            qt_props["caRows"] = rows

    _waterfall_timing(widget, qt_props)
    _waterfall_intensity(widget, qt_props)
    _waterfall_colours(widget, qt_props)

    for key, prop in (("Title", "caTitle"), ("TitleX", "caXTitle"), ("TitleY", "caYTitle")):
        title = _text(widget, key, warnings)
        if title:
            qt_props[prop] = title
    for key, prop in (("grid", "caShowGrid"), ("XaxisEnabled", "caShowXAxis"), ("YaxisEnabled", "caShowYAxis")):
        if props.get(key) is False:
            qt_props[prop] = False

    if qt_props.get("caUpdateMode") != "monitor":
        warnings.append(WATERFALL_DEMO_WARNING.format(widget=widget.label))

    return SourceNode(
        qt_class=None,
        registry_id=WATERFALL_TYPE,
        qt_props=qt_props,
        geometry=widget.geometry or (0, 0, 0, 0),
        raw_class=widget.cls,
        warnings=warnings,
        dropped_props=_dropped(widget, used),
    )


LOWERERS: dict[str, Callable[[CaWidget, Context], SourceNode | None]] = {
    "caStripPlot": _lower_strip,
    "caCartesianPlot": _lower_cartesian,
    "caWaterfallPlot": _lower_waterfall,
}
