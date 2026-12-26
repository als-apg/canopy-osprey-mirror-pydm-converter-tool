"""caQtDM table widgets: caTable and caWaveTable.

caTable -> ``pv-table``, as caQtDM builds it (caqtdm_lib.cpp:3549-3575, catable.cpp):

- ``channels`` is split on ``;`` with empty parts skipped, one row per entry; each entry becomes an
  address as every channel does (:meth:`Context.channel`: macros, soft variables, ``internal://``,
  schemes). ``names`` is the name-column text: the entry as caQtDM shows it after macro expansion, so a
  soft variable keeps its own name while its channel is ``loc://``.
- ``precisionMode`` User states ``precisionFromPV`` false and ``precision`` (caTable's default 0,
  catable.cpp:45); Channel, the default, states neither.
- ``colorMode`` Alarm states ``alarmSensitive`` (the colour pass does not cover caTable).
- ``limitsMode`` User states ``minValue`` / ``maxValue``, caTable's 0 and 1 where the ``.ui`` omits them
  (catable.cpp:46-47).
- ``columnSizes`` gives ``columnWidths``: each entry read as Qt's ``toInt`` reads it (unreadable: 0), for
  the three columns only (catable.cpp:122-137).
- A ``scriptCommand`` (with its ``scriptParameter``) runs on a double-click in caQtDM
  (caqtdm_lib.cpp:8163); nothing runs here, so it is warned once.

caWaveTable -> ``waveform-table``, as caQtDM builds it (ctl/cawavetable.cpp,
cawavetablemodel.cpp):

- ``channel`` becomes the address as every channel does; the lowerer records it in ``ctx.writers`` itself
  (caQtDM classes are never delegated). A table with no channel writes nothing
  and states no ``editable``.
- ``numberOfRows`` / ``numberOfColumns`` give ``rows`` / ``columns``, always stated: caQtDM's default is 1
  (cawavetable.cpp:166-167) where the runtime's absent value is 0, and 0 or less is 0, adapt (:454-464).
- ``columnSize`` gives ``columnWidth``, caQtDM's 80 where the ``.ui`` omits it (:130); never below 0.
- ``alignment`` Center/Right and ``formatType`` other than decimal are stated (Left and decimal are the
  runtime's defaults); ``hexadecimal`` is ``hex``. ``user_defined_format`` has no IR value: warned, shown
  in decimal, its ``formatString`` dropped with it.
- ``precisionMode`` User states ``precisionFromPV`` false and ``precision`` (default 0); ``colorMode``
  Alarm states ``alarmSensitive``.
- ``horizontalString`` / ``verticalString`` give ``columnLabels`` / ``rowLabels`` as caQtDM's header model
  reads them (cawavetablemodel.cpp:73-115): split on ``;`` when it holds one (a section past the list
  reads ``not defined``), otherwise the one string labels every section, so it is repeated per section
  (a table that adapts its count has no fixed sections: warned, numbered instead). ``%1`` is the section
  number; a ``horizontalOffset`` / ``verticalOffset`` other than caQtDM's 1 (:76-77) is warned, as the
  runtime numbers sections from 1.

Writing. The table is ``editable`` unless one of these reasons
applies; each is set as ``writesBlockedReason`` (the data stays readable, the table is not
faded), joined with ``; `` when several apply, with a ``made read-only`` warning and hover label each. The
guards then skip their generic channel reason for it (``guards.py``), so one channel is named once.
The schemes were audited against every corpus caWaveTable (caQtDM bf3df34): CA (tests.ui,
TST-CAQTDM-MAIN), soft (tests.ui ``cawavetable_9``, multisoftpv.ui's three), modbus (modbus.ui), bsread
(bsreadtest.ui), one JSON-filtered CA channel (json.ui); none uses pva.

- a soft channel (``loc://``, or a computed soft variable): :data:`SOFT_TABLE_REASON` (caQtDM
  writes nothing, lib:4635-4659, 10073-10074).
- a modbus or bsread channel, whose plugin's ``pvSetWave`` writes nothing: :data:`PLUGIN_TABLE_REASON`
  (as caQtDM; modbus_Plugin.cpp:256-269, bsread_Plugin.cpp:252-265). Other non-EPICS schemes keep the
  generic guard.
- a ``pva://`` channel: :data:`PVA_TABLE_REASON` (ND-21; epics4_plugin.cpp:1448-1473, 1532-1535).
- an EPICS JSON channel filter that is not monitor-only: :data:`FILTERED_CHANNEL_REASON` (ND-11).
- ``formatType`` string: :data:`STRING_FORMAT_REASON` (ND-11; lib:10151).
- ``editTriggers`` stated without ``DoubleClicked`` (``NoEditTriggers`` included): caQtDM arms a cell
  only on a double-click (cawavetable.cpp:553, 569-583): :data:`EDIT_TRIGGERS_REASON` (ND-20). An absent
  ``editTriggers`` is Qt's default, which includes ``DoubleClicked``.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from pydmconverter.caqtdm import reasons, softpv
from pydmconverter.caqtdm.channels import monitor_only, split_json_suffix
from pydmconverter.caqtdm.guards import READ_ONLY_WARNING, WRITES_BLOCKED_REASON
from pydmconverter.caqtdm.macros import normalize_text
from pydmconverter.caqtdm.passes import enum as _enum
from pydmconverter.ir.source import SourceNode
from pydmconverter.ir.transforms import strip_protocol

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context
    from pydmconverter.caqtdm.parser import CaWidget

TABLE_TYPE = "pv-table"
WAVE_TABLE_TYPE = "waveform-table"

# Write-guard reasons of a caWaveTable (README "Write guards").
# caQtDM writes nothing when a soft caWaveTable is edited.
SOFT_TABLE_REASON = "its channel is a soft variable, and caQtDM writes nothing when a soft caWaveTable is edited"
# As caQtDM: the modbus and bsread plugins' pvSetWave writes nothing.
PLUGIN_TABLE_REASON = "its channel's plugin writes no arrays: caQtDM writes nothing when this table is edited"
# ND-21: the converted table cannot tell which array rule caQtDM's epics4 plugin applies.
PVA_TABLE_REASON = (
    "its channel is a pva channel, whose element type the converted table cannot tell as caQtDM's epics4 plugin does"
)
# ND-11: the array shown is filtered, so it is not the array a write would replace.
FILTERED_CHANNEL_REASON = (
    "its channel carries an EPICS JSON filter, so the array shown is not the array a write would replace"
)
# ND-11: caQtDM writes a CHAR array's first character code, and reads other arrays' text as decimal.
STRING_FORMAT_REASON = "its format is string, whose text caQtDM writes as a character code or a decimal number"
# ND-20: caQtDM opens a cell for editing only on a double-click.
EDIT_TRIGGERS_REASON = "its editTriggers lack DoubleClicked, so caQtDM never opens a cell for editing"

# Display differences, each a named difference (README "Known differences from caQtDM").
# ND-23: caQtDM formats each cell with the .ui's printf format; the IR has no such format.
USER_FORMAT_WARNING = (
    "{widget}: formatType user_defined_format ({fmt!r}) has no equivalent here; shown in decimal (ND-23)"
)
# ND-24: one header string on a table that adapts its count has no fixed sections to label.
LABELS_ADAPT_WARNING = (
    "{widget}: {prop} {text!r} labels every {what} in caQtDM; the table adapts its {what}s, so they are numbered "
    "(ND-24)"
)
# ND-25: caQtDM numbers the sections from the offset (cawavetable.cpp:76-77); the IR numbers them from 1.
OFFSET_WARNING = "{widget}: {prop} {offset} is not carried; {what}s are numbered from 1 (ND-25)"

SCRIPT_COMMAND_WARNING = "{widget}: scriptCommand {command!r} not carried; a double-click on the table runs nothing"

# caTable's defaults (catable.cpp:45-47) and its three columns: name, value, units.
_DEFAULT_PRECISION = 0
# caQtDM gives a soft channel precision 3 (mutexKnobData.cpp:333).
_VECTOR_PRECISION = 3
_DEFAULT_MIN = 0
_DEFAULT_MAX = 1
_COLUMNS = 3

# caWaveTable's defaults (cawavetable.cpp:76-77, 130, 166-167).
_WAVE_DEFAULT_COUNT = 1
_WAVE_DEFAULT_COLUMN_SIZE = 80
_WAVE_DEFAULT_OFFSET = 1
_WAVE_FORMATS = {
    "exponential": "exponential",
    "compact": "compact",
    "hexadecimal": "hex",
    "octal": "octal",
    "string": "string",
}
_WAVE_ALIGNMENTS = {"Center": "center", "Right": "right"}
# Schemes whose caQtDM plugin's pvSetWave writes nothing.
_NO_WAVE_WRITE_SCHEMES = ("modbus://", "bsread://")
_NOT_DEFINED = "not defined"

_WAVE_CONSUMED = frozenset(
    {
        "channel",
        "numberOfRows",
        "numberOfColumns",
        "columnSize",
        "alignment",
        "colorMode",
        "precision",
        "precisionMode",
        "formatType",
        "formatString",
        "horizontalString",
        "verticalString",
        "horizontalOffset",
        "verticalOffset",
        "editTriggers",
    }
)

_INT_RE = re.compile(r"^\s*[+-]?\d+\s*$")

_CONSUMED = frozenset(
    {
        "channels",
        "channelsList",
        "columnSizes",
        "colorMode",
        "precision",
        "precisionMode",
        "limitsMode",
        "minValue",
        "maxValue",
        "scriptCommand",
        "scriptParameter",
    }
)


def _number(value: Any, fallback: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return fallback
    return value


def _to_int(text: str) -> int:
    """Qt's ``QString::toInt``: surrounding whitespace ignored, anything else unreadable gives 0."""
    return int(text) if _INT_RE.match(text) else 0


