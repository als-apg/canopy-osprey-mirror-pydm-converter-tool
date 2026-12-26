"""caQtDM display widgets of their own kind: caClock, caBitnames, caMimeDisplay.

caClock -> ``analog-clock`` (caclock.h:45-100, caclock.cpp:45-51, 96-113):

- ``channel`` is the clock's ``pv``, an address as every channel is (:meth:`Context.channel`).
- ``timeType`` ReceiveTime is ``timeSource: receive``; InternalTime, the default, ``local``.
- ``updateRate`` Fast is ``fastUpdate`` (a 200 ms redraw instead of 1000 ms).
- ``baseColor`` is carried, caQtDM's ``Qt::gray`` where the ``.ui`` omits it (caclock.cpp:50).
  ``scaleColor`` is drawn only with ``scaleDefaultColor`` false (caclock.cpp:96-100); with the default
  true the marks derive from the base colour, so an unset or ignored ``scaleColor`` states nothing.
- ``colorMode`` (``colMode`` in older files) Alarm is ``alarmSensitive``.

caBitnames -> ``pv-byte-led`` (cabitnames.h:35-44, cabitnames.cpp:28-47, 109-139):

- ``channelValue`` is the ``pv``; ``channelEnum``, whose enum state labels name the bits, the
  ``labelsChannel``.
- ``startBit``/``endBit`` start at 0 and 15 and each setter, applied in ``.ui`` order, clamps the range:
  fewer than one bit becomes bit 0 alone, more than sixteen becomes bits 0-15. ``shift`` is the start bit,
  ``numBits`` the bit count.
- One vertical column of square cells (``orientation`` Vertical, ``square`` true): caQtDM fills each cell.
  Each cell is a sunken 1 px panel (``cellStyle`` sunken, eflag.cpp:141-147) whose text sits where
  ``alignment`` says (``labelAlignment``; left, center or right, default left: cabitnames.cpp:39,
  eflag.cpp:392-402).
- ``foreground``/``background`` are the on/off colours, ``Qt::blue``/``Qt::gray`` where the ``.ui`` omits
  them (cabitnames.cpp:36-37).

caMimeDisplay -> ``regular-button`` (camimedisplay.cpp:28-120, carowcolmenu.cpp:39-51, 83-94):

- ``labels``, ``files`` and ``args`` are caRowColMenu's lists, each "1;2" where the ``.ui`` omits it; there
  are as many entries as the shortest list, at most 16.
- An http(s) file is an ``open_webpage`` action; any other an ``open_file`` action, warned once per entry
  (caQtDM hands it to the desktop, the viewer refuses it). A file the Phoebus URL or file check refuses
  drops its entry with a warning.
- Two or more entries are a menu (``actionsAsMenu``) under the ``label``; one entry runs its action on a
  click. ``stackingMode`` other than Menu (caMimeDisplay's default) is warned and drawn as the menu.
- caQtDM draws its ``mime.png`` icon before the label unless the label starts with "-" (removed). The button's
  ``icon`` is :data:`MIME_ICON`, an original drawing of the same size shipped in the converter's package data
  (``caqtdm/data/mime-icon.png``, the runtime's ``packages/widgets/assets/mime-icon.png`` byte for byte; nothing of
  caQtDM's file is copied). ``react.copy_image_assets`` writes it beside the output screen,
  so the runtime resolves it like any image a screen names.
- Colours are the ``.ui`` ``foreground``/``background``, else caRowColMenu's black on ``Qt::gray``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from pydmconverter.bob.gates import FILE_REFERENCE_WARNING, WEB_URL_WARNING, file_reference, web_url
from pydmconverter.caqtdm.fonts import set_font_size
from pydmconverter.caqtdm.macros import static_text
from pydmconverter.ir.source import SourceNode

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context
    from pydmconverter.caqtdm.parser import CaWidget

CLOCK_TYPE = "analog-clock"
BITNAMES_TYPE = "pv-byte-led"
MIME_TYPE = "regular-button"

MIME_FILE_WARNING = "{widget}: file {file!r} is opened by caQtDM's desktop handler; the viewer does not open it"
#: The icon a caMimeDisplay draws before its label, a file beside the output screen.
MIME_ICON = "mime-icon.png"
MIME_STACKING_WARNING = "{widget}: stackingMode {mode} is drawn as a menu, as caQtDM's default Menu stacking"

#: ``Qt::gray`` (caclock.cpp:50, cabitnames.cpp:37, carowcolmenu.cpp:51) and ``Qt::blue`` (cabitnames.cpp:36).
_QT_GRAY = "#a0a0a4"
_QT_BLUE = "#0000ff"
_QT_BLACK = "#000000"

#: caBitnames' constructor range (cabitnames.cpp:31-34) and its largest (cabitnames.cpp:116-119).
_BIT_START = 0
_BIT_END = 15
_MAX_BITS = 16
#: caBitnames ``alignment`` (EFlag::alignmentHor, eflag.h:64); left where the ``.ui`` omits it (cabitnames.cpp:39).
_ALIGNMENTS = frozenset({"left", "center", "right"})
_DEFAULT_ALIGNMENT = "left"

#: caRowColMenu's constructor lists (carowcolmenu.cpp:39-42) and its cell limit (carowcolmenu.h:114).
_ROW_COL_DEFAULT = "1;2"
_MAX_ENTRIES = 16
_WEB_SCHEMES = ("http://", "https://")

# Properties a later step reads from the CaWidget: neither carried nor dropped.
_LATER_STEPS = frozenset({"visibility", "visibilityCalc", "channelB", "channelC", "channelD"})


def _enum(widget: CaWidget, *keys: str) -> str:
    for key in keys:
        value = widget.props.get(key)
        if isinstance(value, str):
            return value.split("::")[-1].strip()
    return ""


def _colour(widget: CaWidget, key: str) -> str | None:
    value = widget.props.get(key)
    return value if isinstance(value, str) and value else None


def _node(
    widget: CaWidget,
    qt_class: str | None,
    registry_id: str,
    qt_props: dict[str, Any],
    warnings: list[str],
    used: set[str],
) -> SourceNode:
    return SourceNode(
        qt_class=qt_class,
        registry_id=registry_id,
        qt_props=qt_props,
        geometry=widget.geometry or (0, 0, 0, 0),
        raw_class=widget.cls,
        warnings=warnings,
        dropped_props=[key for key in widget.props if key not in used and key not in _LATER_STEPS],
    )


# --------------------------------------------------------------------------
# caClock
# --------------------------------------------------------------------------
def _lower_clock(widget: CaWidget, ctx: Context) -> SourceNode:
    props = widget.props
    warnings: list[str] = []
    used = {"channel", "timeType", "updateRate", "baseColor", "scaleColor", "scaleDefaultColor", "colorMode", "colMode"}
    qt_props: dict[str, Any] = {}

    channel = props.get("channel")
    if isinstance(channel, str) and channel.strip():
        qt_props["channel"] = ctx.channel(channel, warnings)
    qt_props["caTimeSource"] = "receive" if _enum(widget, "timeType") == "ReceiveTime" else "local"
    if _enum(widget, "updateRate") == "Fast":
        qt_props["caFastUpdate"] = True
    qt_props["caBaseColor"] = _colour(widget, "baseColor") or _QT_GRAY
    scale = _colour(widget, "scaleColor")
    if scale is not None and props.get("scaleDefaultColor") is False:
        qt_props["caScaleColor"] = scale
    if _enum(widget, "colorMode", "colMode") == "Alarm":
        qt_props["caAlarmSensitive"] = True
    return _node(widget, None, CLOCK_TYPE, qt_props, warnings, used)


# --------------------------------------------------------------------------
# caBitnames
# --------------------------------------------------------------------------
def _bit(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    try:
        return int(str(value).strip())
    except ValueError:
        return None


def bit_range(props: dict[str, Any], *, end: int = _BIT_END, max_bits: int = _MAX_BITS) -> tuple[int, int]:
    """caBitnames' start and end bit: its setters applied in ``.ui`` order, each clamping the range
    (cabitnames.cpp:109-139). caByte's setters are the same with ``end`` 31 and ``max_bits`` 32
    (cabyte.cpp:169-196): fewer than one bit is bit 0 alone, more than ``max_bits`` bits 0 to ``max_bits - 1``."""
    start = _BIT_START
    for key, value in props.items():
        bit = _bit(value) if key in ("startBit", "endBit") else None
        if bit is None:
            continue
        if key == "startBit":
            start = bit
        else:
            end = bit
        rows = end - start + 1
        if rows < 1:
            start, end = 0, 0
        elif rows > max_bits:
            start, end = _BIT_START, max_bits - 1
    return start, end


def _lower_bitnames(widget: CaWidget, ctx: Context) -> SourceNode:
    props = widget.props
    warnings: list[str] = []
    used = {"channelEnum", "channelValue", "startBit", "endBit", "foreground", "background", "alignment"}
    qt_props: dict[str, Any] = {}

    value = props.get("channelValue")
    if isinstance(value, str) and value.strip():
        qt_props["channel"] = ctx.channel(value, warnings)
    names = props.get("channelEnum")
    if isinstance(names, str) and names.strip():
        qt_props["caLabelsChannel"] = ctx.channel(names, warnings)
    start, end = bit_range(props)
    qt_props["shift"] = start
    qt_props["numBits"] = end - start + 1
    qt_props["orientation"] = "Vertical"
    qt_props["square"] = True
    qt_props["onColor"] = _colour(widget, "foreground") or _QT_BLUE
    qt_props["offColor"] = _colour(widget, "background") or _QT_GRAY
    # Each bit is a sunken 1 px Panel (eflag.cpp:141-147), its text placed by ``alignment`` (eflag.cpp:392-402).
    qt_props["caCellStyle"] = "sunken"
    alignment = _enum(widget, "alignment")
    qt_props["caLabelAlignment"] = alignment if alignment in _ALIGNMENTS else _DEFAULT_ALIGNMENT
    return _node(widget, None, BITNAMES_TYPE, qt_props, warnings, used)


# --------------------------------------------------------------------------
# caMimeDisplay
# --------------------------------------------------------------------------
def _list(widget: CaWidget, prop: str) -> list[str]:
    """A caRowColMenu list: the property split on ``;``, or the constructor's "1;2" when the .ui does not set it."""
    value = widget.props.get(prop)
    return (value if isinstance(value, str) else _ROW_COL_DEFAULT if prop not in widget.props else "").split(";")


