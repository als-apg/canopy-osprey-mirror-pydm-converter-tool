"""caQtDM soft channels: a ``caCalc`` whose ``variable`` names a channel other widgets read.

:func:`collect` runs before lowering and fills ``ctx.soft``, ``ctx.soft_computed``,
``ctx.soft_uncarried``, ``ctx.internal`` (the ``genSoftPV`` channels) and the screen's
``ctx.local_channels``; ``LOWERERS`` holds the ``caCalc`` lowerer.

caQtDM source rules (cacalc.h:43-85, caQtDM_Lib.cpp lib:1523-1668,
mutexKnobData.cpp:208-213):

- The soft variable is the ``variable`` property with any ``xxx://`` prefix stripped, then
  macro-substituted with the screen's macros (a ``caCalc`` is resolved before any caFrame macro,
  so the frame-macro pre-pass leaves its properties alone). Names are per file; of two ``caCalc``
  with the same variable the first wins and the second warns (caQtDM: "already defined").
- Other widgets read a soft variable by its bare name (the "intern" plugin); a ``ca://`` prefix
  keeps the control-system channel (:meth:`Context.channel` does the lookup).
- With operand channels (``channel``, ``channelB``..``channelD``) the value is the ``calc`` over
  them: a formula channel (the ``calc://`` form the builder hoists), recorded in
  ``soft_computed``. :func:`soft_url` builds that URL, the one every reader, rule and page channel of
  the caCalc takes: it carries the caCalc's ``initialValue`` (default 0) and, for a variable holding
  no macro, the variable as the formula's name. Without operands, the value is ``initialValue``: a
  local channel, declared in ``localChannels`` so it holds whether or not its caCalc is drawn. A lost
  input gives no current result; nothing here states otherwise.
- A ``<connection>`` into a caCalc: a converted channel widget's ``valueChanged``
  into an operand-less caCalc's ``setValue`` makes the calc follow the sender's channel, a read-only
  computed channel (formula ``{0}`` bound to that channel, with the caCalc's initialValue), never an
  alias of the sender's address; a sender on the caCalc's own variable shares that channel already,
  so nothing is added. Any other connection is not carried (:data:`CONNECTION_WARNING` names it).
- A ``genSoftPV`` declares ``loc://<variable>`` with its ``value`` in ``localChannels``;
  :meth:`Context.channel` gives every ``internal://<variable>`` reader that channel, and warns when the
  generator's behaviour, a field of it, or the name itself is not carried.
- A soft variable that is an operand of another resolves to that variable's own channel; a
  computed one is inlined into the reading formula, except a self-reading one, which the reader binds
  by its own ``calc://`` URL (the builder names it ``formula://<name>``), so its last answer stays its
  own. Every key is registered before any address is built, so forward references and chains resolve.
- A self-reading caCalc (a calc over its own variable, such as the counter ``A>=360?A=0:A+5``) is a
  formula that reads ``{prev}`` in place of that variable, seeded by its initialValue, re-evaluated every
  :func:`soft_period_ms` ms: caQtDM recomputes it from its own last value each time its soft channel is
  refreshed (mutexKnobData.cpp:682-715). A calc that is exactly its own value (``A`` over its own
  variable) stays a local channel holding initialValue: caQtDM starts it there and each recompute gives
  that back, and a widget may write it (a formula is read-only).
- Not carried as written, each with a warning and recorded in ``soft_uncarried``: a calc
  :func:`translate_calc` cannot carry, an operand the calc reads that is not set, a vector
  ``caCalc`` (``variableType`` vector) and a ``caCalc`` in a cycle through another caCalc or
  receiving a ``<connection>`` that is not carried become a local channel.
- An ``eventSignal`` other than Never does not touch the value: caQtDM stores the value first and then
  only emits a Qt signal (cacalc.cpp:69-125). Its readers are carried. :data:`EVENT_SIGNAL_WARNING` says
  that the signal is lost, only when an ``emitSignal`` or ``reduced_emitSignal`` connection listens to it
  and the orchestrator's page-switch step does not carry it as a ``pageChannel`` (``ctx.signal_carried``).
  :func:`page_source` gives that step the caCalc's channel, its ``eventSignal`` and its ``initialValue``.
- The channel of a caCalc whose signal no step carries, or whose calc mixes ``&&`` with ``||`` in one
  group, is in ``ctx.soft_display_only``: :mod:`guards` does not let it unlock a writer.

the soft variable and an operand lose any ``.{...}`` JSON group before they are matched, as
caQtDM names the channel without it (``mycalc.{"caqtdm_monitor":...}`` reads itself); a vector
``caCalc`` computes from its ``channels`` list (its node shows the variable's name, each
entry is resolved as an operand is, and a soft caWaveTable carries them as ``elementChannels`` while any other
reader warns, :func:`vector_members`, :func:`warn_readers`); and a ``caCalc`` whose operand is the value of a
``caCalc`` not converted is not converted either (:data:`UPSTREAM_WARNING`).

A ``caCalc`` with operand channels whose value is not carried
would show its initialValue as if it were the computed value. Its node is the
not-converted placeholder with :data:`NOT_COMPUTED_REASON`, the channel is left undeclared, and
:func:`warn_readers` warns on every widget that reads it.

The ``caCalc`` node is an ESimpleLabel showing the value at ``precision`` (default 2, cacalc.cpp:52;
never the soft channel's) with WidthAndHeight font scaling (cacalc.cpp:50, ``fitText``): a
``pv-label`` readout when the widget has an area, otherwise a
zero-size ``pv-label`` declarer (no ``visible`` prop: a hidden node is never mounted). Either
way the owner of a local channel carries ``loc://name?type=float&init=<v>&precision=3``, the declaring
subscribe Canopy's local PV service needs (as :mod:`pydmconverter.bob.local_pv` does).

Every soft channel declared here (a ``caCalc``'s and a ``genSoftPV``'s) states ``&precision=3``
(:data:`SOFT_PRECISION`): caQtDM gives its soft channels precision 3
(``mutexKnobData.cpp:333, 390``), while a ``loc://`` local without the parameter reports precision 0,
as EDM/PyDM locals keep doing.
"""

from __future__ import annotations

import json
import re
import weakref
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from pydmconverter.caqtdm import passes, reasons
from pydmconverter.caqtdm.calc import mixes_and_or, translate_calc, untranslatable_reason
from pydmconverter.caqtdm.channels import (
    CHANNEL_FILTER_WARNING,
    MONITOR_KEY,
    SCHEME_RE,
    monitor_only,
    split_json_suffix,
)
from pydmconverter.caqtdm.fonts import fits_width, set_font_size
from pydmconverter.caqtdm.macros import normalize_text
from pydmconverter.edm.parser_helpers import _calc_identifier, qs_escape
from pydmconverter.ir.formula import calc_url_keys
from pydmconverter.ir.ids import formula_name_from_hint
from pydmconverter.ir.source import SourceNode

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context
    from pydmconverter.caqtdm.parser import CaConnection, CaScreen, CaWidget

