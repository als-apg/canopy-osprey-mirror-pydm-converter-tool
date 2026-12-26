"""Post-lowering step: the write guards.

:func:`run` makes one sweep after every widget is lowered and after the visibility and colour steps.
It makes a writer read-only when the converted screen could let it write where caQtDM would not:

- **Hidden content**. caQtDM hides a widget's children with it. When an ancestor's hide
  condition was not carried (``ctx.uncarried_hide``; never a background-mode ``caFrame``, whose
  children stay visible), the writer would stay usable while caQtDM hides it. The same holds for a
  writer that is, or sits under, the receiver of a ``<connection>`` whose slot can hide or disable it
  (``hideObject``, ``setVisible``, ``setEnabled`` and the like; see below; no slot is carried), and for a writer on a
  ``QStackedWidget`` page other than ``currentIndex``: the converted stack shows no other page. That last guard is
  lifted for a stack a carried ``selectsPage`` or ``pageChannel`` switches (``ctx.switched``), whose pages caQtDM
  reaches too, for writers and includes alike; it is kept for a stack nothing switches. A stack a first-change
  caCalc sets once at open (``ctx.first_pages``) keeps it, with that page as the current one: caQtDM shows no other.
  An ancestor whose hide rule is carried for display only (``ctx.display_only_hide``) hides as in caQtDM, but
  the rule does not unlock a writer: the writers under it stay read-only.
- **Overlays**. A widget whose hiding caQtDM decides by something not carried (it
  receives a hiding or disabling connection, or its hide condition is in ``ctx.uncarried_hide`` or
  ``ctx.display_only_hide``) stays on
  top in caQtDM until then, and Qt gives a click to the topmost widget under the pointer (caQtDM itself
  makes covering widgets mouse-transparent only to find a context menu, ``caqtdm_lib.cpp:9286-9335``). A
  writer it covers whole, painted earlier, cannot be reached in caQtDM while it shows; the converted
  overlay never hides, so the writer is made read-only. A writer partly covered stays writable. A ``caInclude`` is
  such an overlay over its whole rectangle, and converted it is hidden (below), which would leave the writer free.
- **Channels**. A computed soft channel (``ctx.soft_computed``) cannot be written; a
  channel with a prefix CANOPY does not serve (any scheme but ``ca``, ``pva`` and ``loc``, e.g. ``modbus://``) is
  not one the runtime writes as caQtDM does. A channel with a frame macro left unresolved names no
  real channel. A display-first writer whose lowerer already blocked its writes
  with its own reason (a caWaveTable on a soft, modbus, bsread or pva channel, or with a JSON filter;
  :mod:`widgets.tables`) takes no channel reason here: the table reason replaces the generic one, so a
  node names its channel once.
- **Enabled**. An ancestor whose Qt ``enabled`` is false disables its children, and
  so does the writer's own (``caTextEntry``: ancestors only, caQtDM re-enables the entry itself). The window counts
  as an ancestor. A ``caInclude`` is disabled the same way: the viewer hands ``enabled`` false down to its screen.
  A ``caMessageButton`` whose ``disableChannel`` is a soft channel that was not carried, or is carried for
  display only (``ctx.soft_display_only``), is read-only.

A writer with no channel (``ctx.writers`` holds no address) writes nothing, so this step never guards it; its
lowerer may still make it read-only for a setting of its own (``enabled`` false, a value or step that is not
carried). A ``macro-chooser`` (caReplaceMacro) is the exception: its action is a reload with another macro value,
so it is guarded by the hidden-content, enabled and overlay reasons with no address
(``ctx.reload_writers``); it reads its channels and writes none, so no channel reason applies. A button
carrying a ``wmSignalPropagator``'s ``reloadwindow`` (``reload_display``, :mod:`widgets.window`) is
guarded the same way; its close, print and maximize commands write nothing and are not guarded.

Read-only is one mechanism: the node keeps its type, gets ``enabled`` false, loses every rule that
targets ``enabled`` and its actions, and warns once per reason. The display-first writers
(``waveform-table``, ``live-image``) are the exception: their data must stay readable, so a
reason blocks their writes instead (:data:`DISPLAY_FIRST_WRITE_PROPS`). Each gets ``writesBlockedReason``
(:data:`WRITES_BLOCKED_REASON`, appended to one its lowerer already set, which also replaces the
channel reasons) and loses the prop that makes it
write (``editable``, ``roiWriteType``), never ``enabled`` false; its rules stay, and it warns and is
grouped under its container exactly as a read-only writer is.

A writer's addresses are its ``ctx.writers`` address and every address of ``ctx.multi_writers`` (a
``live-image``'s ROI write channels): a widget in either is guarded,
and the channel reasons are checked for every address.

A page-switching sender (a widget carrying ``selectsPage``, ``ctx.page_senders``) splits the outcome. caQtDM's own
disabling (a stated ``enabled`` false on the widget or an ancestor, or a ``disableChannel`` the converter cannot
carry, which caQtDM may use to disable it) makes it read-only as above, so it neither writes nor switches; a carried
disable channel rule stays on it. Every other reason (hidden content, an overlay, its channel) sets
``writesBlockedReason`` instead: its writes are refused with that sentence, while it keeps
``selectsPage``, its ``enabled`` rules and its actions, so it still switches pages as in caQtDM while its channel is
connected (the viewer selects no page for a stated channel that is not). A channel with a prefix CANOPY does not serve
or an unresolved macro never connects, so the warning of such a sender says that it switches no pages. A sender with
no channel writes nothing and is guarded for caQtDM's disabling only. A sender that also carries ``reload_display``
is a reload writer first: hidden content and an overlay make it read-only too, with or without a channel.

A ``caInclude`` in the hidden situation (its own condition in ``uncarried_hide``, a connection
receiver, or under either, or on a non-current stack page) or under an overlay is hidden with a warning instead:
its writers live in another file and cannot be guarded from here. Where the hide rule is carried for
display only the include is shown and hidden by it, with ``enabled`` false.

A reason that comes from a container (an ancestor whose hide condition is not carried, that receives
a connection, that is disabled, or a non-current stack page) warns once, on the container's node,
naming every writer it made read-only and every include it hid; those widgets carry no warning of
their own for it. A container with no node of its own falls back to one warning per widget.

Every ``<connection>`` the page-switch step did not decide (``ctx.page_handled``; the orchestrator
carries it or warns on its sender) and no macro-chooser carries (``ctx.macro_handled``, a
``setMacroname`` / ``setMacrovalue`` / ``setIndex`` bound to a chooser channel) and the window step
did not decide (``ctx.window_handled``: a button's window command into a ``wmSignalPropagator``, its relay,
or one warned there with its reason) warns on its receiver's node; when the receiver has none (the window, for one),
on its sender's, else on the screen. A ``setValue`` connection also labels its receiver:
caQtDM shows the value the sender emits, which the converted widget never receives. Only a connection whose slot can
hide or disable its receiver guards it: ``hideObject(bool)`` (caQtDM's ``hideobjectcode.h``,
included by every caQtDM widget), and QWidget's ``hide``, ``close``, ``setHidden``, ``setVisible``,
``setEnabled`` and ``setDisabled`` (also caQtDM's ``ENumeric``/``SNumeric`` slots, ``enumeric.h:92-93``,
``snumeric.h:98-99``). Every other slot leaves the receiver visible and writable in caQtDM:
``setValue`` on a caTextEntry or caNumeric only sets the shown value (``catextentry.cpp:50-59``),
``applyValue`` on a caApplyNumeric writes the value the operator typed (``eapplynumeric.h:225``), a
``setCurrentIndex`` / ``setCurrentWidget`` page switch shows another page, and
``animation(QRect)`` only calls ``setGeometry`` (``animationcode.h``). Those
connections still warn that they are not carried, and guard nothing.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from pydmconverter.caqtdm import reasons as reason_labels
from pydmconverter.caqtdm import softpv
from pydmconverter.caqtdm.channels import SCHEME_RE
from pydmconverter.caqtdm.parser import MULTI_PAGE_CLASSES, CaConnection, CaWidget
from pydmconverter.caqtdm.passes import background_frame as _background
from pydmconverter.caqtdm.passes import walk as _walk
from pydmconverter.caqtdm.passes import warn as _warn
from pydmconverter.ir.source import SourceNode

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context

__all__ = [
    "CONNECTION_WARNING",
    "CONTAINER_HIDDEN_WARNING",
    "CONTAINER_BLOCKED_NEVER_CONNECTS_WARNING",
    "CONTAINER_BLOCKED_WARNING",
    "CONTAINER_READ_ONLY_WARNING",
    "DISPLAY_FIRST_WRITE_PROPS",
    "INCLUDE_HIDDEN_WARNING",
    "READ_ONLY_WARNING",
    "RESTRICTING_SLOTS",
    "WRITES_BLOCKED_NEVER_CONNECTS_WARNING",
    "WRITES_BLOCKED_REASON",
    "WRITES_BLOCKED_WARNING",
    "run",
]

READ_ONLY_WARNING = "{widget}: {reason}; made read-only"
INCLUDE_HIDDEN_WARNING = "{widget}: {reason}; hidden, since its writers live in another file and cannot be guarded"
CONNECTION_WARNING = "{widget}: receives the connection {sender}.{signal} -> {slot}, which is not carried"
CONTAINER_READ_ONLY_WARNING = "{widget}: {reason}; the writers inside are made read-only: {names}"
WRITES_BLOCKED_WARNING = "{widget}: {reason}; its writes are blocked, and it still switches pages"
CONTAINER_BLOCKED_WARNING = (
    "{widget}: {reason}; the page-switching senders inside have their writes blocked and still switch pages: {names}"
)
#: The same two for a sender whose channel never connects (:func:`_never_connects`): it selects no page either.
WRITES_BLOCKED_NEVER_CONNECTS_WARNING = (
    "{widget}: {reason}; its writes are blocked, and it switches no pages, since its channel never connects"
)
CONTAINER_BLOCKED_NEVER_CONNECTS_WARNING = (
    "{widget}: {reason}; the page-switching senders inside have their writes blocked and switch no pages, "
    "since their channels never connect: {names}"
)
#: The sentence a blocked sender's writes are refused with (``writesBlockedReason``).
WRITES_BLOCKED_REASON = "Writes blocked: {reasons}"
#: Display-first writer type -> the Qt prop key (its registry ``qtPropMap`` key) and the IR prop
#: whose presence makes it write; a guard reason drops both and sets ``writesBlockedReason`` instead of
#: ``enabled`` false.
DISPLAY_FIRST_WRITE_PROPS = {
    "waveform-table": ("caEditable", "editable"),
    "live-image": ("caRoiWriteType", "roiWriteType"),
}
CONTAINER_HIDDEN_WARNING = (
    "{widget}: {reason}; the includes inside are hidden, since their writers live in another file "
    "and cannot be guarded: {names}"
)

#: The only slots that can hide or disable a receiver (hideobjectcode.h; QWidget; enumeric.h:92-93).
RESTRICTING_SLOTS = frozenset({"hideObject", "hide", "close", "setHidden", "setVisible", "setEnabled", "setDisabled"})

#: Slots through which a connection sets the value a widget shows (catextentry.cpp:50-59, caNumeric setValue).
VALUE_SLOTS = frozenset({"setValue"})
#: The hover reason of a widget whose shown value caQtDM takes from such a connection.
VALUE_CONNECTION_LABEL = (
    "Not updated by {sender}: caQtDM shows the value {sender} sends through a connection, which is not carried"
)

_EPICS_SCHEMES = frozenset({"ca", "pva", "loc"})

#: Why a hide rule or a disable channel that is carried still leaves its writers read-only.
_DISPLAY_ONLY = "carried for display only"


# A reason: (the container it comes from, or None for the widget's own; its text for the widget;
# its text for the container's warning).
_Reason = tuple["CaWidget | None", str, str]


def run(ctx: Context) -> None:
    """Warn on every connection receiver, guard every writer, hide every unguardable include."""
    # The readers of a caCalc value that is not carried, or whose initial value waits on another page:
    # the last post-lowering step of this module set, once every node is final.
    softpv.warn_readers(ctx)
    widgets = list(_walk(ctx.screen.root))
    receivers = _receivers(ctx, widgets)
    overlays = _overlays(widgets, ctx, receivers)
    grouped: _Grouped = {}
    for widget in widgets:
        node = ctx.nodes.get(id(widget))
        if node is None or node.placeholder_reason is not None:
            continue
        if widget.cls == "caInclude":
            hidden = _hidden_reasons(widget, ctx, receivers)
            hidden += [(None, reason, reason) for reason in _overlay_reasons(widget, widgets, overlays, ctx)]
            _guard_include_enabled(widget, node, ctx, grouped)
            for container, reason, container_reason in hidden:
                if container is not None and ctx.nodes.get(id(container)) is not None:
                    _hide(widget, node, None)
                    _group(grouped, container, container_reason)[2].append(widget.name or widget.cls)
                else:
                    _hide(widget, node, reason)
        elif id(widget) in ctx.page_senders:
            _guard_sender(widget, node, ctx, receivers, widgets, overlays, grouped)
        # A writer with no channel writes nothing: never guarded. A macro-chooser's action, and a
        # button's carried reloadwindow, is a reload, so it is guarded without one.
        elif ctx.writers.get(id(widget)) or ctx.multi_writers.get(id(widget)) or id(widget) in ctx.reload_writers:
            reasons = _hidden_reasons(widget, ctx, receivers)
            # One reason per node: a table reason its lowerer set names the channel already.
            if not _lowerer_blocked(node):
                reasons += [(None, reason, reason) for reason in _write_channel_reasons(widget, ctx)]
            reasons += _enabled_reasons(widget, node, ctx)
            reasons += [(None, reason, reason) for reason in _overlay_reasons(widget, widgets, overlays, ctx)]
            guard = _block_writes if node.registry_id in DISPLAY_FIRST_WRITE_PROPS else _read_only
            for container, reason, container_reason in reasons:
                if container is not None and ctx.nodes.get(id(container)) is not None:
                    guard(widget, node, None, reason)
                    _group(grouped, container, container_reason)[1].append(widget.name or widget.cls)
                else:
                    guard(widget, node, reason, reason)
    for (_, reason), (container, writers, includes, blocked, never) in grouped.items():
        node = ctx.nodes[id(container)]
        label = container.name or container.cls
        if writers:
            _warn(node, CONTAINER_READ_ONLY_WARNING.format(widget=label, reason=reason, names=", ".join(writers)))
        if includes:
            _warn(node, CONTAINER_HIDDEN_WARNING.format(widget=label, reason=reason, names=", ".join(includes)))
        if blocked:
            _warn(node, CONTAINER_BLOCKED_WARNING.format(widget=label, reason=reason, names=", ".join(blocked)))
        if never:
            text = CONTAINER_BLOCKED_NEVER_CONNECTS_WARNING
            _warn(node, text.format(widget=label, reason=reason, names=", ".join(never)))


# The container, then the names of its writers made read-only, its includes hidden, its senders blocked, and its
# senders blocked whose channel never connects.
_Group = tuple[CaWidget, list[str], list[str], list[str], list[str]]
# (container id, container text) -> its group
_Grouped = dict[tuple[int, str], _Group]


def _group(grouped: _Grouped, container: CaWidget, reason: str) -> _Group:
    return grouped.setdefault((id(container), reason), (container, [], [], [], []))


def _guard_include_enabled(widget: CaWidget, node: SourceNode, ctx: Context, grouped: _Grouped) -> None:
    """Disable an include Qt disables, or one a display-only rule hides: the viewer hands ``enabled`` false
    down to the included screen's writers."""
    for container, reason, container_reason in _enabled_reasons(widget, node, ctx) + _display_only_reasons(widget, ctx):
        if container is not None and ctx.nodes.get(id(container)) is not None:
            _read_only(widget, node, None, reason)
            _group(grouped, container, container_reason)[1].append(widget.name or widget.cls)
        else:
            _read_only(widget, node, reason, reason)


