"""Tests for the caQtDM input lowerers (:mod:`pydmconverter.caqtdm.widgets.inputs`).

Rules:

- every input records its node in ``ctx.writers``, read-only or not;
- caTextEntry: always ``pv-text-input``; user limits that differ are stated as ``minValue`` /
  ``maxValue`` (caQtDM skips values outside, lib:10039-10044), channel limits as ``limitsFromPV``; a soft
  channel, which caQtDM writes unchecked (lib:10033), states neither; hexadecimal and octal
  -> read-only, as caQtDM reads typed text in base 16 / 8; its own Qt ``enabled`` is
  ignored (caQtDM re-enables the entry);
- caNumeric / caApplyNumeric / caSpinbox -> ``pv-spinbox``; user limits cut by the digits,
  channel limits by ``limitsFromPV``; caApplyNumeric confirms each write (no apply button);
- caSlider -> ``pv-slider``; low/high limit modes become ``minSource`` / ``maxSource``, and ``min`` /
  ``max`` always state its own range, -50..50 by default; on a soft channel (equal limits) both sides are
  ``stated``;
- caMenu -> ``pv-enum-combobox``; a ``channelMask`` becomes ``offeredStatesChannel``;
- caChoice -> ``pv-radio-group``; ``startBit`` / ``endBit`` become ``firstState`` / ``lastState`` as
  caQtDM's setters leave them (cachoice.cpp:454-478);
- a writer whose own Qt ``enabled`` is false is read-only.

The limit tests assert, per class, that the converted node allows no value outside the source's
limits: the node's own limits lie inside them, or the node follows the channel exactly as caQtDM
does, or the node writes nothing.
"""

from __future__ import annotations

import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from pydmconverter.caqtdm.classes import CAQTDM_CLASSES, QT_INPUT_CLASSES
from pydmconverter.caqtdm.fonts import FLOOR_FONT_PX, text_em
from pydmconverter.caqtdm.ir_adapter import Context, caqtdm_file_to_ir
from pydmconverter.caqtdm.parser import CaScreen, CaWidget
from pydmconverter.caqtdm.widgets import inputs
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import boolean as _bool, double as _dbl, geom as _geom, number as _num, string as _str


def _enum(name: str, cls: str, value: str) -> str:
    return f'<property name="{name}"><enum>{cls}::{value}</enum></property>'


def _widget(cls: str, *props: str, name: str = "w", geom: str = _geom(10, 20, 120, 30)) -> str:
    return f'<widget class="{cls}" name="{name}">{geom}{_str("channel", "SR:VAL")}{"".join(props)}</widget>'


def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "screen.ui"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 400, 300)}\n{body}\n</widget>\n</ui>\n',
        encoding="utf-8",
    )
    return path


def _node(tmp_path: Path, body: str) -> dict:
    wire = to_wire_dict(caqtdm_file_to_ir(_write(tmp_path, body)))
    assert validate_screen_json(wire) == []
    (child,) = wire["root"]["children"]
    return child


def _lower(cls: str, props: dict, geometry=(0, 0, 120, 30)):
    widget = CaWidget(cls=cls, name="w", props=props, geometry=geometry, in_layout=False, element=ET.Element("widget"))
    ctx = Context(screen=CaScreen(root=widget, connections=[]))
    return inputs.LOWERERS[cls](widget, ctx), ctx, widget


def _read_only_reasons(node: dict) -> list[str]:
    """The node's read-only warnings (a caTextEntry on a channel no longer carries a blur one)."""
    return [w for w in node.get("warnings", []) if "read-only" in w]


def _writes_inside(node: dict, lo: float, hi: float, lo_key: str = "minValue", hi_key: str = "maxValue") -> bool:
    """True when the node can write no value outside ``lo`` .. ``hi``."""
    props = node["props"]
    if props.get("enabled") is False:
        return True
    return lo_key in props and hi_key in props and lo <= props[lo_key] <= props[hi_key] <= hi


# --------------------------------------------------------------------------
# Registration and writers
# --------------------------------------------------------------------------
_CA_INPUTS = ("caTextEntry", "caNumeric", "caApplyNumeric", "caSpinbox", "caSlider", "caMenu", "caChoice")
# Plain Qt inputs caQtDM screens use without a channel: lowered here, never writers.
_QT_INPUTS = ("QCheckBox", "QRadioButton", "QListWidget")


def test_registers_exactly_the_input_classes():
    assert set(inputs.LOWERERS) == set(_CA_INPUTS) | set(_QT_INPUTS)
    assert set(_QT_INPUTS) == QT_INPUT_CLASSES
    assert not QT_INPUT_CLASSES & CAQTDM_CLASSES, "a plain Qt class must not mark a file as caQtDM"


def test_qt_inputs_golden_converts_every_plain_qt_input():
    """The inputs-qt-plain golden shows every plain Qt input converted, none as a placeholder."""
    wire = json.loads((Path(__file__).parent / "fixtures" / "inputs-qt-plain.screen.json").read_text())
    types = [child["type"] for child in wire["root"]["children"]]
    assert "unknown-widget" not in types
    assert {"pv-checkbox", "pv-radio-group"} <= set(types)
    assert types.count("text-label") == 2  # the caLabel marker and the QListWidget


@pytest.mark.parametrize("cls", sorted(_CA_INPUTS))
def test_every_input_records_its_writer(cls):
    _, ctx, widget = _lower(cls, {"channel": "SR:VAL"})
    assert ctx.writers == {id(widget): "SR:VAL"}


@pytest.mark.parametrize("cls", sorted(_CA_INPUTS))
def test_input_without_channel_records_none(cls):
    node, ctx, widget = _lower(cls, {})
    assert ctx.writers == {id(widget): None}
    assert "channel" not in node.qt_props


# caTextEntry ignores its own Qt enabled and has no read-only path of its own.
@pytest.mark.parametrize("cls", sorted(set(_CA_INPUTS) - {"caTextEntry"}))
def test_read_only_input_is_still_recorded(cls):
    node, ctx, widget = _lower(cls, {"channel": "SR:VAL", "enabled": False})
    assert ctx.writers == {id(widget): "SR:VAL"}
    assert node.node_props.get("enabled") is False


# --------------------------------------------------------------------------
# caTextEntry
# --------------------------------------------------------------------------
def test_text_entry_defaults_to_text_input(tmp_path):
    node = _node(tmp_path, _widget("caTextEntry"))
    assert node["type"] == "pv-text-input"
    assert node["props"]["pv"] == "SR:VAL"
    assert node["props"]["format"] == "decimal"
    assert _read_only_reasons(node) == []


@pytest.mark.writes("caTextEntry")
def test_text_entry_on_a_channel_is_writable_and_writes_on_enter(tmp_path):
    """caQtDM's caTextEntry writes only on Return
    (catextentry.cpp:83-94) and puts the channel's text back on focus out (catextentry.cpp:128-131). The spec
    declares ``pv-text-input.writeOnEnter`` and the viewer writes on Enter only and restores the text on focus
    loss, so the entry is writable and states ``writeOnEnter: true``; nothing writes on blur.
    """
    node = _node(tmp_path, _widget("caTextEntry"))
    assert node["type"] == "pv-text-input"
    assert node["props"]["pv"] == "SR:VAL"
    assert node["props"]["writeOnEnter"] is True
    assert node["props"].get("enabled") is not False
    assert "revertOnBlur" not in node["props"]
    assert "hoverLabel" not in node["props"]
    assert not any("read-only" in w or "focus" in w for w in node.get("warnings", []))


def test_text_entry_without_channel_states_no_write_mode(tmp_path):
    node = _node(tmp_path, '<widget class="caTextEntry" name="w">' + _geom(10, 20, 120, 30) + "</widget>")
    assert "writeOnEnter" not in node["props"]


def test_text_entry_without_channel_is_not_made_read_only(tmp_path):
    node = _node(tmp_path, '<widget class="caTextEntry" name="w">' + _geom(10, 20, 120, 30) + "</widget>")
    assert node["props"].get("enabled") is not False
    assert not any("read-only" in w for w in node.get("warnings", []))


@pytest.mark.requirement(2)
@pytest.mark.writes("caTextEntry")
def test_text_entry_with_differing_user_limits_states_them(tmp_path):
    """caTextEntry is a caLineEdit (caQtDM_QtControls/src/catextentry.h:41), a line edit with
    no arrows, whatever its limits.

    caQtDM skips a value outside user limits (caqtdm_lib.cpp:10042-10046, ``if(value > getMaxValue())
    return``); pv-text-input has ``minValue`` / ``maxValue``, so the entry states them and writes.
    """
    body = _widget(
        "caTextEntry", _enum("limitsMode", "caLineEdit", "User"), _dbl("minValue", -2.5), _dbl("maxValue", 7)
    )
    node = _node(tmp_path, body)
    assert node["type"] == "pv-text-input"
    assert node["props"]["pv"] == "SR:VAL"
    assert "enabled" not in node["props"]
    assert (node["props"]["minValue"], node["props"]["maxValue"]) == (-2.5, 7.0)
    assert "limitsFromPV" not in node["props"]
    assert _read_only_reasons(node) == []
    assert _writes_inside(node, -2.5, 7.0)


