"""Post-lowering step: caQtDM visibility (``visibility`` / ``visibilityCalc``) as node visibility.

:func:`run` makes one sweep over ``ctx.nodes`` after every widget is lowered.

Classes. Only ``caFrame``, ``caInclude``, ``caGraphics``, ``caImage``, ``caPolyLine``,
``caLabel`` and ``caLabelVertical`` have visibility properties (caVisibProps.h, lib:4796-4840).

Modes (ComputeVisibility, lib:143-157), each a ``visible`` rule over the operand channels
``channel`` (A), ``channelB``, ``channelC`` and ``channelD``, resolved with ``ctx.channel``:

- ``StaticV``: always visible. Nothing to do.
- ``IfNotZero`` / ``IfZero``: visible while channel A is not zero / is zero. With any of channels
  B to D set, caQtDM follows whichever channel updated last, which cannot be carried.
  Without channel A there is nothing to monitor, so caQtDM never hides the widget.
- ``Calc``: visible while ``visibilityCalc`` is non-zero (CalcVisibility, lib:4933-5295), the calc
  translated by :func:`~pydmconverter.caqtdm.calc.translate_calc` (``J`` is channel A's severity).
  An operand slot the calc reads but no channel fills reads 0. A calc reading no channel is
  constant; caQtDM evaluates it once at load and the runtime folds it the same way. A ``%/regex/``
  of plain words is a test of channel A's text (``label({0})``): caQtDM hides the widget when the
  text does not match (lib:4993-5070), so the rule hides it too; it needs channel A to be a channel
  of its own (a computed soft channel would be inlined into ``label()``, which reads one channel).

Not carried: a calc ``translate_calc`` refuses, ``IfZero``/``IfNotZero`` with channels B to D, or
a condition reading a soft channel that was itself not carried (``ctx.soft_uncarried``). The
widget then stays visible, its node gets a warning, and it is entered in ``ctx.uncarried_hide``,
which the guards step reads.

Carried for display only: a condition reading a channel of ``ctx.soft_display_only``, or a calc
that mixes ``&&`` with ``||`` in one group (:func:`~pydmconverter.caqtdm.calc.mixes_and_or`). The widget gets its
rule and is entered in ``ctx.display_only_hide``, so the guards keep the writers it hides read-only.

``caFrame`` with ``visibilityMode=Background`` toggles only its background (autoFillBackground,
lib:4796-4840); its children stay visible. The rule goes on the target's background colour when it
has one, else the node warns. Such a frame is never entered in ``uncarried_hide``.

Disconnected operands. caQtDM does not recompute visibility while a channel is disconnected (the
widget keeps its last state) and a calc reads a disconnected operand as 0. The runtime gives a rule
with a lost input no output, and the viewer then draws the widget as an outline only (ND-106). The rule
``default`` (``False``) only applies when no condition matches a live value.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from pydmconverter.caqtdm.calc import mixes_and_or, translate_calc
from pydmconverter.caqtdm.colors import ir_prop_of
from pydmconverter.caqtdm.parser import CaWidget
from pydmconverter.caqtdm.passes import background_frame as _background
from pydmconverter.caqtdm.passes import enum as _enum
from pydmconverter.caqtdm.passes import walk as _walk
from pydmconverter.caqtdm.passes import warn as _warn
from pydmconverter.ir.source import RuleSpec, SourceNode

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context

__all__ = [
    "BACKGROUND_NO_TARGET_WARNING",
    "CALC_NOT_CARRIED_WARNING",
    "MULTI_CHANNEL_WARNING",
    "SOFT_NOT_CARRIED_WARNING",
    "VISIBILITY_CLASSES",
    "run",
]

VISIBILITY_CLASSES = frozenset(
    {"caFrame", "caInclude", "caGraphics", "caImage", "caPolyLine", "caLabel", "caLabelVertical"}
)

CALC_NOT_CARRIED_WARNING = "{widget}: visibilityCalc {calc!r} is not carried; the widget stays visible"
MULTI_CHANNEL_WARNING = (
    "{widget}: visibility {mode} with channels B to D set is not carried (caQtDM follows whichever "
    "channel updated last); the widget stays visible"
)
SOFT_NOT_CARRIED_WARNING = (
    "{widget}: visibility reads {channel}, a soft channel that is not carried; the widget stays visible"
)
BACKGROUND_NO_TARGET_WARNING = (
    "{widget}: visibilityMode Background is not carried; {target} has no background colour to toggle"
)

_OPERAND_PROPS = ("channel", "channelB", "channelC", "channelD")
_PLACEHOLDER_RE = re.compile(r"\{(\d)\}")
_RULE_NAME = "Visibility"


def run(ctx: Context) -> None:
    """Give every lowered widget of a visibility class the rule its ``visibility`` mode asks for."""
    for widget in _walk(ctx.screen.root):
        node = ctx.nodes.get(id(widget))
        if node is None or node.placeholder_reason is not None or widget.cls not in VISIBILITY_CLASSES:
            continue
        mode = _enum(widget.props.get("visibility"), "StaticV")
        if mode in ("IfNotZero", "IfZero"):
            _if_zero(widget, node, mode, ctx)
        elif mode == "Calc":
            _calc(widget, node, ctx)


def _operand_text(widget: CaWidget, slot: int) -> str | None:
    text = widget.props.get(_OPERAND_PROPS[slot])
    return text if isinstance(text, str) and text.strip() else None


def _address(widget: CaWidget, node: SourceNode, slot: int, ctx: Context) -> str:
    text = _operand_text(widget, slot)
    assert text is not None
    warnings: list[str] = []
    address = ctx.channel(text, warnings)
    for message in warnings:
        _warn(node, message)
    return address


def _not_carried(widget: CaWidget, node: SourceNode, ctx: Context, message: str) -> None:
    _warn(node, message)
    if not _background(widget):
        ctx.uncarried_hide.add(id(widget))


def _if_zero(widget: CaWidget, node: SourceNode, mode: str, ctx: Context) -> None:
    if any(_operand_text(widget, slot) for slot in (1, 2, 3)):
        _not_carried(widget, node, ctx, MULTI_CHANNEL_WARNING.format(widget=widget.name, mode=mode))
        return
    if _operand_text(widget, 0) is None:
        return  # nothing monitored: caQtDM never hides it
    operator = "!=" if mode == "IfNotZero" else "=="
    _apply(widget, node, ctx, f"{{0}} {operator} 0", [_address(widget, node, 0, ctx)])


def _calc(widget: CaWidget, node: SourceNode, ctx: Context) -> None:
    calc = widget.props.get("visibilityCalc")
    calc = calc if isinstance(calc, str) else ""
    expression = translate_calc(calc, regex=True)
    if expression == "True":
        return  # empty calc: always visible
    if expression is not None:
        expression, addresses = _bind(widget, node, ctx, expression)
    if expression is None:
        _not_carried(widget, node, ctx, CALC_NOT_CARRIED_WARNING.format(widget=widget.name, calc=calc))
        return
    _apply(widget, node, ctx, expression, addresses, display_only=mixes_and_or(calc))


def _bind(widget: CaWidget, node: SourceNode, ctx: Context, expression: str) -> tuple[str | None, list[str]]:
    """Renumber the slots the expression reads onto the channels that fill them; empty slots read 0."""
    addresses: list[str] = []
    index: dict[int, str] = {}
    for slot in sorted({int(found) for found in _PLACEHOLDER_RE.findall(expression)}):
        if _operand_text(widget, slot) is None:
            if f"severity({{{slot}}})" in expression or f"label({{{slot}}})" in expression:
                return None, []
            index[slot] = "0"
        else:
            address = _address(widget, node, slot, ctx)
            if f"label({{{slot}}})" in expression and address in ctx.soft_computed:
                return None, []  # label() reads one channel; a computed soft channel is inlined
            index[slot] = f"{{{len(addresses)}}}"
            addresses.append(address)
    return _PLACEHOLDER_RE.sub(lambda m: index[int(m.group(1))], expression), addresses


def _apply(
    widget: CaWidget,
    node: SourceNode,
    ctx: Context,
    expression: str,
    addresses: list[str],
    display_only: bool = False,
) -> None:
    for address in addresses:
        if address in ctx.soft_uncarried:
            _not_carried(widget, node, ctx, SOFT_NOT_CARRIED_WARNING.format(widget=widget.name, channel=address))
            return
    pvs = [(address, True) for address in addresses]
    if _background(widget):
        target = ir_prop_of(node, "backgroundColor")
        colour = node.qt_props.get("backgroundColor")
        if target is None or colour is None:
            _warn(node, BACKGROUND_NO_TARGET_WARNING.format(widget=widget.name, target=node.registry_id))
            return
        node.rules.append(RuleSpec(target, _RULE_NAME, pvs, [(expression, colour)], "transparent"))
        return
    node.rules.append(RuleSpec("visible", _RULE_NAME, pvs, [(expression, True)], False))
    if display_only or not ctx.soft_display_only.isdisjoint(addresses):
        ctx.display_only_hide.add(id(widget))
