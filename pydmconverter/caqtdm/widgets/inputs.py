"""Lowerers for the caQtDM writing inputs: caTextEntry, caNumeric, caApplyNumeric, caSpinbox,
caSlider, caMenu and caChoice.

Every lowerer records its node in ``ctx.writers`` (the address, or ``None`` with no channel), even
when the node is made read-only. Read-only keeps the type, sets ``enabled`` false, warns and gives the operator its
short reason as the node's hover label (:mod:`reasons`). The rules below follow the
caQtDM source, cited per class (commit bf3df34):

- caTextEntry (catextentry.h:41-47, a caLineEdit) writes on Return. It is always a line edit
  (``pv-text-input``), never a spinbox. ``limitsMode=User`` with a minimum and maximum
  that differ makes caQtDM silently skip values outside them (lib:10039-10044): the node states both as
  ``minValue`` / ``maxValue``, each 0 when the ``.ui`` omits it (calineedit.cpp:109-110); equal limits,
  Designer's 0/0, mean no check and state nothing. ``limitsMode=Channel`` (the default) checks against
  the channel's display limits: the node states ``limitsFromPV`` true. caQtDM checks the limits only on
  a control-system channel: a value typed for a soft channel is set without the check
  (lib:10033-10038), so a soft entry states no limit field. In the
  hexadecimal and octal formats caQtDM reads the typed text in base 16 / 8 (lib:9830-9836, soft channels
  included): the node states ``entryBase`` ``hex`` / ``octal`` with the matching ``format``, and the text input reads
  and shows the text in that base. Its own Qt ``enabled`` is ignored: caQtDM re-enables the entry itself. caQtDM
  writes only on Return and puts the channel's value back when the entry loses the focus (catextentry.cpp:83-94,
  :128-131); an entry on a channel states the spec's ``writeOnEnter`` true, and the viewer writes on Enter only and
  restores the text on focus loss. As a caLineEdit it takes that class's Static colours and monospace font fit.
- caNumeric / caApplyNumeric / caSpinbox (canumeric.h:37-58) become ``pv-spinbox`` drawn as caQtDM's
  digit wheel: ``digitStepping`` ``per-digit`` for caNumeric and caApplyNumeric,
  ``selected-digit`` for caSpinbox. caNumeric writes each step (``writeOn`` ``step``); caApplyNumeric
  writes on its apply button (``writeOn`` ``apply``), with no screen-requested confirmation. A
  ``fixedFormat`` numeric states its ``integerDigits`` / ``decimalDigits``; otherwise the digits are
  sized from the channel at connect: with ``precisionMode`` User only ``decimalDigits`` is stated,
  with Channel neither. ``maxChannelPrecision`` is stated where the ``.ui`` sets it. The limit
  source is ``limitsFromPV`` for Channel, with caQtDM's +-100000 stated as the range the
  spinbox falls back to when the channel's limits are equal (lib:9608-9615), and the ``.ui`` user limits
  for User, a limit the ``.ui`` leaves unstated being the class's constructor default, -100000 or 100000.
  Write guards: a fixed-format numeric whose user limits lie wholly
  outside what its digits can show, ``autoDigitShift`` true (the step unit follows the value,
  enumeric.cpp:351-371) and a caApplyNumeric whose apply button is hidden (``buttonVisible`` false: caQtDM
  then writes only through a connection to its ``applyValue`` slot, which is not carried, ND-26;
  eapplynumeric.cpp:86-89, 109) are read-only; that caApplyNumeric states no ``writeOn``, so it is drawn as
  the button-less wheel caQtDM shows.
- caSlider (caslider.h:47-130) takes each limit from ``lowLimitMode`` / ``highLimitMode``
  (``limitsMode`` is the fallback): the node states ``minSource`` / ``maxSource`` per side, ``channel``
  for Channel and ``stated`` for User. It always states its own range as ``min`` / ``max``: the ``.ui``
  ``minValue`` / ``maxValue``, or the constructor's -50 / 50 where the ``.ui`` leaves one out
  (caslider.cpp:117-118). A channel limit is taken only when the channel's two display limits
  differ (lib:5791-5798); otherwise the slider keeps that own range, as ``channel`` does in the spec. A
  soft channel has no limits, so a slider on one keeps its own range whatever its modes: both
  sides are ``stated``. Every slider states its ``increment``: ``incrementValue``, 1 where
  the ``.ui`` omits it (caslider.cpp:115); an ``incrementValue`` not above 0 is read-only, as the IR has no
  such step.
- caMenu (camenu.h:35-54) becomes ``pv-enum-combobox``; a ``channelMask`` offers only the states whose
  bit is set in that channel's value: the node states it as ``offeredStatesChannel``, resolved like
  ``channel`` (soft name, macros, protocol). ``labelDisplay`` adds a fixed first item, the channel name before
  its first ``:`` (empty without one), stated as ``labelItem`` (camenu.cpp:191-215).
- Colours a non-``Default`` colour mode shows when the ``.ui`` sets none are the constructors': caMenu (230,230,230)
  on black (camenu.cpp:64-65), caChoice (155,255,255) on black (cachoice.cpp:78-79). Outside ``Default`` caChoice
  draws each button's 1 px border in ``bordercolor`` (cachoice.cpp:276-285; (0,0,176) when the ``.ui`` omits it,
  cachoice.cpp:81): the node states it as ``buttonBorderColor``. ``Default`` mode's 3 px outset border has no colour
  of its own, so states none.
- caSlider without ``direction`` runs Up (caslider.cpp:116), so it is vertical. Its ``scalePosition`` LeadingScale /
  TrailingScale is ``scalePosition`` leading / trailing; it shows its value (``showValue`` true, with
  ``valueColor`` and the value's ``format`` / ``precision``) only with a scale and ``scaleValueEnabled``
  (caslider.cpp:813-820).
- caChoice (cachoice.h:42-67) becomes ``pv-radio-group`` drawn as buttons. A click writes the
  clicked state's enum string (lib:7228-7250, cachoice.cpp:187), which the channel takes as that
  state's enum value ``i + startBit``. The radio group takes its items from the channel and writes the
  clicked item's index, which is the same enum value. It offers only the enum states
  ``startBit`` .. ``endBit`` (cachoice.cpp:130-136): the node states the range caQtDM ends up with as
  ``firstState`` / ``lastState``, found by replaying ``setStartBit`` / ``setEndBit`` in ``.ui``
  property order from 0 / 15 (cachoice.cpp:454-478; see :func:`_choice_bits`). ``Row`` (the default,
  cachoice.cpp:74) gives each button its own grid row, a vertical stack (cachoice.cpp:169-170);
  ``Column`` puts them side by side (173-174); ``RowInverse`` is the vertical stack last state first
  (``itemsReversed``, 171-172). Each button fits its own font (cachoice.cpp:83, WidthAndHeight),
  so the start ``fontSize`` is estimated for one button's cell of a two-button choice (see :func:`_choice_font`)
  and the node states ``fitText``: the viewer shrinks a state name to the button it is drawn in.
- caTextEntry fits its font to width and height unless its ``fontScaleMode`` says otherwise
  (calineedit.cpp:119): the node states ``fitText`` beside the fitted start ``fontSize``.
- Plain Qt QCheckBox, QRadioButton and QListWidget carry no channel in caQtDM; they are lowered to
  the closest IR node (``pv-checkbox``, a one-item ``pv-radio-group``, a ``text-label`` listing the
  items) with no channel, are not writers, and warn what they lose.

A user limit the file does not state is the class's constructor default (caSlider -50/50, the numeric
inputs -100000/100000), as caQtDM keeps it. Alarm colour modes and visibility belong to later steps.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from pydmconverter.caqtdm import reasons
from pydmconverter.caqtdm.fonts import fits_width, set_font_size
from pydmconverter.caqtdm.guards import READ_ONLY_WARNING
from pydmconverter.caqtdm.macros import normalize_text
from pydmconverter.caqtdm.widgets.text import (
    _READOUT_STATIC_MODES,
    _STATIC_DEFAULT_COLOURS,
    _monospace,
    _readout_sample,
    font_family_warning,
)
from pydmconverter.caqtdm.widgets.text import _mode as _readout_mode
from pydmconverter.ir.source import SourceNode

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context
    from pydmconverter.caqtdm.parser import CaWidget

FORMAT_WARNING = "{widget}: formatType {fmt} has no equivalent here; shown in the default format"
# caQtDM's formatType values whose typed text is read in another base (caqtdm_lib.cpp:9830-9836
# getDoubleValueFromString, strtoul(..., 16 / 8)): the IR entryBase each states.
_ENTRY_BASES = {"hexadecimal": "hex", "octal": "octal"}
NUMERIC_DIGITS_LABEL = "Read-only: its user limits lie outside the values its digits can show"
# With autoDigitShift the step unit follows the value (enumeric.cpp:351-371); the digit wheel has none.
AUTO_DIGIT_SHIFT_REASON = (
    "autoDigitShift is true: caQtDM moves the stepped digit with the value, which the digit wheel does not"
)
AUTO_DIGIT_SHIFT_LABEL = (
    "Read-only: caQtDM moves the stepped digit with the value (autoDigitShift); the Screen IR digit wheel cannot"
)
# ND-26: with its apply button hidden (eapplynumeric.cpp:86-89, 99) caQtDM writes only when a Designer
# connection calls the applyValue slot (eapplynumeric.cpp:109; tests.ui ApplyBySignal), which is not carried.
APPLY_HIDDEN_REASON = (
    "buttonVisible is false: the apply button is hidden, and caQtDM then writes only when a connection calls its "
    "applyValue slot, which is not carried"
)
APPLY_HIDDEN_LABEL = (
    "Read-only: its apply button is hidden; caQtDM then writes only when a connection calls its applyValue slot, "
    "which is not carried"
)
# pv-slider's increment is above 0; caQtDM's step of 0 or less has no IR form.
SLIDER_STEP_REASON = "incrementValue {step:g} is not above 0, and the slider's increment must be"
SLIDER_STEP_LABEL = "Read-only: caQtDM steps by {step:g}; the Screen IR slider steps only by more than 0"
# caChoice's border colour when the .ui omits it (cachoice.cpp:81 QColor(0,0,176)).
_CHOICE_BORDER = "#0000b0"
DIRECTION_WARNING = "{widget}: direction {direction} (inverted) is not carried; the slider runs the usual way"
STACKING_WARNING = "{widget}: stackingMode {mode} has no equivalent here; {how}"
QT_INPUT_WARNING = "{widget}: plain {cls} has no channel; {lost}"

# caQtDM formatType -> IR displayFormat (the formats both can show).
_FORMATS = {
    "decimal": "decimal",
    "exponential": "exponential",
    "engr_notation": "engineering",
    "compact": "compact",
    "hexadecimal": "hex",
    "octal": "octal",
    "string": "string",
}
# caSlider's own limits when the .ui states none (caslider.cpp:117-118 thisMinimum/thisMaximum).
_SLIDER_DEFAULT_LIMITS = (-50.0, 50.0)
# (foreground, background) a non-Default colour mode shows when the .ui sets none.
_DEFAULT_COLOURS = {
    "caMenu": ("#000000", "#e6e6e6"),  # camenu.cpp:64-65 thisBackColor (230,230,230), thisForeColor black
    "caChoice": ("#000000", "#9bffff"),  # cachoice.cpp:78-79 thisForeColor (0,0,0), thisBackColor (155,255,255)
}
# caChoice's default bit range (cachoice.cpp:75-76): every state of an enum; also the widest range its
# setters keep (cachoice.cpp:454-478 reset a range of more than 16 states to it).
_CHOICE_BITS = (0, 15)
# caChoice grid spacing between buttons (cachoice.cpp:70 ``grid->setSpacing(2)``).
_CHOICE_SPACING = 2
# The buttons a font start size is fitted for: the state names, and so the count, come from the channel,
# and a choice of more than one state offers at least two.
_CHOICE_MIN_BUTTONS = 2
CHOICE_LABEL_CHARS = 8
"""Characters assumed for a caChoice state name: the names come from the channel at run time, so the
width rule of the font fit uses a typical enum string length."""
CHOICE_LABEL = "0" * CHOICE_LABEL_CHARS
"""The nominal state name the width rule measures: ``CHOICE_LABEL_CHARS`` characters of the average
advance (a digit's, :data:`~pydmconverter.caqtdm.fonts.DEFAULT_ADVANCE`). A name of the
widest letter (``M``) would shrink the text to 8-9 px where caQtDM fills the button."""
# Properties every lowerer here consumes (or leaves for a later step); others are dropped by name.
_COMMON = frozenset(
    {
        "channel",
        "foreground",
        "background",
        "colorMode",
        "colMode",
        "alarmHandling",
        "visibility",
        "visibilityCalc",
        "channelB",
        "channelC",
        "channelD",
        "fontSize",
        "fontScaleMode",
        "enabled",
    }
)


class _Lower:
    """Shared state of one input lowering: warnings, props and the read-only switch."""

    def __init__(self, widget: CaWidget, ctx: Context, consumed: frozenset[str]) -> None:
        self.widget = widget
        self.props = widget.props
        self.warnings: list[str] = []
        self.qt_props: dict[str, Any] = {}
        self.node_props: dict[str, Any] = {}
        self.read_only = False
        text = self.props.get("channel")
        address = ctx.channel(text, self.warnings) if isinstance(text, str) and text.strip() else None
        ctx.writers[id(widget)] = address
        if address:
            self.qt_props["channel"] = address
        for key, target in (("foreground", "foregroundColor"), ("background", "backgroundColor")):
            if isinstance(self.props.get(key), str):
                self.qt_props[target] = self.props[key]
        self.dropped = [key for key in self.props if key not in _COMMON and key not in consumed]

    def make_read_only(self, reason: str, label: str) -> None:
        """Read-only with ``reason`` warned and ``label``, the operator's short reason, on the node."""
        if not self.read_only:
            self.read_only = True
            self.node_props["enabled"] = False
        self.warnings.append(READ_ONLY_WARNING.format(widget=self.widget.name, reason=reason))
        reasons.add(self.node_props, label)

    def own_enabled(self) -> None:
        """A writer whose own Qt ``enabled`` is false is read-only."""
        if self.props.get("enabled") is False:
            self.make_read_only("its Qt enabled property is false", reasons.UI_DISABLED)

    def font(self, fitted: bool, sample: str | None = None, mono: bool = False) -> None:
        geometry = self.widget.geometry
        box = geometry[2:] if fitted and geometry is not None else None
        set_font_size(self.qt_props, self.props, box, sample, mono=mono)

    def mode(self, key: str, fallback: str = "Channel") -> str:
        value = self.props.get(key)
        return value if isinstance(value, str) and value else fallback

    def number(self, key: str) -> float | None:
        value = self.props.get(key)
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                return None
        return None

    def default_colours(self) -> None:
        """caQtDM's constructor colours where the ``.ui`` sets none (the colours step replaces a Default mode)."""
        for target, colour in zip(("foregroundColor", "backgroundColor"), _DEFAULT_COLOURS[self.widget.cls]):
            self.qt_props.setdefault(target, colour)

    def user_limits(self, defaults: tuple[float, float]) -> tuple[float, float]:
        """The stated ``minValue`` / ``maxValue`` (ordered).

        A limit the ``.ui`` does not state as a finite number takes the class's own from ``defaults``, the
        value caQtDM's constructor gives it.
        """
        lo, hi = self.number("minValue"), self.number("maxValue")
        lo = defaults[0] if lo is None or not math.isfinite(lo) else lo
        hi = defaults[1] if hi is None or not math.isfinite(hi) else hi
        return (min(lo, hi), max(lo, hi))

    def node(self, qt_class: str, registry_id: str) -> SourceNode:
        return SourceNode(
            qt_class=qt_class,
            registry_id=registry_id,
            qt_props=self.qt_props,
            geometry=self.widget.geometry or (0, 0, 0, 0),
            raw_class=self.widget.cls,
            warnings=self.warnings,
            dropped_props=self.dropped,
            node_props=self.node_props,
        )


def _format(low: _Lower) -> str | None:
    """The IR displayFormat for ``formatType`` (absent -> decimal), or ``None`` (warned) for none."""
    fmt = low.mode("formatType", "decimal")
    if fmt in _FORMATS:
        return _FORMATS[fmt]
    low.warnings.append(FORMAT_WARNING.format(widget=low.widget.name, fmt=fmt))
    return None


def _user_precision(low: _Lower) -> None:
    if low.mode("precisionMode") == "User" and low.number("precision") is not None:
        low.qt_props["precision"] = int(low.number("precision"))
        low.qt_props["precisionFromPV"] = False


_TEXT_ENTRY_PROPS = frozenset(
    {"limitsMode", "minValue", "maxValue", "precision", "precisionMode", "formatType", "unitsEnabled"}
)


def _lower_text_entry(widget: CaWidget, ctx: Context) -> SourceNode:
    # caTextEntry is a caLineEdit (catextentry.cpp:30): in a Static mode a colour the .ui omits is caLineEdit's
    # class colour (calineedit.cpp:81-82). Set before _Lower copies the colours and the colours step reads them.
    if _readout_mode(widget, "Default") in _READOUT_STATIC_MODES:
        for key, colour in _STATIC_DEFAULT_COLOURS["caLineEdit"].items():
            widget.props.setdefault(key, colour)
    low = _Lower(widget, ctx, _TEXT_ENTRY_PROPS)
    fmt = _format(low)
    _user_precision(low)
    if fmt is not None:
        low.qt_props["displayFormat"] = fmt
    # caTextEntry is a caLineEdit: units only when unitsEnabled is set (calineedit.cpp:79 default false). The IR
    # always says so, so no viewer default decides it.
    shows_units = bool(widget.props.get("unitsEnabled", False))
    low.qt_props["entryShowUnits"] = shows_units
    # It draws in caLineEdit's monospace face (calineedit.cpp:54-66) and refits the font to the text it shows
    # (calineedit.cpp:121-124 setFromTextEntry): fit a stand-in value, as for a caLineEdit readout.
    mono = _monospace(widget)
    low.font(fitted=True, sample=_readout_sample({**low.qt_props, "showUnits": shows_units}), mono=mono)
    if fits_width(widget.props.get("fontScaleMode")):
        low.qt_props["caFitText"] = True  # The viewer shrinks the shown value until it fits
    if mono:
        low.qt_props["caFontFace"] = "fixed-width"
    font_family_warning(widget, low.warnings, target="pv-text-input", noun="entry")  # a named proportional face
    # A limit the .ui omits is caLineEdit's 0.0 (calineedit.cpp:109-110).
    lo, hi = low.number("minValue") or 0.0, low.number("maxValue") or 0.0
    channel = low.qt_props.get("channel")
    if channel:
        # caQtDM writes on Return only (catextentry.cpp:83-94); the spec's writeOnEnter says so.
        low.qt_props["writeOnPress"] = True
    if channel and not _soft(ctx, channel):
        # caQtDM skips a value outside the limits (lib:10039-10044), on a control-system channel only: a soft
        # channel is set unchecked (lib:10033-10038), so a soft entry states no limits.
        if low.mode("limitsMode") != "User":
            low.qt_props["limitsFromPV"] = True
        elif lo != hi:  # equal limits (Designer's 0/0) mean no check
            low.qt_props["userMinimum"], low.qt_props["userMaximum"] = lo, hi
    base = _ENTRY_BASES.get(low.mode("formatType", "decimal"))
    if base is not None:
        # Typed text is read in caQtDM's base; the format shows the value in it.
        low.qt_props["caEntryBase"] = base
    return low.node("PyDMLineEdit", "pv-text-input")


_NUMERIC_PROPS = frozenset(
    {
        "limitsMode",
        "minValue",
        "maxValue",
        "integerDigits",
        "decimalDigits",
        "fixedFormat",
        "precisionMode",
        "maxChannelPrecision",
        "autoDigitShift",
        "buttonVisible",
    }
)

# ENumeric's default digits (enumeric.h:67, ``ENumeric(QWidget*, int intDigits = 2, int decDigits = 1)``).
_NUMERIC_DEFAULT_INTEGERS = 2
_NUMERIC_DEFAULT_DECIMALS = 1
# The most digits ENumeric shows (enumeric.cpp:437-451): integer digits 1-18, decimals 0-(18 - integer digits).
_NUMERIC_MAX_DIGITS = 18
# The range caQtDM gives a Channel-mode numeric whose channel display limits are equal (caqtdm_lib.cpp:9609-9612).
_NUMERIC_CHANNEL_FALLBACK = 100000.0
# The limits caNumeric, caApplyNumeric and caSpinbox construct with (canumeric.cpp:39-40,
# caapplynumeric.cpp:43-44, caspinbox.cpp:41-42), which a user limit the .ui does not state keeps.
_NUMERIC_DEFAULT_LIMITS = (-100000.0, 100000.0)
# ENumeric's wheel (a pair per digit) for caNumeric / caApplyNumeric, SNumeric's (one pair stepping the
# selected digit) for caSpinbox.
_DIGIT_STEPPING = {"caNumeric": "per-digit", "caApplyNumeric": "per-digit", "caSpinbox": "selected-digit"}


def _digits(low: _Lower) -> tuple[int, int]:
    """The ``.ui`` integer / decimal digits (default 2 / 1), clamped as ENumeric clamps them."""
    integers = low.number("integerDigits")
    decimals = low.number("decimalDigits")
    whole = int(integers) if integers is not None and math.isfinite(integers) else _NUMERIC_DEFAULT_INTEGERS
    whole = min(max(whole, 1), _NUMERIC_MAX_DIGITS)
    places = int(decimals) if decimals is not None and math.isfinite(decimals) else _NUMERIC_DEFAULT_DECIMALS
    return whole, min(max(places, 0), _NUMERIC_MAX_DIGITS - whole)


def _lower_numeric(widget: CaWidget, ctx: Context) -> SourceNode:
    low = _Lower(widget, ctx, _NUMERIC_PROPS)
    low.own_enabled()
    low.font(fitted=False)
    fixed = low.props.get("fixedFormat") is True
    whole, places = _digits(low)
    low.qt_props["caDigitStepping"] = _DIGIT_STEPPING[widget.cls]
    if widget.cls == "caNumeric":
        low.qt_props["caWriteOn"] = "step"
    elif widget.cls == "caApplyNumeric" and low.props.get("buttonVisible") is not False:
        # No screen-requested confirmation. A hidden apply button states no mode: the runtime would
        # draw the button, and the widget writes only through applyValue (ND-26 below).
        low.qt_props["caWriteOn"] = "apply"
    if fixed:
        # The digits are fixed (caqtdm_lib.cpp:9643 skips the resize).
        low.qt_props["caIntegerDigits"], low.qt_props["caDecimalDigits"] = whole, places
    elif low.mode("precisionMode") == "User":
        # The decimals are the .ui's, the integer digits sized from the channel at connect.
        low.qt_props["caDecimalDigits"] = min(places, _NUMERIC_MAX_DIGITS - 1)
    # Neither digit prop with Channel precision; the decimals stop at maxChannelPrecision.
    most = low.number("maxChannelPrecision")
    if most is not None and math.isfinite(most):
        low.qt_props["caMaxChannelPrecision"] = min(max(int(most), 0), _NUMERIC_MAX_DIGITS)
    # caQtDM takes the decimals from the channel only when the format is not fixed and the
    # precision mode is Channel; otherwise the widget keeps its own decimalDigits
    # (caqtdm_lib.cpp:9643-9690, ComputeNumericMaxMinPrec).
    if fixed or low.mode("precisionMode") == "User":
        low.qt_props["precision"] = places if fixed else low.qt_props["caDecimalDigits"]
        low.qt_props["precisionFromPV"] = False
    # The widest value fixed digits can show (enumeric.cpp:424); a non-fixed numeric is resized to fit.
    cap = 10**whole - 10**-places if fixed else math.inf
    if low.mode("limitsMode") == "User":
        # The .ui limits, intersected with the digit capacity.
        # A limit the .ui leaves unstated is the class's constructor default.
        lo, hi = low.user_limits(_NUMERIC_DEFAULT_LIMITS)
        lo, hi = max(lo, -cap), min(hi, cap)
        if lo > hi:
            low.make_read_only("its user limits lie outside the values its digits can show", NUMERIC_DIGITS_LABEL)
            lo = hi = max(min(lo, cap), -cap)
        low.qt_props["userMinimum"] = lo
        low.qt_props["userMaximum"] = hi
        low.qt_props["limitsFromPV"] = False
    else:
        # The channel's display limits when they differ, else +-100000 (caqtdm_lib.cpp:9608-9615), stated as
        # the fallback; the wheel intersects them with what its digits can show.
        bound = min(_NUMERIC_CHANNEL_FALLBACK, cap)
        low.qt_props["limitsFromPV"] = True
        low.qt_props["userMinimum"] = -bound
        low.qt_props["userMaximum"] = bound
    if low.props.get("autoDigitShift") is True:
        low.make_read_only(AUTO_DIGIT_SHIFT_REASON, AUTO_DIGIT_SHIFT_LABEL)
    if widget.cls == "caApplyNumeric" and low.props.get("buttonVisible") is False:
        low.make_read_only(APPLY_HIDDEN_REASON, APPLY_HIDDEN_LABEL)
    return low.node("PyDMSpinbox", "pv-spinbox")


_SLIDER_PROPS = frozenset(
    {
        "limitsMode",
        "lowLimitMode",
        "highLimitMode",
        "minValue",
        "maxValue",
        "direction",
        "incrementValue",
        "scalePosition",
        "scaleValueEnabled",
        "scaleValueColor",
        "formatType",
        "precision",
        "precisionMode",
    }
)
# caSlider formatType -> pv-slider format of its value text (setFormat, caslider.cpp:903-931): engr_notation prints
# "%.Nle" as exponential does.
_SLIDER_FORMATS = {
    "decimal": "decimal",
    "exponential": "exponential",
    "engr_notation": "exponential",
    "compact": "compact",
}
# The spec's pv-slider minSource / maxSource per caSlider limit mode.
_SLIDER_SOURCES = {"Channel": "channel", "User": "stated"}


def _soft(ctx: Context, address: str | None) -> bool:
    """True when ``address`` is a caQtDM soft channel (a caCalc variable; :mod:`~pydmconverter.caqtdm.softpv`)."""
    return address is not None and address in ctx.soft.values()


def _lower_slider(widget: CaWidget, ctx: Context) -> SourceNode:
    low = _Lower(widget, ctx, _SLIDER_PROPS)
    low.own_enabled()
    fallback = low.mode("limitsMode")
    # A soft channel's display limits are equal, so caQtDM keeps the slider's own range on every side
    # (lib:5791-5798 "when limits are the same, do nothing"): both sides are stated.
    soft = _soft(ctx, low.qt_props.get("channel"))
    for key, target in (("lowLimitMode", "minSource"), ("highLimitMode", "maxSource")):
        mode = low.mode(key, fallback)
        low.qt_props[target] = "stated" if soft else _SLIDER_SOURCES.get(mode, "channel")
    # The own range is always stated: a Channel side falls back to it when the channel's limits are equal.
    low.qt_props["userMinimum"], low.qt_props["userMaximum"] = low.user_limits(_SLIDER_DEFAULT_LIMITS)
    # Every caSlider states its step; caSlider's own is 1.0 (caslider.cpp:115).
    step = low.number("incrementValue")
    step = 1.0 if step is None or not math.isfinite(step) else step
    if step > 0:
        low.qt_props["caIncrement"] = step
    else:
        low.make_read_only(SLIDER_STEP_REASON.format(step=step), SLIDER_STEP_LABEL.format(step=step))
    direction = low.props.get("direction")
    if direction is None:
        direction = "Up"  # the caSlider constructor default (caslider.cpp:116); Designer omits it
    if direction in ("Up", "Down"):
        low.qt_props["orientation"] = "Vertical"
    elif direction in ("Left", "Right"):
        low.qt_props["orientation"] = "Horizontal"
    if direction in ("Down", "Left"):
        low.warnings.append(DIRECTION_WARNING.format(widget=widget.name, direction=direction))
    # caSlider draws its value beside the handle only with a scale and scaleValueEnabled (drawSlider,
    # caslider.cpp:813-820); both are off by default (NoScale, caslider.cpp:125; false, :149).
    position = str(low.props.get("scalePosition") or "NoScale").split("::")[-1].strip()
    if position in ("LeadingScale", "TrailingScale"):
        low.qt_props["caScalePosition"] = "leading" if position == "LeadingScale" else "trailing"
        if low.props.get("scaleValueEnabled") is True:
            _slider_value_text(low)
    return low.node("PyDMSlider", "pv-slider")


def _slider_value_text(low: _Lower) -> None:
    """The value caSlider writes beside its handle (paintValue, caslider.cpp:813-820): its colour (scaleValueColor,
    black when silent, caslider.cpp:141) and its format (setFormat, caslider.cpp:903-931; precision 1 and the
    channel's precision when silent, caslider.cpp:146-148). A negative decimal precision prints an exponent;
    truncated prints "%d", stated as decimal with no digits (it truncates where the viewer rounds)."""
    low.qt_props["showValueLabel"] = True
    colour = low.props.get("scaleValueColor")
    low.qt_props["caValueColor"] = colour if isinstance(colour, str) and colour else "#000000"
    kind = str(low.props.get("formatType") or "decimal").split("::")[-1].strip()
    user = str(low.props.get("precisionMode") or "Channel").split("::")[-1].strip() == "User"
    number = low.number("precision")
    precision = int(number) if number is not None else 1
    if kind == "truncated":
        low.qt_props["caFormat"] = "decimal"
        low.qt_props["caPrecision"] = 0
        low.qt_props["caPrecisionFromPV"] = False
        return
    fmt = _SLIDER_FORMATS.get(kind, "decimal")
    if user:
        if precision < 0 and fmt == "decimal":
            fmt = "exponential"
        low.qt_props["caPrecision"] = min(abs(precision), 17)
        low.qt_props["caPrecisionFromPV"] = False
    low.qt_props["caFormat"] = fmt


def _lower_menu(widget: CaWidget, ctx: Context) -> SourceNode:
    low = _Lower(widget, ctx, frozenset({"channelMask", "labelDisplay"}))
    low.default_colours()
    low.own_enabled()
    low.font(fitted=False)
    if low.props.get("labelDisplay") is True:
        # A fixed first item, always shown: the channel name before its first ":", else empty (getLabel and
        # setLabelDisplay, camenu.cpp:191-215; kept shown after every choice, 241-242, 277-279).
        text = low.props.get("channel")
        text = text.strip() if isinstance(text, str) else ""
        label, found = normalize_text(text.split(":", 1)[0] if ":" in text else "")
        low.warnings.extend(found)
        low.qt_props["caLabelItem"] = label
    mask = low.props.get("channelMask")
    if isinstance(mask, str) and mask.strip():
        # Bit i of the mask channel offers state i (camenu.cpp channelMask); resolved like ``channel``.
        low.qt_props["offeredStatesChannel"] = ctx.channel(mask, low.warnings)
    return low.node("PyDMEnumComboBox", "pv-enum-combobox")


def _lower_choice(widget: CaWidget, ctx: Context) -> SourceNode:
    low = _Lower(widget, ctx, frozenset({"startBit", "endBit", "stackingMode", "bordercolor"}))
    low.default_colours()
    low.own_enabled()
    low.qt_props["variant"] = "buttons"
    bits = _choice_bits(low)
    low.qt_props["firstState"], low.qt_props["lastState"] = bits
    # Only a non-Default mode draws the border colour (cachoice.cpp:231-247 returns early for Default; the
    # Static/Alarm sheet sets it on every button, cachoice.cpp:276-285).
    border = low.props.get("bordercolor")
    colour_mode = str(low.props.get("colorMode", low.props.get("colMode", "Default"))).split("::")[-1].strip()
    if colour_mode != "Default":
        low.qt_props["caButtonBorderColor"] = border if isinstance(border, str) and border else _CHOICE_BORDER
    stacking = low.props.get("stackingMode")
    stacking = stacking.split("::")[-1].strip() if isinstance(stacking, str) and stacking.strip() else "Row"
    if stacking == "Column":
        low.qt_props["orientation"] = "Horizontal"
    else:
        low.qt_props["orientation"] = "Vertical"
        if stacking == "RowInverse":
            # The same column, last state at the top (cachoice.cpp:171-172).
            low.qt_props["caItemsReversed"] = True
            how = None
        elif stacking == "RowColumn":
            how = "buttons stacked vertically in one column, not wrapped into a grid"
        elif stacking != "Row":
            how = "buttons stacked vertically"
        else:
            how = None
        if how is not None:
            low.warnings.append(STACKING_WARNING.format(widget=widget.name, mode=stacking, how=how))
    _choice_font(low, bits, vertical=low.qt_props["orientation"] == "Vertical")
    return low.node("PyDMEnumButton", "pv-radio-group")


def _choice_bits(low: _Lower) -> tuple[int, int]:
    """The states caQtDM offers: ``setStartBit`` / ``setEndBit`` replayed in ``.ui`` property order.

    Each setter stores its bit, then resets the range to 0..0 when it holds fewer than one state and to
    0..15 when it holds more than 16 (cachoice.cpp:454-478), so the result depends on the order the
    ``.ui`` states them in (``startBit`` 20 then ``endBit`` 25 ends at 0..15).
    """
    start, end = _CHOICE_BITS
    for key in low.props:
        if key not in ("startBit", "endBit"):
            continue
        bit = low.number(key)
        if bit is None or not math.isfinite(bit):
            continue
        if key == "startBit":
            start = int(bit)
        else:
            end = int(bit)
        rows = end - start + 1
        if rows < 1:
            start, end = 0, 0
        elif rows > _CHOICE_BITS[1] + 1:
            start, end = _CHOICE_BITS
    return start, end


def _choice_cell(w: int, h: int, count: int, vertical: bool) -> tuple[int, int]:
    """One button's cell in a ``w`` x ``h`` caChoice of ``count`` buttons (grid spacing 2, margin 0)."""
    if vertical:
        return w, max(1, (h - _CHOICE_SPACING * (count - 1)) // count)
    return max(1, (w - _CHOICE_SPACING * (count - 1)) // count), h


def _choice_font(low: _Lower, bits: tuple[int, int], vertical: bool) -> None:
    """Fit the font to one button: each EPushButton scales its own font (cachoice.cpp:139-147).

    caQtDM draws one button per enum string in the bit range (cachoice.cpp:126-133), so the count is known
    only at run time: the start size is fitted for the fewest buttons, two (one for a one-state range), the
    largest a button can be, and the viewer shrinks each label to the button it is drawn in (``fitText``).
    Buttons of one size so get one text size whatever their bit range says. The state names are unknown,
    so the width rule measures :data:`CHOICE_LABEL`. The fit keeps the readable floor of
    :func:`fitted_font_px`.
    """
    if low.widget.geometry is None:
        low.font(fitted=False)
        return
    _, _, w, h = low.widget.geometry
    count = max(1, min(bits[1] - bits[0] + 1, _CHOICE_MIN_BUTTONS))
    cell_w, cell_h = _choice_cell(w, h, count, vertical)
    set_font_size(low.qt_props, low.props, (cell_w, cell_h), CHOICE_LABEL)
    if fits_width(low.props.get("fontScaleMode")):
        # Each EPushButton refits its own label (cachoice.cpp:83 WidthAndHeight): the estimate above is the
        # start size, and the viewer shrinks a longer state name until it fits its button.
        low.qt_props["caFitText"] = True


def _qt_input(widget: CaWidget, consumed: frozenset[str]) -> tuple[dict[str, Any], list[str], list[str]]:
    """Static colours, font and dropped props of a plain Qt input (no channel, not a writer)."""
    qt_props: dict[str, Any] = {}
    if widget.props.get("fontSize") is not None:
        qt_props["fontSize"] = widget.props["fontSize"]
    read = consumed | {"fontSize", "enabled", "visibility", "visibilityCalc", "channel"}
    dropped = [key for key in widget.props if key not in read]
    return qt_props, [], dropped


def _qt_text(widget: CaWidget, key: str = "text") -> str:
    value = widget.props.get(key)
    return value if isinstance(value, str) else ""


def _qt_node(widget: CaWidget, qt_class: str, registry_id: str, qt_props: dict, warnings: list, dropped: list):
    node_props: dict[str, Any] = {}
    if widget.props.get("enabled") is False:
        node_props["enabled"] = False
        reasons.add(node_props, reasons.UI_DISABLED)
    return SourceNode(
        qt_class=qt_class,
        registry_id=registry_id,
        qt_props=qt_props,
        geometry=widget.geometry or (0, 0, 0, 0),
        raw_class=widget.cls,
        warnings=warnings,
        dropped_props=dropped,
        node_props=node_props,
    )


def _lower_qcheckbox(widget: CaWidget, ctx: Context) -> SourceNode:
    qt_props, warnings, dropped = _qt_input(widget, frozenset({"text", "checked", "checkable", "tristate"}))
    qt_props["text"] = _qt_text(widget)
    # A click steps the box's own mark and writes nothing, as Qt does (the runtime's no-channel
    # check box); only the source's checked state is lost.
    lost = "shown as a check box whose click steps its own mark and writes nothing; its checked state is not carried"
    warnings.append(QT_INPUT_WARNING.format(widget=widget.name, cls=widget.cls, lost=lost))
    return _qt_node(widget, "PyDMCheckbox", "pv-checkbox", qt_props, warnings, dropped)


def _lower_qradiobutton(widget: CaWidget, ctx: Context) -> SourceNode:
    qt_props, warnings, dropped = _qt_input(widget, frozenset({"text", "checked", "checkable", "autoExclusive"}))
    qt_props["items"] = [_qt_text(widget)]
    qt_props["itemsFromPV"] = False
    qt_props["orientation"] = "Vertical"
    lost = (
        "shown as an unconnected one-item radio group; its checked state and its exclusive group with "
        "sibling radio buttons are not carried"
    )
    warnings.append(QT_INPUT_WARNING.format(widget=widget.name, cls=widget.cls, lost=lost))
    return _qt_node(widget, "PyDMEnumButton", "pv-radio-group", qt_props, warnings, dropped)


def _list_items(widget: CaWidget) -> list[str]:
    items = []
    for item in widget.element.findall("item"):
        text = item.find("./property[@name='text']/string")
        items.append(text.text or "" if text is not None else "")
    return items


def _lower_qlistwidget(widget: CaWidget, ctx: Context) -> SourceNode:
    qt_props, warnings, dropped = _qt_input(widget, frozenset({"currentRow", "sortingEnabled"}))
    qt_props["text"] = "\n".join(_list_items(widget))
    lost = (
        "the IR has no list node, so its items are shown as static text, one per line; "
        "selection and scrolling are not carried"
    )
    warnings.append(QT_INPUT_WARNING.format(widget=widget.name, cls=widget.cls, lost=lost))
    return _qt_node(widget, "QLabel", "text-label", qt_props, warnings, dropped)


LOWERERS: dict[str, Callable[[CaWidget, Context], SourceNode | None]] = {
    "caTextEntry": _lower_text_entry,
    "caNumeric": _lower_numeric,
    "caApplyNumeric": _lower_numeric,
    "caSpinbox": _lower_numeric,
    "caSlider": _lower_slider,
    "caMenu": _lower_menu,
    "caChoice": _lower_choice,
    "QCheckBox": _lower_qcheckbox,
    "QRadioButton": _lower_qradiobutton,
    "QListWidget": _lower_qlistwidget,
}