def test_text_entry_user_mode_with_only_a_maximum_takes_the_minimum_zero(tmp_path):
    """caLineEdit's constructor sets both limits to 0.0 (calineedit.cpp:109-110), and Designer omits a 0:
    a .ui stating only maxValue 10 checks 0..10, so both are stated."""
    body = _widget("caTextEntry", _enum("limitsMode", "caLineEdit", "User"), _dbl("maxValue", 10))
    props = _node(tmp_path, body)["props"]
    assert (props["minValue"], props["maxValue"]) == (0.0, 10.0)
    assert "limitsFromPV" not in props


def test_text_entry_with_equal_user_limits_states_no_limits(tmp_path):
    """Equal limits mean no check in caQtDM and in the spec: nothing is stated."""
    body = _widget("caTextEntry", _enum("limitsMode", "caLineEdit", "User"), _dbl("minValue", 3), _dbl("maxValue", 3))
    node = _node(tmp_path, body)
    assert node["type"] == "pv-text-input"
    assert not {"minValue", "maxValue", "limitsFromPV"} & set(node["props"])


def test_text_entry_user_mode_without_limits_means_no_check(tmp_path):
    """Designer omits the 0/0 defaults: equal limits, so caQtDM checks nothing."""
    node = _node(tmp_path, _widget("caTextEntry", _enum("limitsMode", "caLineEdit", "User")))
    assert node["type"] == "pv-text-input"
    assert not {"minValue", "maxValue", "limitsFromPV"} & set(node["props"])


@pytest.mark.parametrize("mode", [None, "Channel"])
def test_text_entry_channel_limits_state_limits_from_pv(tmp_path, mode):
    """Channel is caLineEdit's default limitsMode (calineedit.cpp:105): caQtDM checks against the channel's
    display limits, so the node states limitsFromPV true and not the .ui's unused minValue/maxValue."""
    extra = () if mode is None else (_enum("limitsMode", "caLineEdit", mode),)
    node = _node(tmp_path, _widget("caTextEntry", *extra, _dbl("minValue", 1), _dbl("maxValue", 9)))
    assert node["type"] == "pv-text-input"
    assert node["props"]["limitsFromPV"] is True
    assert "minValue" not in node["props"] and "maxValue" not in node["props"]


def test_text_entry_lowers_limits_to_qt_props_the_registry_maps():
    lowered, _, _ = _lower("caTextEntry", {"channel": "SR:VAL", "limitsMode": "User", "maxValue": 10.0})
    assert (lowered.qt_props["userMinimum"], lowered.qt_props["userMaximum"]) == (0.0, 10.0)
    assert not {"limitsMode", "minValue", "maxValue"} & set(lowered.dropped_props)


def test_text_entry_user_precision(tmp_path):
    body = _widget("caTextEntry", _enum("precisionMode", "caLineEdit", "User"), _num("precision", 3))
    props = _node(tmp_path, body)["props"]
    assert props["precision"] == 3
    assert props["precisionFromPV"] is False


def test_text_entry_channel_precision_is_left_to_the_channel(tmp_path):
    props = _node(tmp_path, _widget("caTextEntry", _num("precision", 3)))["props"]
    assert "precision" not in props


@pytest.mark.parametrize(
    ("fmt", "expected"),
    [
        ("decimal", "decimal"),
        ("exponential", "exponential"),
        ("engr_notation", "engineering"),
        ("compact", "compact"),
        ("string", "string"),
    ],
)
def test_text_entry_formats(tmp_path, fmt, expected):
    node = _node(tmp_path, _widget("caTextEntry", _enum("formatType", "caLineEdit", fmt)))
    assert node["props"]["format"] == expected
    assert _read_only_reasons(node) == []


# caQtDM reads the text typed into an octal or hexadecimal entry in base 8 / 16
# (caqtdm_lib.cpp:9830-9836 getDoubleValueFromString, strtoul(..., 16 / 8)). The entry states the base and the
# matching format, and stays writable.
@pytest.mark.writes("caTextEntry")
def test_octal_text_entry_states_entry_base_and_format_octal(tmp_path):
    node = _node(tmp_path, _widget("caTextEntry", _enum("formatType", "caLineEdit", "octal")))
    props = node["props"]
    assert node["type"] == "pv-text-input"
    assert (props["entryBase"], props["format"]) == ("octal", "octal")
    assert props.get("enabled") is not False
    assert "hoverLabel" not in props
    assert _read_only_reasons(node) == []
    assert not any("octal" in w for w in node.get("warnings", []))


@pytest.mark.writes("caTextEntry")
def test_hex_text_entry_states_entry_base_and_format_hex(tmp_path):
    node = _node(tmp_path, _widget("caTextEntry", _enum("formatType", "caLineEdit", "hexadecimal")))
    props = node["props"]
    assert (props["entryBase"], props["format"]) == ("hex", "hex")
    assert props.get("enabled") is not False
    assert _read_only_reasons(node) == []


@pytest.mark.parametrize("fmt", ["decimal", "exponential", "engr_notation", "compact", "string"])
def test_text_entry_in_another_format_states_no_entry_base(tmp_path, fmt):
    node = _node(tmp_path, _widget("caTextEntry", _enum("formatType", "caLineEdit", fmt)))
    assert "entryBase" not in node["props"]


def test_text_entry_in_decimal_format_stays_writable(tmp_path):
    node = _node(tmp_path, _widget("caTextEntry", _enum("formatType", "caLineEdit", "decimal")))
    assert node["props"].get("enabled", True) is True
    assert "hoverLabel" not in node["props"]


def test_text_entry_unshowable_format_is_warned_and_dropped(tmp_path):
    node = _node(tmp_path, _widget("caTextEntry", _enum("formatType", "caLineEdit", "sexagesimal")))
    assert "format" not in node["props"]
    assert _read_only_reasons(node) == []
    assert any("sexagesimal" in w for w in node.get("warnings", []))


def test_text_entry_hex_with_user_limits_is_a_writable_hex_line_edit(tmp_path):
    # A hex line edit, not a spinbox, with its user limits stated (caqtdm_lib.cpp:10042-10046).
    # it reads typed text in base 16 and writes; it was read-only while the IR had no entryBase.
    body = _widget(
        "caTextEntry",
        _enum("formatType", "caLineEdit", "hexadecimal"),
        _enum("limitsMode", "caLineEdit", "User"),
        _dbl("minValue", 0),
        _dbl("maxValue", 255),
    )
    node = _node(tmp_path, body)
    assert node["type"] == "pv-text-input"
    assert (node["props"]["format"], node["props"]["entryBase"]) == ("hex", "hex")
    assert node["props"].get("enabled") is not False
    assert (node["props"]["minValue"], node["props"]["maxValue"]) == (0.0, 255.0)
    assert _read_only_reasons(node) == []


def test_text_entry_own_enabled_false_is_ignored(tmp_path):
    node = _node(tmp_path, _widget("caTextEntry", _bool("enabled", False)))
    assert _read_only_reasons(node) == []


def test_text_entry_fitted_font_and_static_colours(tmp_path):
    body = _widget(
        "caTextEntry",
        '<property name="foreground"><color><red>255</red><green>0</green><blue>0</blue></color></property>',
        '<property name="background"><color><red>0</red><green>0</green><blue>255</blue></color></property>',
    )
    props = _node(tmp_path, body)["props"]
    # caTextEntry's colorMode defaults to Default: the colours step shows its fallback colours.
    from pydmconverter.caqtdm.colors import FALLBACK_BACKGROUND, FALLBACK_FOREGROUND

    assert props["foregroundColor"] == FALLBACK_FOREGROUND
    assert props["backgroundColor"] == FALLBACK_BACKGROUND
    assert isinstance(props["fontSize"], int)


# caTextEntry is a caLineEdit (catextentry.cpp:30 ``caTextEntry(...) : caLineEdit(parent)``), so it
# takes caLineEdit's class colours in Static modes (calineedit.cpp:81-82, Qt::gray / black) and draws in its
# monospace face (calineedit.cpp:54-66), refitting the font to the shown text (calineedit.cpp:121-124).
@pytest.mark.parametrize("mode", ["Static", "Alarm_Static"])
def test_static_text_entry_without_colours_takes_the_calineedit_class_colours(tmp_path, mode):
    props = _node(tmp_path, _widget("caTextEntry", _enum("colorMode", "caLineEdit", mode)))["props"]
    assert props["foregroundColor"] == "#000000"
    assert props["backgroundColor"] == "#a0a0a4"


