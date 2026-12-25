"""Lowerers for caQtDM graphics and containers: caGraphics, caPolyLine, caImage, caFrame, caDoubleTabWidget.

The rules come from the caQtDM source, cited per class (commit bf3df34):

* ``caGraphics`` (cagraphics.h:39-89, cagraphics.cpp:336-439) draws one ``form``: Rectangle
  and Circle become ``rectangle`` and ``ellipse`` filling the widget; Arc becomes ``arc``
  (``startAngle``/``spanAngle`` in degrees); Triangle becomes a three-point ``polygon`` and
  Line a horizontal ``line`` through the vertical centre, both inset by ``lineSize``/2 as
  caQtDM draws them; Arrow becomes a horizontal ``line`` with an arrow head at the end
  (``arrowMode`` Single) or both ends (Double). The pen is ``lineColor``/``lineSize`` and
  ``linestyle`` (Dash is a Qt DotLine, so ``dotted``; BigDash is a Qt DashLine, so
  ``dashed``); ``fillstyle`` Filled fills with ``foreground``.
* ``caPolyLine`` (capolyline.h:41-68, capolyline.cpp:227-290): ``xyPairs`` ``"x,y;x,y"`` in
  widget-local pixels; ``polystyle`` Polygon closes the shape, Polyline is an open ``line``.
* ``caImage`` (caimage.h:43-48) shows its ``filename`` as an ``image-view``; the name passes
  the file-reference check of the Phoebus front-end. ``imageCalc`` picks the frame of a
  multi-frame GIF (caqtdm_lib.cpp:6550-6595): it becomes ``frameChannel``, a formula channel
  over the operand channels ``channel`` (A) to ``channelD``, built as a caCalc's soft channel is
  (:mod:`~pydmconverter.caqtdm.softpv`); a slot no channel fills reads 0. A disconnected operand
  leaves the formula without an answer, so the image keeps its frame and shows the cue, where
  caQtDM reads the operand as 0. A calc the formula cannot carry gives
  ``framePeriodMs`` 0, so the first frame shows, with a warning naming the calc. A picture of one
  frame ignores the calc in caQtDM too (caqtdm_lib.cpp:6542-6543). Without a calc caQtDM cycles
  the frames every ``delayMilliseconds`` (default 500; caqtdm_lib.cpp:1779-1783, caimage.cpp:44,
  119-139; 0 shows the first frame): that is ``framePeriodMs``.
* ``caFrame`` (caframe.h:35-65) is a container (``frame``). Its ``macro`` was already applied
  to its descendants by the orchestrator's pre-pass; ``visibilityMode`` belongs to the
  visibility step. The ``frame`` target carries shape, shadow, ``lineWidth``/``midLineWidth``,
  the line colour (``background``, default Qt::gray, caframe.cpp:30-55) and the fill
  (``background`` when ``backgroundMode`` is Filled). :func:`frame_qt_props` builds those Qt
  props for any QFrame on the caQtDM path.
* ``caDoubleTabWidget`` (cadoubletabwidget.h:73-76) has a horizontal and a vertical tab bar.
  caQtDM finds a page by its object name ``Page_<row>_<col>`` (cadoubletabwidget.cpp:153-166),
  whatever its place in the file. When every page's name parses and the pages fill a dense
  rows x columns grid (:func:`double_tab_grid`), the pages are emitted row-major (the
  orchestrator's page-switch step reorders the lowered children) and the node carries
  ``pageGrid`` ``{columns}``. With both item lists set it also carries
  ``pageGrid.rowBar``: the viewer draws the two bars (cadoubletabwidget.cpp:59-62), titling column
  tab c by the page at row 0, column c, and row tab r by ``pageGrid.rowTitles[r]``, itemsVertical's
  item r. The pages of row 0 are named by their column's item, the first page of each later row by
  its row's item, and every other page ``<row item> / <column item>``.
  A grid with one item list keeps one bar, each page named by the items of its row and column.
  Pages that do not fill a dense grid keep their file order, on one bar whose tab names combine
  both items (:data:`DOUBLE_TAB_WARNING`).

``tiltAngle`` on a caImage and on a caGraphics of any form but Arc becomes ``contentRotation``
(degrees clockwise, taken modulo 360); an arc's tilt is consumed silently, because caQtDM does
not turn arcs. An ``arrowMode`` the target cannot draw is listed as dropped with a warning. Channels, visibility and
colour modes are left on the widget for the later steps; every other property not carried is listed as dropped.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydmconverter.bob.gates import FILE_REFERENCE_WARNING, file_reference
from pydmconverter.caqtdm.calc import MACRO_REASON, REGEX_REASON, translate_calc, untranslatable_reason
from pydmconverter.caqtdm.macros import normalize_text
from pydmconverter.caqtdm.parser import double_tab_cells, double_tab_items, double_tab_row_titles
from pydmconverter.caqtdm.passes import number as _number
from pydmconverter.caqtdm.softpv import _calc_url, _compose, _Formula
from pydmconverter.ir.formula import parse_calc_url
from pydmconverter.ir.source import SourceNode

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context
    from pydmconverter.caqtdm.parser import CaWidget

__all__ = [
    "ARROW_WARNING",
    "CAFRAME_DEFAULT_BACKGROUND",
    "CONTENT_ROTATION",
    "DEFAULT_LINE_COLOR",
    "DOUBLE_TAB_WARNING",
    "FRAME_BACKGROUND",
    "FRAME_CHANNEL",
    "FRAME_FOREGROUND",
    "FRAME_LINE_WIDTH",
    "FRAME_MID_LINE_WIDTH",
    "FRAME_PERIOD",
    "FRAME_QT_KEYS",
    "IMAGE_CALC_GAP_WARNING",
    "IMAGE_CALC_UNCARRIED_WARNING",
    "LOWERERS",
    "NO_POINTS_WARNING",
    "POINTS_WARNING",
    "double_tab_grid",
    "frame_qt_props",
]

ARROW_WARNING = "{widget}: arrowMode {mode} is not carried by a {form}; dropped"
NO_POINTS_WARNING = "{widget}: caPolyLine has no xyPairs points; caQtDM draws nothing, so the line is hidden"
POINTS_WARNING = "{widget}: xyPairs item {item!r} is not an 'x,y' pair; skipped"
# An imageCalc the formula channel cannot carry. The first frame shows (framePeriodMs 0).
IMAGE_CALC_UNCARRIED_WARNING = (
    "{widget}: imageCalc {calc!r} cannot be carried ({reason}); the image shows its first frame"
)
# A named gap, distinct from the fallback above: an imageCalc with a %/regex/ form
# (no regex function in the Formula Engine) or one that holds a macro (not expanded at run time). The first frame
# shows, as for the fallback.
IMAGE_CALC_GAP_WARNING = "{widget}: imageCalc {calc!r} is not carried: {reason}; the image shows its first frame"
_NAMED_GAPS = (REGEX_REASON, MACRO_REASON)
DOUBLE_TAB_WARNING = "{widget}: the horizontal and vertical tab bars become one tab bar with combined names"

# caimage.cpp:44: the frame timer's default period, ms.
_IMAGE_DELAY = 500
# Qt keys of the image-view and shape registry entries (-> IR frameChannel, framePeriodMs,
# contentRotation). caQtDM-only, so the PyDM ``.ui`` and ``.bob`` paths cannot hit them.
FRAME_CHANNEL = "caFrameChannel"
FRAME_PERIOD = "caFramePeriodMs"
CONTENT_ROTATION = "caContentRotation"
_IMAGE_OPERANDS = ("channel", "channelB", "channelC", "channelD")
_SLOT_RE = re.compile(r"\{(\d)\}")

# Read by the later steps (visibility, colours, soft channels), so never listed as dropped here.
_LATER_STEPS = frozenset({"channel", "channelB", "channelC", "channelD", "visibility", "visibilityCalc", "colorMode"})
_FRAME_CONSUMED = frozenset({"macro", "visibilityMode", "backgroundMode"})
_FRAME_LINE_WIDTHS = ("lineWidth", "midLineWidth")
# caQtDM-only Qt keys of the ``frame`` registry entry (-> IR lineWidth, midLineWidth, lineColor,
# backgroundColor). Never a Qt property name, so the PyDM ``.ui`` and ``.bob`` paths cannot hit them.
FRAME_LINE_WIDTH = "caFrameLineWidth"
FRAME_MID_LINE_WIDTH = "caFrameMidLineWidth"
FRAME_FOREGROUND = "caFrameForeground"
FRAME_BACKGROUND = "caFrameBackground"
FRAME_QT_KEYS = (FRAME_LINE_WIDTH, FRAME_MID_LINE_WIDTH, FRAME_FOREGROUND, FRAME_BACKGROUND)
# caFrame's constructor colour (caframe.cpp:32, ``thisBackColor = Qt::gray``): Qt::gray is #a0a0a4.
CAFRAME_DEFAULT_BACKGROUND = "#a0a0a4"
# caGraphics/caPolyLine pen and fill default (Qt::black).
DEFAULT_LINE_COLOR = "#000000"
# caQtDM LineStyle -> builder line style (Dash is Qt DotLine, BigDash is Qt DashLine).
_LINE_STYLE = {"Solid": "solid", "Dash": "dotted", "BigDash": "dashed"}


def _dropped(widget: CaWidget, used: set[str], consumed: frozenset[str] = frozenset()) -> list[str]:
    """caQtDM properties neither carried nor left for a later step, in source order."""
    return [key for key in widget.props if key not in used and key not in _LATER_STEPS and key not in consumed]


def _node(
    widget: CaWidget,
    qt_class: str | None,
    registry_id: str,
    qt_props: dict[str, Any],
    warnings: list[str],
    used: set[str],
    consumed: frozenset[str] = frozenset(),
) -> SourceNode:
    return SourceNode(
        qt_class=qt_class,
        qt_props=qt_props,
        registry_id=registry_id,
        geometry=widget.geometry or (0, 0, 0, 0),
        raw_class=widget.cls,
        warnings=warnings,
        dropped_props=_dropped(widget, used, consumed),
    )


def _pen(widget: CaWidget, used: set[str], *, style: bool = True) -> dict[str, Any]:
    """Pen and fill props shared by the shape types (lineColor, lineSize, linestyle, fill)."""
    props = widget.props
    # caGraphics and caPolyLine both default the pen to black (cagraphics.cpp:46, capolyline.cpp:40).
    qt_props: dict[str, Any] = {"penColor": DEFAULT_LINE_COLOR}
    if isinstance(props.get("lineColor"), str):
        qt_props["penColor"] = props["lineColor"]
        used.add("lineColor")
    if "lineSize" in props:
        qt_props["penWidth"] = int(_number(props["lineSize"], 1))
        used.add("lineSize")
    if style:
        qt_props["penStyle"] = _LINE_STYLE.get(str(props.get("linestyle", "Solid")), "solid")
        used.add("linestyle")
    return qt_props


def _fill(widget: CaWidget, qt_props: dict[str, Any], used: set[str]) -> None:
    filled = widget.props.get("fillstyle") == "Filled"
    used.add("fillstyle")
    qt_props["brushFill"] = filled
    # The fill defaults to black too (thisForeColor, cagraphics.cpp:47, capolyline.cpp:42).
    qt_props["brushColor"] = DEFAULT_LINE_COLOR
    if isinstance(widget.props.get("foreground"), str):
        qt_props["brushColor"] = widget.props["foreground"]
        used.add("foreground")


def _tilt(widget: CaWidget, qt_props: dict[str, Any], used: set[str]) -> None:
    """``tiltAngle`` as ``contentRotation`` (degrees clockwise, within [0, 360)); none when it is a
    whole number of turns. The tilt is consumed either way."""
    if "tiltAngle" not in widget.props:
        return
    used.add("tiltAngle")
    angle = _number(widget.props["tiltAngle"]) % 360
    if angle:
        qt_props[CONTENT_ROTATION] = int(angle) if angle.is_integer() else angle


def _point(x: float, y: float) -> dict[str, float]:
    return {"x": float(x), "y": float(y)}


# --------------------------------------------------------------------------
# caGraphics
# --------------------------------------------------------------------------
def _lower_graphics(widget: CaWidget, ctx: Context) -> SourceNode:
    del ctx
    warnings: list[str] = []
    used: set[str] = {"form"}
    form = str(widget.props.get("form", "Rectangle"))
    _, _, width, height = widget.geometry or (0, 0, 0, 0)

    if form == "Arc":
        # caQtDM does not turn an arc (cagraphics.cpp): its tilt is consumed and not carried.
        used.add("tiltAngle")
        # The arc type has no pen style: a non-solid linestyle stays listed as dropped.
        qt_props = _pen(widget, used, style=False)
        if widget.props.get("linestyle", "Solid") == "Solid":
            used.add("linestyle")
        for key in ("startAngle", "spanAngle"):
            if key in widget.props:
                qt_props[key] = _number(widget.props[key])
                used.add(key)
        _fill(widget, qt_props, used)
        node = ("PyDMDrawingArc", "arc")
    elif form in ("Triangle", "Line", "Arrow"):
        qt_props = _pen(widget, used)
        inset = qt_props.get("penWidth", 1) / 2
        if form == "Triangle":
            qt_props["points"] = [
                _point(inset, height - inset),
                _point(width / 2, inset),
                _point(width - inset, height - inset),
            ]
            qt_props["closePolygon"] = True
            _fill(widget, qt_props, used)
            node = ("PyDMDrawingIrregularPolygon", "polygon")
        else:
            start = inset if form == "Line" else 0
            qt_props["points"] = [_point(start, height / 2), _point(width - start, height / 2)]
            if form == "Arrow":
                double = widget.props.get("arrowMode") == "Double"
                qt_props["arrowStartPoint"] = double
                qt_props["arrowEndPoint"] = True
                used.add("arrowMode")
            node = ("PyDMDrawingPolyline", "line")
    else:
        qt_props = _pen(widget, used)
        _fill(widget, qt_props, used)
        node = ("PyDMDrawingEllipse", "ellipse") if form == "Circle" else ("PyDMDrawingRectangle", "rectangle")

    if form != "Arc":
        _tilt(widget, qt_props, used)
    if "arrowMode" in widget.props and "arrowMode" not in used:
        warnings.append(ARROW_WARNING.format(widget=widget.label, mode=widget.props["arrowMode"], form=form))
    return _node(widget, node[0], node[1], qt_props, warnings, used)


# --------------------------------------------------------------------------
# caPolyLine
# --------------------------------------------------------------------------
def _xy_pairs(widget: CaWidget, warnings: list[str]) -> list[dict[str, float]]:
    text = widget.props.get("xyPairs")
    if not isinstance(text, str):
        return []
    points: list[dict[str, float]] = []
    for item in text.split(";"):
        if not item.strip():
            continue
        parts = item.split(",")
        try:
            if len(parts) != 2:
                raise ValueError(item)
            points.append(_point(float(parts[0]), float(parts[1])))
        except ValueError:
            warnings.append(POINTS_WARNING.format(widget=widget.label, item=item.strip()))
    return points


def _lower_polyline(widget: CaWidget, ctx: Context) -> SourceNode:
    del ctx
    warnings: list[str] = []
    used: set[str] = {"xyPairs", "polystyle"}
    qt_props = _pen(widget, used)
    qt_props["points"] = _xy_pairs(widget, warnings)
    if not qt_props["points"]:
        # capolyline.cpp:279 draws only ``if(nbPoints > 0)``: no points, nothing drawn.
        warnings.append(NO_POINTS_WARNING.format(widget=widget.label))
        node = _node(widget, "PyDMDrawingPolyline", "line", qt_props, warnings, used | {"fillstyle"})
        node.visible = False
        return node
    if widget.props.get("polystyle") == "Polygon":
        qt_props["closePolygon"] = True
        _fill(widget, qt_props, used)
        return _node(widget, "PyDMDrawingIrregularPolygon", "polygon", qt_props, warnings, used)
    # An open line has no fill: a Filled fillstyle stays listed as dropped.
    if widget.props.get("fillstyle", "Outline") == "Outline":
        used.add("fillstyle")
    return _node(widget, "PyDMDrawingPolyline", "line", qt_props, warnings, used)


# --------------------------------------------------------------------------
# caImage
# --------------------------------------------------------------------------
def gif_animation(path: Path) -> tuple[int, int | None] | None:
    """``(frames, loop)`` of a GIF file, or ``None`` when it cannot be read as a GIF.

    ``loop`` is the NETSCAPE2.0 application extension's loop count: ``None`` without the
    extension (a browser plays the animation once), ``0`` for an endless loop, else the number
    of repeats after the first pass (GIF89a, Netscape 2.0 extension). Only the block structure is
    walked; no pixel data is decoded.
    """
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if data[:6] not in (b"GIF87a", b"GIF89a") or len(data) < 13:
        return None

    def skip_sub_blocks(pos: int) -> int:
        while pos < len(data) and data[pos]:
            pos += data[pos] + 1
        return pos + 1

    pos = 13
    if data[10] & 0x80:  # global colour table
        pos += 3 * (2 ** ((data[10] & 0x07) + 1))
    frames, loop = 0, None
    while pos < len(data):
        block = data[pos]
        if block == 0x3B:  # trailer
            break
        if block == 0x2C:  # image descriptor (9 bytes), local colour table, LZW size, data
            if pos + 10 > len(data):
                return None
            packed = data[pos + 9]
            pos += 10
            if packed & 0x80:
                pos += 3 * (2 ** ((packed & 0x07) + 1))
            frames += 1
            pos = skip_sub_blocks(pos + 1)
        elif block == 0x21 and pos + 1 < len(data):  # extension
            label = data[pos + 1]
            pos += 2
            if label == 0xFF and data[pos : pos + 12] == b"\x0bNETSCAPE2.0":
                sub = pos + 12
                if sub + 4 <= len(data) and data[sub] == 3 and data[sub + 1] == 1:
                    loop = data[sub + 2] | (data[sub + 3] << 8)
            pos = skip_sub_blocks(pos)
        else:
            return None
    return (frames, loop) if frames else None


def _image_file(file: str, ctx: Context) -> Path | None:
    """The image file beside the screen, as caQtDM's search finds it first; ``None`` if not known."""
    if ctx.source_dir is None or "$(" in file or "${" in file or "://" in file:
        return None
    path = ctx.source_dir / file.replace("\\", "/")
    return path if path.is_file() else None


