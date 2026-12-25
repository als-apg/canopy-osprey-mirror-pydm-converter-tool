"""Tests for the operator's reasons on read-only and not-converted nodes and the
32-bit caByteController sign bit, on the converted IR.

Every node the converter makes read-only, and every ``unknown-widget`` placeholder, carries its
specific reason in the spec's ``hoverLabel`` with ``hoverLabelAlways`` (the viewer otherwise shows only
"Disabled on this screen"). The label is the reason alone: a ``.ui`` ``toolTip`` is
never glued to it: it is the node's own ``hoverText``.

caQtDM sets a bit with ``number |= 1 << bit`` on an int and writes the sign-extended value
(caqtdm_lib.cpp:8034-8037), so bit 31 writes a negative 32-bit value; the bit button writes 2^31 + value
and pv-button cannot state the value, so the cell writing bit 31 is read-only with its reason.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.caqtdm import reasons
from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import enum as _enum, geom as _geom, number as _num, string as _str

FIXTURES = Path(__file__).parent / "fixtures"
GENERIC = {"Disabled on this screen", "Read-only", "Read-only:", "Not converted", "Not converted:", "Disabled"}


def _screen(tmp_path: Path, body: str, connections: str = "") -> dict:
    path = tmp_path / "screen.ui"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 600, 400)}\n{body}\n</widget>\n{connections}</ui>\n',
        encoding="utf-8",
    )
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    assert validate_screen_json(wire) == []
    return wire


def _walk(node: dict):
    for child in node.get("children", []):
        yield child
        yield from _walk(child)


def _held(wire: dict) -> list[dict]:
    """Every read-only or placeholder node of a converted screen."""
    return [n for n in _walk(wire["root"]) if n["props"].get("enabled") is False or n["type"] == "unknown-widget"]


# --------------------------------------------------------------------------
# Across every fixture
# --------------------------------------------------------------------------
_FIXTURE_NAMES = sorted(p.stem for p in FIXTURES.glob("*.ui"))


@pytest.mark.parametrize("name", _FIXTURE_NAMES)
def test_every_held_node_in_every_fixture_names_its_reason(name):
    wire = to_wire_dict(caqtdm_file_to_ir(FIXTURES / f"{name}.ui"))
    for node in _held(wire):
        label = node["props"].get("hoverLabel")
        assert isinstance(label, str) and label.strip(), f"{node['id']} ({node['type']}) has no hoverLabel"
        assert node["props"].get("hoverLabelAlways") is True, node["id"]
        reason = label  # The label is the reason alone
        assert reason.strip() not in GENERIC, f"{node['id']}: generic label {label!r}"
        prefix = reasons.NOT_CONVERTED if node["type"] == "unknown-widget" else reasons.READ_ONLY
        assert reason.startswith(prefix), f"{node['id']}: {label!r}"
        assert len(reason) > len(prefix) + 10, f"{node['id']}: {label!r} names no reason"


def test_fixtures_have_held_nodes_of_both_kinds():
    """The sweep above is not vacuous: the fixtures hold read-only nodes and placeholders."""
    kinds = set()
    for name in _FIXTURE_NAMES:
        for node in _held(to_wire_dict(caqtdm_file_to_ir(FIXTURES / f"{name}.ui"))):
            kinds.add("placeholder" if node["type"] == "unknown-widget" else "read-only")
    assert kinds == {"placeholder", "read-only"}


def test_writable_nodes_carry_no_reason(tmp_path):
    """A label appears only where something is held: a plain readout and a writable entry have none."""
    wire = _screen(
        tmp_path,
        f'<widget class="caLineEdit" name="ro">{_geom(10, 10, 100, 20)}{_str("channel", "SR:RO")}</widget>'
        f'<widget class="caTextEntry" name="te">{_geom(10, 40, 100, 20)}{_str("channel", "SR:TE")}</widget>',
    )
    for node in _walk(wire["root"]):
        assert "hoverLabel" not in node["props"], node


# --------------------------------------------------------------------------
# Per source of read-only
# --------------------------------------------------------------------------
def test_guard_reason_from_a_non_epics_channel(tmp_path):
    """guards.py: demo:// is not a channel the runtime writes as caQtDM does."""
    wire = _screen(
        tmp_path,
        f'<widget class="caTextEntry" name="te">{_geom(10, 10, 100, 20)}{_str("channel", "demo://BIDON1")}</widget>',
    )
    (node,) = wire["root"]["children"]
    assert node["props"]["enabled"] is False
    assert (
        node["props"]["hoverLabel"]
        == "Read-only: it writes demo://BIDON1, a channel with the prefix 'demo', which CANOPY does not serve"
    )
    assert node["props"]["hoverLabelAlways"] is True


