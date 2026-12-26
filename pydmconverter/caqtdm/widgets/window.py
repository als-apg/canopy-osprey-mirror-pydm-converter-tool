"""wmSignalPropagator -> its grey "wmSignals" label; its window commands -> actions on the sending button.

caQtDM's ``wmSignalPropagator`` is a label (black ``wmSignals`` text on Qt::lightGray, its font scaled
to width and height, ``wmsignalpropagator.cpp``) whose slots only re-emit a window signal:
``closewindow`` -> ``wmCloseWindow``, ``reloadwindow`` -> ``wmReloadWindow``, ``printwindow`` ->
``wmPrintWindow``, ``showmaximized`` -> ``wmShowMaximized``, ``showfullscreen`` -> ``wmShowFullScreen``,
``showminimized`` / ``shownormal`` -> ``wmShowMinimized`` / ``wmShowNormal``, ``resizeMainWindow(QRect)``
-> ``wmResizeMainWindow``; ``setResizeFactors`` emits ``wmFactorX`` / ``wmFactorY``, and
``propagateToParent(QRect)`` moves the enclosing caInclude. caQtDM connects every propagator's window
signals to its own window (``caqtdm_lib.cpp:764-773``), so a ``.ui`` relay of one of them to the window
(``wmShowMaximized`` -> ``MainWindow.showMaximized``) changes nothing.

Carried: a **button's** signal (``clicked`` / ``pressed`` / ``released``) into a command slot becomes an
action on that button's node, in connection order: ``close_display``, ``reload_display``,
``print_display``, ``maximize_display`` (``fullScreen`` for ``showfullscreen``). The relay of a carried
command to the window is carried with it and warns nothing. A button carrying ``reload_display`` is
guarded as a writer whose action is a reload (``ctx.reload_writers``; :mod:`guards`), as a macro
chooser is: hidden content, an uncarried overlay or caQtDM's disabling make it read-only, which drops
its actions.

Not carried, each warned on the propagator's node with its reason: minimize and show-normal (no browser
meaning); ``resizeMainWindow``, ``propagateToParent`` and ``wmFactorX`` / ``wmFactorY`` (window geometry);
a menu action's signal (the menu bar and all window chrome are not drawn). A
command slot reached from any other sender (a caCalc that reloads the window, for example) keeps the guards'
generic connection warning, on the parent when the propagator lies outside the window and is not drawn.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydmconverter.caqtdm.fonts import set_font_size
from pydmconverter.caqtdm.parser import CaConnection, CaWidget
from pydmconverter.caqtdm.passes import walk
from pydmconverter.caqtdm.passes import warn as _warn
from pydmconverter.ir.source import SourceNode

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context

__all__ = [
    "CHROME_WARNING",
    "COMMAND_ACTIONS",
    "GEOMETRY_WARNING",
    "LABEL_TEXT",
    "LOWERERS",
    "NO_BROWSER_MEANING_WARNING",
    "run",
]

PROPAGATOR = "wmSignalPropagator"
#: The text caQtDM's propagator shows (wmsignalpropagator.cpp: setText("wmSignals")).
LABEL_TEXT = "wmSignals"
# setForeAndBackground(Qt::black, Qt::lightGray); ESimpleLabel centres its text (esimplelabel.cpp:38).
_FOREGROUND = "#000000"
_BACKGROUND = "#c0c0c0"
_ALIGNMENT = "Qt::AlignHCenter|Qt::AlignVCenter"

#: Propagator slot -> the action a button carrying it gets.
COMMAND_ACTIONS: dict[str, dict[str, Any]] = {
    "closewindow": {"type": "close_display"},
    "reloadwindow": {"type": "reload_display"},
    "printwindow": {"type": "print_display"},
    "showmaximized": {"type": "maximize_display"},
    "showfullscreen": {"type": "maximize_display", "fullScreen": True},
}
# The propagator signal each command slot emits (its relay to the window).
_RELAYS = frozenset({"wmCloseWindow", "wmReloadWindow", "wmPrintWindow", "wmShowMaximized", "wmShowFullScreen"})
# Slots and signals with no browser meaning -> what they do to the window.
_NO_MEANING = {
    "showminimized": "minimize",
    "shownormal": "show-normal",
    "wmShowMinimized": "minimize",
    "wmShowNormal": "show-normal",
}
# Slots and signals of caQtDM's window geometry.
_GEOMETRY = frozenset({"resizeMainWindow", "propagateToParent", "wmResizeMainWindow", "wmFactorX", "wmFactorY"})
# IR types a button lowers to, and the button signals a click emits.
_BUTTON_TYPES = frozenset({"regular-button", "pv-button", "related-display-button", "shell-command-button"})
# Their Qt classes, for a delegated node the builder types by class (a plain QPushButton is regular-button).
_BUTTON_QT_CLASSES = frozenset({"QPushButton", "PyDMPushButton", "PyDMRelatedDisplayButton", "PyDMShellCommand"})
_BUTTON_SIGNALS = frozenset({"clicked", "pressed", "released"})

NO_BROWSER_MEANING_WARNING = (
    "{widget}: the connection {connection} is not carried: the window's {what} has no browser meaning"
)
GEOMETRY_WARNING = (
    "{widget}: the connection {connection} is not carried: caQtDM's window geometry ({what}) is not carried"
)
CHROME_WARNING = (
    "{widget}: the connection {connection} is not carried: {sender} is a menu action, and the window's "
    "menu bar is not drawn (window chrome)"
)


def _name(text: str) -> str:
    return text.split("(", 1)[0].strip()


def _text(connection: CaConnection) -> str:
    return f"{connection.sender}.{connection.signal} -> {connection.receiver}.{connection.slot}"


def run(ctx: Context) -> None:
    """Carry each button's window command onto its node; warn every propagator connection not carried.

    Runs after lowering and before :func:`guards.run`: marks every connection it decides in
    ``ctx.window_handled`` (so the guards do not warn it again) and adds each reload button to
    ``ctx.reload_writers``.
    """
    widgets = list(walk(ctx.screen.root))
    by_name: dict[str, CaWidget] = {}
    for widget in widgets:
        if widget.name:
            by_name.setdefault(widget.name, widget)
    menu_actions = {element.get("name") for element in ctx.screen.root.element.iter("action") if element.get("name")}
    for connection in ctx.screen.connections:
        receiver = by_name.get(connection.receiver)
        sender = by_name.get(connection.sender)
        if receiver is not None and receiver.cls == PROPAGATOR:
            _into(connection, receiver, sender, menu_actions, ctx)
        elif sender is not None and sender.cls == PROPAGATOR:
            _relay(connection, sender, ctx)


def _into(
    connection: CaConnection, propagator: CaWidget, sender: CaWidget | None, menu_actions: set[str], ctx: Context
) -> None:
    """A connection into a propagator slot."""
    slot = _name(connection.slot)
    note = _note_for(slot, connection, propagator)
    if note is None and slot in COMMAND_ACTIONS:
        if sender is None:
            if connection.sender in menu_actions:
                note = CHROME_WARNING.format(
                    widget=propagator.name, connection=_text(connection), sender=connection.sender
                )
        else:
            node = ctx.nodes.get(id(sender))
            if (
                node is not None
                and node.placeholder_reason is None
                and _is_button(node)
                and _name(connection.signal) in _BUTTON_SIGNALS
            ):
                _add_action(node, dict(COMMAND_ACTIONS[slot]))
                if slot == "reloadwindow":
                    ctx.reload_writers.add(id(sender))
                ctx.window_handled.add(id(connection))
                return
    if note is None:
        return  # not a window command from a button: the guards' connection warning stands
    _warn_on(propagator, note, ctx)
    ctx.window_handled.add(id(connection))


def _relay(connection: CaConnection, propagator: CaWidget, ctx: Context) -> None:
    """A propagator signal relayed on: a carried command's relay is carried with the button."""
    signal = _name(connection.signal)
    if signal in _RELAYS:
        if connection.receiver != ctx.screen.root.name:
            return  # caQtDM relays it to its own window only: the guards' connection warning stands
        ctx.window_handled.add(id(connection))
        return
    note = _note_for(signal, connection, propagator)
    if note is not None:
        _warn_on(propagator, note, ctx)
        ctx.window_handled.add(id(connection))