def _frame_channel(widget: CaWidget, calc: str, ctx: Context, warnings: list[str]) -> str | None:
    """``imageCalc`` as a ``calc://`` URL (the builder hoists it to ``formula://``); ``None`` with
    an :data:`IMAGE_CALC_UNCARRIED_WARNING` when it cannot be carried, or :data:`IMAGE_CALC_GAP_WARNING` for a named gap
    (a ``%/regex/`` form, a macro).

    The slots the calc reads are renumbered onto the operand channels that fill them, as the
    visibility step does; an empty slot reads 0. An operand that is a computed soft channel is
    inlined, as :mod:`~pydmconverter.caqtdm.softpv` composes one caCalc over another.
    """
    expression = translate_calc(calc, formula=True)
    reason = None if expression is not None else untranslatable_reason(calc, formula=True)
    parts: dict[int, _Formula] = {}
    if expression is not None:
        replacements: dict[int, str] = {}
        for slot in sorted({int(found) for found in _SLOT_RE.findall(expression)}):
            text = widget.props.get(_IMAGE_OPERANDS[slot])
            if not isinstance(text, str) or not text.strip():
                replacements[slot] = "0"
                continue
            address = ctx.channel(text, warnings)
            if address in ctx.soft_uncarried:
                reason = f"it reads {address}, a soft channel that is not carried"
                break
            computed = parse_calc_url(address)
            if computed is None:
                part = _Formula("{0}", [address])
            else:
                inner, bindings = computed
                part = _Formula(inner, [bindings[str(index)] for index in range(len(bindings))])
            replacements[slot] = f"{{{len(parts)}}}"
            parts[len(parts)] = part
        expression = _SLOT_RE.sub(lambda m: replacements[int(m.group(1))], expression)
    if reason is not None:
        template = IMAGE_CALC_GAP_WARNING if reason in _NAMED_GAPS else IMAGE_CALC_UNCARRIED_WARNING
        warnings.append(template.format(widget=widget.label, calc=calc, reason=reason))
        return None
    return _calc_url(_compose(expression, parts))