def _guard_sender(
    widget: CaWidget,
    node: SourceNode,
    ctx: Context,
    receivers: set[int],
    widgets: list[CaWidget],
    overlays: dict[int, str],
    grouped: _Grouped,
) -> None:
    """Guard a page-switching sender: caQtDM's own disabling makes it read-only
    (it neither writes nor switches); any other reason blocks its writes and leaves it switching. A sender that also
    reloads the window is made read-only by hidden content and an overlay too: a block on its writes would leave the
    reload."""
    label = widget.name or widget.cls
    restricting = _enabled_reasons(widget, node, ctx)
    if id(widget) in ctx.reload_writers:
        restricting += _hidden_reasons(widget, ctx, receivers)
        restricting += [(None, reason, reason) for reason in _overlay_reasons(widget, widgets, overlays, ctx)]
    if restricting:
        for container, reason, container_reason in restricting:
            if container is not None and ctx.nodes.get(id(container)) is not None:
                _read_only(widget, node, None, reason)
                _group(grouped, container, container_reason)[1].append(label)
            else:
                _read_only(widget, node, reason, reason)
        return
    address = ctx.writers.get(id(widget))
    if not address:  # no channel: it writes nothing
        return
    reasons = _hidden_reasons(widget, ctx, receivers)
    reasons += [(None, reason, reason) for reason in _channel_reasons(address, ctx)]
    reasons += [(None, reason, reason) for reason in _overlay_reasons(widget, widgets, overlays, ctx)]
    never = _never_connects(address, ctx)
    warning = WRITES_BLOCKED_NEVER_CONNECTS_WARNING if never else WRITES_BLOCKED_WARNING
    texts: list[str] = []
    for container, reason, container_reason in reasons:
        if reason not in texts:
            texts.append(reason)
        if container is not None and ctx.nodes.get(id(container)) is not None:
            _group(grouped, container, container_reason)[4 if never else 3].append(label)
        else:
            _warn(node, warning.format(widget=label, reason=reason))
    if texts:
        node.node_props["writesBlockedReason"] = WRITES_BLOCKED_REASON.format(reasons="; ".join(texts))


