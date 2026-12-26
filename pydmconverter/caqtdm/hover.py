"""What hovering a converted caQtDM widget shows: its channels, its tooltip and its popup display."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from pydmconverter.bob.actions import display_macros
from pydmconverter.bob.gates import screen_file
from pydmconverter.caqtdm.classes import CAQTDM_CLASSES
from pydmconverter.caqtdm.macros import normalize_text, parse_macro_definitions
from pydmconverter.caqtdm.parser import CaWidget
from pydmconverter.caqtdm.passes import walk as _walk
from pydmconverter.caqtdm.passes import warn as _warn
from pydmconverter.ir.source import SourceNode

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context

POPUP_NO_CHANNEL_WARNING = (
    "{name}: caqtdmPopupUI {value!r} is not carried: caQtDM shows a hover display only over a widget that reads "
    "a channel, a caRelatedDisplay, a caInclude or a caScript"
)
POPUP_IN_POPUP_WARNING = (
    "{name}: caqtdmPopupUI {value!r} is not carried: caQtDM shows no hover display on a screen whose file name "
    "contains 'popup.ui'"
)
POPUP_FILE_WARNING = (
    "{name}: caqtdmPopupUI {value!r} is not carried: caQtDM opens a hover display only from a file name "
    "containing 'popup.ui'"
)
POPUP_REFUSED_WARNING = "{name}: caqtdmPopupUI file {file!r} is not a file path; no hover display"

# caQtDM substitutes macros in the toolTip of these classes only (caqtdm_lib.cpp reaffectText calls).
_TOOLTIP_MACRO_CLASSES = frozenset(
    {"caLineEdit", "caMultiLineString", "caGraphics", "caPolyLine", "caMessageButton", "caLed"}
)
# The text a hover display's file, and a screen that shows none, contain (caqtdm_lib.cpp:136 POPUPDEFENITION).
_POPUP_DEFINITION = "popup.ui"
# caQtDM installs its hover filter on these without a channel, and never on these (caqtdm_lib.cpp:3944-3958).
_HOVER_FILTER_ALWAYS = ("caRel", "caInclude", "caScript")
_HOVER_FILTER_NEVER = ("caTable", "caShellCommand")
# Properties whose name holds "channel" but that name no channel.
_NOT_CHANNELS = frozenset({"channelMask"})
_INTEGER_TEXT_RE = re.compile(r"^\s*[+-]?\d+\s*$")


def run(ctx: Context) -> None:
    """What hovering each node shows: the spec's ``hoverShowsChannels``, ``hoverText`` and ``hoverDisplay``.

    caQtDM sets a monitored widget's tooltip to its channel names, an authored ``toolTip`` after them as
    ``name: tip`` (caqtdm_lib.cpp:4685-4697), so every caQtDM widget reading a channel shows its channels. The
    ``toolTip`` is the node's ``hoverText``, never merged into a ``hoverLabel`` reason.
    ``caqtdmPopupUI`` is its ``hoverDisplay`` where caQtDM would open it (:func:`_hover_display`).
    """
    for widget in _walk(ctx.screen.root):
        node = ctx.nodes.get(id(widget))
        if node is None:
            continue
        carried: list[str] = []
        if _reads_channel(widget):
            node.node_props["hoverShowsChannels"] = True
        tip = _tooltip(widget, node, ctx)
        if tip is not None:
            node.node_props["hoverText"] = tip
            carried.append("toolTip")
        display = _hover_display(widget, node, ctx)
        if display is not None:
            node.node_props["hoverDisplay"] = display
            carried.extend(("caqtdmPopupUI", "caqtdmPopupUI_Delay"))
        if carried:
            node.dropped_props = [key for key in node.dropped_props if key not in carried]


def _reads_channel(widget: CaWidget) -> bool:
    """Whether caQtDM monitors a channel of ``widget``: a caQtDM class with a non-empty channel property
    (its value channels, its visibility channels ``channel``..``channelD``, a plot's ``channels_N``), or a
    caCalc's soft variable."""
    if widget.cls not in CAQTDM_CLASSES:
        return False
    for key, value in widget.props.items():
        if key in _NOT_CHANNELS or not ("channel" in key.lower() or (key == "variable" and widget.cls == "caCalc")):
            continue
        if key == "countNumOrChannel" and isinstance(value, str) and _INTEGER_TEXT_RE.match(value):
            continue
        if isinstance(value, str) and value.strip():
            return True
        if isinstance(value, list) and any(isinstance(item, str) and item.strip() for item in value):
            return True
    return False


def _tooltip(widget: CaWidget, node: SourceNode, ctx: Context) -> str | None:
    """The ``toolTip`` as caQtDM shows it, or ``None`` when blank.

    A class caQtDM substitutes macros for takes the frame map (the pre-pass) and the screen's macros (IR
    form); any other shows the text as written, its ``$(`` escaped so the runtime expands nothing in it.
    """
    if widget.cls in _TOOLTIP_MACRO_CLASSES:
        tip = widget.props.get("toolTip")
        if not isinstance(tip, str) or not tip.strip():
            return None
        if tip in ctx.frame_unresolved:
            return _literal(tip)
        if "$(" in tip and ")" in tip:  # reaffectText
            tip, found = normalize_text(tip)
            for message in found:
                _warn(node, message)
        return tip
    tip = next(
        (prop.findtext("string") for prop in widget.element.findall("property") if prop.get("name") == "toolTip"),
        None,
    )
    if not isinstance(tip, str) or not tip.strip():
        return None
    return _literal(tip)


def _literal(text: str) -> str:
    """``text`` with every macro opener escaped, so the runtime shows it as written."""
    return text.replace("$(", "\\$(").replace("${", "\\${")


def _hover_display(widget: CaWidget, node: SourceNode, ctx: Context) -> dict[str, Any] | None:
    """``caqtdmPopupUI`` (``file[;macros]``) and ``caqtdmPopupUI_Delay`` as a ``hoverDisplay``, or ``None``.

    As caqtdm_lib.cpp:10619-10660: the value is trimmed and split on ``;`` (empty parts skipped); the first
    part is the file, opened only when it contains ``popup.ui``; the second, its double quotes removed, the
    macros. caQtDM installs the hover filter only where :func:`_hover_filter` says, and never on a screen
    whose file name contains ``popup.ui``. The file is written as a caInclude's is (``.ui`` -> the converted
    screen). A popup caQtDM would not open stays warned with the reason.
    """
    raw = widget.props.get("caqtdmPopupUI")
    if not isinstance(raw, str) or not raw.strip():
        return None
    value = raw.strip()
    label = widget.label

    def warn(message: str) -> None:
        _warn(node, message)

    if not _hover_filter(widget):
        warn(POPUP_NO_CHANNEL_WARNING.format(name=label, value=value))
        return None
    if ctx.source_file is not None and _POPUP_DEFINITION in str(ctx.source_file):
        warn(POPUP_IN_POPUP_WARNING.format(name=label, value=value))
        return None
    fields = [part for part in value.split(";") if part]
    if not fields or _POPUP_DEFINITION not in fields[0]:
        warn(POPUP_FILE_WARNING.format(name=label, value=value))
        return None
    raw_file = fields[0].strip()
    text, found = normalize_text(raw_file)
    for message in found:
        warn(message)
    text = text.replace("\\", "/")
    file = screen_file(text)
    if file is None:
        warn(POPUP_REFUSED_WARNING.format(name=label, file=raw_file))
        return None
    args = fields[1].replace('"', "") if len(fields) > 1 else ""
    macros = {name: normalize_text(item)[0] for name, item in parse_macro_definitions(args).items()}
    values, formed = display_macros(macros, text, label, warn)
    if not formed:
        warn(POPUP_REFUSED_WARNING.format(name=label, file=raw_file))
        return None
    display: dict[str, Any] = {"file": file}
    if values:
        display["macros"] = dict(values)
    delay = _popup_delay(widget.props.get("caqtdmPopupUI_Delay"))
    if delay:
        display["delayMs"] = delay
    return display


def _hover_filter(widget: CaWidget) -> bool:
    """Whether caQtDM installs its hover filter on ``widget`` (caqtdm_lib.cpp:3944-3958)."""
    cls = widget.cls
    if any(part in cls for part in _HOVER_FILTER_ALWAYS):
        return True
    return "ca" in cls and not any(part in cls for part in _HOVER_FILTER_NEVER) and _reads_channel(widget)


def _popup_delay(value: Any) -> int:
    """``caqtdmPopupUI_Delay`` in ms as ``QVariant::toInt`` reads it (not a number: 0); never negative."""
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return max(int(value), 0)
    if isinstance(value, str) and _INTEGER_TEXT_RE.match(value):
        return max(int(value), 0)
    return 0