def test_guard_reason_from_a_container_reaches_each_writer(tmp_path):
    """A container's reason warns once on the container; each writer still says why it is held."""
    frame = (
        f'<widget class="QFrame" name="box">{_geom(0, 0, 300, 200)}'
        '<property name="enabled"><bool>false</bool></property>'
        f'<widget class="caSlider" name="sl">{_geom(10, 10, 100, 20)}{_str("channel", "SR:SL")}'
        f'{_enum("limitsMode", "caSlider::User")}<property name="minValue"><double>0</double></property>'
        '<property name="maxValue"><double>100</double></property></widget>'
        "</widget>"
    )
    wire = _screen(tmp_path, frame)
    slider = next(n for n in _walk(wire["root"]) if n["type"] == "pv-slider")
    assert slider["props"]["enabled"] is False
    assert slider["props"]["hoverLabel"] == "Read-only: it sits in box, whose Qt enabled property is false"
    assert not any("made read-only" in w for w in slider.get("warnings", []))


def test_disabled_slider_with_an_increment_has_one_reason(tmp_path):
    """A disabled slider with an increment other than 1 is held for being disabled alone: the increment
    itself holds nothing (it is carried as ``increment``), so the label has one "Read-only: "."""
    body = (
        f'<widget class="caSlider" name="sl">{_geom(10, 10, 100, 20)}{_str("channel", "SR:SL")}'
        '<property name="enabled"><bool>false</bool></property>'
        '<property name="incrementValue"><double>0.1</double></property>'
        "</widget>"
    )
    (node,) = _screen(tmp_path, body)["root"]["children"]
    label = node["props"]["hoverLabel"]
    assert label.count(reasons.READ_ONLY) == 1
    assert "disabled in the .ui file" in label
    assert node["props"]["increment"] == 0.1


def test_tooltip_on_a_held_node_stays_out_of_the_label(tmp_path):
    """The label is the reason alone and
    the tooltip is the node's hoverText, as on any other node."""
    body = (
        f'<widget class="caTextEntry" name="te">{_geom(10, 10, 100, 20)}{_str("channel", "demo://X")}'
        f"{_str('toolTip', 'Set the gap')}</widget>"
    )
    (node,) = _screen(tmp_path, body)["root"]["children"]
    assert (
        node["props"]["hoverLabel"]
        == "Read-only: it writes demo://X, a channel with the prefix 'demo', which CANOPY does not serve"
    )
    assert node["props"]["hoverText"] == "Set the gap"


def test_tooltip_on_a_writable_node_is_hover_text(tmp_path):
    """A writable node shows no label; its tooltip is its hoverText."""
    body = f'<widget class="caTextEntry" name="te">{_geom(10, 10, 100, 20)}{_str("channel", "SR:X")}{_str("toolTip", "Tip")}</widget>'
    (node,) = _screen(tmp_path, body)["root"]["children"]
    assert "hoverLabel" not in node["props"]
    assert node["props"]["hoverText"] == "Tip"


def test_ui_disabled_plain_qt_input_says_so(tmp_path):
    body = f'<widget class="QCheckBox" name="cb">{_geom(10, 10, 100, 20)}<property name="enabled"><bool>false</bool></property></widget>'
    (node,) = _screen(tmp_path, body)["root"]["children"]
    assert node["props"]["enabled"] is False
    assert node["props"]["hoverLabel"] == reasons.UI_DISABLED


# --------------------------------------------------------------------------
# Placeholders
# --------------------------------------------------------------------------
def test_unregistered_class_placeholder_names_the_missing_widget(tmp_path):
    (node,) = _screen(tmp_path, f'<widget class="caAlarmTree" name="cam">{_geom(10, 10, 100, 100)}</widget>')["root"][
        "children"
    ]
    assert node["type"] == "unknown-widget"
    assert node["props"]["hoverLabel"] == "Not converted: the Screen IR has no widget for caAlarmTree"
    assert node["props"]["hoverLabelAlways"] is True