def _lower_image(widget: CaWidget, ctx: Context) -> SourceNode:
    warnings: list[str] = []
    used: set[str] = {"filename", "imageCalc", "delayMilliseconds"}
    qt_props: dict[str, Any] = {}
    raw = widget.props.get("filename")
    file: str | None = None
    if isinstance(raw, str) and raw.strip():
        text, found = normalize_text(raw.strip())
        warnings.extend(found)
        file = file_reference(text)
        if file is None:
            warnings.append(FILE_REFERENCE_WARNING.format(widget=widget.label, what="filename", reference=raw.strip()))
        else:
            qt_props["filename"] = file
    gif = isinstance(raw, str) and raw.strip().lower().endswith(".gif")
    path = _image_file(file, ctx) if gif and file is not None else None
    animation = gif_animation(path) if path is not None else None
    # caqtdm_lib.cpp:6542-6543: a picture of one frame shows as it is, calc or not.
    animated = gif and (animation is None or animation[0] > 1)
    calc = widget.props.get("imageCalc")
    if animated and isinstance(calc, str) and calc.strip():
        # With a calc the frame timer never runs: the channel alone picks the frame.
        channel = _frame_channel(widget, calc.strip(), ctx, warnings)
        if channel is None:
            qt_props[FRAME_PERIOD] = 0
        else:
            qt_props[FRAME_CHANNEL] = channel
    elif animated:
        qt_props[FRAME_PERIOD] = max(0, int(_number(widget.props.get("delayMilliseconds"), _IMAGE_DELAY)))
    _tilt(widget, qt_props, used)
    return _node(widget, "PyDMDrawingImage", "image-view", qt_props, warnings, used)