def test_static_text_entry_keeps_the_colours_its_ui_states(tmp_path):
    body = _widget(
        "caTextEntry",
        _enum("colorMode", "caLineEdit", "Static"),
        '<property name="background"><color><red>255</red><green>248</green><blue>220</blue></color></property>',
    )
    props = _node(tmp_path, body)["props"]
    assert props["backgroundColor"] == "#fff8dc"
    assert props["foregroundColor"] == "#000000"


def test_text_entry_font_fits_a_value_in_the_monospace_face(tmp_path):
    from pydmconverter.caqtdm.fonts import fitted_font_px

    # 40x30: the height alone would allow a larger font than "00.00" fits across the width.
    props = _node(tmp_path, _widget("caTextEntry", geom=_geom(0, 0, 40, 30)))["props"]
    assert props["fontSize"] == fitted_font_px(None, 40, 30, "00.00", mono=True)
    assert props["fontSize"] < fitted_font_px(None, 40, 30, None)


# --------------------------------------------------------------------------
# caNumeric / caApplyNumeric / caSpinbox
# --------------------------------------------------------------------------
_NUMERICS = ("caNumeric", "caApplyNumeric", "caSpinbox")


@pytest.mark.parametrize("cls", _NUMERICS)
@pytest.mark.requirement(2, 8)
@pytest.mark.writes("caApplyNumeric", "caNumeric", "caSpinbox")
def test_numeric_user_limits_bound_the_spinbox(tmp_path, cls):
    body = _widget(cls, _enum("limitsMode", cls, "User"), _dbl("minValue", -10), _dbl("maxValue", 20))
    node = _node(tmp_path, body)
    assert node["type"] == "pv-spinbox"
    assert node["props"]["limitsFromPV"] is False
    assert _writes_inside(node, -10.0, 20.0)
    assert (node["props"]["minValue"], node["props"]["maxValue"]) == (-10.0, 20.0)


@pytest.mark.parametrize("cls", _NUMERICS)
def test_numeric_user_limits_are_cut_by_the_digits(tmp_path, cls):
    """A fixed-format numeric's user limits are intersected with what its digits can show."""
    body = _widget(
        cls,
        _bool("fixedFormat", True),
        _enum("limitsMode", cls, "User"),
        _dbl("minValue", -1000),
        _dbl("maxValue", 50),
        _num("integerDigits", 2),
        _num("decimalDigits", 1),
    )
    node = _node(tmp_path, body)
    assert node["props"]["minValue"] == pytest.approx(-99.9)
    assert node["props"]["maxValue"] == 50.0
    assert _writes_inside(node, -1000.0, 50.0)


@pytest.mark.parametrize("cls", _NUMERICS)
@pytest.mark.guards("caNumeric")
def test_numeric_user_limits_outside_the_digits_are_read_only(tmp_path, cls):
    """Write guard: user limits outside the digits of a fixed-format numeric."""
    body = _widget(
        cls,
        _bool("fixedFormat", True),
        _enum("limitsMode", cls, "User"),
        _dbl("minValue", 500),
        _dbl("maxValue", 600),
        _num("integerDigits", 2),
    )
    node = _node(tmp_path, body)
    assert node["props"]["enabled"] is False
    assert node["props"]["hoverLabel"] == inputs.NUMERIC_DIGITS_LABEL


@pytest.mark.parametrize("cls", _NUMERICS)
def test_non_fixed_numeric_user_limits_outside_its_digits_stay_writable(tmp_path, cls):
    """A non-fixed numeric is resized to fit its limits, so they are stated whole."""
    body = _widget(
        cls, _enum("limitsMode", cls, "User"), _dbl("minValue", 500), _dbl("maxValue", 600), _num("integerDigits", 2)
    )
    node = _node(tmp_path, body)
    assert node["props"].get("enabled") is not False
    assert (node["props"]["minValue"], node["props"]["maxValue"]) == (500.0, 600.0)


@pytest.mark.parametrize("cls", _NUMERICS)
@pytest.mark.parametrize(
    ("stated", "limits"),
    [
        ({}, (-100000.0, 100000.0)),
        ({"maxValue": 5}, (-100000.0, 5.0)),
        ({"minValue": -5}, (-5.0, 100000.0)),
        ({"minValue": -5, "maxValue": 5}, (-5.0, 5.0)),
    ],
    ids=["neither", "max-only", "min-only", "both"],
)
@pytest.mark.writes("caApplyNumeric", "caNumeric", "caSpinbox")
def test_numeric_user_limits_default_to_caqtdms_constructor_limits(tmp_path, cls, stated, limits):
    """A user limit the .ui does not state is caQtDM's constructor default, -100000 or 100000
    (canumeric.cpp:39-40, caapplynumeric.cpp:43-44, caspinbox.cpp:41-42), so the input stays a writer."""
    body = _widget(cls, _enum("limitsMode", cls, "User"), *(_dbl(key, value) for key, value in stated.items()))
    node = _node(tmp_path, body)
    props = node["props"]
    assert props.get("enabled") is not False
    assert "hoverLabel" not in props
    assert _read_only_reasons(node) == []
    assert props["limitsFromPV"] is False
    assert (props["minValue"], props["maxValue"]) == limits
    assert _writes_inside(node, *limits)
    assert not hasattr(inputs, "USER_LIMITS_UNSTATED_LABEL")


@pytest.mark.parametrize("cls", _NUMERICS)
def test_numeric_channel_limits_follow_the_channel(tmp_path, cls):
    """Channel mode: the channel's limits, and caQtDM's +-100000 when they are equal (caqtdm_lib.cpp:9608-9615,
    ``maxValue = 100000.0; minValue = -100000.0``). The viewer's spinbox takes the channel's limits when they
    differ, else minValue/maxValue (CarbonWidgets.tsx:1054-1072), so the fallback is stated (the viewer was
    unbounded). The .ui minValue/maxValue (-10/20) are not caQtDM's in this mode.
    """
    node = _node(tmp_path, _widget(cls, _dbl("minValue", -10), _dbl("maxValue", 20)))
    assert node["props"]["limitsFromPV"] is True
    assert (node["props"]["minValue"], node["props"]["maxValue"]) == (-100000.0, 100000.0)
    assert node["props"].get("enabled") is not False


@pytest.mark.parametrize("cls", _NUMERICS)
@pytest.mark.writes("caApplyNumeric", "caNumeric", "caSpinbox")
def test_fixed_format_numeric_states_both_digit_props(tmp_path, cls):
    """A fixedFormat numeric states its .ui digits, and writes: the wheel caps writes at what its digits
    can show itself. The fallback range is cut to the cap."""
    body = _widget(cls, _bool("fixedFormat", True), _num("integerDigits", 3), _num("decimalDigits", 1))
    node = _node(tmp_path, body)
    props = node["props"]
    assert (props["integerDigits"], props["decimalDigits"]) == (3, 1)
    assert props.get("enabled") is not False
    assert (props["minValue"], props["maxValue"]) == (-999.9, 999.9)
    assert _read_only_reasons(node) == []


@pytest.mark.parametrize("cls", _NUMERICS)
def test_fixed_format_numeric_defaults_and_clamps_its_digits(tmp_path, cls):
    """Default 2 / 1; integer digits clamped to 1-18, decimals to 0-(18 - integer digits)."""
    props = _node(tmp_path, _widget(cls, _bool("fixedFormat", True)))["props"]
    assert (props["integerDigits"], props["decimalDigits"]) == (2, 1)
    body = _widget(cls, _bool("fixedFormat", True), _num("integerDigits", 25), _num("decimalDigits", 3))
    props = _node(tmp_path, body)["props"]
    assert (props["integerDigits"], props["decimalDigits"]) == (18, 0)
    body = _widget(cls, _bool("fixedFormat", True), _num("integerDigits", 0), _num("decimalDigits", 20))
    props = _node(tmp_path, body)["props"]
    assert (props["integerDigits"], props["decimalDigits"]) == (1, 17)


@pytest.mark.parametrize("cls", _NUMERICS)
@pytest.mark.writes("caApplyNumeric", "caNumeric", "caSpinbox")
def test_non_fixed_channel_precision_numeric_states_neither_digit_prop(tmp_path, cls):
    """Not fixedFormat, precisionMode Channel: the digits are sized from the channel at connect."""
    body = _widget(cls, _num("integerDigits", 3), _num("decimalDigits", 2))
    props = _node(tmp_path, body)["props"]
    assert "integerDigits" not in props and "decimalDigits" not in props
    assert "maxChannelPrecision" not in props
    assert props.get("enabled") is not False


@pytest.mark.parametrize("cls", _NUMERICS)
def test_max_channel_precision_is_stated_where_the_ui_sets_it(tmp_path, cls):
    props = _node(tmp_path, _widget(cls, _num("maxChannelPrecision", 6)))["props"]
    assert props["maxChannelPrecision"] == 6
    assert "integerDigits" not in props and "decimalDigits" not in props