DUPLICATE_WARNING = "{widget}: caCalc soft variable {key!r} is already defined by {owner}; this one is not a channel"
UNCARRIED_CALC_WARNING = "{widget}: caCalc calc {calc!r} cannot be carried; {key!r} is a local channel"
EMPTY_CALC_WARNING = "{widget}: caCalc has operand channels but no calc; {key!r} is a local channel"
MISSING_OPERAND_WARNING = (
    "{widget}: caCalc calc {calc!r} reads operand {letter}, which is not set; {key!r} is a local channel"
)
VECTOR_WARNING = "{widget}: vector caCalc is not supported; {key!r} is a local channel"
#: A vector caCalc's array is carried to a soft caWaveTable (``elementChannels``) and to a
#: caCartesianPlot curve (``yElementChannels``, ``xElementChannels``). Any other widget that reads it shows no value.
VECTOR_READER_WARNING = (
    "{widget}: {address} is the array vector caCalc {calc} composes from its channels, which is carried only to "
    "a caWaveTable and a caCartesianPlot curve; this shows no value, where caQtDM shows that array"
)
VECTOR_READER_LABEL = (
    "No value: caQtDM composes {names} in vector {calcs}, an array only a table or a plot curve shows here"
)
EVENT_SIGNAL_WARNING = "{widget}: caCalc eventSignal {signal} is not carried; its signal is never emitted"
CYCLE_WARNING = "{widget}: caCalc soft variable {key!r} depends on itself; it is a local channel"
#: A connection into a caCalc that is not carried (any but a channel widget's valueChanged into an operand-less
#: caCalc's setValue, which makes the calc follow the sender's channel).
CONNECTION_WARNING = (
    "{widget}: caCalc receives the connection {sender}.{signal} -> {slot}, which is not carried; "
    "{key!r} is a local channel"
)
#: A caCalc whose operand is the value of another caCalc that is not converted.
UPSTREAM_WARNING = (
    "{widget}: caCalc calc {calc!r} reads {operand!r}, the value of caCalc {source}, which is not converted; "
    "{key!r} is a local channel"
)
#: A caCalc with operand channels whose value is not carried. Its node is the not-converted
#: placeholder with this reason, so no constant is shown as if it were the computed value.
NOT_COMPUTED_REASON = (
    "{widget}: caCalc {key!r} is not converted: {why}. No value is shown, where caQtDM shows the value it computes"
)
#: A widget that reads that value.
NOT_COMPUTED_READER_WARNING = (
    "{widget}: {address} is the value of caCalc {calc}, which is not converted ({why}); nothing here computes it, "
    "so this shows no value unless a widget writes one, where caQtDM shows the computed value"
)
#: The same, on a widget that writes the channel it reads. While the channel has no value the
#: widget writes nothing (the viewer disables a text input then; a spin box takes typing and writes nothing),
#: so it cannot put the value in itself; another widget's write would. The wording holds
#: before and after that write, so it does not say "disabled".
NOT_COMPUTED_WRITER_WARNING = (
    "{widget}: {address} is the value of caCalc {calc}, which is not converted ({why}); nothing here computes it, "
    "so this shows no value and writes nothing (it cannot write the channel itself) until another widget writes "
    "one, where caQtDM shows the computed value"
)
#: The reason each such widget shows where the operator sees it (its hoverLabel).
#: The not-converted caCalc's own placeholder states why it is not converted; the consumer names it.
NOT_COMPUTED_LABEL = "No value: caQtDM computes {names} in {calcs}, which {verb} not converted"
#: A writer's label holds both before and after another widget has written the channel.
NOT_COMPUTED_WRITER_LABEL = (
    "No value until another widget writes one, and this writes nothing until then: caQtDM computes {names} in "
    "{calcs}, which {verb} not converted"
)
VISIBILITY_WARNING = "{widget}: visibility {mode} is not applied to the not-converted placeholder; it always shows"
#: A %QRect caCalc over soft channels shows the text caQtDM writes once its operands update (cacalc.cpp:162-165).
QRECT_TEXT = "QRect=ok"

#: A genSoftPV whose channel behaviour is not carried; its internal:// readers say why.
GENERATOR_MODE_REASON = (
    "its genSoftPV {widget} generates its value (mode {mode}), which is not carried; it holds its initial value"
)
GENERATOR_ARRAY_REASON = "its genSoftPV {widget} holds an array value, which is not carried; it starts at 0"

#: Senders whose ``valueChanged`` into a caCalc's ``setValue`` is not a channel widget's value, so the calc never
#: follows them. Explicit, not derived from PLACEHOLDER_CLASSES: a class stays here when its lowerer lands.
NOT_CHANNEL_SENDERS: frozenset[str] = frozenset(
    {
        # a calc-to-calc relay
        "caCalc",
        # caTable: TableDoubleClickedSignal(QString) only (catable.h:123-124).
        "caTable",
        # caClock: updateTime(QTime); its QwtAbstractSlider valueChanged(double) is the hand, not a channel
        # (caclock.h:41,103-104).
        "caClock",
        # caBitnames: an EFlag QWidget with no signal (cabitnames.h:32).
        "caBitnames",
        # caMimeDisplay: clicked(int) / triggered(int) / triggerURLWeb(QString) (carowcolmenu.h:109-111,
        # camimedisplay.h:60-61).
        "caMimeDisplay",
        # Not converted yet; each is decided when its lowerer lands.
        "caCamera",
        "caWaterfallPlot",
        "caScan2D",
        "caWaveTable",
        "caAlarmTree",
        "caAlarmLog",
        "caHMIConfig",
        "wmSignalRescale",
        "genSoftPV",
    }
)
#: The query parameter every caQtDM soft channel's declaration ends with: caQtDM gives soft channels
#: precision 3 (mutexKnobData.cpp:333, 390).
SOFT_PRECISION = "&precision=3"
# genSoftPV dataType (gensoftpv.h DataType) -> the loc:// type.
_GENERATOR_TYPES = {"Double": "float", "Float": "float", "String": "str"}
_OPERANDS = ("channel", "channelB", "channelC", "channelD")
_LETTERS = "ABCD"
_PLACEHOLDER_RE = re.compile(r"\{(\d+)\}")
_MAX_PRECISION = 17
_CALC_BASE = "caqtdm_soft"
# A caCalc's soft refresh rate in Hz (caqtdm_lib.cpp:9354) and the shortest formula period (formulas[].periodMs).
_SOFT_RATE = 5
_MIN_PERIOD_MS = 100
# Properties a later step reads from the CaWidget: neither carried nor dropped.
_LATER_STEPS = frozenset({"colorMode", "visibility", "visibilityCalc"})
#: caCalc's defaults: Qt::black on Qt::lightGray (cacalc.cpp:51), centred (esimplelabel.cpp:38).
CALC_DEFAULT_FOREGROUND = "#000000"
CALC_DEFAULT_BACKGROUND = "#c0c0c0"
CALC_DEFAULT_ALIGNMENT = "Qt::AlignHCenter|Qt::AlignVCenter"
#: caCalc's default precision (cacalc.cpp:52 setPrecision(2)).
CALC_DEFAULT_PRECISION = 2
# Properties this module reads.
_READ = frozenset(
    {
        "variable",
        "variableType",
        "channels",
        "channelList",
        "calc",
        *_OPERANDS,
        "initialValue",
        "precision",
        "eventSignal",
        "fontScaleMode",
        "fontSize",
        "alignment",
        "foreground",
        "background",
    }
)