def _name(entry: str, ctx: Context) -> str:
    """The name-column text: the entry with its macros in IR form (their warnings come from the channel)."""
    if entry in ctx.frame_unresolved:
        return entry.strip()
    text, _ = normalize_text(entry)
    return text.strip()


def _lower_table(widget: CaWidget, ctx: Context) -> SourceNode:
    props = widget.props
    warnings: list[str] = []
    qt_props: dict[str, Any] = {}

    entries = [entry for entry in str(props.get("channels") or "").split(";") if entry.strip()]
    if entries:
        qt_props["caChannels"] = [ctx.channel(entry, warnings) for entry in entries]
        qt_props["caNames"] = [_name(entry, ctx) for entry in entries]

    if _enum(props.get("precisionMode"), "") == "User":
        precision = props.get("precision")
        qt_props["caPrecisionFromPV"] = False
        qt_props["caPrecision"] = (
            precision if isinstance(precision, int) and not isinstance(precision, bool) else _DEFAULT_PRECISION
        )

    if _enum(props.get("colorMode"), "") == "Alarm":
        qt_props["caAlarmSensitive"] = True

    if _enum(props.get("limitsMode"), "") == "User":
        qt_props["caMinValue"] = _number(props.get("minValue"), _DEFAULT_MIN)
        qt_props["caMaxValue"] = _number(props.get("maxValue"), _DEFAULT_MAX)

    sizes = props.get("columnSizes")
    if isinstance(sizes, str) and sizes:
        qt_props["caColumnWidths"] = [max(0, _to_int(size)) for size in sizes.split(";")[:_COLUMNS]]

    command = props.get("scriptCommand")
    if isinstance(command, str) and command.strip():
        warnings.append(SCRIPT_COMMAND_WARNING.format(widget=widget.name, command=command.strip()))

    return SourceNode(
        qt_class=None,
        registry_id=TABLE_TYPE,
        qt_props=qt_props,
        geometry=widget.geometry or (0, 0, 0, 0),
        raw_class=widget.cls,
        warnings=warnings,
        dropped_props=[key for key in props if key not in _CONSUMED and key not in ("enabled", "visible")],
    )