@pytest.mark.parametrize("cls", _NUMERICS)
@pytest.mark.writes("caApplyNumeric", "caNumeric", "caSpinbox")
def test_non_fixed_user_precision_numeric_states_only_decimal_digits(tmp_path, cls):
    """Not fixedFormat, precisionMode User: decimalDigits (default 1) stated, integerDigits not."""
    body = _widget(cls, _enum("precisionMode", cls, "User"), _num("integerDigits", 4), _num("decimalDigits", 3))
    props = _node(tmp_path, body)["props"]
    assert props["decimalDigits"] == 3
    assert "integerDigits" not in props
    props = _node(tmp_path, _widget(cls, _enum("precisionMode", cls, "User")))["props"]
    assert props["decimalDigits"] == 1


@pytest.mark.parametrize("cls", _NUMERICS)
@pytest.mark.writes("caApplyNumeric", "caNumeric", "caSpinbox")
def test_limit_source_channel_and_user(tmp_path, cls):
    """limitsMode Channel states limitsFromPV (the +-100000 fallback stated); User the .ui limits."""
    props = _node(tmp_path, _widget(cls))["props"]
    assert props["limitsFromPV"] is True
    assert (props["minValue"], props["maxValue"]) == (-100000.0, 100000.0)
    body = _widget(cls, _enum("limitsMode", cls, "User"), _dbl("minValue", -3), _dbl("maxValue", 7))
    props = _node(tmp_path, body)["props"]
    assert props["limitsFromPV"] is False
    assert (props["minValue"], props["maxValue"]) == (-3.0, 7.0)


@pytest.mark.writes("caNumeric")
def test_canumeric_steps_per_digit_and_writes_each_step(tmp_path):
    props = _node(tmp_path, _widget("caNumeric"))["props"]
    assert (props["digitStepping"], props["writeOn"]) == ("per-digit", "step")
    assert props.get("enabled") is not False


@pytest.mark.writes("caSpinbox")
def test_caspinbox_steps_the_selected_digit(tmp_path):
    props = _node(tmp_path, _widget("caSpinbox"))["props"]
    assert props["digitStepping"] == "selected-digit"
    assert props.get("writeOn", "step") == "step"
    assert props.get("enabled") is not False


@pytest.mark.writes("caApplyNumeric")
def test_caapplynumeric_writes_on_apply_without_confirmation(tmp_path):
    """Per-digit wheel, writeOn apply, no screen-requested confirmation and no CONFIRM warning."""
    node = _node(tmp_path, _widget("caApplyNumeric", _bool("buttonVisible", True)))
    props = node["props"]
    assert (props["digitStepping"], props["writeOn"]) == ("per-digit", "apply")
    assert "confirmWrites" not in props
    assert props.get("enabled") is not False
    assert not any("apply button" in w for w in node.get("warnings", []))


@pytest.mark.guards("caApplyNumeric")
def test_caapplynumeric_with_hidden_apply_button_is_read_only(tmp_path):
    """buttonVisible false hides the APPLY button, so caQtDM writes only through a connection to its
    applyValue slot, which is not carried (ND-26): a README write guard whose label names that difference."""
    node = _node(tmp_path, _widget("caApplyNumeric", _bool("buttonVisible", False)))
    props = node["props"]
    assert props["enabled"] is False
    assert props["hoverLabel"] == inputs.APPLY_HIDDEN_LABEL
    assert "applyValue" in props["hoverLabel"] and "never writes" not in props["hoverLabel"]
    (warning,) = _read_only_reasons(node)
    assert "buttonVisible is false" in warning and "applyValue" in warning


@pytest.mark.guards("caApplyNumeric")
def test_caapplynumeric_with_hidden_apply_button_states_no_apply_mode(tmp_path):
    """A hidden apply button takes no click (eapplynumeric.cpp:86-89), so no ``writeOn: apply`` asks the runtime to
    draw one: the widget is caQtDM's button-less digit wheel, still read-only."""
    props = _node(tmp_path, _widget("caApplyNumeric", _bool("buttonVisible", False)))["props"]
    assert "writeOn" not in props
    assert props["digitStepping"] == "per-digit"
    assert props["enabled"] is False


@pytest.mark.parametrize("cls", ["caNumeric", "caSpinbox"])
def test_button_visible_false_on_other_numerics_is_not_a_guard(tmp_path, cls):
    assert _node(tmp_path, _widget(cls, _bool("buttonVisible", False)))["props"].get("enabled") is not False


@pytest.mark.parametrize("cls", _NUMERICS)
@pytest.mark.guards("caNumeric")
def test_numeric_auto_digit_shift_is_read_only(tmp_path, cls):
    """Write guard: with autoDigitShift the step unit follows the value (enumeric.cpp:351-371)."""
    node = _node(tmp_path, _widget(cls, _bool("autoDigitShift", True)))
    assert node["props"]["enabled"] is False
    assert node["props"]["hoverLabel"] == inputs.AUTO_DIGIT_SHIFT_LABEL
    assert _node(tmp_path, _widget(cls, _bool("autoDigitShift", False)))["props"].get("enabled") is not False


def test_numeric_channel_mode_fixed_format_on_a_soft_channel_writes_inside_the_cap(tmp_path):
    """A soft channel has equal limits, so caQtDM's range is the fallback cut to the digits, which is stated."""
    body = _soft_calc() + _soft_input("caNumeric", _bool("fixedFormat", True), _num("integerDigits", 2))
    node = _by_class(tmp_path, body, "pv-spinbox")
    assert node["props"].get("enabled") is not False
    assert (node["props"]["minValue"], node["props"]["maxValue"]) == (-99.9, 99.9)


@pytest.mark.parametrize("cls", _NUMERICS)
def test_numeric_fixed_format_precision(tmp_path, cls):
    props = _node(tmp_path, _widget(cls, _bool("fixedFormat", True), _num("decimalDigits", 3)))["props"]
    assert props["precision"] == 3
    assert props["precisionFromPV"] is False


@pytest.mark.parametrize("cls", _NUMERICS)
def test_numeric_user_precision_mode_carries_decimal_digits(tmp_path, cls):
    """precisionMode User keeps the widget's decimalDigits; caQtDM reads the channel's
    precision only when the format is not fixed and the mode is Channel
    (caqtdm_lib.cpp:9643-9690)."""
    node = _node(tmp_path, _widget(cls, _enum("precisionMode", cls, "User"), _num("decimalDigits", 0)))
    assert node["props"]["precision"] == 0
    assert node["props"]["precisionFromPV"] is False
    assert not any("precisionMode" in w or "decimalDigits" in w for w in node.get("warnings", []))


@pytest.mark.parametrize("cls", _NUMERICS)
def test_numeric_user_precision_mode_without_digits_uses_the_default(tmp_path, cls):
    """ENumeric's default is one decimal digit (enumeric.h:67)."""
    node = _node(tmp_path, _widget(cls, _enum("precisionMode", cls, "User")))
    assert node["props"]["precision"] == 1


@pytest.mark.parametrize("cls", _NUMERICS)
def test_numeric_channel_precision_mode_follows_the_channel(tmp_path, cls):
    node = _node(tmp_path, _widget(cls, _num("decimalDigits", 3)))
    assert "precision" not in node["props"]


@pytest.mark.parametrize("cls", _NUMERICS)
def test_numeric_own_enabled_false_is_read_only(tmp_path, cls):
    node = _node(tmp_path, _widget(cls, _bool("enabled", False)))
    assert node["props"]["enabled"] is False


@pytest.mark.parametrize("cls", ["caNumeric", "caSpinbox", "caApplyNumeric"])
def test_numerics_ask_for_no_confirmation(tmp_path, cls):
    assert "confirmWrites" not in _node(tmp_path, _widget(cls))["props"]


def test_numeric_uncarried_props_are_dropped():
    node, _, _ = _lower("caNumeric", {"channel": "X", "integerDigits": 3, "toolTip": "tip", "colMode": "Static"})
    assert node.dropped_props == ["toolTip"]


# --------------------------------------------------------------------------
# caSlider
# --------------------------------------------------------------------------
@pytest.mark.requirement(2, 8)
@pytest.mark.writes("caSlider")
def test_slider_user_limits(tmp_path):
    body = _widget("caSlider", _enum("limitsMode", "caSlider", "User"), _dbl("minValue", 2), _dbl("maxValue", 8))
    node = _node(tmp_path, body)
    assert node["type"] == "pv-slider"
    assert _writes_inside(node, 2.0, 8.0, "min", "max")
    assert (node["props"]["min"], node["props"]["max"]) == (2.0, 8.0)


def test_slider_both_side_modes_user(tmp_path):
    body = _widget(
        "caSlider",
        _enum("lowLimitMode", "caSlider", "User"),
        _enum("highLimitMode", "caSlider", "User"),
        _dbl("minValue", -1),
        _dbl("maxValue", 1),
    )
    node = _node(tmp_path, body)
    assert _writes_inside(node, -1.0, 1.0, "min", "max")
    assert "enabled" not in node["props"]