def _mime_action(raw: str, label: str, widget: str, warnings: list[str]) -> dict[str, Any] | None:
    """The entry's action: ``open_webpage`` for http(s), ``open_file`` otherwise; ``None`` when refused."""
    text = static_text(raw.strip(), warnings)
    action: dict[str, Any]
    if text.lower().startswith(_WEB_SCHEMES):
        url = web_url(text)
        if url is None:
            warnings.append(WEB_URL_WARNING.format(widget=widget, reference=raw))
            return None
        action = {"type": "open_webpage", "url": url}
    else:
        file = file_reference(text)
        if file is None:
            warnings.append(FILE_REFERENCE_WARNING.format(widget=widget, what="open_file", reference=raw))
            return None
        warnings.append(MIME_FILE_WARNING.format(widget=widget, file=file))
        action = {"type": "open_file", "file": file}
    if label:
        action["description"] = label
    return action


def _lower_mime(widget: CaWidget, ctx: Context) -> SourceNode:
    props = widget.props
    name = widget.label
    warnings: list[str] = []
    used = {"label", "labels", "files", "args", "stackingMode", "foreground", "background", "fontScaleMode"}

    labels, files, args = _list(widget, "labels"), _list(widget, "files"), _list(widget, "args")
    count = min(len(labels), len(files), len(args), _MAX_ENTRIES)
    actions = []
    for index in range(count):
        if not files[index].strip():
            continue
        action = _mime_action(files[index], static_text(labels[index], warnings).strip(), name, warnings)
        if action is not None:
            actions.append(action)

    mode = _enum(widget, "stackingMode") or "Menu"
    if mode != "Menu":
        warnings.append(MIME_STACKING_WARNING.format(widget=name, mode=mode))
    text = static_text(props.get("label"), warnings).strip()
    icon_hidden = text.startswith("-")
    if icon_hidden:
        text = text[1:].strip()
    qt_props: dict[str, Any] = {"actions": actions}
    if mode == "Menu" and not icon_hidden:
        qt_props["caMimeIcon"] = MIME_ICON
    if len(actions) > 1:
        qt_props["actionsAsMenu"] = True
    if text:
        qt_props["text"] = text
    box = widget.geometry[2:] if widget.geometry is not None else None
    set_font_size(qt_props, props, box, text)
    qt_props["foregroundColor"] = _colour(widget, "foreground") or _QT_BLACK
    qt_props["backgroundColor"] = _colour(widget, "background") or _QT_GRAY
    return _node(widget, "QPushButton", MIME_TYPE, qt_props, warnings, used)


LOWERERS: dict[str, Callable[[CaWidget, Context], SourceNode | None]] = {
    "caClock": _lower_clock,
    "caBitnames": _lower_bitnames,
    "caMimeDisplay": _lower_mime,
}