def _int(value: Any, fallback: int) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else fallback


def _labels(widget: CaWidget, prop: str, count: int, what: str, warnings: list[str]) -> list[str] | None:
    """caQtDM's header text for every section (cawavetablemodel.cpp:73-115), or None to number them."""
    text = widget.props.get(prop)
    if not isinstance(text, str) or not text:
        return None
    if ";" in text:
        parts = text.split(";")
        return parts + [_NOT_DEFINED] * (count - len(parts))
    if count > 0:
        return [text] * count
    warnings.append(LABELS_ADAPT_WARNING.format(widget=widget.name, prop=prop, text=text, what=what))
    return None


def _edit_triggers_lack_double_click(value: Any) -> bool:
    """A stated ``editTriggers`` set without ``DoubleClicked`` (``AllEditTriggers`` holds it)."""
    if not isinstance(value, str):
        return False
    flags = {part.split("::")[-1].strip() for part in value.split("|")}
    return not flags & {"DoubleClicked", "AllEditTriggers"}


def _write_reasons(widget: CaWidget, text: str, address: str, ctx: Context) -> list[str]:
    """The reasons that make a caWaveTable ``widget`` read-only."""
    found: list[str] = []
    if address.startswith("loc://") or address in ctx.soft_computed:
        found.append(SOFT_TABLE_REASON)
    elif address.lower().startswith(_NO_WAVE_WRITE_SCHEMES):
        found.append(PLUGIN_TABLE_REASON)
    elif address.lower().startswith("pva://"):
        found.append(PVA_TABLE_REASON)
    normalized, _ = normalize_text(text)
    _, suffix = split_json_suffix(normalized.strip())
    if suffix is not None and not monitor_only(suffix):
        found.append(FILTERED_CHANNEL_REASON)
    if _enum(widget.props.get("formatType"), "") == "string":
        found.append(STRING_FORMAT_REASON)
    if _edit_triggers_lack_double_click(widget.props.get("editTriggers")):
        found.append(EDIT_TRIGGERS_REASON)
    return found