@pytest.mark.writes("caSlider")
def test_slider_channel_limits_state_their_own_range_as_the_fallback(tmp_path):
    """With equal channel display limits caQtDM keeps the slider's own range (caqtdm_lib.cpp:5791-5798, here
    2..8). pv-slider's ``minSource`` / ``maxSource`` ``channel`` take the channel's limits when they differ,
    else the stated min/max: the slider states both and writes."""
    node = _node(tmp_path, _widget("caSlider", _dbl("minValue", 2), _dbl("maxValue", 8)))
    props = node["props"]
    assert (props["min"], props["max"]) == (2.0, 8.0)
    assert (props["minSource"], props["maxSource"]) == ("channel", "channel")
    assert "enabled" not in props
    assert _read_only_reasons(node) == []


def test_slider_channel_channel_without_a_range_falls_back_to_the_constructor_range(tmp_path):
    """No limitsMode, no minValue/maxValue: both sides Channel, own range caSlider's -50..50
    (caslider.cpp:117-118), stated so the viewer falls back to it and not to 0..100."""
    body = _widget(
        "caSlider", _enum("lowLimitMode", "caSlider", "Channel"), _enum("highLimitMode", "caSlider", "Channel")
    )
    props = _node(tmp_path, body)["props"]
    assert (props["min"], props["max"]) == (-50.0, 50.0)
    assert (props["minSource"], props["maxSource"]) == ("channel", "channel")
    assert "enabled" not in props


@pytest.mark.parametrize(("ui", "step"), [((), 1.0), ((0.01,), 0.01), ((0.5,), 0.5), ((1.0,), 1.0), ((5,), 5.0)])
@pytest.mark.writes("caSlider")
def test_every_caslider_states_its_increment(tmp_path, ui, step):
    """Every caSlider states increment, 1 where the .ui omits incrementValue (caslider.cpp:115),
    and writes: the digit-step read-only path is gone."""
    props = [_dbl("incrementValue", value) for value in ui]
    node = _node(tmp_path, _widget("caSlider", _enum("limitsMode", "caSlider", "User"), *props))
    assert node["props"]["increment"] == step
    assert node["props"].get("enabled") is not False
    assert _read_only_reasons(node) == []
    lowered, _, _ = _lower("caSlider", {"channel": "SR:VAL", "limitsMode": "User", "incrementValue": step})
    assert "incrementValue" not in lowered.dropped_props


@pytest.mark.parametrize("step", [0, -1])
def test_slider_increment_not_above_zero_is_read_only(tmp_path, step):
    """pv-slider's increment is above 0; a caSlider step of 0 or less has no IR form, so it fails closed."""
    node = _node(tmp_path, _widget("caSlider", _dbl("incrementValue", step)))
    assert "increment" not in node["props"]
    assert node["props"]["enabled"] is False


_SOURCE = {"User": "stated", "Channel": "channel"}


@pytest.mark.parametrize(("low", "high"), [("User", "Channel"), ("Channel", "User")])
@pytest.mark.requirement(8)
@pytest.mark.writes("caSlider")
def test_slider_mixed_modes_state_a_source_per_side(tmp_path, low, high):
    """Each side takes its own mode (caslider.h lowLimitMode/highLimitMode): pv-slider states the source
    per side, so a mixed slider writes."""
    body = _widget(
        "caSlider",
        _enum("lowLimitMode", "caSlider", low),
        _enum("highLimitMode", "caSlider", high),
        _dbl("minValue", 2),
        _dbl("maxValue", 8),
    )
    node = _node(tmp_path, body)
    props = node["props"]
    assert "enabled" not in props
    assert (props["minSource"], props["maxSource"]) == (_SOURCE[low], _SOURCE[high])
    assert (props["min"], props["max"]) == (2.0, 8.0)


def test_slider_side_mode_overrides_legacy_fallback(tmp_path):
    body = _widget(
        "caSlider",
        _enum("limitsMode", "caSlider", "User"),
        _enum("highLimitMode", "caSlider", "Channel"),
        _dbl("minValue", 2),
        _dbl("maxValue", 8),
    )
    props = _node(tmp_path, body)["props"]
    assert (props["minSource"], props["maxSource"]) == ("stated", "channel")
    assert "enabled" not in props


def test_slider_user_limits_state_both_sources(tmp_path):
    body = _widget("caSlider", _enum("limitsMode", "caSlider", "User"), _dbl("maxValue", 8))
    props = _node(tmp_path, body)["props"]
    assert (props["minSource"], props["maxSource"]) == ("stated", "stated")
    assert (props["min"], props["max"]) == (-50.0, 8.0)


@pytest.mark.parametrize(("direction", "orientation"), [("Up", "vertical"), ("Right", "horizontal")])
def test_slider_orientation(tmp_path, direction, orientation):
    node = _node(tmp_path, _widget("caSlider", _enum("direction", "caSlider", direction)))
    assert str(node["props"]["orientation"]).lower() == orientation


def test_slider_inverted_direction_is_warned(tmp_path):
    node = _node(tmp_path, _widget("caSlider", _enum("direction", "caSlider", "Down")))
    assert str(node["props"]["orientation"]).lower() == "vertical"
    assert any("Down" in w for w in node.get("warnings", []))


def test_slider_own_enabled_false_is_read_only(tmp_path):
    assert _node(tmp_path, _widget("caSlider", _bool("enabled", False)))["props"]["enabled"] is False


def test_slider_shows_no_scale_or_value_by_default(tmp_path):
    """NoScale and no value text by default (caslider.cpp:125, 149): nothing stated, the spec defaults."""
    p = _node(tmp_path, _widget("caSlider"))["props"]
    assert not {"showValue", "scalePosition", "valueColor", "format", "precision"} & set(p)


@pytest.mark.parametrize(("position", "placed"), [("LeadingScale", "leading"), ("TrailingScale", "trailing")])
def test_slider_scale_position(tmp_path, position, placed):
    node = _node(tmp_path, _widget("caSlider", _enum("scalePosition", "QwtSlider::ScalePosition", position)))
    assert node["props"]["scalePosition"] == placed
    assert "showValue" not in node["props"]
    assert not any("scale" in w for w in node.get("warnings", []))


def test_slider_value_text_takes_caqtdm_colour_and_format(tmp_path):
    """paintValue (caslider.cpp:813-820) in scaleValueColor (black by default, :141), formatted by setFormat
    (:903-931); precisionMode Channel leaves the channel's precision."""
    scale = _enum("scalePosition", "QwtSlider::ScalePosition", "TrailingScale")
    p = _node(tmp_path, _widget("caSlider", scale, _bool("scaleValueEnabled", True)))["props"]
    assert (p["showValue"], p["valueColor"], p["format"]) == (True, "#000000", "decimal")
    assert "precision" not in p
    user = (
        scale,
        _bool("scaleValueEnabled", True),
        _enum("formatType", "caSlider", "engr_notation"),
        _enum("precisionMode", "caSlider", "User"),
        '<property name="precision"><number>3</number></property>',
        '<property name="scaleValueColor"><color><red>255</red><green>0</green><blue>0</blue></color></property>',
    )
    p = _node(tmp_path, _widget("caSlider", *user))["props"]
    assert (p["format"], p["precision"], p["precisionFromPV"], p["valueColor"]) == ("exponential", 3, False, "#ff0000")


def test_slider_truncated_value_has_no_digits(tmp_path):
    props = (
        _enum("scalePosition", "QwtSlider::ScalePosition", "LeadingScale"),
        _bool("scaleValueEnabled", True),
        _enum("formatType", "caSlider", "truncated"),
    )
    p = _node(tmp_path, _widget("caSlider", *props))["props"]
    assert (p["format"], p["precision"], p["precisionFromPV"]) == ("decimal", 0, False)


def test_slider_value_needs_a_scale(tmp_path):
    node = _node(tmp_path, _widget("caSlider", _bool("scaleValueEnabled", True)))
    assert "showValue" not in node["props"]


# --------------------------------------------------------------------------
# caMenu / caChoice
# --------------------------------------------------------------------------
@pytest.mark.writes("caMenu")
def test_menu_is_enum_combobox(tmp_path):
    node = _node(tmp_path, _widget("caMenu"))
    assert node["type"] == "pv-enum-combobox"
    assert node["props"]["pv"] == "SR:VAL"
    assert "enabled" not in node["props"]


@pytest.mark.requirement(8)
@pytest.mark.writes("caMenu")
def test_menu_with_mask_channel_states_offered_states_channel(tmp_path):
    """A channelMask offers only the states whose bit is set (camenu.h channelMask): the node states it as
    offeredStatesChannel and writes."""
    node = _node(tmp_path, _widget("caMenu", _str("channelMask", "SR:MASK")))
    assert node["props"]["offeredStatesChannel"] == "SR:MASK"
    assert "enabled" not in node["props"]
    assert _read_only_reasons(node) == []


def test_menu_without_mask_states_no_offered_states_channel(tmp_path):
    assert "offeredStatesChannel" not in _node(tmp_path, _widget("caMenu"))["props"]