def _note_for(name: str, connection: CaConnection, propagator: CaWidget) -> str | None:
    if name in _NO_MEANING:
        return NO_BROWSER_MEANING_WARNING.format(
            widget=propagator.name, connection=_text(connection), what=_NO_MEANING[name]
        )
    if name in _GEOMETRY:
        return GEOMETRY_WARNING.format(widget=propagator.name, connection=_text(connection), what=name)
    return None


def _is_button(node: SourceNode) -> bool:
    if node.registry_id is not None:
        return node.registry_id in _BUTTON_TYPES
    return node.qt_class in _BUTTON_QT_CLASSES


def _warn_on(propagator: CaWidget, message: str, ctx: Context) -> None:
    node = ctx.nodes.get(id(propagator))
    if node is not None:
        _warn(node, message)


def _add_action(node: SourceNode, action: dict[str, Any]) -> None:
    """Append to the node's action list: the mapped one when its lowerer wrote one, else the carrier."""
    holder = node.qt_props if isinstance(node.qt_props.get("actions"), list) else node.node_props
    actions = holder.setdefault("actions", [])
    if action not in actions:
        actions.append(action)


def _lower_propagator(widget: CaWidget, ctx: Context) -> SourceNode:
    """The propagator's own label: black ``wmSignals`` on light grey, centred, its font fitted to the box."""
    qt_props: dict[str, Any] = {
        "text": LABEL_TEXT,
        "foregroundColor": _FOREGROUND,
        "backgroundColor": _BACKGROUND,
        "alignment": _ALIGNMENT,
    }
    geometry = widget.geometry
    if geometry is not None:
        set_font_size(qt_props, {}, (geometry[2], geometry[3]), LABEL_TEXT)
    return SourceNode(
        qt_class=None,
        registry_id="text-label",
        qt_props=qt_props,
        geometry=geometry or (0, 0, 0, 0),
        raw_class=widget.cls,
        warnings=[],
        dropped_props=[key for key in widget.props if key not in ("geometry", "enabled", "visible")],
    )


LOWERERS = {PROPAGATOR: _lower_propagator}