@dataclass
class _Formula:
    """A computed soft channel: an expression over ``{0}``..``{n}`` and the address of each."""

    expression: str
    bindings: list[str]


@dataclass
class _Soft:
    """What :func:`collect` decided for one ``caCalc``; read back by its lowerer."""

    key: str | None  # the soft variable, None when the variable is empty
    local_name: str
    owner: bool = True  # False for a duplicate of an earlier caCalc's variable
    formula: _Formula | None = None  # set once resolved, for a computed channel
    address: str | None = None
    warnings: list[str] = field(default_factory=list)
    uncarried: bool = False
    # Its eventSignal is not carried: no page-switch step carries every emitSignal connection of it.
    signal_uncarried: bool = False
    # Its calc, or one it reads, mixes && with || in one group: carried, but it unlocks no writer.
    mixed: bool = False
    # (the local-channel warning, why) when a caCalc with operands has its value not carried.
    not_computed: tuple[str, str] | None = None
    # A vector caCalc's member channels, one per ``channels`` entry (None for an empty entry).
    members: list[str | None] | None = None
    # A self-reading caCalc: its formula reads ``{prev}`` and is re-evaluated every period_ms ms.
    period_ms: int | None = None


# Per-widget decisions, alive as long as the parsed screen is.
_DECISIONS: weakref.WeakKeyDictionary[CaWidget, _Soft] = weakref.WeakKeyDictionary()


def _calcs(screen: CaScreen) -> list[CaWidget]:
    """The screen's ``caCalc`` widgets, in source order."""
    return [widget for widget in passes.walk(screen.root) if widget.cls == "caCalc"]


def _text(widget: CaWidget, prop: str) -> str:
    value = widget.props.get(prop)
    return value.strip() if isinstance(value, str) else ""


def _key(widget: CaWidget, warnings: list[str]) -> str | None:
    variable = SCHEME_RE.sub("", _text(widget, "variable"), count=1).strip()
    if not variable:
        return None
    key, found = normalize_text(variable)
    warnings.extend(found)
    # caQtDM names the soft channel without its ``.{...}`` JSON group (caQtDM_Lib.cpp:4554-4596).
    key, suffix = split_json_suffix(key.strip())
    if suffix is not None and not monitor_only(suffix):
        warnings.append(CHANNEL_FILTER_WARNING.format(text=variable, suffix=suffix))
    return key.strip() or None


def _soft_name(text: str) -> str | None:
    """The soft variable an operand names: no plugin prefix, macros normalised, any JSON group removed."""
    normalized, _found = normalize_text(text)
    stripped = normalized.strip()
    if SCHEME_RE.match(stripped):
        return None
    return split_json_suffix(stripped)[0].strip()


def _member_list(widget: CaWidget) -> list[str | None]:
    """A vector caCalc's ``channels`` entries as caQtDM splits them: ``simplified().split(";")``, empty
    entries kept (as None; cacalc.h:88, caqtdm_lib.cpp:1581-1602). Empty when no entry names a channel."""
    value = widget.props.get("channels", widget.props.get("channelList"))
    if not isinstance(value, str):
        return []
    items = [item.strip() or None for item in " ".join(value.split()).split(";")]
    return items if any(items) else []


def _channel_list(widget: CaWidget) -> list[str]:
    """A vector caCalc's channels (``channels``, ``;``-separated; caqtdm_lib.cpp:1581-1602 getPVList)."""
    value = widget.props.get("channels", widget.props.get("channelList"))
    items = value.split(";") if isinstance(value, str) else list(value) if isinstance(value, (list, tuple)) else []
    return [item.strip() for item in items if isinstance(item, str) and item.strip()]


def _signature(text: str) -> str:
    """A signal's or slot's name without its argument list (``setValue(double)`` -> ``setValue``)."""
    return text.split("(", 1)[0].strip()


def _collect_generators(screen: CaScreen, ctx: Context) -> None:
    """Each ``genSoftPV`` names an ``internal://`` channel (caqtdm_lib.cpp: ``"internal://" +
    variable``). Its ``value`` (the channelConfigJSON ``val``) becomes the ``localChannels`` init of
    ``loc://<variable>``, which :meth:`Context.channel` gives every ``internal://`` reader. ``ctx.internal``
    maps the variable to why its behaviour is not carried (a counter mode, an array value) or None. Of two
    with one variable the first wins, as with a caCalc."""
    for widget in passes.walk(screen.root):
        if widget.cls != "genSoftPV":
            continue
        variable = _text(widget, "variable")
        variable = variable.removeprefix("internal://")
        name, _found = normalize_text(variable)
        name = name.strip()
        if not name or name in ctx.internal:
            continue
        kind = _GENERATOR_TYPES.get(passes.enum(widget.props.get("dataType"), "Double"), "int")
        mode = passes.enum(widget.props.get("mode"), "Constant")
        raw = widget.props.get("value")
        value = raw.strip() if isinstance(raw, str) else "" if raw is None else str(raw)
        why = None if mode == "Constant" else GENERATOR_MODE_REASON.format(widget=widget.label, mode=mode)
        init = value
        if kind != "str":
            try:
                number = float(value) if value else 0.0
                init = repr(number) if kind == "float" else str(int(number))
            except ValueError:
                init = "0.0" if kind == "float" else "0"
                if ";" in value and why is None:
                    why = GENERATOR_ARRAY_REASON.format(widget=widget.label)
        ctx.internal[name] = why
        declaration = f"loc://{name}?type={kind}&init={quote(init, safe='')}{SOFT_PRECISION}"
        if declaration not in ctx.local_channels:
            ctx.local_channels.append(declaration)