def test_menu_mask_on_a_soft_channel_is_its_local_channel(tmp_path):
    body = _soft_calc("myMask") + _widget("caMenu", _str("channelMask", "myMask"))
    node = _by_class(tmp_path, body, "pv-enum-combobox")
    assert node["props"]["offeredStatesChannel"] == "loc://myMask"


def test_menu_mask_with_a_macro_is_normalised(tmp_path):
    node = _node(tmp_path, _widget("caMenu", _str("channelMask", "$(P)MASK")))
    assert node["props"]["offeredStatesChannel"] == "${P}MASK"


@pytest.mark.parametrize(("mask", "expected"), [("ca://SR:MASK", "SR:MASK"), ("pva://SR:MASK", "pva://SR:MASK")])
def test_menu_mask_protocol_is_handled_like_the_channel(tmp_path, mask, expected):
    """ca:// is stripped and pva:// kept, as for ``pv`` (channels.keep_pv_access)."""
    node = _node(tmp_path, _widget("caMenu", _str("channelMask", mask)))
    assert node["props"]["offeredStatesChannel"] == expected


@pytest.mark.writes("caChoice")
def test_choice_is_button_radio_group(tmp_path):
    # Column is horizontal: caQtDM lays its buttons side by side (caQtDM_QtControls/src/cachoice.cpp:173-174 ``addWidget(temp, 0, i)``).
    node = _node(tmp_path, _widget("caChoice", _enum("stackingMode", "caChoice", "Column")))
    assert node["type"] == "pv-radio-group"
    assert node["props"]["variant"] == "buttons"
    assert str(node["props"]["orientation"]).lower() == "horizontal"
    assert "enabled" not in node["props"]


def test_choice_with_default_bits_writes(tmp_path):
    node = _node(tmp_path, _widget("caChoice", _num("startBit", 0), _num("endBit", 15)))
    assert "enabled" not in node["props"]
    assert (node["props"]["firstState"], node["props"]["lastState"]) == (0, 15)


def test_choice_without_bits_states_the_default_range(tmp_path):
    props = _node(tmp_path, _widget("caChoice"))["props"]
    assert (props["firstState"], props["lastState"]) == (0, 15)


@pytest.mark.parametrize(
    ("bits", "states"),
    [
        ((2, 15), (2, 15)),
        ((0, 3), (0, 3)),
        ((0, 1), (0, 1)),
        ((1, 20), (0, 15)),  # endBit 20 makes 20 states: setEndBit resets to 0..15
        ((0, 20), (0, 15)),
        ((20, 25), (0, 15)),  # startBit 20 > endBit 15 resets to 0..0, then endBit 25 makes 26 states
        ((5, 3), (0, 0)),  # startBit 5 leaves 5..15, endBit 3 then leaves no state: reset to 0..0
    ],
)
@pytest.mark.writes("caChoice")
def test_choice_states_its_bit_range_as_caqtdm_setters_leave_it(tmp_path, bits, states):
    """caQtDM creates buttons only for states startBit..endBit (caQtDM_QtControls/src/cachoice.cpp:130-131
    ``if((i + thisStartBit) > thisEndBit) break``). Each setter stores its bit, then resets the range to 0..0
    when it holds no state and to 0..15 when it holds more than 16 (cachoice.cpp:454-478), applied in .ui
    property order from 0..15. The node states the result as firstState/lastState and writes.
    """
    node = _node(tmp_path, _widget("caChoice", _num("startBit", bits[0]), _num("endBit", bits[1])))
    assert node["type"] == "pv-radio-group"
    assert node["props"]["pv"] == "SR:VAL"
    assert "enabled" not in node["props"]
    assert (node["props"]["firstState"], node["props"]["lastState"]) == states
    assert isinstance(node["props"]["firstState"], int) and isinstance(node["props"]["lastState"], int)
    assert _read_only_reasons(node) == []


def test_choice_bits_replay_in_ui_order(tmp_path):
    """The setters run in .ui property order (cachoice.cpp:454-478): endBit 3 first leaves 0..3, then
    startBit 5 leaves no state (5..3), reset to 0..0; endBit 25 first resets to 0..15, then startBit 20
    leaves none (20..15), reset to 0..0 -- where startBit 20 then endBit 25 ends at 0..15."""
    node = _node(tmp_path, _widget("caChoice", _num("endBit", 3), _num("startBit", 5)))
    assert (node["props"]["firstState"], node["props"]["lastState"]) == (0, 0)
    node = _node(tmp_path, _widget("caChoice", _num("endBit", 25), _num("startBit", 20)))
    assert (node["props"]["firstState"], node["props"]["lastState"]) == (0, 0)
    node = _node(tmp_path, _widget("caChoice", _num("endBit", 9), _num("startBit", 4)))
    assert (node["props"]["firstState"], node["props"]["lastState"]) == (4, 9)


def test_choice_unsupported_stacking_is_warned(tmp_path):
    node = _node(tmp_path, _widget("caChoice", _enum("stackingMode", "caChoice", "RowColumn")))
    assert any("RowColumn" in w for w in node.get("warnings", []))


@pytest.mark.parametrize("cls", ["caMenu", "caChoice"])
def test_enum_inputs_own_enabled_false_is_read_only(tmp_path, cls):
    assert _node(tmp_path, _widget(cls, _bool("enabled", False)))["props"]["enabled"] is False


# --------------------------------------------------------------------------
# caSlider default direction
# --------------------------------------------------------------------------
def test_slider_without_direction_is_vertical(tmp_path):
    """A caSlider with no ``direction`` runs Up, i.e. vertically.

    The caSlider constructor sets ``thisDirection = Up`` (caQtDM_QtControls/src/caslider.cpp:116) and
    Designer omits the default, so an absent ``direction`` is Up.
    """
    node = _node(tmp_path, _widget("caSlider"))
    assert str(node["props"]["orientation"]).lower() == "vertical"
    assert not any("direction" in w for w in node.get("warnings", []))


# --------------------------------------------------------------------------
# caChoice stacking and font
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("stacking", "orientation"),
    [(None, "vertical"), ("Row", "vertical"), ("RowInverse", "vertical"), ("Column", "horizontal")],
)
def test_choice_stacking_follows_caqtdm_grid(tmp_path, stacking, orientation):
    """``Row`` (the constructor default, cachoice.cpp:74) puts each button in its own grid
    row (cachoice.cpp:169-170 ``addWidget(temp, i, 0)``): a vertical stack. ``RowInverse`` is the same
    stack reversed (cachoice.cpp:171-172); ``Column`` puts every button in row 0 (cachoice.cpp:173-174):
    side by side."""
    props = () if stacking is None else (_enum("stackingMode", "caChoice", stacking),)
    node = _node(tmp_path, _widget("caChoice", *props))
    assert str(node["props"]["orientation"]).lower() == orientation


def test_choice_row_inverse_reverses_the_items(tmp_path):
    """cachoice.cpp:171-172: RowInverse is the vertical stack with the last state at the top."""
    node = _node(tmp_path, _widget("caChoice", _enum("stackingMode", "caChoice", "RowInverse")))
    assert node["props"]["itemsReversed"] is True
    assert str(node["props"]["orientation"]).lower() == "vertical"
    assert not any("RowInverse" in w for w in node.get("warnings", []))
    assert "itemsReversed" not in _node(tmp_path, _widget("caChoice"))["props"]


def test_menu_label_display_is_the_label_item(tmp_path):
    """camenu.cpp:191-215: labelDisplay shows the channel name before its first ":" as a fixed first item."""
    body = _widget("caMenu", _bool("labelDisplay", True), name="m").replace("SR:VAL", "$(P)DEV:MODE:SET")
    node = _node(tmp_path, body)
    assert node["props"]["labelItem"] == "${P}DEV"
    assert "labelItem" not in _node(tmp_path, _widget("caMenu"))["props"]


def test_menu_label_display_without_a_colon_is_an_empty_item(tmp_path):
    body = _widget("caMenu", _bool("labelDisplay", True)).replace("SR:VAL", "MODE")
    assert _node(tmp_path, body)["props"]["labelItem"] == ""


def test_choice_row_column_is_vertical_and_warned(tmp_path):
    """RowColumn fills columns of ceil(sqrt(n)) rows ("preferentially vertical", cachoice.cpp:106-107,
    176-181); the radio group has no grid, so it is stacked vertically and warned."""
    node = _node(tmp_path, _widget("caChoice", _enum("stackingMode", "caChoice", "RowColumn")))
    assert str(node["props"]["orientation"]).lower() == "vertical"
    assert any("RowColumn" in w for w in node.get("warnings", []))


def _choice_font(tmp_path, w, h, *props):
    node = _node(tmp_path, _widget("caChoice", *props, geom=_geom(10, 20, w, h)))
    return node["props"]["fontSize"]