# --------------------------------------------------------------------------
# Connections
# --------------------------------------------------------------------------
def _receivers(ctx: Context, widgets: list[CaWidget]) -> set[int]:
    """Warn on each receiver's node; return the ids of every receiving widget.

    A receiver with no node (the window, its central widget, window chrome, an object that is no widget) warns on the
    sender's node, or on the screen when the sender has none either."""
    by_name: dict[str, list[CaWidget]] = {}
    for widget in widgets:
        by_name.setdefault(widget.name, []).append(widget)
    found: set[int] = set()
    for connection in ctx.screen.connections:
        _warn_nodeless(connection, by_name, ctx)
        for widget in by_name.get(connection.receiver, []):
            if _slot_name(connection.slot) in RESTRICTING_SLOTS:
                found.add(id(widget))
            node = ctx.nodes.get(id(widget))
            # A caCalc receiver is softpv's: it follows a channel widget's valueChanged or warns naming the
            # sender, signal and slot; a page switch
            # the orchestrator decided is carried, or warned on its sender; a macro-chooser's bound channel
            # carries the connection into its setMacroname/setMacrovalue/setIndex.
            # A wmSignalPropagator connection is carried onto its button, or warned with its reason, by
            # widgets/window.py.
            if node is not None and widget.cls != "caCalc" and not _handled(connection, ctx):
                message = CONNECTION_WARNING.format(
                    widget=widget.name, sender=connection.sender, signal=connection.signal, slot=connection.slot
                )
                _warn(node, message)
                if widget.cls == "wmSignalPropagator":
                    ctx.lost_commands.setdefault(id(node), []).append(message)
                # caQtDM shows the value the sender emits (a caCalc's result, typically); here the
                # widget shows only its own channel, so say where the operator sees it.
                if _slot_name(connection.slot) in VALUE_SLOTS:
                    reason_labels.add(node.node_props, VALUE_CONNECTION_LABEL.format(sender=connection.sender))
    return found