def collect(screen: CaScreen, ctx: Context) -> None:
    """Fill the context's soft-channel tables from the screen's ``caCalc`` and ``genSoftPV`` widgets.

    Every local channel a ``caCalc`` declares (one without operands, or one not carried that is not the
    not-converted placeholder) and every ``genSoftPV`` channel goes into ``ctx.local_channels``, so the
    screen declares it with its initial value whether or not its declaring widget is drawn.
    """
    _collect_generators(screen, ctx)
    calcs = _calcs(screen)
    if not calcs:
        return None
    owners: dict[str, CaWidget] = {}
    for widget in calcs:
        warnings: list[str] = []
        key = _key(widget, warnings)
        decision = _Soft(key=key, local_name=key or f"{widget.label}_value", warnings=warnings)
        if key is not None and key in owners:
            decision.owner = False
            decision.warnings.append(DUPLICATE_WARNING.format(widget=widget.label, key=key, owner=owners[key].label))
        elif key is not None:
            owners[key] = widget
        _DECISIONS[widget] = decision

    resolver = _Resolver(ctx, owners)
    for widget in calcs:
        resolver.resolve(widget)
    for widget in calcs:
        decision = _DECISIONS[widget]
        if decision.owner and decision.formula is None and decision.not_computed is None and decision.members is None:
            declaration = _declaration(widget, decision)
            if declaration not in ctx.local_channels:
                ctx.local_channels.append(declaration)
    for key, widget in owners.items():
        decision = _DECISIONS[widget]
        ctx.soft[key] = decision.address or f"loc://{decision.local_name}"
        if decision.formula is not None:
            ctx.soft_computed.add(ctx.soft[key])
    for widget in calcs:
        decision = _DECISIONS[widget]
        if decision.signal_uncarried and widget.name and widget.name in ctx.signal_carried:
            # Every emitSignal connection is carried as a pageChannel: the signal is emitted.
            decision.signal_uncarried = False
            decision.warnings = [w for w in decision.warnings if not _is_event_signal_warning(w, widget)]
    for key, widget in owners.items():
        decision = _DECISIONS[widget]
        if decision.uncarried:
            ctx.soft_uncarried.add(ctx.soft[key])
        elif decision.signal_uncarried or decision.mixed:
            ctx.soft_display_only.add(ctx.soft[key])
    return None


def _is_event_signal_warning(message: str, widget: CaWidget) -> bool:
    signal = _text(widget, "eventSignal").split("::")[-1]
    return message == EVENT_SIGNAL_WARNING.format(widget=widget.label, signal=signal)


def page_source(widget: CaWidget) -> tuple[str, str | None, float, str | None] | None:
    """A ``caCalc``'s page channel: (its channel, its ``eventSignal``, its initialValue, why it is not
    computed or None), or None for a widget :func:`collect` did not decide.

    The channel is the calc's own address, never the declaring form: a ``calc://`` URL for a computed
    one (the builder interns it as a ``formula://``), ``loc://<name>`` for a local or uncarried one.
    The ``eventSignal`` is its enum tail; None when absent.
    """
    decision = _DECISIONS.get(widget)
    if decision is None:
        return None
    address = decision.address or f"loc://{decision.local_name}"
    signal = _text(widget, "eventSignal").split("::")[-1] or None
    why = decision.not_computed[1] if decision.not_computed is not None else None
    return address, signal, float(_initial_value(widget)), why


def unlocks_no_writer(widget: CaWidget) -> bool:
    """Whether a ``caCalc`` rests on a calc that mixes ``&&`` with ``||``: a page it selects shows, and a
    writer on it stays as read-only as if nothing selected it."""
    decision = _DECISIONS.get(widget)
    return decision is not None and decision.mixed


