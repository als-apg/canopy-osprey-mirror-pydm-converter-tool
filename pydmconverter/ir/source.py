"""SourceNode — the neutral hand-off between a front-end and the IR builder.

Both front-ends normalize their parsed widgets into ``SourceNode`` trees:

* the EDM adapter maps EDM class/props -> Qt class/props (``pydmconverter/edm/ir_adapter.py``),
* the (future) ``.ui`` adapter reads Qt class/props straight from the XML.

The :class:`~pydmconverter.ir.builder.IRBuilder` consumes ``SourceNode`` trees and
knows nothing about EDM or Qt XML — it only resolves ``qt_class`` against the
registry and walks ``qt_props`` through the widget's ``qtPropMap``. This is what
lets all downstream code be written once.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydmconverter.ir.model import NodeMeta, Number


#: Props the runtime reads on every widget node, whatever its type, so a front-end may
#: set them outside the node's registry ``qtPropMap`` (through ``SourceNode.node_props``):
#:
#: * ``actions`` / ``actionsOn`` / ``actionsAsMenu``: the actions of any node, not only a
#:   button: run on a click (offered as a menu on the click with ``actionsAsMenu``), or
#:   with ``actionsOn: "menu"`` offered as rows of the node's right-click menu;
#: * ``confirmWrites`` / ``confirmText``: the node asks for the write-confirmation dialog
#:   before its writes (its click actions' and its own widget's), and what the dialog says;
#: * ``hoverLabel`` / ``hoverLabelAlways``: the label the renderer shows while the pointer
#:   is on a node (props the screen schema lists for every widget), and that it shows in a
#:   viewer whose hover labels are switched off too;
#: * ``hoverText`` / ``hoverShowsChannels`` / ``hoverDisplay``: the authored hover text (a Qt
#:   ``toolTip``, from either Qt front end), the switch that shows the channels the node reads on
#:   hover, and the screen drawn next to the pointer while it is on the node;
#: * ``alarmBorder``: the IR alarm-border flag, translated for every widget type by the
#:   renderer's widget mapping.
#: * ``enabled``: ``false`` disables the node: its widget writes nothing, its actions do
#:   not run, and it is drawn faded.
#: * ``writePasswordHash``: the node asks for a password before its writes and actions,
#:   given as a salted hash.
#: * ``writesBlockedReason``: the node's writes are refused with this sentence, on any channel,
#:   while it stays operable for what is not a write (a page-switching sender still switches).
#: * ``outlineColor`` / ``outlineWidth`` / ``outlineStyle``: the resting outline drawn just inside
#:   the node's box (the frame Qt draws around a caQtDM push button).
#:
#: A registry slot that later covers one of these replaces its entry here: a prop the
#: registry mapping already wrote is never overwritten by the carrier.
NODE_PROPS: frozenset[str] = frozenset(
    {
        "actions",
        "actionsOn",
        "actionsAsMenu",
        "confirmWrites",
        "confirmText",
        "hoverLabel",
        "hoverLabelAlways",
        "hoverText",
        "hoverShowsChannels",
        "hoverDisplay",
        "alarmBorder",
        "enabled",
        "writePasswordHash",
        "writesBlockedReason",
        "outlineColor",
        "outlineWidth",
        "outlineStyle",
    }
)


@dataclass
class RuleSpec:
    """An author-form rule without an id, produced by a front-end.

    The :class:`~pydmconverter.ir.builder.IRBuilder` allocates the ``r-NNN`` id and
    turns this into a :class:`~pydmconverter.ir.model.Rule`. ``pvs`` are
    ``(name, trigger)`` pairs; ``conditions`` are ``(expression, value)`` pairs whose
    expressions reference the pvs positionally (``{0}``, ``{1}``).
    """

    target_property: str
    name: str
    pvs: list[tuple[str, bool]] = field(default_factory=list)
    conditions: list[tuple[str, Any]] = field(default_factory=list)
    default: Any = None


@dataclass
class SourceNode:
    """One source widget, normalized to Qt vocabulary.

    Attributes
    ----------
    qt_class:
        Qt/PyDM class to resolve against the registry (``"PyDMLabel"``). ``None``
        for a node with no widget mapping (forces an ``unknown-widget``).
    qt_props:
        Prop values keyed by Qt property name (the keys the registry's ``qtPropMap``
        expects). The builder selects and transforms these.
    registry_id:
        Direct registry id to resolve (bypasses Qt-class lookup) — for source
        concepts with no Qt analog, e.g. EDM groups -> the ``"group"`` definition.
        When set, it wins over ``qt_class``.
    geometry:
        Absolute ``(x, y, width, height)``.
    children:
        Child source nodes, in z-order (D14).
    raw_class:
        Original source class (EDM/Qt) for the ``unknown-widget`` ``originalClass``
        and warnings. Defaults to ``qt_class`` when omitted.
    raw_props:
        Original source props, surfaced verbatim on ``unknown-widget`` nodes.
    warnings:
        Convert-time notes to attach to the resulting node (D11).
    meta:
        Source metadata (e.g. an author comment) carried onto the IR node's
        ``meta`` unchanged, on both the mapped and the ``unknown-widget`` path.
    dropped_props:
        Source prop names the front-end neither mapped nor used, in the
        front-end's order. The builder copies them onto the IR node's
        ``dropped_props`` (never emitted) and appends the Qt props it drops
        itself, so a conversion loss is recorded instead of silent.
    placeholder_reason:
        When set, the builder emits an ``unknown-widget`` placeholder with this
        warning instead of resolving the node (a front-end failed to convert it).
    node_props:
        IR props from :data:`NODE_PROPS` the runtime reads on every node; the builder
        writes them as they are, after the registry mapping, never over a prop the
        mapping wrote. A key outside :data:`NODE_PROPS` is recorded in
        ``dropped_props`` instead.
    visible:
        ``False`` for a widget the source hides statically. The builder writes it as
        the ``props.visible`` carrier the runtime reads as the base visibility (absent
        means visible), on the mapped and the ``unknown-widget`` path alike. A string is a
        visibility written with a macro (``${SHOW=false}``), which the runtime reads once
        the macro is substituted. ``None`` leaves the prop out.
    """

    qt_class: str | None
    qt_props: dict[str, Any] = field(default_factory=dict)
    registry_id: str | None = None
    geometry: tuple[Number, Number, Number, Number] = (0, 0, 0, 0)
    children: list["SourceNode"] = field(default_factory=list)
    rules: list[RuleSpec] = field(default_factory=list)
    raw_class: str | None = None
    raw_props: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    meta: NodeMeta | None = None
    dropped_props: list[str] = field(default_factory=list)
    placeholder_reason: str | None = None
    visible: bool | str | None = None
    node_props: dict[str, Any] = field(default_factory=dict)

    @property
    def original_class(self) -> str | None:
        return self.raw_class or self.qt_class


def exception_detail(exc: BaseException) -> str:
    """The first line of ``exc``'s message, capped at 200 characters ("" when it has none)."""
    message = str(exc).strip()
    return message.splitlines()[0][:200] if message else ""


def conversion_failure(source_class: str | None, exc: BaseException) -> str:
    """The placeholder warning for a widget whose conversion raised ``exc``."""
    return f"Conversion of {source_class} failed ({type(exc).__name__}: {exception_detail(exc)}); rendering placeholder"