@pytest.mark.parametrize(("w", "h"), [(131, 116), (166, 166), (71, 71), (56, 36)])
def test_choice_font_fits_one_button_cell_not_the_box(tmp_path, w, h):
    """Each caChoice button is its own EPushButton that fits its font to its own cell
    (cachoice.cpp:139-143 ``setFontScaleMode``), not to the whole widget. The MAIN screen's 131x116 box
    got fontSize 95 and showed a clipped "It"; the per-button estimate is far smaller and leaves room
    for a state name across the cell width."""
    size = _choice_font(tmp_path, w, h)
    # Default Row stacking, at least two buttons share the height (spacing 2, cachoice.cpp:70).
    cell_h = (h - 2) / 2
    assert size <= math.floor((cell_h - 2) / 1.2)
    # A state name of the nominal length fits across the button. (measured with the
    # nominal label's own advance, not a flat 0.6 em per character.)
    assert size * text_em(inputs.CHOICE_LABEL) <= w - 4
    assert size >= 5


def test_choice_font_column_divides_the_width(tmp_path):
    """Column stacking: the buttons share the width (thin 136x21 boxes on the MAIN stylesheet page)."""
    size = _choice_font(tmp_path, 136, 21, _enum("stackingMode", "caChoice", "Column"))
    cell_w = (136 - 2) / 2
    # The nominal label's own advance, not a flat 0.6 em per character.
    assert size * text_em(inputs.CHOICE_LABEL) <= cell_w - 4
    assert size <= math.floor((21 - 2) / 1.2)


def test_choice_font_is_fitted_for_two_buttons_whatever_the_bit_range(tmp_path):
    """caQtDM draws one button per enum string in the range (cachoice.cpp:126-133), a count known only at run
    time, and refits each button's font to its own size (cachoice.cpp:139-147). The start size is the two-button
    cell's and the viewer shrinks it (fitText): same-size buttons get one text size (CameraExpert's 0..4 and
    0..2 choices drew 8 and 14 px where their two buttons were alike)."""
    two = _choice_font(tmp_path, 160, 92)
    assert _choice_font(tmp_path, 160, 92, _num("startBit", 0), _num("endBit", 4)) == two
    assert _choice_font(tmp_path, 160, 92, _num("startBit", 1), _num("endBit", 3)) == two
    assert two <= math.floor(((92 - 2) / 2 - 2) / 1.2)


def test_choice_font_of_a_one_state_range_fills_the_box(tmp_path):
    one = _choice_font(tmp_path, 160, 46, _num("startBit", 2), _num("endBit", 2))
    assert one > _choice_font(tmp_path, 160, 46)


def test_choice_font_mode_none_keeps_designer_font(tmp_path):
    body = _widget(
        "caChoice",
        _enum("fontScaleMode", "EPushButton", "None"),
        '<property name="font"><font><pointsize>12</pointsize></font></property>',
        geom=_geom(10, 20, 166, 166),
    )
    node = _node(tmp_path, body)
    assert node["props"].get("fontSize") == 16


# --------------------------------------------------------------------------
# Plain Qt QCheckBox / QRadioButton / QListWidget
# --------------------------------------------------------------------------
def _qt(cls: str, inner: str, name: str = "q", geom: str = _geom(10, 20, 102, 22)) -> str:
    return f'<widget class="{cls}" name="{name}">{geom}{inner}</widget>'


def test_qcheckbox_becomes_unconnected_checkbox(tmp_path):
    """A plain QCheckBox (checkBox_3 on the caQtDM tests screen) is the closest IR node,
    a ``pv-checkbox`` with its text and no channel, not an "Unknown widget" placeholder. Its checked
    state is warned as not carried. A click steps the box's own mark and writes nothing, as Qt does,
    so the warning does not say the toggling is lost."""
    node = _node(tmp_path, _qt("QCheckBox", _str("text", "show") + _bool("checked", True)))
    assert node["type"] == "pv-checkbox"
    assert node["props"]["label"] == "show"
    assert "pv" not in node["props"]
    warnings = [w for w in node.get("warnings", []) if "QCheckBox" in w]
    assert warnings == [
        "q: plain QCheckBox has no channel; shown as a check box whose click steps its own mark and "
        "writes nothing; its checked state is not carried"
    ]
    # Qt fills the indicator box with palette Base, white in Qt's default palette.
    assert node["props"]["backgroundColor"] == "#ffffff"


def test_qradiobutton_becomes_one_item_radio_group(tmp_path):
    """A plain QRadioButton becomes a ``pv-radio-group`` with its text as the single item,
    no channel; its checked state and exclusive group are warned as not carried."""
    node = _node(tmp_path, _qt("QRadioButton", _str("text", "mode A")))
    assert node["type"] == "pv-radio-group"
    assert node["props"]["items"] == ["mode A"]
    assert node["props"].get("itemsFromPV") is False
    assert "pv" not in node["props"]
    assert any("QRadioButton" in w for w in node.get("warnings", []))


def test_qlistwidget_items_shown_as_text(tmp_path):
    """QListWidget has no IR list node, so its items are shown one per line in a
    ``text-label`` and the warning names what is lost (selection, scrolling)."""
    items = "".join(f'<item><property name="text"><string>{t}</string></property></item>' for t in ("one", "two"))
    node = _node(tmp_path, _qt("QListWidget", items, geom=_geom(10, 20, 120, 60)))
    assert node["type"] == "text-label"
    assert node["props"]["text"] == "one\ntwo"
    assert any("QListWidget" in w and "selection" in w for w in node.get("warnings", []))


def test_qt_inputs_are_not_writers():
    for cls in _QT_INPUTS:
        _, ctx, _ = _lower(cls, {"text": "x"})
        assert ctx.writers == {}


# --------------------------------------------------------------------------
# caSlider default limits
# --------------------------------------------------------------------------
@pytest.mark.writes("caSlider")
def test_slider_user_mode_without_limits_takes_caqtdm_default_range(tmp_path):
    """tests.ui caslider (w-549) has limitsMode User and no minValue/maxValue. The caSlider
    constructor's limits are -50 / 50 (caQtDM_QtControls/src/caslider.cpp:117-118) and Designer omits
    them, so the slider is writable over -50..50, not read-only.
    """
    node = _node(tmp_path, _widget("caSlider", _enum("limitsMode", "caSlider::SourceMode", "User")))
    assert node["type"] == "pv-slider"
    assert "enabled" not in node["props"]
    assert (node["props"]["min"], node["props"]["max"]) == (-50.0, 50.0)


def test_slider_user_mode_with_one_limit_defaults_the_other(tmp_path):
    body = _widget("caSlider", _enum("limitsMode", "caSlider::SourceMode", "User"), _dbl("maxValue", 80))
    node = _node(tmp_path, body)
    assert (node["props"]["min"], node["props"]["max"]) == (-50.0, 80.0)
    assert "enabled" not in node["props"]


# --------------------------------------------------------------------------
# caMenu and caChoice default colours, caChoice bordercolor
# --------------------------------------------------------------------------
def test_static_menu_without_colours_gets_caqtdm_light_grey(tmp_path):
    """object_quad caMenu_0 (colorMode Static, no colours) is (230,230,230) with black text
    (caQtDM_QtControls/src/camenu.cpp:64-65), not transparent.
    """
    node = _node(tmp_path, _widget("caMenu", _enum("colorMode", "caMenu", "Static")))
    assert node["props"]["backgroundColor"] == "#e6e6e6"
    assert node["props"]["foregroundColor"] == "#000000"


def test_static_choice_without_colours_gets_caqtdm_defaults(tmp_path):
    """caChoice's constructor colours are (155,255,255) on black (cachoice.cpp:78-79)."""
    node = _node(tmp_path, _widget("caChoice", _enum("colorMode", "caChoice::colMode", "Static")))
    assert node["props"]["backgroundColor"] == "#9bffff"
    assert node["props"]["foregroundColor"] == "#000000"


def test_static_choice_authored_background_wins(tmp_path):
    body = _widget(
        "caChoice",
        _enum("colorMode", "caChoice::colMode", "Static"),
        '<property name="background"><color><red>255</red><green>0</green><blue>0</blue></color></property>',
    )
    node = _node(tmp_path, body)
    assert node["props"]["backgroundColor"] == "#ff0000"
    assert node["props"]["foregroundColor"] == "#000000"


def test_choice_bordercolor_is_the_button_border_outside_default_mode(tmp_path):
    """caChoice draws ``bordercolor`` on every button only outside Default mode (cachoice.cpp:231-247
    returns early for Default; 276-285): the node states it as ``buttonBorderColor``, and nothing warns."""
    border = '<property name="bordercolor"><color><red>255</red><green>0</green><blue>0</blue></color></property>'
    static = _node(tmp_path, _widget("caChoice", _enum("colorMode", "caChoice::colMode", "Static"), border))
    assert static["props"]["buttonBorderColor"] == "#ff0000"
    assert not any("bordercolor" in w for w in static.get("warnings", []))
    default = _node(tmp_path, _widget("caChoice", _enum("colorMode", "caChoice::colMode", "Default"), border))
    assert "buttonBorderColor" not in default["props"]
    assert not any("bordercolor" in w for w in default.get("warnings", []))


