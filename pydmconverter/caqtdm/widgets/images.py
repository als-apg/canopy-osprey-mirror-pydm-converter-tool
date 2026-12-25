"""caQtDM image widgets: caCamera and caScan2D -> ``live-image``.

A converted caCamera can write its region of interest (ROI); a converted caScan2D never does.

caCamera -> ``live-image`` as caQtDM builds it (caQtDM bf3df34: ``ctl/cacamera.h:74-142``,
``cacamera.cpp:80-120``; setup ``caqtdm_lib.cpp:1940-2005``):

- ``channelData`` / ``channelWidth`` / ``channelHeight`` give ``pv`` / ``widthChannel`` / ``heightChannel``, each
  through :meth:`Context.channel` (macros, soft variables, ``internal://``, schemes).
- ``colorMode`` gives ``encoding`` (``RGB1_CA`` -> ``rgb1``, ``BayerRG_8`` -> ``bayer-rg8``, ``YUV421`` ->
  ``yuv421``, ...); ``packMode`` gives ``packing`` (``MSB12Bit`` -> ``msb12``, ...). caQtDM's defaults (``Mono``,
  ``packNo``) are the runtime's absent values, so they are omitted.
- ``ColorMap`` gives ``colorMap`` (``as_is`` the default, omitted; ``color_to_mono`` -> ``grey``, ``mono_to_*`` ->
  the map's name); ``customColorMap`` is split on ``;`` as caQtDM splits it (``cacamera.h:221``) into
  ``customColors``; ``discreteCustomColorMap`` true gives ``discreteCustomColors``.
- ``automaticLevels`` false gives ``levels: fixed`` (auto is the runtime's absent value). ``minLevel`` /
  ``maxLevel`` are text: an integer as Qt's ``toInt`` reads it is the level, other text names a level channel
  (``isAlphaMinLevel``, ``cacamera.cpp:930-942``; lib:1947-1955) -> ``minLevelChannel`` / ``maxLevelChannel``.
- ``Zoom`` Yes gives ``fit``; ``simpleZoomedView`` true gives ``simpleView``.
- ``ROI_readChannels`` is split on ``;``: with four or more entries whose first four are non-empty, those four
  become ``roiReadChannels`` (lib:1957-1967); ``ROI_readType`` / ``ROI_readmarkerType`` give ``roiReadType`` /
  ``roiReadMarker`` beside them (``xy_only`` -> ``point``, ``xy1_xy2`` -> ``corners``, ``xyUpleft_xyLowright`` ->
  ``upper-left-lower-right``, ``xycenter_width_height`` -> ``center-size``; ``box_crosshairs`` -> ``box-crosshairs``).

ROI write rule (ND-12; caQtDM lib:1957-2005, 11117-11187, ``cacamera.cpp:454``):

- a caCamera with ``simpleZoomedView`` false (absent = false) whose ``ROI_writeChannels`` has four or more
  entries, the first four non-empty, writes those four. With an ``ROI_writeType`` of ``corners``,
  ``upper-left-lower-right`` or ``center-size`` (each needs four channels) the lowerer emits exactly those
  four, each through :meth:`Context.channel`, as ``roiWriteChannels`` with ``roiWriteType`` and
  ``roiWriteMarker``, and records them in the multi-address writer record ``ctx.multi_writers``, which the write
  guards check address by address. The frame channel is a read channel and is never recorded as a writer.
- A simple-view camera writes nothing: no ``roiWriteType``, no reason. Type ``none``, an unset type, or no
  list: nothing, no reason. A ``point`` type needs two channels and never matches a list cut to four: it writes
  nothing. caQtDM sets up a list only when it qualifies, and writes a point only to a list of exactly two entries
  (caqtdm_lib.cpp:1962, 11133-11136, 11186-11198), so with any other list caQtDM writes nothing either: no reason. A
  two-entry list is never set up, so caQtDM writes the point to its raw names; the camera states why it does not with
  :data:`ROI_POINT_REASON` (ND-12).
- A camera with any other write type whose list does not qualify writes nothing here, and states why with
  :data:`ROI_NOT_WRITTEN_REASON` as ``writesBlockedReason`` (ND-12: caQtDM writes the raw names then, which reach a
  channel only when another widget happens to monitor it, ``mutexKnobData.cpp:490``).
- Only a camera that writes carries its write channels and marker (ND-16: no write marker on a camera that does
  not write).

caScan2D -> ``live-image`` in scan mode (``ctl/cascan2d.h:63-125``, ``cascan2d.cpp:48-68``; lib:3646-3720):

- The frame, size, levels, zoom, simple view and colour-map props as caCamera's, with caScan2D's map names
  (``grey``, ``spectrum_wavelength`` -> ``wavelength``, ...). caScan2D's constructor sets ``spectrum_wavelength``
  (``cascan2d.cpp:68``), so an unset ``ColorMap`` is stated as ``colorMap: wavelength``.
- ``channelYCPT`` gives ``rowChannel`` (which makes the ``live-image`` a scan), ``channelYNEWDATA`` gives
  ``newScanChannel``.
- ``ROI_readChannels`` needs exactly four non-empty entries (lib:3692-3698).
- A scan writes nothing on a drag (ND-12): never ``roiWriteChannels`` or ``roiWriteType``. A scan with a
  write list and a write type other than ``none`` states :data:`ROI_NOT_WRITTEN_REASON`; tests.ui ``cascan2d``
  (a list, no type) states nothing.

Not carried, warned (ND-16): caCamera's combo boxes (``showComboBoxes``: colour map, zoom, colour mode, packing
and the compressed encodings ``Zlib`` / ``JPG``, which only that combo box selects, ``cacamera.cpp:159-164``), its
colour-mode and packing override channels and its X/Y average channels; caScan2D's save-data channels and the MDA
file reload they drive (``cascan2d.cpp:620-665``).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from pydmconverter.caqtdm import reasons
from pydmconverter.caqtdm.guards import READ_ONLY_WARNING, WRITES_BLOCKED_REASON
from pydmconverter.caqtdm.passes import enum as _enum
from pydmconverter.ir.source import SourceNode

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context
    from pydmconverter.caqtdm.parser import CaWidget

IMAGE_TYPE = "live-image"

# ND-12 (README "Write guards"): the ROI is not set up as caQtDM writes it.
ROI_NOT_WRITTEN_REASON = (
    "its ROI write channels are not four channels caQtDM sets up for its write type, "
    "so caQtDM writes their raw names and a drag writes nothing here"
)

# ND-12: a point (xy_only) camera with a two-entry write list, whose names caQtDM writes raw
# (caqtdm_lib.cpp:11133-11136, 11186-11198; never set up, :1962).
ROI_POINT_REASON = (
    "its ROI write type is a point (xy_only), which caQtDM writes to its two write channels by their raw names, "
    "so a drag writes nothing here"
)

# ND-16: what a live-image does not carry.
COMBO_BOXES_WARNING = (
    "{widget}: showComboBoxes not carried; the colour map, zoom, colour mode and packing cannot be changed on the "
    "screen, and the compressed encodings (Zlib, JPG) only that combo box selects are not available"
)
OVERRIDE_CHANNEL_WARNING = "{widget}: {prop} {channel!r} not carried; the image keeps its {what}"
AVERAGE_CHANNEL_WARNING = "{widget}: {prop} {channel!r} not carried; no average is shown"
SAVE_DATA_WARNING = "{widget}: {prop} {channel!r} not carried"
MDA_RELOAD_WARNING = "{widget}: the scan is not reloaded from its MDA save-data file when a scan ends"

_ENCODINGS = {
    "Mono": "mono",
    "Mono8": "mono8",
    "Mono10p": "mono10p",
    "Mono12p": "mono12p",
    "Mono10Packed": "mono10packed",
    "RGB1_CA": "rgb1",
    "RGB2_CA": "rgb2",
    "RGB3_CA": "rgb3",
    "BayerRG_8": "bayer-rg8",
    "BayerGB_8": "bayer-gb8",
    "BayerGR_8": "bayer-gr8",
    "BayerBG_8": "bayer-bg8",
    "BayerRG_12": "bayer-rg12",
    "BayerGB_12": "bayer-gb12",
    "BayerGR_12": "bayer-gr12",
    "BayerBG_12": "bayer-bg12",
    "RGB_8": "rgb8",
    "BGR_8": "bgr8",
    "RGBA_8": "rgba8",
    "BGRA_8": "bgra8",
    "YUV444": "yuv444",
    "YUV422": "yuv422",
    "YUV411": "yuv411",
    "YUV421": "yuv421",
}
_DEFAULT_ENCODING = "mono"
_PACKINGS = {"MSB12Bit": "msb12", "LSB12Bit": "lsb12", "Reversed": "reversed"}
_CAMERA_MAPS = {
    "color_to_mono": "grey",
    "mono_to_wavelength": "wavelength",
    "mono_to_hot": "hot",
    "mono_to_heat": "heat",
    "mono_to_jet": "jet",
    "mono_to_custom": "custom",
}
_SCAN_MAPS = {
    "grey": "grey",
    "spectrum_wavelength": "wavelength",
    "spectrum_hot": "hot",
    "spectrum_heat": "heat",
    "spectrum_jet": "jet",
    "spectrum_custom": "custom",
}
_SCAN_DEFAULT_MAP = "wavelength"
_ROI_TYPES = {
    "none": "none",
    "xy_only": "point",
    "xy1_xy2": "corners",
    "xyUpleft_xyLowright": "upper-left-lower-right",
    "xycenter_width_height": "center-size",
}
_ROI_MARKERS = {"box_crosshairs": "box-crosshairs", "line": "line", "arrow": "arrow"}

_INT_RE = re.compile(r"^\s*[+-]?\d+\s*$")

_COMMON_CONSUMED = frozenset(
    {
        "channelData",
        "channelWidth",
        "channelHeight",
        "simpleZoomedView",
        "Zoom",
        "automaticLevels",
        "minLevel",
        "maxLevel",
        "ColorMap",
        "customColorMap",
        "discreteCustomColorMap",
        "ROI_readChannels",
        "ROI_readmarkerType",
        "ROI_readType",
        "ROI_writeChannels",
        "ROI_writemarkerType",
        "ROI_writeType",
    }
)
_CAMERA_CONSUMED = _COMMON_CONSUMED | {
    "colorMode",
    "colorModeOverwriteChannel",
    "packMode",
    "packingModeOverwriteChannel",
    "showComboBoxes",
    "channelXaverage",
    "channelYaverage",
}
_SAVE_DATA_PROPS = ("channelSAVEDATA_PATH", "channelSAVEDATA_SUBDIR", "channelSAVEDATA_FILENAME")
_SCAN_CONSUMED = _COMMON_CONSUMED | {"channelYCPT", "channelYNEWDATA", *_SAVE_DATA_PROPS}


def _text(props: dict[str, Any], key: str) -> str:
    value = props.get(key)
    return value.strip() if isinstance(value, str) else ""


def _roi_list(text: Any, *, exact: bool) -> list[str] | None:
    """The four ROI entries caQtDM sets up, or None: split on ``;``, four or more entries (exactly four when
    ``exact``, caScan2D) with the first four non-empty (lib:1957-1967, 3692-3698)."""
    if not isinstance(text, str):
        return None
    parts = text.split(";")
    if len(parts) < 4 or (exact and len(parts) != 4):
        return None
    four = parts[:4]
    return four if all(part.strip() for part in four) else None


def _point_list(props: dict[str, Any]) -> bool:
    """A write list caQtDM writes a point to by raw name: exactly two entries, not both blank."""
    parts = _text(props, "ROI_writeChannels").split(";")
    return len(parts) == 2 and any(part.strip() for part in parts)


def _block(widget: CaWidget, node_props: dict[str, Any], warnings: list[str], reason: str) -> None:
    """State a lowerer write block: the data stays readable, the node is not faded."""
    node_props["writesBlockedReason"] = WRITES_BLOCKED_REASON.format(reasons=reason)
    reasons.add(node_props, reasons.READ_ONLY + reason)
    warnings.append(READ_ONLY_WARNING.format(widget=widget.name or widget.cls, reason=reason))


def _common(
    widget: CaWidget, ctx: Context, maps: dict[str, str], warnings: list[str], *, exact_roi: bool
) -> dict[str, Any]:
    """The props caCamera and caScan2D share: channels, view, levels, colour map and the ROI read."""
    props = widget.props
    qt_props: dict[str, Any] = {}

    for prop, key in (
        ("channelData", "channel"),
        ("channelWidth", "caWidthChannel"),
        ("channelHeight", "caHeightChannel"),
    ):
        text = _text(props, prop)
        if text:
            qt_props[key] = ctx.channel(props[prop], warnings)

    if props.get("simpleZoomedView") is True:
        qt_props["caSimpleView"] = True
    if _enum(props.get("Zoom"), "") == "Yes":
        qt_props["caFit"] = True

    if props.get("automaticLevels") is False:
        qt_props["caLevels"] = "fixed"
    for prop, value_key, channel_key in (
        ("minLevel", "caMinLevel", "caMinLevelChannel"),
        ("maxLevel", "caMaxLevel", "caMaxLevelChannel"),
    ):
        text = _text(props, prop)
        if _INT_RE.match(text) and -(2**31) <= int(text) < 2**31:
            qt_props[value_key] = int(text)
        elif text:
            qt_props[channel_key] = ctx.channel(props[prop], warnings)

    color_map = maps.get(_enum(props.get("ColorMap"), ""))
    if color_map:
        qt_props["caColorMap"] = color_map
    custom = props.get("customColorMap")
    if isinstance(custom, str) and custom:
        qt_props["caCustomColors"] = custom.split(";")
    if props.get("discreteCustomColorMap") is True:
        qt_props["caDiscreteCustomColors"] = True

    read = _roi_list(props.get("ROI_readChannels"), exact=exact_roi)
    if read:
        qt_props["caRoiReadChannels"] = [ctx.channel(entry, warnings) for entry in read]
        read_type = _ROI_TYPES.get(_enum(props.get("ROI_readType"), ""))
        if read_type and read_type != "none":
            qt_props["caRoiReadType"] = read_type
        marker = _ROI_MARKERS.get(_enum(props.get("ROI_readmarkerType"), ""))
        if marker:
            qt_props["caRoiReadMarker"] = marker
    return qt_props


def _lower_camera(widget: CaWidget, ctx: Context) -> SourceNode:
    props = widget.props
    name = widget.name or widget.cls
    warnings: list[str] = []
    node_props: dict[str, Any] = {}
    qt_props = _common(widget, ctx, _CAMERA_MAPS, warnings, exact_roi=False)

    encoding = _ENCODINGS.get(_enum(props.get("colorMode"), ""))
    if encoding and encoding != _DEFAULT_ENCODING:
        qt_props["caEncoding"] = encoding
    packing = _PACKINGS.get(_enum(props.get("packMode"), ""))
    if packing:
        qt_props["caPacking"] = packing

    # Only a full-view camera whose list is cut to four and whose type needs four writes.
    write_type = _ROI_TYPES.get(_enum(props.get("ROI_writeType"), ""), "none")
    if props.get("simpleZoomedView") is not True and write_type not in ("none", "point"):
        write = _roi_list(props.get("ROI_writeChannels"), exact=False)
        if write:
            addresses = [ctx.channel(entry, warnings) for entry in write]
            qt_props["caRoiWriteChannels"] = addresses
            qt_props["caRoiWriteType"] = write_type
            marker = _ROI_MARKERS.get(_enum(props.get("ROI_writemarkerType"), ""))
            if marker:
                qt_props["caRoiWriteMarker"] = marker
            ctx.multi_writers[id(widget)] = addresses
        elif _text(props, "ROI_writeChannels"):
            _block(widget, node_props, warnings, ROI_NOT_WRITTEN_REASON)
    elif props.get("simpleZoomedView") is not True and write_type == "point" and _point_list(props):
        _block(widget, node_props, warnings, ROI_POINT_REASON)

    if props.get("showComboBoxes") is True:
        warnings.append(COMBO_BOXES_WARNING.format(widget=name))
    for prop, what in (("colorModeOverwriteChannel", "encoding"), ("packingModeOverwriteChannel", "packing")):
        text = _text(props, prop)
        if text:
            warnings.append(OVERRIDE_CHANNEL_WARNING.format(widget=name, prop=prop, channel=text, what=what))
    for prop in ("channelXaverage", "channelYaverage"):
        text = _text(props, prop)
        if text:
            warnings.append(AVERAGE_CHANNEL_WARNING.format(widget=name, prop=prop, channel=text))

    return SourceNode(
        qt_class=None,
        registry_id=IMAGE_TYPE,
        qt_props=qt_props,
        node_props=node_props,
        geometry=widget.geometry or (0, 0, 0, 0),
        raw_class=widget.cls,
        warnings=warnings,
        dropped_props=[key for key in props if key not in _CAMERA_CONSUMED and key not in ("enabled", "visible")],
    )


def _lower_scan(widget: CaWidget, ctx: Context) -> SourceNode:
    props = widget.props
    name = widget.name or widget.cls
    warnings: list[str] = []
    node_props: dict[str, Any] = {}
    qt_props = _common(widget, ctx, _SCAN_MAPS, warnings, exact_roi=True)
    qt_props.setdefault("caColorMap", _SCAN_DEFAULT_MAP)

    for prop, key in (("channelYCPT", "caRowChannel"), ("channelYNEWDATA", "caNewScanChannel")):
        if _text(props, prop):
            qt_props[key] = ctx.channel(props[prop], warnings)

    # ND-12: a scan never writes its ROI; a stated write setup says why.
    write_type = _ROI_TYPES.get(_enum(props.get("ROI_writeType"), ""), "none")
    if _text(props, "ROI_writeChannels") and write_type != "none":
        _block(widget, node_props, warnings, ROI_NOT_WRITTEN_REASON)

    saved = [prop for prop in _SAVE_DATA_PROPS if _text(props, prop)]
    for prop in saved:
        warnings.append(SAVE_DATA_WARNING.format(widget=name, prop=prop, channel=_text(props, prop)))
    # cascan2d.cpp:620-665: with all three and the row channel, caQtDM reloads the scan from its MDA file.
    if len(saved) == len(_SAVE_DATA_PROPS) and _text(props, "channelYCPT"):
        warnings.append(MDA_RELOAD_WARNING.format(widget=name))

    return SourceNode(
        qt_class=None,
        registry_id=IMAGE_TYPE,
        qt_props=qt_props,
        node_props=node_props,
        geometry=widget.geometry or (0, 0, 0, 0),
        raw_class=widget.cls,
        warnings=warnings,
        dropped_props=[key for key in props if key not in _SCAN_CONSUMED and key not in ("enabled", "visible")],
    )


LOWERERS: dict[str, Callable[[CaWidget, Context], SourceNode | None]] = {
    "caCamera": _lower_camera,
    "caScan2D": _lower_scan,
}
