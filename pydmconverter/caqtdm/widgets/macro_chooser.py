"""caReplaceMacro (class ``replaceMacro``) -> ``macro-chooser``.

caQtDM's replaceMacro offers values for one of the screen's macros (``macroKey``) and, with
``reloadOnChange``, reloads the window with the chosen value (caqtdm_lib.cpp:2098-2124,
``Callback_ReloadWindowL``). The converted node follows the spec's chooser contract:

- ``displayMode`` ``List`` / ``Channel`` / ``Value`` gives ``entry`` ``list`` / ``channel`` / ``typed``
  (absent: ``list``). ``macroValues`` gives ``choices`` for a list, split on ``;`` exactly as caQtDM
  fills its combobox, so the leading blank entry of ``;a;b`` is kept. ``enumChannel`` is the ``pv``
  whose states a ``Channel`` form offers. ``defineInexistentMacro`` gives ``addsMissingMacro``.
- A ``<connection>`` into ``setMacroname`` / ``setMacrovalue`` / ``setIndex`` binds ``nameChannel`` /
  ``valueChannel`` / ``indexChannel`` to the channel the sender's value travels on: the sender's own
  channel, or, for a sender without one, a screen-local ``loc://`` channel declared in the screen's
  ``localChannels`` that the sender writes, declared with caQtDM's soft-channel precision
  (:data:`~pydmconverter.caqtdm.softpv.SOFT_PRECISION`) as every soft channel is. Such senders are a plain
  QLineEdit wired to ``setMacroname`` / ``setMacrovalue`` (it becomes a ``pv-text-input`` committed on Enter,
  ``widgets/text.py``) and the caQtDM value inputs (``caNumeric``, ``caApplyNumeric``, ``caSpinbox``,
  ``caSlider``, ``caTextEntry``). A bound channel acts only on a change after the first value it
  delivers, so the local channel's initial value (the line edit's text, the input's ``value``) never
  chooses. A second sender into one slot, a read-only QLineEdit, or any other sender without a channel
  is not carried and keeps the guards' connection warning.

The chooser writes no channel, but its action (a reload with another macro value) is one caQtDM
would not allow from a hidden or disabled widget: it is guarded as a writer even without an
address (``ctx.reload_writers``; :mod:`guards`).

Named differences (Known differences): the ``Value`` form edits the fixed ``macroKey`` (caQtDM also
lets the operator pick the key); a typed value commits on Enter only (caQtDM also takes it when the
pointer or the focus leaves the field, without reloading; replacemacro.cpp:294-335); a value set
through ``setMacrovalue`` is selected at once (and reloads with ``reloadOnChange``), where caQtDM's
first append only adds the entry.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from pydmconverter.caqtdm.macros import normalize_text
from pydmconverter.caqtdm.parser import CaScreen, CaWidget
from pydmconverter.caqtdm.passes import walk
from pydmconverter.caqtdm.softpv import SOFT_PRECISION
from pydmconverter.ir.model import MACRO_CHOOSER_TYPE
from pydmconverter.ir.source import SourceNode

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context

__all__ = ["LOWERERS", "SLOT_PROPS", "plan"]

#: caReplaceMacro slot -> the registry prop its bound channel fills.
SLOT_PROPS = {"setMacroname": "caNameChannel", "setMacrovalue": "caValueChannel", "setIndex": "caIndexChannel"}
_TEXT_SLOTS = frozenset({"setMacroname", "setMacrovalue"})
_FORMS = {"List": "list", "Channel": "channel", "Value": "typed"}
# caQtDM inputs whose lowerer writes ``props["channel"]``: (local channel type, whether the value is text).
_VALUE_SENDERS = {
    "caNumeric": "float",
    "caApplyNumeric": "float",
    "caSpinbox": "float",
    "caSlider": "float",
    "caTextEntry": "str",
}
_CONSUMED = frozenset(
    {"geometry", "macroKey", "macroValues", "displayMode", "reloadOnChange", "defineInexistentMacro", "enumChannel"}
)
_UNSAFE = re.compile(r"[^A-Za-z0-9_]")


def plan(screen: CaScreen, ctx: Context) -> None:
    """Decide, before lowering and after the soft-channel step, which connections a chooser carries.

    Fills ``ctx.macro_slots`` (chooser -> registry prop -> sender), ``ctx.macro_senders`` (a sender
    without a channel -> its ``loc://`` channel), ``ctx.local_channels`` and ``ctx.macro_handled``. A
    value input without a channel is given the local channel through the soft-channel table, so its own
    lowerer writes it.
    """
    widgets = list(walk(screen.root))
    by_name: dict[str, CaWidget] = {}
    for widget in widgets:
        if widget.name:
            by_name.setdefault(widget.name, widget)
    taken = _taken_names(widgets, ctx)
    for connection in screen.connections:
        target = by_name.get(connection.receiver)
        sender = by_name.get(connection.sender)
        slot = connection.slot.split("(", 1)[0].strip()
        if target is None or sender is None or target.cls != "replaceMacro" or slot not in SLOT_PROPS:
            continue
        slots = ctx.macro_slots.setdefault(id(target), {})
        prop = SLOT_PROPS[slot]
        if prop in slots:
            continue  # a second sender into one slot: not carried, the guards warn
        if id(sender) not in ctx.macro_senders and not _has_channel(sender):
            kind = _local_kind(sender, slot)
            if kind is None:
                continue
            name = _local_name(sender, taken)
            address = f"loc://{name}"
            ctx.macro_senders[id(sender)] = address
            # Declared like every other soft channel, with caQtDM's soft-channel precision.
            init = quote(_initial(sender, kind), safe="")
            ctx.local_channels.append(f"{address}?type={kind}&init={init}{SOFT_PRECISION}")
            if sender.cls in _VALUE_SENDERS:
                # The input's own lowerer resolves its channel through the soft table (ctx.channel).
                sender.props["channel"] = name
                ctx.soft[name] = address
        slots[prop] = sender
        ctx.macro_handled.add(id(connection))


def _has_channel(widget: CaWidget) -> bool:
    text = widget.props.get("channel")
    return isinstance(text, str) and bool(text.strip())


def _local_kind(sender: CaWidget, slot: str) -> str | None:
    """The local channel type a sender without a channel writes, or ``None`` when it is not carried."""
    if sender.cls == "QLineEdit":
        if slot not in _TEXT_SLOTS or sender.props.get("readOnly") is True:
            return None
        return "str"
    return _VALUE_SENDERS.get(sender.cls)


def _initial(sender: CaWidget, kind: str) -> str:
    if kind == "str":
        text = sender.props.get("text")
        return text if isinstance(text, str) else ""
    value = sender.props.get("value", 0.0)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        try:
            value = float(str(value).strip())
        except ValueError:
            value = 0.0
    return repr(float(value))


def _taken_names(widgets: list[CaWidget], ctx: Context) -> set[str]:
    """Names a new local channel must not take: every soft channel and every plain channel text."""
    taken = set(ctx.soft)
    taken.update(address.removeprefix("loc://").split("?", 1)[0] for address in ctx.soft.values())
    for widget in widgets:
        for key in ("channel", "variable"):
            text = widget.props.get(key)
            if isinstance(text, str):
                taken.add(text.strip().removeprefix("loc://").split("?", 1)[0])
    return taken


def _local_name(sender: CaWidget, taken: set[str]) -> str:
    base = _UNSAFE.sub("_", sender.name or sender.cls) or "macro_sender"
    name, index = base, 1
    while name in taken:
        index += 1
        name = f"{base}_{index}"
    taken.add(name)
    return name


def _text(value: Any, ctx: Context, warnings: list[str]) -> str:
    if not isinstance(value, str):
        return ""
    if value in ctx.frame_unresolved:
        return value
    text, found = normalize_text(value)
    warnings.extend(found)
    return text


def _lower_replace_macro(widget: CaWidget, ctx: Context) -> SourceNode:
    props = widget.props
    warnings: list[str] = []
    form = str(props.get("displayMode") or "List").split("::")[-1].strip()
    entry = _FORMS.get(form, "list")
    qt_props: dict[str, Any] = {
        "caMacroName": _text(props.get("macroKey"), ctx, warnings),
        "caEntry": entry,
        "caReloadOnChange": props.get("reloadOnChange") is True,
        "caAddsMissingMacro": props.get("defineInexistentMacro") is True,
    }
    if entry == "list":
        qt_props["caChoices"] = [_text(item, ctx, warnings) for item in str(props.get("macroValues") or "").split(";")]
    if entry == "channel":
        text = props.get("enumChannel")
        if isinstance(text, str) and text.strip():
            qt_props["channel"] = ctx.channel(text, warnings)
    for prop, sender in ctx.macro_slots.get(id(widget), {}).items():
        address = ctx.macro_senders.get(id(sender))
        if address is None:
            address = ctx.channel(sender.props["channel"], warnings)
        qt_props[prop] = address
    ctx.reload_writers.add(id(widget))
    return SourceNode(
        qt_class=None,
        registry_id=MACRO_CHOOSER_TYPE,
        qt_props=qt_props,
        geometry=widget.geometry or (0, 0, 0, 0),
        raw_class=widget.cls,
        warnings=warnings,
        dropped_props=[key for key in props if key not in _CONSUMED and key not in ("enabled", "visible")],
    )


LOWERERS = {"replaceMacro": _lower_replace_macro}