class _Resolver:
    """Builds every ``caCalc``'s address by depth-first resolution, marking cycles."""

    def __init__(self, ctx: Context, owners: dict[str, CaWidget]) -> None:
        self.ctx = ctx
        self.owners = owners
        # receiver name -> the connections into it, in file order; sender name -> its widget.
        self.incoming: dict[str, list[CaConnection]] = {}
        # The names of the senders with a connection on a signal that eventSignal governs (cacalc.cpp:81-121).
        self.emitting: set[str] = set()
        for connection in ctx.screen.connections:
            self.incoming.setdefault(connection.receiver, []).append(connection)
            if _signature(connection.signal) in ("emitSignal", "reduced_emitSignal"):
                self.emitting.add(connection.sender)
        self.senders: dict[str, CaWidget] = {}
        for widget in passes.walk(ctx.screen.root):
            if widget.name:
                self.senders.setdefault(widget.name, widget)
        self.stack: list[CaWidget] = []
        self.cyclic: set[int] = set()
        # id(widget) -> the soft variables of its cycle, starting at its own.
        self.cycles: dict[int, list[str]] = {}
        self.done: set[int] = set()

    def resolve(self, widget: CaWidget) -> _Soft:
        decision = _DECISIONS[widget]
        if id(widget) in self.done:
            return decision
        self.stack.append(widget)
        formula = self._formula(widget, decision)
        self.stack.pop()
        self.done.add(id(widget))
        label = widget.label
        key = decision.key or decision.local_name
        if id(widget) in self.cyclic and _holds_itself(formula, decision, self.cycles.get(id(widget), [key])):
            # A calc that is its own value (``A`` over its own variable) keeps it: caQtDM starts it at
            # initialValue (caqtdm_lib.cpp:1622-1626) and every recompute gives that value back, so it
            # is a local channel holding initialValue until a widget writes it.
            formula = None
        elif id(widget) in self.cyclic and formula is not None and len(self.cycles.get(id(widget), [key])) == 1:
            # A calc over its own variable: its own last answer is the formula's {prev}, seeded by initialValue,
            # and caQtDM recomputes it on each refresh of its soft channel.
            formula = _reads_prev(formula, f"loc://{decision.local_name}")
            decision.period_ms = soft_period_ms(widget)
        elif id(widget) in self.cyclic:
            why = _cycle_reason(_text(widget, "calc"), self.cycles.get(id(widget), [key]))
            self._uncarried(decision, CYCLE_WARNING.format(widget=label, key=key), why)
            formula = None
        decision.formula = formula
        decision.address = (
            soft_url(widget, decision, formula) if formula is not None else f"loc://{decision.local_name}"
        )
        signal = _text(widget, "eventSignal").split("::")[-1] or "Never"
        if signal != "Never":
            decision.signal_uncarried = True
            if widget.name in self.emitting:
                decision.warnings.append(EVENT_SIGNAL_WARNING.format(widget=label, signal=signal))
        return decision

    def _formula(self, widget: CaWidget, decision: _Soft) -> _Formula | None:
        """The computed value of ``widget``, or None for a local channel (warned when not carried)."""
        label = widget.label
        key = decision.key or decision.local_name
        operands = [_text(widget, prop) for prop in _OPERANDS]
        computed = any(operands)  # with no monitors the value is initialValue (cacalc.h:116)
        calc = _text(widget, "calc")
        incoming = self.incoming.get(widget.name, []) if widget.name else []
        if incoming:
            followed, refused = self._follow(decision, incoming, computed)
            if refused is not None:
                message = CONNECTION_WARNING.format(
                    widget=label, sender=refused.sender, signal=refused.signal, slot=refused.slot, key=key
                )
                why = (
                    f"it receives the connection {refused.sender}.{refused.signal} -> {refused.slot}, which is not "
                    "carried"
                    if computed
                    else None
                )
                return self._uncarried(decision, message, why)
            if followed is not None:
                return followed
            # Every connection names the caCalc's own variable: the shared channel already carries it.
        if _text(widget, "variableType").split("::")[-1] == "vector" and _member_list(widget):
            # The viewer composes the array from the members (elementChannels on a soft caWaveTable);
            # caQtDM reads only the channels list for a vector, never channel..channelD (caqtdm_lib.cpp:1581-1602).
            # The channel itself is never declared; any reader but a soft table warns (:func:`warn_readers`).
            decision.members = [self._member(text, decision) if text else None for text in _member_list(widget)]
            decision.uncarried = True
            return None
        if _text(widget, "variableType").split("::")[-1] == "vector":
            # A vector (tests.ui cacalc_66) composes its value from the ``channels`` list
            # (caqtdm_lib.cpp:1581-1602), with or without channel..channelD.
            why = "a vector caCalc is not supported" if computed or _channel_list(widget) else None
            return self._uncarried(decision, VECTOR_WARNING.format(widget=label, key=key), why)
        if not computed:
            return None
        if not calc:
            message = EMPTY_CALC_WARNING.format(widget=label, key=key)
            return self._uncarried(decision, message, "it has operand channels but no calc")
        expression = translate_calc(calc, formula=True, regex=True)
        if expression is None:
            why = f"its calc {calc!r} cannot be carried: {untranslatable_reason(calc, formula=True)}"
            return self._uncarried(decision, UNCARRIED_CALC_WARNING.format(widget=label, calc=calc, key=key), why)
        decision.mixed = mixes_and_or(calc)
        used = sorted({int(index) for index in _PLACEHOLDER_RE.findall(expression)})
        for index in used:
            if not operands[index]:
                message = MISSING_OPERAND_WARNING.format(widget=label, calc=calc, letter=_LETTERS[index], key=key)
                why = f"its calc {calc!r} reads operand {_LETTERS[index]}, which is not set"
                return self._uncarried(decision, message, why)
        parts: dict[int, _Formula] = {}
        for index in used:
            parts[index] = self._operand(operands[index], decision.warnings)
            if f"label({{{index}}})" in expression and parts[index].expression != "{0}":
                # A %/regex/ reads the text of one channel; a computed caCalc's formula cannot be read so.
                why = f"its calc {calc!r} matches the text of operand {_LETTERS[index]}, the value another caCalc computes"
                message = UNCARRIED_CALC_WARNING.format(widget=label, calc=calc, key=key)
                return self._uncarried(decision, message, why)
            # An operand that is the value of a caCalc not converted (tests.ui cacalc_68) has
            # no value here, so this one would show a number caQtDM never shows.
            name = _soft_name(operands[index])
            source = self.owners.get(name) if name else None
            # A member of this caCalc's own cycle is not upstream of it: the cycle reason says more.
            in_cycle = id(widget) in self.cyclic and source is not None and id(source) in self.cyclic
            if source is not None and not in_cycle and _DECISIONS[source].not_computed is not None:
                upstream = _DECISIONS[source]
                message = UPSTREAM_WARNING.format(widget=label, calc=calc, operand=name, source=source.label, key=key)
                why = (
                    f"its operand {_LETTERS[index]} is {name!r}, the value of caCalc {source.label}, which is "
                    f"not converted ({upstream.not_computed[1]})"
                )
                return self._uncarried(decision, message, why)
            if source is not None and _DECISIONS[source].mixed:
                decision.mixed = True
        return _compose(expression, parts)

    def _follow(
        self, decision: _Soft, incoming: list[CaConnection], computed: bool
    ) -> tuple[_Formula | None, CaConnection | None]:
        """The connections into a ``caCalc``: (the formula it follows, None) when every one is carried,
        else (None, the first connection that is not).

        A converted channel widget's ``valueChanged`` into an operand-less caCalc's
        ``setValue`` makes the calc follow the sender's channel, as a read-only computed channel (formula
        ``{0}`` bound to that channel, never an alias of its address). A sender whose channel is the caCalc's
        own variable (tests.ui ``canumeric_15`` -> ``cacalc_33``) shares that channel already: nothing is added
        (the formula is None). Any other sender, slot or signal, any connection into a caCalc with operands,
        and a second sender with another channel are not carried.
        """
        channels: list[str] = []
        for connection in incoming:
            sender = self.senders.get(connection.sender)
            text = _text(sender, "channel") if sender is not None else ""
            if (
                computed
                or sender is None
                or sender.cls in NOT_CHANNEL_SENDERS
                or not text
                or _signature(connection.signal) != "valueChanged"
                or _signature(connection.slot) != "setValue"
            ):
                return None, connection
            if _soft_name(text) == decision.key and decision.key is not None:
                continue
            if channels and text != channels[0]:
                return None, connection
            channels.append(text)
        if not channels:
            return None, None
        return self._operand(channels[0], decision.warnings), None

    def _uncarried(self, decision: _Soft, message: str, why: str | None = None) -> None:
        """Mark ``decision`` not carried. ``why`` is set when the caCalc computes its value from
        operand channels: the value itself is then lost, and the lowerer decides the message."""
        decision.uncarried = True
        if why is None:
            decision.warnings.append(message)
        elif decision.not_computed is None:
            decision.not_computed = (message, why)
        return None

    def _member(self, text: str, decision: _Soft) -> str:
        """One vector member's address, resolved as an operand is: a soft variable's own channel (the
        ``calc://`` URL of a computed one, the ``loc://`` of any other), else the control-system channel."""
        name = _soft_name(text)
        if name is not None and name in self.owners:
            source = self.owners[name]
            if source in self.stack:  # the vector itself, or a calc on its path: its array is no number
                return f"loc://{_DECISIONS[source].local_name}"
            resolved = self.resolve(source)
            return resolved.address or f"loc://{resolved.local_name}"
        return self.ctx.channel(text, decision.warnings)

    def _operand(self, text: str, warnings: list[str]) -> _Formula:
        """One operand as a formula: a soft variable's own value, or a channel binding."""
        name = _soft_name(text)
        if name is not None and name in self.owners:
            source = self.owners[name]
            if source in self.stack:
                start = self.stack.index(source)
                members = self.stack[start:]
                self.cyclic.update(id(member) for member in members)
                keys = [_DECISIONS[member].key or _DECISIONS[member].local_name for member in members]
                for offset, member in enumerate(members):
                    self.cycles.setdefault(id(member), keys[offset:] + keys[:offset])
                return _Formula("{0}", [f"loc://{_DECISIONS[source].local_name}"])
            resolved = self.resolve(source)
            if resolved.formula is not None and resolved.period_ms is None:
                return resolved.formula
            # A self-reading calc is bound, never inlined: inlined, its {prev} would be the reader's.
            return _Formula("{0}", [resolved.address or f"loc://{resolved.local_name}"])
        return _Formula("{0}", [self.ctx.channel(text, warnings)])