def _lower_wave_table(widget: CaWidget, ctx: Context) -> SourceNode:
    props = widget.props
    warnings: list[str] = []
    qt_props: dict[str, Any] = {}
    node_props: dict[str, Any] = {}

    text = props.get("channel")
    address = ctx.channel(text, warnings) if isinstance(text, str) and text.strip() else None
    ctx.writers[id(widget)] = address
    if address:
        qt_props["channel"] = address
    # A vector caCalc's soft variable. The viewer composes the array from the caCalc's member channels
    # (elementChannels); pv stays the soft variable's loc:// name, which nothing declares.
    members = softpv.vector_members(ctx, address)
    if members is not None:
        qt_props["caElementChannels"] = [strip_protocol(member) if member else None for member in members]

    rows = max(0, _int(props.get("numberOfRows"), _WAVE_DEFAULT_COUNT))
    columns = max(0, _int(props.get("numberOfColumns"), _WAVE_DEFAULT_COUNT))
    qt_props["caRows"] = rows
    qt_props["caColumns"] = columns
    qt_props["caColumnWidth"] = max(0, _int(props.get("columnSize"), _WAVE_DEFAULT_COLUMN_SIZE))

    alignment = _WAVE_ALIGNMENTS.get(_enum(props.get("alignment"), ""))
    if alignment:
        qt_props["caAlignment"] = alignment

    fmt = _enum(props.get("formatType"), "")
    if fmt in _WAVE_FORMATS:
        qt_props["caFormat"] = _WAVE_FORMATS[fmt]
    elif fmt == "user_defined_format":
        warnings.append(USER_FORMAT_WARNING.format(widget=widget.name, fmt=str(props.get("formatString") or "")))

    if _enum(props.get("precisionMode"), "") == "User":
        qt_props["caPrecisionFromPV"] = False
        qt_props["caPrecision"] = _int(props.get("precision"), _DEFAULT_PRECISION)
    elif members is not None:
        # Channel mode takes the soft channel's precision, 3 (mutexKnobData.cpp:333); the composed array has none.
        qt_props["caPrecisionFromPV"] = False
        qt_props["caPrecision"] = _VECTOR_PRECISION

    if _enum(props.get("colorMode"), "") == "Alarm":
        qt_props["caAlarmSensitive"] = True

    for prop, key, count, what in (
        ("horizontalString", "caColumnLabels", columns, "column"),
        ("verticalString", "caRowLabels", rows, "row"),
    ):
        labels = _labels(widget, prop, count, what, warnings)
        if labels is not None:
            qt_props[key] = labels
    for prop, what in (("horizontalOffset", "column"), ("verticalOffset", "row")):
        offset = props.get(prop)
        if _int(offset, _WAVE_DEFAULT_OFFSET) != _WAVE_DEFAULT_OFFSET:
            warnings.append(OFFSET_WARNING.format(widget=widget.name, prop=prop, offset=offset, what=what))

    if address:
        found = _write_reasons(widget, text, address, ctx)
        if found:
            node_props["writesBlockedReason"] = WRITES_BLOCKED_REASON.format(reasons="; ".join(found))
            for reason in found:
                reasons.add(node_props, reasons.READ_ONLY + reason)
                warnings.append(READ_ONLY_WARNING.format(widget=widget.name or widget.cls, reason=reason))
        else:
            qt_props["caEditable"] = True

    return SourceNode(
        qt_class=None,
        registry_id=WAVE_TABLE_TYPE,
        qt_props=qt_props,
        node_props=node_props,
        geometry=widget.geometry or (0, 0, 0, 0),
        raw_class=widget.cls,
        warnings=warnings,
        dropped_props=[key for key in props if key not in _WAVE_CONSUMED and key not in ("enabled", "visible")],
    )


LOWERERS: dict[str, Callable[[CaWidget, Context], SourceNode | None]] = {
    "caTable": _lower_table,
    "caWaveTable": _lower_wave_table,
}