def test_calc_placeholder_names_why_the_calc_is_not_carried(tmp_path):
    body = (
        f'<widget class="caCalc" name="cc">{_geom(10, 10, 100, 20)}{_str("variable", "calcX")}'
        f"{_str('calc', 'SINH(A)')}{_str('channel', 'SR:A')}</widget>"
    )
    nodes = [n for n in _walk(_screen(tmp_path, body)["root"]) if n["type"] == "unknown-widget"]
    (node,) = nodes
    label = node["props"]["hoverLabel"]
    # The label says "its calc"; the warning keeps the expression.
    assert label == (
        "Not converted: caCalc 'calcX': its calc cannot be carried: the function SINH has no counterpart in the "
        "formula language"
    )
    assert any("'SINH(A)'" in w for w in node.get("warnings", []))


# --------------------------------------------------------------------------
# Every label is one complete line and quotes no source code
# --------------------------------------------------------------------------
_SOURCE_TOKENS = ("def ", "import ", "lambda", "\\n", "\\t")


def _assert_clean(label: str, where: str = "") -> None:
    assert "\n" not in label and "\t" not in label, f"{where}: line break in {label!r}"
    assert not label.rstrip().endswith(("\u2026", "...")), f"{where}: cut label {label!r}"
    assert not any(token in label for token in _SOURCE_TOKENS), f"{where}: source code in {label!r}"


@pytest.mark.parametrize("name", _FIXTURE_NAMES)
def test_no_label_in_any_fixture_is_cut_or_quotes_source(name):
    wire = to_wire_dict(caqtdm_file_to_ir(FIXTURES / f"{name}.ui"))
    for node in _walk(wire["root"]):
        label = node["props"].get("hoverLabel")
        if label is not None:
            _assert_clean(label, f"{name} {node['id']}")


_PYTHON_CALC = (
    "%P/&#10;#!/usr/bin/python&#10;def PythonCalc(a, b, c, d):&#10;&#09;import math&#10;&#09;return a*b&#10;/"
)


def _calc(name: str, variable: str, calc: str, channel: str = "SR:A", y: int = 10) -> str:
    return (
        f'<widget class="caCalc" name="{name}">{_geom(10, y, 100, 20)}{_str("variable", variable)}'
        f"{_str('calc', calc)}{_str('channel', channel)}</widget>"
    )


def _placeholder_labels(wire: dict) -> dict[str, str]:
    return {n["id"]: n["props"]["hoverLabel"] for n in _walk(wire["root"]) if n["type"] == "unknown-widget"}


def test_python_calc_label_names_the_reason_without_its_script(tmp_path):
    """tests cacalc_16 (myPython3): the label names the reason, never the multi-line script."""
    wire = _screen(tmp_path, _calc("cacalc_16", "myPython3", _PYTHON_CALC))
    (label,) = _placeholder_labels(wire).values()
    _assert_clean(label)
    assert label == (
        "Not converted: caCalc 'myPython3': its calc cannot be carried: the special form %P runs a Python body "
        "the converter does not lower"
    )


def test_calc_reading_a_not_converted_calc_names_it_without_its_reason(tmp_path):
    """tests cacalc_15 (ACM:MOTOR) reads myPython3: its label stops at the upstream caCalc, whose own label says
    why; the nested reason (with the upstream script) is left to the warning."""
    body = _calc("cacalc_16", "myPython3", _PYTHON_CALC) + _calc("cacalc_15", "ACM:MOTOR", "A+1", "myPython3", 40)
    labels = sorted(_placeholder_labels(_screen(tmp_path, body)).values())
    for label in labels:
        _assert_clean(label)
    assert (
        "Not converted: caCalc 'ACM:MOTOR': its operand A is 'myPython3', the value of caCalc cacalc_16, "
        "which is not converted"
    ) in labels