# --------------------------------------------------------------------------
# caFrame
# --------------------------------------------------------------------------
def frame_qt_props(
    *,
    shape: str | None = None,
    shadow: str | None = None,
    line_width: Any = None,
    mid_line_width: Any = None,
    foreground: str | None = None,
    background: str | None = None,
) -> dict[str, Any]:
    """The Qt props of a ``frame`` node (registry id ``frame``, Qt class ``QFrame``) on the caQtDM path.

    Shared with the plain-``QFrame`` lowering of the adapter. ``shape``/``shadow`` are Qt enum
    names (``QFrame::Panel`` or ``Panel``); the line widths are Qt's ``lineWidth`` and
    ``midLineWidth`` in px; ``foreground`` is the colour of a plain frame's line (Qt's
    ``WindowText``) and ``background`` the fill (Qt's ``Window`` with ``autoFillBackground``).
    A ``None`` argument is omitted, so the viewer applies Qt's default (lineWidth 1,
    midLineWidth 0, line in the text colour, no fill). The keys are caQtDM-only Qt keys
    (:data:`FRAME_QT_KEYS`), so a PyDM ``.ui`` frame's own ``lineWidth`` never reaches them.
    """
    values = {
        "frameShape": shape,
        "frameShadow": shadow,
        FRAME_LINE_WIDTH: None if line_width is None else max(0, int(_number(line_width, 1))),
        FRAME_MID_LINE_WIDTH: None if mid_line_width is None else max(0, int(_number(mid_line_width, 0))),
        FRAME_FOREGROUND: foreground,
        FRAME_BACKGROUND: background,
    }
    return {key: value for key, value in values.items() if value is not None}