def test_choice_without_bordercolor_takes_the_class_border_outside_default_mode(tmp_path):
    """cachoice.cpp:81: the border a Static caChoice draws when the .ui states none is (0,0,176)."""
    static = _node(tmp_path, _widget("caChoice", _enum("colorMode", "caChoice::colMode", "Static")))
    assert static["props"]["buttonBorderColor"] == "#0000b0"
    assert "buttonBorderColor" not in _node(tmp_path, _widget("caChoice"))["props"]


@pytest.mark.parametrize(
    ("mode", "fits"),
    [(None, True), ("WidthAndHeight", True), ("Height", False), ("None", False)],
)
def test_choice_fits_text_for_width_and_height(tmp_path, mode, fits):
    """Each caChoice button refits its label (cachoice.cpp:83 WidthAndHeight); the height-fitted
    estimate stays the start fontSize."""
    props = [_enum("fontScaleMode", "EPushButton", mode)] if mode is not None else []
    node = _node(tmp_path, _widget("caChoice", *props, geom=_geom(0, 0, 120, 60)))
    assert node["props"].get("fitText", False) is fits
    if mode != "None":
        assert isinstance(node["props"]["fontSize"], (int, float))


@pytest.mark.parametrize(
    ("mode", "fits"),
    [(None, True), ("WidthAndHeight", True), ("Height", False), ("None", False)],
)
def test_text_entry_fits_text_for_width_and_height(tmp_path, mode, fits):
    """A caTextEntry (calineedit.cpp:119 WidthAndHeight by default) states fitText unless
    its fontScaleMode is Height or None."""
    props = [_enum("fontScaleMode", "caLineEdit", mode)] if mode is not None else []
    node = _node(tmp_path, _widget("caTextEntry", *props))
    assert node["props"].get("fitText", False) is fits


# --------------------------------------------------------------------------
# Slider fallback range, text-entry soft channels, caChoice font
# --------------------------------------------------------------------------
def _soft_calc(variable: str = "mySoft1") -> str:
    """A caCalc declaring a soft variable with no operands: a local channel (softpv)."""
    return f'<widget class="caCalc" name="calc">{_geom(0, 0, 0, 0)}{_str("variable", variable)}</widget>'


def _soft_input(cls: str, *props: str, name: str = "w") -> str:
    return f'<widget class="{cls}" name="{name}">{_geom(10, 20, 56, 241)}{_str("channel", "mySoft1")}{"".join(props)}</widget>'


def _by_class(tmp_path: Path, body: str, cls: str) -> dict:
    wire = to_wire_dict(caqtdm_file_to_ir(_write(tmp_path, body)))
    assert validate_screen_json(wire) == []
    (node,) = [child for child in wire["root"]["children"] if child.get("type") == cls]
    return node


@pytest.mark.requirement(2, 8)
@pytest.mark.writes("caSlider")
def test_slider_on_a_soft_channel_keeps_caqtdm_default_range(tmp_path):
    """caslider_4, w-474 on soft mySoft1: caQtDM takes a channel limit only when the channel's
    display limits differ (caQtDM_Lib/src/caqtdm_lib.cpp:5792 "when limits are the same, do nothing");
    a soft channel states none, so the slider keeps its constructor range -50..50
    (caQtDM_QtControls/src/caslider.cpp:117-118). The node must span -50..50, not the viewer's 0..100."""
    node = _by_class(tmp_path, _soft_calc() + _soft_input("caSlider"), "pv-slider")
    assert node["props"]["pv"].startswith("loc://mySoft1")
    assert (node["props"]["min"], node["props"]["max"]) == (-50.0, 50.0)
    assert (node["props"]["minSource"], node["props"]["maxSource"]) == ("stated", "stated")
    assert _writes_inside(node, -50.0, 50.0, "min", "max")
    assert "enabled" not in node["props"]
    assert not any("display limits are equal" in w for w in node.get("warnings", []))


def test_slider_on_a_soft_channel_keeps_its_ui_range(tmp_path):
    """Channel mode on a soft channel: the .ui minValue/maxValue are the slider's own range
    (caslider.h Q_PROPERTY minValue/maxValue), kept because the soft limits are equal (lib:5792)."""
    body = _soft_calc() + _soft_input("caSlider", _dbl("minValue", 3), _dbl("maxValue", 9))
    node = _by_class(tmp_path, body, "pv-slider")
    assert (node["props"]["min"], node["props"]["max"]) == (3.0, 9.0)


@pytest.mark.parametrize(("low", "high"), [("User", "Channel"), ("Channel", "User")])
def test_slider_mixed_modes_on_a_soft_channel_write_inside_own_range(tmp_path, low, high):
    """On a soft channel both sides keep the slider's own limit (lib:5792-5797 sets nothing when the
    limits are equal), so a mixed pair is fully known: writable inside it."""
    body = _soft_calc() + _soft_input(
        "caSlider", _enum("lowLimitMode", "caSlider", low), _enum("highLimitMode", "caSlider", high)
    )
    node = _by_class(tmp_path, body, "pv-slider")
    assert "enabled" not in node["props"]
    assert (node["props"]["min"], node["props"]["max"]) == (-50.0, 50.0)
    assert (node["props"]["minSource"], node["props"]["maxSource"]) == ("stated", "stated")


def test_slider_on_a_control_system_channel_states_the_fallback_range(tmp_path):
    """On a control-system channel the limits are known only at run time; when they are equal caQtDM keeps
    -50..50 (lib:5792). pv-slider's ``channel`` sources take the channel's limits when they differ and the
    stated min/max otherwise, so the fallback is stated and nothing is warned."""
    node = _node(tmp_path, _widget("caSlider"))
    props = node["props"]
    assert (props["min"], props["max"]) == (-50.0, 50.0)
    assert (props["minSource"], props["maxSource"]) == ("channel", "channel")
    assert not any("own range" in w for w in node.get("warnings", []))


@pytest.mark.writes("caTextEntry")
def test_text_entry_with_user_limits_on_a_soft_channel_writes(tmp_path):
    """caQtDM sets a soft channel's value without the limit check (caqtdm_lib.cpp:10033 ``if(kPtr->soft)``
    precedes the caTextEntry bounds test at 10042), so the converted entry writes no more than caQtDM."""
    body = _soft_calc() + _soft_input(
        "caTextEntry", _enum("limitsMode", "caLineEdit", "User"), _dbl("minValue", 0), _dbl("maxValue", 10)
    )
    node = _by_class(tmp_path, body, "pv-text-input")
    assert _read_only_reasons(node) == []
    assert not {"minValue", "maxValue", "limitsFromPV"} & set(node["props"])


@pytest.mark.parametrize(
    ("w", "h", "stacking"),
    [(56, 36, "Row"), (136, 21, "Column")],
)
def test_choice_font_fills_a_two_state_button_readably(tmp_path, w, h, stacking):
    """MAIN's cachoice (w-429, 56x36, endBit 1) and the horizontal cachoice_3/4/7/8/9/23
    (136x21) showed 8-9 px text. Each EPushButton fits its font to its own cell with no top/bottom border
    (caQtDM_QtControls/src/cachoice.cpp:145-148), and the two-state "Off"/"On" fills about 11-12 px.
    The estimate measures a nominal state name of average advance, not of the widest letter."""
    size = _choice_font(
        tmp_path, w, h, _num("startBit", 0), _num("endBit", 1), _enum("stackingMode", "caChoice", stacking)
    )
    assert size >= 11
    assert size > FLOOR_FONT_PX
    cell_h = (h - 2) / 2 if stacking == "Row" else h
    assert size <= math.floor((cell_h - 2) / 1.2)


# --------------------------------------------------------------------------
# Each read-only input says why where the operator sees it
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("cls", "props", "label"),
    [
        (
            "caSlider",
            (_dbl("minValue", 0), _dbl("maxValue", 100), _dbl("incrementValue", 0)),
            "Read-only: caQtDM steps by 0; the Screen IR slider steps only by more than 0",
        ),
        (
            "caNumeric",
            (_bool("autoDigitShift", True),),
            (
                "Read-only: caQtDM moves the stepped digit with the value (autoDigitShift); the Screen IR digit wheel "
                "cannot"
            ),
        ),
        (
            "caApplyNumeric",
            (_bool("buttonVisible", False),),
            (
                "Read-only: its apply button is hidden; caQtDM then writes only when a connection calls its "
                "applyValue slot, which is not carried"
            ),
        ),
        (
            "caMenu",
            (_bool("enabled", False),),
            "Read-only: disabled in the .ui file (Qt enabled is false)",
        ),
    ],
)
def test_read_only_input_names_its_reason_in_its_hover_label(tmp_path, cls, props, label):
    node = _node(tmp_path, _widget(cls, *props))
    assert node["props"]["enabled"] is False
    assert node["props"]["hoverLabel"] == label
    assert node["props"]["hoverLabelAlways"] is True