def _holds_itself(formula: _Formula | None, decision: _Soft, keys: list[str]) -> bool:
    """Whether a calc in a cycle is the identity over its own variable (cycle of one, formula ``{0}``)."""
    return (
        formula is not None
        and len(keys) == 1
        and formula.expression == "{0}"
        and formula.bindings == [f"loc://{decision.local_name}"]
    )


def _reads_prev(formula: _Formula, own: str) -> _Formula:
    """``formula`` with every binding of ``own`` (the calc's own variable) read as ``{prev}``, the others
    renumbered."""
    kept: list[str] = []
    numbers: dict[int, str] = {}
    for index, address in enumerate(formula.bindings):
        if address == own:
            numbers[index] = "{prev}"
        else:
            numbers[index] = f"{{{len(kept)}}}"
            kept.append(address)
    return _Formula(_PLACEHOLDER_RE.sub(lambda m: numbers[int(m.group(1))], formula.expression), kept)


def soft_period_ms(widget: CaWidget) -> int:
    """How often caQtDM recomputes a self-reading caCalc, in ms.

    A soft channel is refreshed when 2/repRate s have passed (mutexKnobData.cpp:713). A caCalc's repRate is
    5 Hz (caqtdm_lib.cpp:9354, kept as its RATE property at 9384-9387 and read back by addMonitor at
    4662-4665), so 400 ms, unless its variable carries ``.{"caqtdm_monitor":{"maxdisplayrate":N}}``
    (caqtdm_lib.cpp:9369-9378, 10202-10235): then 2000/N ms (a rate below 1 counts as 1, mutexKnobData.cpp:
    707-708), never under the 100 ms a formula period allows.
    """
    rate = _SOFT_RATE
    _name, suffix = split_json_suffix(_text(widget, "variable"))
    if suffix is not None:
        try:
            value = json.loads(suffix).get(MONITOR_KEY, {}).get("maxdisplayrate")
        except (ValueError, AttributeError):
            value = None
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            rate = max(int(value), 1)
    return max(round(2000 / rate), _MIN_PERIOD_MS)


def _cycle_reason(calc: str, keys: list[str]) -> str:
    """Why a caCalc in a cycle is not carried (say more than "depends on itself")."""
    if len(keys) == 1:
        reads = f"reads its own result {keys[0]!r}"
    else:
        reads = f"reads its own result through {' -> '.join(repr(key) for key in [*keys, keys[0]])}"
    return (
        f"its calc {calc!r} {reads}, so caQtDM recomputes it from its own last value; a formula channel "
        "has no last value"
    )


def _compose(expression: str, parts: dict[int, _Formula]) -> _Formula:
    """Substitute each operand's formula for its placeholder, renumbering the bindings."""
    bindings: list[str] = []
    replacements: dict[int, str] = {}
    for index in sorted(parts):
        part = parts[index]
        offset = len(bindings)
        inner = _PLACEHOLDER_RE.sub(lambda m: f"{{{int(m.group(1)) + offset}}}", part.expression)
        bindings.extend(part.bindings)
        replacements[index] = inner if _PLACEHOLDER_RE.fullmatch(inner) else f"({inner})"
    return _Formula(_PLACEHOLDER_RE.sub(lambda m: replacements[int(m.group(1))], expression), bindings)


def _calc_url(
    formula: _Formula,
    *,
    initial_value: float | None = None,
    name: str | None = None,
    period_ms: int | None = None,
) -> str:
    pairs = [f"{index}={qs_escape(address, plus=False)}" for index, address in enumerate(formula.bindings)]
    pairs.append(f"expr={qs_escape(formula.expression, plus=False)}")
    query = "&".join(pairs) + calc_url_keys(initial_value=initial_value, name=name, period_ms=period_ms)
    return f"calc://{_calc_identifier(_CALC_BASE, query)}?{query}"


def soft_url(widget: CaWidget, decision: _Soft, formula: _Formula) -> str:
    """The one ``calc://`` URL of a computed ``caCalc``: its node, its readers, a rule or a page channel
    reading it all take this string, so they share one formula declaration.

    It carries the caCalc's ``initialValue`` (default 0, as caQtDM; cacalc.h:116) and, when the soft
    variable holds no macro reference, the variable as the formula's name hint. A caCalc that reads another
    computed one inlines that one's formula and carries its own initialValue; a self-reading one also carries
    its period.
    """
    name = decision.key if formula_name_from_hint(decision.key) is not None else None
    return _calc_url(formula, initial_value=float(_initial_value(widget)), name=name, period_ms=decision.period_ms)


def _declaration(widget: CaWidget, decision: _Soft) -> str:
    """The declaring form of a ``caCalc``'s local channel: its name, type and initialValue."""
    return f"loc://{decision.local_name}?type=float&init={_initial_value(widget)}{SOFT_PRECISION}"


def _initial_value(widget: CaWidget) -> str:
    value = widget.props.get("initialValue", 0.0)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        try:
            value = float(str(value).strip())
        except ValueError:
            value = 0.0
    return repr(float(value))