def _lower_frame(widget: CaWidget, ctx: Context) -> SourceNode:
    """caFrame (caframe.cpp:30-55): ``background`` (default Qt::gray) is the palette's WindowText,
    so it colours a plain frame's line, and its Window, which fills the frame only when
    ``backgroundMode`` is Filled (``setAutoFillBackground``). The 3D shades of a raised or sunken
    edge are ``background.lighter()``/``darker()``, which the viewer derives from ``lineColor``."""
    del ctx
    props = widget.props
    used: set[str] = {"background", *_FRAME_LINE_WIDTHS}
    explicit = isinstance(props.get("background"), str)
    colour = props["background"] if explicit else CAFRAME_DEFAULT_BACKGROUND
    filled = props.get("backgroundMode") == "Filled" or str(props.get("backgroundMode", "")).endswith("::Filled")
    shape = props.get("frameShape") if isinstance(props.get("frameShape"), str) else None
    shadow = props.get("frameShadow") if isinstance(props.get("frameShadow"), str) else None
    used.update(key for key, value in (("frameShape", shape), ("frameShadow", shadow)) if value is not None)
    qt_props = frame_qt_props(
        shape=shape,
        shadow=shadow,
        line_width=props.get("lineWidth"),
        mid_line_width=props.get("midLineWidth"),
        foreground=colour,
        background=colour if filled else None,
    )
    warnings: list[str] = []
    return _node(widget, "QFrame", "frame", qt_props, warnings, used, _FRAME_CONSUMED)