def _handled(connection: CaConnection, ctx: Context) -> bool:
    """Whether another step carried ``connection`` or warned for it."""
    return id(connection) in ctx.page_handled | ctx.macro_handled | ctx.window_handled


def _warn_nodeless(connection: CaConnection, by_name: dict[str, list[CaWidget]], ctx: Context) -> None:
    receivers = by_name.get(connection.receiver, [])
    if _handled(connection, ctx) or any(ctx.nodes.get(id(widget)) is not None for widget in receivers):
        return
    message = CONNECTION_WARNING.format(
        widget=connection.receiver, sender=connection.sender, signal=connection.signal, slot=connection.slot
    )
    senders = [ctx.nodes[id(w)] for w in by_name.get(connection.sender, []) if ctx.nodes.get(id(w)) is not None]
    if senders:
        _warn(senders[0], message)
    elif message not in ctx.screen_warnings:
        ctx.screen_warnings.append(message)


def _slot_name(slot: str) -> str:
    return slot.split("(", 1)[0].strip()


# --------------------------------------------------------------------------
# Reasons
# --------------------------------------------------------------------------
def _hidden_reasons(widget: CaWidget, ctx: Context, receivers: set[int]) -> list[_Reason]:
    reasons: list[_Reason] = []
    if widget.cls == "caInclude" and id(widget) in ctx.uncarried_hide:
        reasons.append((None, "its hide condition is not carried", ""))
    if id(widget) in receivers:
        reasons.append((None, "it receives a connection", ""))
    child = widget
    for ancestor in _ancestors(widget, ctx):
        label = ancestor.name or ancestor.cls
        if id(ancestor) in ctx.uncarried_hide and not _background(ancestor):
            reasons.append(
                (
                    ancestor,
                    f"it sits in {label}, whose hide condition is not carried",
                    "its hide condition is not carried",
                )
            )
        if id(ancestor) in receivers:
            reasons.append((ancestor, f"it sits in {label}, which receives a connection", "it receives a connection"))
        if ancestor.cls == "QStackedWidget" and id(ancestor) not in ctx.switched:  # CF-1r
            current = _int(ancestor.props.get("currentIndex"), 0)
            first = ctx.first_pages.get(id(ancestor))
            if first is not None and 0 <= first < len(ancestor.children):
                current = first  # a first-change calc shows this page at open, and no other
            index = next(i for i, page in enumerate(ancestor.children) if page is child)
            if index != current:
                reasons.append(
                    (
                        ancestor,
                        f"it sits on page {index} of {label}, which is not its current page {current}",
                        f"page {index} is not its current page {current}",
                    )
                )
        child = ancestor
    if widget.cls != "caInclude":  # an include is disabled for it, not hidden
        reasons += _display_only_reasons(widget, ctx)
    return reasons