def _own_channel(widget: CaWidget, decision: _Soft, ctx: Context) -> str:
    """The channel the caCalc's node carries: the declaring form for a local channel it owns."""
    if not decision.owner and decision.key is not None:
        return ctx.soft.get(decision.key, f"loc://{decision.local_name}")
    if decision.formula is not None and decision.address is not None:
        return decision.address
    return _declaration(widget, decision)


def _lower_calc(widget: CaWidget, ctx: Context) -> SourceNode:
    decision = _DECISIONS.get(widget)
    if decision is None:  # collect did not see this widget: decide it alone
        found: list[str] = []
        key = _key(widget, found)
        _DECISIONS[widget] = _Soft(key=key, local_name=key or f"{widget.label}_value", warnings=found)
        decision = _Resolver(ctx, {}).resolve(widget)
    warnings = list(decision.warnings)
    if decision.not_computed is not None:
        message, why = decision.not_computed
        if decision.owner and _qrect_shown(widget, ctx):
            # The calc stays uncarried (its warning says so): only the text caQtDM shows is carried.
            return _text_node(widget, QRECT_TEXT, [*warnings, message])
        if decision.owner:
            # A local channel would show initialValue (0) as if caQtDM computed it. The
            # not-converted placeholder shows no number; the channel stays undeclared, so its readers
            # show none either (each warns, :func:`warn_readers`).
            key = decision.key or decision.local_name
            mode = str(widget.props.get("visibility") or "StaticV").split("::")[-1]
            if mode != "StaticV":  # the visibility step skips placeholders
                warnings.append(VISIBILITY_WARNING.format(widget=widget.label, mode=mode))
            return SourceNode(
                qt_class=None,
                geometry=widget.geometry or (0, 0, 0, 0),
                raw_class=widget.cls,
                raw_props=dict(widget.props),
                warnings=warnings,
                placeholder_reason=NOT_COMPUTED_REASON.format(widget=widget.label, key=key, why=why),
            )
        warnings.append(message)
    if decision.members is not None:
        return _vector_node(widget, decision, warnings)
    # cacalc.h:116 setInitialValue sets the value the caCalc starts from: a local channel's init=, a
    # computed channel's formula initialValue (:func:`soft_url`).
    qt_props: dict[str, Any] = {"channel": _own_channel(widget, decision, ctx)}
    read = set(_READ)
    geometry = widget.geometry
    if geometry is not None and geometry[2] > 0 and geometry[3] > 0:
        # caCalc formats with its own precision, 2 unless the .ui sets one (cacalc.cpp:52, 69-80), never
        # the soft channel's 3.
        precision = widget.props.get("precision")
        if isinstance(precision, (int, float)) and not isinstance(precision, bool):
            qt_props["precision"] = min(abs(int(precision)), _MAX_PRECISION)
        else:
            qt_props["precision"] = CALC_DEFAULT_PRECISION
        qt_props["precisionFromPV"] = False
        # caCalc's own colours are black on lightGray (cacalc.cpp:51 setForeAndBackground(Qt::black,
        # Qt::lightGray)); ESimpleLabel centres its text (esimplelabel.cpp:38).
        for prop, target, default in (
            ("foreground", "foregroundColor", CALC_DEFAULT_FOREGROUND),
            ("background", "backgroundColor", CALC_DEFAULT_BACKGROUND),
        ):
            value = widget.props.get(prop)
            qt_props[target] = value if isinstance(value, str) and value else default
        alignment = widget.props.get("alignment")
        qt_props["alignment"] = alignment if isinstance(alignment, str) and alignment else CALC_DEFAULT_ALIGNMENT
        # The font is fitted to the value it starts from, as caQtDM formats it (cacalc.cpp:69-80).
        sample = f"{float(_initial_value(widget)):.{qt_props['precision']}f}"
        set_font_size(qt_props, widget.props, (geometry[2], geometry[3]), sample)
        if fits_width(widget.props.get("fontScaleMode")):
            qt_props["caFitText"] = True  # WidthAndHeight (cacalc.cpp:50): the value shrinks until it fits
        return SourceNode(
            qt_class="PyDMLabel",
            registry_id="pv-label",
            qt_props=qt_props,
            geometry=geometry,
            raw_class=widget.cls,
            warnings=warnings,
            dropped_props=[name for name in widget.props if name not in read and name not in _LATER_STEPS],
        )
    return SourceNode(
        qt_class="PyDMLabel",
        registry_id="pv-label",
        qt_props=qt_props,
        geometry=(0, 0, 0, 0),
        raw_class=widget.cls,
        raw_props={"name": f"{widget.label}.init"},
        warnings=warnings,
        dropped_props=[],
    )


def _qrect_shown(widget: CaWidget, ctx: Context) -> bool:
    """Whether a ``%QRect`` caCalc shows its fixed text: it has operands and each names a soft channel of
    this screen. caQtDM evaluates it when an operand updates, and a soft channel is always connected, so it
    writes ``QRect=ok`` at once (caqtdm_lib.cpp:5072-5121, cacalc.cpp:162-165); it is ``QRect=const`` only
    with no operand, and then caQtDM shows initialValue instead (caqtdm_lib.cpp:1622-1626)."""
    if not _text(widget, "calc").startswith("%QRect"):
        return False
    names = [_soft_name(text) for text in (_text(widget, prop) for prop in _OPERANDS) if text]
    return bool(names) and all(name is not None and name in ctx.soft for name in names)


def _vector_node(widget: CaWidget, decision: _Soft, warnings: list[str]) -> SourceNode:
    """A vector caCalc shows its variable's name as text (caqtdm_lib.cpp:1603, cacalc.cpp:133), in its
    own colours, alignment and font; its array is carried by the soft caWaveTables that read it."""
    return _text_node(widget, decision.key or "", warnings)


def _text_node(widget: CaWidget, text: str, warnings: list[str]) -> SourceNode:
    """A caCalc that shows fixed text, in its own colours, alignment and font.

    It is the label caCalc's value is drawn in (an ESimpleLabel), with text and no channel: under
    WidthAndHeight (cacalc.cpp:50) it fits the text (``fitText``), so the viewer shrinks a name too long for
    the estimated size and marks with an ellipsis what still does not fit (ND-71).
    """
    qt_props: dict[str, Any] = {"text": text}
    geometry = widget.geometry or (0, 0, 0, 0)
    read = set(_READ)
    if geometry[2] > 0 and geometry[3] > 0:
        for prop, target, default in (
            ("foreground", "foregroundColor", CALC_DEFAULT_FOREGROUND),
            ("background", "backgroundColor", CALC_DEFAULT_BACKGROUND),
        ):
            value = widget.props.get(prop)
            qt_props[target] = value if isinstance(value, str) and value else default
        alignment = widget.props.get("alignment")
        qt_props["alignment"] = alignment if isinstance(alignment, str) and alignment else CALC_DEFAULT_ALIGNMENT
        # WidthAndHeight (cacalc.cpp:50): the font is fitted to the text, which is fixed here.
        set_font_size(qt_props, widget.props, (geometry[2], geometry[3]), text)
        if fits_width(widget.props.get("fontScaleMode")):
            qt_props["caFitText"] = True  # esimplelabel.cpp:49-52: the text shrinks until it fits
    return SourceNode(
        qt_class="PyDMLabel",
        registry_id="pv-label",
        qt_props=qt_props,
        geometry=geometry,
        raw_class=widget.cls,
        warnings=warnings,
        dropped_props=[name for name in widget.props if name not in read and name not in _LATER_STEPS],
    )