def test_calc_label_is_complete_however_long_its_name(tmp_path):
    """tests cacalc_71's name: a long result name does not cut the label short."""
    name = "caCartesianPlot:curve1Y"
    (label,) = _placeholder_labels(_screen(tmp_path, _calc("cacalc_71", name, "SINH(A)"))).values()
    _assert_clean(label)
    assert label == (
        f"Not converted: caCalc '{name}': its calc cannot be carried: the function SINH has no counterpart in the "
        "formula language"
    )


def test_long_placeholder_reason_is_never_cut():
    reason = "w: caCalc 'p' is not converted: the reason " + "is long " * 40 + "but whole"
    label = reasons.fallback([], placeholder=reason)
    assert label.endswith("but whole")


def test_tidy_drops_nested_reasons_with_brackets_inside_quotes_and_keeps_apostrophes():
    text = (
        "Read-only: it reads 'x', the value of caCalc c1, which is not converted (its calc 'f(a)' reads "
        "(its own) result); nothing here computes it; the GIF's frame"
    )
    assert reasons.tidy(text) == (
        "Read-only: it reads 'x', the value of caCalc c1, which is not converted; nothing here computes it; "
        "the GIF's frame"
    )


def test_add_tidies_every_label_another_module_hands_in():
    props: dict = {}
    reasons.add(props, "Read-only: its calc 'def f():\n  return 1' is not carried")
    assert props["hoverLabel"] == "Read-only: its calc is not carried"


def test_placeholder_tooltip_stays_out_of_the_label(tmp_path):
    """A placeholder's label is its reason alone; the tooltip is its own hoverText."""
    body = (
        f'<widget class="caAlarmTree" name="clk">{_geom(10, 10, 100, 100)}{_str("toolTip", "Local&#10;time")}</widget>'
    )
    (node,) = _screen(tmp_path, body)["root"]["children"]
    assert node["props"]["hoverLabel"] == "Not converted: the Screen IR has no widget for caAlarmTree"
    assert node["props"]["hoverText"] == "Local\ntime"


def test_setvalue_receiver_with_a_tooltip_shows_the_reason_alone(tmp_path):
    """tests.ui canumeric_8 (w-822): a spin box fed by a caCalc's setValue connection has
    a reason ("Not updated by ..."); its tooltip is not glued to it and is its hoverText, like
    canumeric_15/_16's."""
    tip = _str("toolTip", "automatically incremented by clock")
    body = (
        f'<widget class="caCalc" name="cacalc_18">{_geom(0, 0, 80, 20)}{_str("variable", "myDouble1")}</widget>'
        f'<widget class="caNumeric" name="canumeric_8">{_geom(0, 40, 100, 30)}{_str("channel", "myDouble1")}{tip}</widget>'
        f'<widget class="caNumeric" name="canumeric_15">{_geom(0, 80, 100, 30)}{_str("channel", "myDouble1")}{tip}</widget>'
    )
    connections = (
        "<connections><connection><sender>cacalc_18</sender><signal>emitSignal(double)</signal>"
        "<receiver>canumeric_8</receiver><slot>setValue(double)</slot></connection></connections>"
    )
    wire = _screen(tmp_path, body, connections)
    tipped = [n for n in _walk(wire["root"]) if n["props"].get("hoverText") == "automatically incremented by clock"]
    assert len(tipped) == 2
    (held,) = [n for n in tipped if "hoverLabel" in n["props"]]
    label = held["props"]["hoverLabel"]
    assert label.startswith("Not updated by cacalc_18: ")
    assert " | " not in label and "automatically incremented" not in label


def _corpus_tests_ui() -> Path | None:
    import os

    path = Path(os.environ.get("CAQTDM_REPO", "")) / "caQtDM_Tests" / "tests.ui"
    return path if path.is_file() else None


def _tooltips_of(ui: Path) -> dict[str, str]:
    """Each widget name with its non-empty ``toolTip`` string, read from the ``.ui`` source."""
    import xml.etree.ElementTree as ET

    found = {}
    for widget in ET.parse(ui).iter("widget"):
        for prop in widget.findall("property"):
            text = prop.findtext("string")
            if prop.get("name") == "toolTip" and text and text.strip():
                found[widget.get("name")] = " ".join(text.split())
    return found