def _display_only_reasons(widget: CaWidget, ctx: Context) -> list[_Reason]:
    reasons: list[_Reason] = []
    if id(widget) in ctx.display_only_hide:
        reasons.append((None, f"its hide condition is {_DISPLAY_ONLY}", ""))
    for ancestor in _ancestors(widget, ctx):
        if id(ancestor) in ctx.display_only_hide:
            label = ancestor.name or ancestor.cls
            own = f"its hide condition is {_DISPLAY_ONLY}"
            reasons.append((ancestor, f"it sits in {label}, whose hide condition is {_DISPLAY_ONLY}", own))
    return reasons


def _unresolved(address: str, ctx: Context) -> bool:
    return "$(" in address or address in ctx.frame_unresolved


def _unserved_prefix(address: str) -> str | None:
    """The prefix of ``address`` when CANOPY does not serve it, else None."""
    match = SCHEME_RE.match(address.strip())
    return match.group(1) if match and match.group(1).lower() not in _EPICS_SCHEMES else None


def _never_connects(address: str, ctx: Context) -> bool:
    """Whether no channel can stand behind ``address``; a computed soft channel connects."""
    return _unresolved(address, ctx) or (address not in ctx.soft_computed and _unserved_prefix(address) is not None)


def _channel_reasons(address: str | None, ctx: Context) -> list[str]:
    if not address:
        return []
    if _unresolved(address, ctx):
        return [f"its channel {address} has an unresolved macro"]
    if address in ctx.soft_computed:
        # Name the soft variable the operator knows from caQtDM, not the calc:// URL computing it.
        name = next((key for key, value in ctx.soft.items() if value == address), address)
        return [f"it writes {name}, a computed soft channel"]
    prefix = _unserved_prefix(address)
    if prefix is not None:
        return [f"it writes {address}, a channel with the prefix {prefix!r}, which CANOPY does not serve"]
    return []