def vector_members(ctx: Context, address: str | None) -> list[str | None] | None:
    """The member channels of the vector caCalc whose channel is ``address`` (None for an empty entry), or
    None when ``address`` is not a vector caCalc's channel."""
    if address is None:
        return None
    for widget in _calcs(ctx.screen):
        decision = _DECISIONS.get(widget)
        if decision is None or not decision.owner or decision.members is None or decision.key is None:
            continue
        if ctx.soft.get(decision.key) == address:
            return list(decision.members)
    return None


# --------------------------------------------------------------------------
# Readers (run after lowering, from guards.run)
# --------------------------------------------------------------------------
# IR types that only write their channel and show no value of it.
_WRITE_ONLY_TYPES = frozenset({"pv-button"})


def warn_readers(ctx: Context) -> None:
    """Warn on each widget that reads the value of a caCalc that is not converted.

    That channel is never declared or computed, so the widget shows no value. Every other local channel a
    caCalc declares is in the screen's ``localChannels`` (:func:`collect`), so it holds its initial value
    whether or not the declaring caCalc's page is shown.

    Each such widget also says why in its ``hoverLabel``, and a widget that writes the
    channel it reads is told apart: it writes nothing while the channel has no value, so it cannot put
    the value in itself. Its label holds before and after another widget writes the channel.
    """
    lost: dict[str, tuple[CaWidget, str]] = {}
    vectors: dict[str, CaWidget] = {}
    for widget in _calcs(ctx.screen):
        decision = _DECISIONS.get(widget)
        if decision is None or not decision.owner or decision.key is None:
            continue
        address = ctx.soft.get(decision.key)
        if decision.members is not None and address is not None:
            vectors[address] = widget
        if decision.not_computed is None:
            continue
        if address is not None and address.startswith("loc://"):
            lost[address] = (widget, decision.not_computed[1])
    if vectors:
        _warn_vector_readers(ctx, vectors)
    if not lost:
        return
    for widget in passes.walk(ctx.screen.root):
        node = ctx.nodes.get(id(widget))
        if node is None or node.placeholder_reason is not None or node.registry_id in _WRITE_ONLY_TYPES:
            continue
        label = widget.label
        writing_lost = False
        lost_names: list[str] = []
        lost_calcs: list[str] = []
        # A container's pageChannel is not a shown value; the page-switch step says what it loses.
        shown = {key: value for key, value in node.qt_props.items() if key != "pageChannel"}
        for address in sorted(_addresses(shown) & set(lost)):
            # An input on the channel writes nothing while the channel has no value.
            writes = ctx.writers.get(id(widget)) == address
            owner, why = lost[address]
            template = NOT_COMPUTED_WRITER_WARNING if writes else NOT_COMPUTED_READER_WARNING
            passes.warn(node, template.format(widget=label, address=address, calc=owner.label, why=why))
            writing_lost = writing_lost or writes
            lost_names.append(_local_name(address))
            if owner.label not in lost_calcs:
                lost_calcs.append(owner.label)
        if lost_names:
            template = NOT_COMPUTED_WRITER_LABEL if writing_lost else NOT_COMPUTED_LABEL
            calcs = ("caCalcs " if len(lost_calcs) > 1 else "caCalc ") + _and(lost_calcs)
            verb = "are" if len(lost_calcs) > 1 else "is"
            reasons.add(node.node_props, template.format(names=_and(lost_names), calcs=calcs, verb=verb))


def _warn_vector_readers(ctx: Context, vectors: dict[str, CaWidget]) -> None:
    """Every widget but a soft caWaveTable (which carries ``caElementChannels``) that reads a vector
    caCalc's array shows no value; it warns and says why on hover. A plot curve that carries the array
    (:func:`_carried_by_curves`) shows it."""
    for widget in passes.walk(ctx.screen.root):
        node = ctx.nodes.get(id(widget))
        if node is None or node.placeholder_reason is not None or node.registry_id in _WRITE_ONLY_TYPES:
            continue
        if "caElementChannels" in node.qt_props:
            continue
        shown = {key: value for key, value in node.qt_props.items() if key != "pageChannel"}
        found = sorted((_addresses(shown) & set(vectors)) - _carried_by_curves(node.qt_props))
        for address in found:
            owner = vectors[address].label
            passes.warn(node, VECTOR_READER_WARNING.format(widget=widget.label, address=address, calc=owner))
        if found:
            calcs = _and(list(dict.fromkeys("caCalc " + vectors[address].label for address in found)))
            names = _and([_local_name(address) for address in found])
            reasons.add(node.node_props, VECTOR_READER_LABEL.format(names=names, calcs=calcs))


def _carried_by_curves(qt_props: dict[str, Any]) -> set[str]:
    """The vector caCalc channels a plot's curves carry with their members (``yElementChannels``,
    ``xElementChannels``): the viewer composes those arrays, so the plot shows them."""
    carried: set[str] = set()
    for curve in qt_props.get("curves") or []:
        if not isinstance(curve, dict):
            continue
        for axis in ("x", "y"):
            channel = curve.get(f"{axis}_channel")
            if f"{axis}ElementChannels" in curve and isinstance(channel, str):
                carried.add(channel)
    return carried


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _local_name(address: str) -> str:
    """The local channel's name, as the operator knows it from caQtDM (no ``loc://``, no query)."""
    return address.removeprefix("loc://").split("?", 1)[0]


def _addresses(value: Any) -> set[str]:
    """Every string in a (nested) prop value: a channel, a trace's or a curve's channel."""
    if isinstance(value, str):
        return {value}
    if isinstance(value, dict):
        return set().union(*(_addresses(item) for item in value.values())) if value else set()
    if isinstance(value, (list, tuple)):
        return set().union(*(_addresses(item) for item in value)) if value else set()
    return set()


LOWERERS: dict[str, Callable[[CaWidget, Context], SourceNode | None]] = {"caCalc": _lower_calc}