# --------------------------------------------------------------------------
# caDoubleTabWidget
# --------------------------------------------------------------------------
def double_tab_grid(widget: CaWidget) -> tuple[list[int], list[tuple[int, int]], int] | None:
    """A ``caDoubleTabWidget``'s pages as a dense row-major grid, or None (:func:`parser.double_tab_cells`)."""
    return double_tab_cells([page.name or "" for page in widget.children])


def _item(items: list[str], index: int) -> str:
    return items[index] if index < len(items) else ""


def _lower_double_tabs(widget: CaWidget, ctx: Context) -> SourceNode:
    del ctx
    warnings: list[str] = []
    used: set[str] = {"itemsHorizontal", "itemsVertical"}
    horizontal = double_tab_items(widget.props.get("itemsHorizontal"))
    vertical = double_tab_items(widget.props.get("itemsVertical"))
    grid = double_tab_grid(widget)
    row_bar = grid is not None and bool(horizontal) and bool(vertical)
    if grid is None:
        if horizontal and vertical:
            combined = [f"{v} / {h}" for v in vertical for h in horizontal]
            warnings.append(DOUBLE_TAB_WARNING.format(widget=widget.label))
        else:
            combined = horizontal or vertical
    else:
        # Row-major by (row, column). On two bars the viewer titles column c by page (0, c) and row r
        # by page (r, 0) (spec README, tabs pageGrid.rowBar), so those pages carry the one item their tab shows.
        combined = []
        for index, (row, column) in enumerate(grid[1]):
            if row_bar and row == 0:
                parts: tuple[str, ...] = (_item(horizontal, column),)
            elif row_bar and column == 0:
                parts = (_item(vertical, row),)
            else:
                parts = (_item(vertical, row), _item(horizontal, column))
            combined.append(" / ".join(part for part in parts if part) or f"Tab {index + 1}")
    pages = len(widget.children)
    count = pages or len(combined)
    names: list[str] = []
    for index in range(count):
        label = combined[index] if index < len(combined) else f"Tab {index + 1}"
        text, found = normalize_text(label)
        warnings.extend(message for message in found if message not in warnings)
        names.append(text)
    qt_props: dict[str, Any] = {"tabNames": names, "activeTab": 0, "tabDirection": "horizontal"}
    if grid is not None:
        qt_props["pageGrid"] = {"columns": grid[2], **({"rowBar": True} if row_bar else {})}
        if row_bar:
            # Row tab r shows itemsVertical's item r (cadoubletabwidget.cpp:59-62), the first row's included.
            titles: list[str] = []
            for raw in double_tab_row_titles(widget.props, [page.name or "" for page in widget.children]) or []:
                text, found = normalize_text(raw)
                warnings.extend(message for message in found if message not in warnings)
                titles.append(text)
            qt_props["pageGrid"]["rowTitles"] = titles
    if widget.props.get("fontSize") is not None:
        qt_props["fontSize"] = widget.props["fontSize"]
        used.add("fontSize")
    return _node(widget, "QTabWidget", "tabs", qt_props, warnings, used)


LOWERERS: dict[str, Callable[[CaWidget, Context], SourceNode | None]] = {
    "caGraphics": _lower_graphics,
    "caPolyLine": _lower_polyline,
    "caImage": _lower_image,
    "caFrame": _lower_frame,
    "caDoubleTabWidget": _lower_double_tabs,
}