def _lowerer_blocked(node: SourceNode) -> bool:
    """A display-first writer whose lowerer already blocked its writes (a caWaveTable reason)."""
    return node.registry_id in DISPLAY_FIRST_WRITE_PROPS and bool(node.node_props.get("writesBlockedReason"))


def _write_channel_reasons(widget: CaWidget, ctx: Context) -> list[str]:
    """The channel reasons of every address ``widget`` writes: its ``ctx.writers`` address, then each of
    its ``ctx.multi_writers`` addresses, each reason once."""
    addresses = [ctx.writers.get(id(widget)), *ctx.multi_writers.get(id(widget), [])]
    found: list[str] = []
    for address in addresses:
        for reason in _channel_reasons(address, ctx):
            if reason not in found:
                found.append(reason)
    return found


def _enabled_reasons(widget: CaWidget, node: SourceNode, ctx: Context) -> list[_Reason]:
    reasons: list[_Reason] = []
    own_handled = node.node_props.get("enabled") is False  # the lowerer already made it read-only
    if widget.props.get("enabled") is False and widget.cls != "caTextEntry" and not own_handled:
        reasons.append((None, "its Qt enabled property is false", ""))
    for ancestor in (*_ancestors(widget, ctx), ctx.screen.root):  # a disabled window disables what it shows
        if ancestor.props.get("enabled") is False:
            label = ancestor.name or ancestor.cls
            reasons.append(
                (
                    ancestor,
                    f"it sits in {label}, whose Qt enabled property is false",
                    "its Qt enabled property is false",
                )
            )
    if widget.cls == "caMessageButton":
        text = widget.props.get("disableChannel")
        if isinstance(text, str) and text.strip():
            address = ctx.channel(text, [])
            if address in ctx.soft_uncarried:
                reasons.append((None, f"its disableChannel {address} is a soft channel that is not carried", ""))
            elif address in ctx.soft_display_only:
                reasons.append((None, f"its disableChannel {address} is {_DISPLAY_ONLY}", ""))
    return reasons