def _tooltip_rule_holds(ui: Path) -> int:
    """Check one converted screen: no label carries " | " or a tooltip text, no node warns of
    a toolTip, and a node's tooltip is its own hoverText. Returns how many nodes carry one."""
    tips = _tooltips_of(ui)
    wire = to_wire_dict(caqtdm_file_to_ir(ui))
    checked = 0
    for node in _walk(wire["root"]):
        label = node["props"].get("hoverLabel", "")
        assert " | " not in label, (node["id"], label)
        assert not any(tip in label for tip in tips.values() if len(tip) > 3), (node["id"], label)
        assert not any("the toolTip" in w for w in node.get("warnings", [])), node["id"]
        if node["props"].get("hoverText"):
            checked += 1
    return checked


@pytest.mark.parametrize("name", _FIXTURE_NAMES)
def test_no_label_in_any_fixture_carries_a_tooltip(name):
    """A widget's own tooltip stays in ``hoverText``; no fixture's hover label repeats it."""
    _tooltip_rule_holds(FIXTURES / f"{name}.ui")


@pytest.mark.skipif(_corpus_tests_ui() is None, reason="caQtDM checkout (CAQTDM_REPO) not available")
def test_tests_ui_tooltips_never_join_a_label():
    """On the real ``tests`` conversion: canumeric_8 (w-822), canumeric_15 and canumeric_16
    share the tooltip "automatically incremented by clock"; all three carry it as hoverText, and w-822 shows
    its reason alone."""
    assert _tooltip_rule_holds(_corpus_tests_ui()) >= 3
    wire = to_wire_dict(caqtdm_file_to_ir(_corpus_tests_ui()))
    tipped = [n for n in _walk(wire["root"]) if n["props"].get("hoverText") == "automatically incremented by clock"]
    assert len(tipped) >= 3
    assert any(n["props"].get("hoverLabel", "").startswith("Not updated by cacalc_18: ") for n in tipped)


# --------------------------------------------------------------------------
# Reasons.add
# --------------------------------------------------------------------------
def test_add_does_not_repeat_a_reason():
    props: dict = {}
    reasons.add(props, "Read-only: a")
    reasons.add(props, "Read-only: a")
    reasons.add(props, "Read-only: b")
    assert props == {"hoverLabel": "Read-only: a; b", "hoverLabelAlways": True}


# --------------------------------------------------------------------------
# The sign bit of a 32-bit caByteController
# --------------------------------------------------------------------------
def _controller(tmp_path: Path, start: int, end: int, direction: str, channel: str | None = "ACM:TEST:LO") -> dict:
    body = (
        f'<widget class="caByteController" name="bc">{_geom(10, 10, 576, 20)}'
        + (_str("channel", channel) if channel else "")
        + f"{_num('startBit', start)}{_num('endBit', end)}{_enum('direction', f'caByteController::{direction}')}</widget>"
    )
    (group,) = _screen(tmp_path, body)["root"]["children"]
    return group


def test_32_bit_controller_writes_bit_31_as_a_signed_word(tmp_path):
    """The bit-31 cell is not read-only; it writes the signed 32-bit word (signedWord)."""
    group = _controller(tmp_path, 0, 31, "Right")
    assert all(c["props"].get("enabled") is not False for c in group["children"])
    (cell,) = [c for c in group["children"] if c["props"].get("signedWord")]
    assert cell["props"]["bit"] == 31
    assert "hoverLabel" not in cell["props"]
    assert not [w for w in group.get("warnings", []) if "bit 31" in w]


def test_controller_below_bit_31_stays_writable(tmp_path):
    group = _controller(tmp_path, 0, 15, "Right")
    assert all(c["props"].get("enabled") is not False for c in group["children"])
    assert not any("bit 31" in w for w in group.get("warnings", []))


def test_up_controller_never_writes_bit_31(tmp_path):
    """Up/Left cell i writes bit end-start-i (cabytecontroller.cpp:103-108): 16..31 writes 0..15 only."""
    group = _controller(tmp_path, 16, 31, "Up")
    assert max(c["props"]["bit"] for c in group["children"]) == 15
    assert all(c["props"].get("enabled") is not False for c in group["children"])


def test_controller_without_channel_writes_nothing_and_is_not_held(tmp_path):
    group = _controller(tmp_path, 0, 31, "Right", channel=None)
    assert all(c["props"].get("enabled") is not False for c in group["children"])