# --------------------------------------------------------------------------
# Overlays
# --------------------------------------------------------------------------
def _overlays(widgets: list[CaWidget], ctx: Context, receivers: set[int]) -> dict[int, str]:
    """Widgets whose hiding caQtDM decides by something not carried -> why they stay on top.

    Qt delivers a click to the topmost widget under the pointer, so a writer that such a widget covers
    cannot be reached in caQtDM until the widget is hidden; in the converted screen the widget never hides. A
    caInclude is such a widget over its whole rectangle, the parts its screen leaves empty included (a plain QWidget,
    never mouse-transparent); converted it is hidden, so nothing would stop a click there.
    """
    found: dict[int, str] = {}
    for widget in widgets:
        if widget.geometry is None:
            continue
        if id(widget) in receivers:
            slots = sorted(
                {
                    _slot_name(c.slot)
                    for c in ctx.screen.connections
                    if c.receiver == widget.name and _slot_name(c.slot) in RESTRICTING_SLOTS
                }
            )
            found[id(widget)] = f"until its {'/'.join(slots)} signal, which is not carried, hides it"
        elif id(widget) in ctx.uncarried_hide and not _background(widget):
            found[id(widget)] = "until its hide condition, which is not carried, hides it"
        elif id(widget) in ctx.display_only_hide:
            found[id(widget)] = f"until its hide condition, which is {_DISPLAY_ONLY}, hides it"
    return found


def _overlay_reasons(widget: CaWidget, widgets: list[CaWidget], overlays: dict[int, str], ctx: Context) -> list[str]:
    """A reason for each overlay that lies above ``widget`` and covers its whole rectangle.

    ``widgets`` is in paint order (parse order with each ``<zorder>`` applied): a widget painted later and
    not an ancestor lies above. Rectangles are compared relative to the two widgets' closest common
    ancestor; two pages of one multi-page container are never shown together, so they never cover. An include
    counts with its saved rectangle and with the one its file gives it (:func:`_rectangles`).
    """
    if not overlays or widget.geometry is None:
        return []
    order = {id(item): index for index, item in enumerate(widgets)}
    path = _path(widget, ctx)
    reasons = []
    for overlay in widgets[order[id(widget)] + 1 :]:
        why = overlays.get(id(overlay))
        if why is None or overlay in path:
            continue
        other = _path(overlay, ctx)
        shared = 0
        while shared < min(len(path), len(other)) and path[shared] is other[shared]:
            shared += 1
        common = path[shared - 1] if shared else None
        if common is not None and common.cls in MULTI_PAGE_CLASSES:
            continue
        inner = _rectangles(path[shared:], ctx)
        outer = _rectangles(other[shared:], ctx)
        if any(_covers(above, below) for above in outer for below in inner):
            reasons.append(f"it lies under {overlay.name or overlay.cls}, which caQtDM keeps on top {why}")
    return reasons


def _path(widget: CaWidget, ctx: Context) -> list[CaWidget]:
    """``widget``'s ancestors from the window root down, then ``widget``."""
    chain = [widget]
    current = ctx.parent.get(id(widget))
    while current is not None:
        chain.append(current)
        current = ctx.parent.get(id(current))
    return chain[::-1]


_Rectangle = tuple[int, int, int, int]


def _rectangles(chain: list[CaWidget], ctx: Context) -> list[_Rectangle]:
    """The last widget's rectangle in the coordinates of the first one's parent; for a caInclude also the one its
    file gives it, since caQtDM resizes it to what it shows once that is read (caqtdm_lib.cpp:3068-3090)."""
    x = y = 0
    for item in chain[:-1]:
        if item.geometry is not None:
            x, y = x + item.geometry[0], y + item.geometry[1]
    widget = chain[-1]
    found = [widget.geometry] if widget.geometry is not None else []
    node = ctx.nodes.get(id(widget))
    if found and widget.cls == "caInclude" and node is not None and node.geometry not in found:
        found.append(node.geometry)
    return [(x + left, y + top, width, height) for left, top, width, height in found]


def _covers(above: _Rectangle, below: _Rectangle) -> bool:
    x, y, w, h = below
    ox, oy, ow, oh = above
    return w > 0 and h > 0 and ox <= x and oy <= y and ox + ow >= x + w and oy + oh >= y + h


# --------------------------------------------------------------------------
# Effects
# --------------------------------------------------------------------------
def _read_only(widget: CaWidget, node: SourceNode, reason: str | None, label: str) -> None:
    """Make ``node`` read-only; warn with ``reason`` unless its container warns for it (``None``). ``label``,
    the widget's own reason, is its hover label in either case."""
    reason_labels.add(node.node_props, reason_labels.READ_ONLY + label)
    node.node_props["enabled"] = False
    node.rules = [rule for rule in node.rules if rule.target_property != "enabled"]
    for key in ("actions", "actionsAsMenu"):
        node.node_props.pop(key, None)
        node.qt_props.pop(key, None)
    if reason is not None:
        _warn(node, READ_ONLY_WARNING.format(widget=widget.name or widget.cls, reason=reason))


def _block_writes(widget: CaWidget, node: SourceNode, reason: str | None, label: str) -> None:
    """Block a display-first writer's writes: ``label`` joins its ``writesBlockedReason`` (after any
    reason its lowerer set), its write prop is dropped, and it keeps ``enabled``, its rules and its data.
    Warns and labels as :func:`_read_only` does, so a container's warning groups it the same way."""
    reason_labels.add(node.node_props, reason_labels.READ_ONLY + label)
    current = node.node_props.get("writesBlockedReason")
    if not isinstance(current, str) or not current:
        node.node_props["writesBlockedReason"] = WRITES_BLOCKED_REASON.format(reasons=label)
    elif label not in current:
        node.node_props["writesBlockedReason"] = f"{current}; {label}"
    for key in DISPLAY_FIRST_WRITE_PROPS[node.registry_id]:
        node.qt_props.pop(key, None)
        node.node_props.pop(key, None)
    if reason is not None:
        _warn(node, READ_ONLY_WARNING.format(widget=widget.name or widget.cls, reason=reason))


def _hide(widget: CaWidget, node: SourceNode, reason: str | None) -> None:
    """Hide ``node``; warn with ``reason`` unless its container warns for it (``None``)."""
    node.visible = False
    node.rules = [rule for rule in node.rules if rule.target_property != "visible"]
    if reason is not None:
        _warn(node, INCLUDE_HIDDEN_WARNING.format(widget=widget.name or widget.cls, reason=reason))


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def _ancestors(widget: CaWidget, ctx: Context) -> Iterator[CaWidget]:
    """Parents up to, not including, the window root (which has no node and hides nothing)."""
    current = ctx.parent.get(id(widget))
    while current is not None and current is not ctx.screen.root:
        yield current
        current = ctx.parent.get(id(current))


def _int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
