"""Tests for caQtDM soft channels (:mod:`pydmconverter.caqtdm.softpv`).

Rules from the semantics note (caQtDM source at commit bf3df34), section 3 and the channel table:

- A ``caCalc``'s ``variable`` (any ``xxx://`` prefix stripped) is a soft variable other widgets read
  by its bare name; ``ca://name`` keeps the control-system channel; ``internal://name`` is a local
  channel a ``genSoftPV`` declares (warned when none does). Soft variables are resolved with the
  screen's macros, never a caFrame's.
- With operand channels the value is the calc (a formula channel, in ``soft_computed``); without,
  it is ``initialValue`` (a local channel). Duplicates: the first wins, the second warns.
- A calc over its own variable is a formula reading ``{prev}``, seeded by initialValue, with periodMs
  400 (2000/maxdisplayrate with a monitor suffix); a reader binds it, never inlines it.
- A cycle through another caCalc, a calc that cannot be carried, a vector caCalc and a
  caCalc receiving a ``<connection>`` that is not carried become local channels recorded in
  ``soft_uncarried``; a channel widget's valueChanged into an operand-less caCalc's setValue makes
  the calc follow the sender's channel (5a).
- The node is a readout at ``precision`` when the widget has an area, else a zero-size declarer.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.caqtdm import softpv
from pydmconverter.caqtdm.classes import PLACEHOLDER_CLASSES
from pydmconverter.caqtdm.ir_adapter import Context, _frame_macro_pass, caqtdm_file_to_ir
from pydmconverter.caqtdm.parser import parse_caqtdm_ui
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.formula import parse_calc_url
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import (
    connection as _connection,
    double as _double,
    enum as _enum,
    geom as _geom,
    number as _num,
    string as _str,
)


def _ui(body: str, connections: str = "") -> str:
    conns = f"<connections>{connections}</connections>" if connections else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 400, 300)}\n{body}\n</widget>\n{conns}</ui>\n'
    )


def _calc(name: str, variable: str, calc: str = "", geom: str = _geom(0, 0, 0, 0), **channels: str) -> str:
    props = _str("variable", variable) + (_str("calc", calc) if calc else "")
    props += "".join(_str(prop, value) for prop, value in channels.items())
    return f'<widget class="caCalc" name="{name}">{geom}{props}</widget>'


def _readout(name: str, channel: str, y: int = 100) -> str:
    return (
        f'<widget class="caLineEdit" name="{name}">{_geom(0, y, 100, 20)}{_str("channel", channel)}'
        f"{_enum('colorMode', 'caLineEdit::Static')}</widget>"
    )


def _write(tmp_path: Path, body: str, connections: str = "") -> Path:
    path = tmp_path / "screen.ui"
    path.write_text(_ui(body, connections), encoding="utf-8")
    return path


def _convert(tmp_path: Path, body: str, connections: str = "") -> dict:
    wire = to_wire_dict(caqtdm_file_to_ir(_write(tmp_path, body, connections)))
    assert validate_screen_json(wire) == []
    return wire


def _collect(tmp_path: Path, body: str, connections: str = "") -> Context:
    screen = parse_caqtdm_ui(_write(tmp_path, body, connections))
    ctx = Context(screen=screen)
    _frame_macro_pass(screen.root, {}, ctx)
    softpv.collect(screen, ctx)
    return ctx


def _nodes(node: dict) -> list[dict]:
    found = [node]
    for child in node.get("children", []):
        found.extend(_nodes(child))
    return found


def _formula(wire: dict, pv: str) -> dict:
    assert pv.startswith("formula://"), pv
    name = pv[len("formula://") :]
    return next(f for f in wire["formulas"] if f["name"] == name)


# --------------------------------------------------------------------------
# Readers
# --------------------------------------------------------------------------
@pytest.mark.requirement(5)
def test_bare_reader_carries_the_soft_channel(tmp_path):
    body = _calc("sum", "$(P):sum", "A+B", channel="SR:a", channelB="SR:b") + _readout("r", "$(P):sum")
    ctx = _collect(tmp_path, body)
    address = ctx.soft["${P}:sum"]
    assert address.startswith("calc://")
    assert parse_calc_url(address) == ("{0} + {1}", {"0": "SR:a", "1": "SR:b"})
    assert ctx.soft_computed == {address}
    assert ctx.soft_uncarried == set()

    wire = _convert(tmp_path, body)
    reader = next(n for n in _nodes(wire["root"]) if n["geometry"]["y"] == 100)
    formula = _formula(wire, reader["props"]["pv"])
    assert formula["expression"] == "{0} + {1}"
    assert formula["bindings"] == {"0": "SR:a", "1": "SR:b"}


def test_ca_prefixed_reader_keeps_the_control_system_address(tmp_path):
    body = _calc("sum", "$(P):sum", "A+1", channel="SR:a") + _readout("r", "ca://$(P):sum")
    wire = _convert(tmp_path, body)
    reader = next(n for n in _nodes(wire["root"]) if n["geometry"]["y"] == 100)
    assert reader["props"]["pv"] == "${P}:sum"


def test_internal_reader_is_local_with_warning(tmp_path):
    body = _calc("sum", "sum", "A+1", channel="SR:a") + _readout("r", "internal://sum")
    wire = _convert(tmp_path, body)
    reader = next(n for n in _nodes(wire["root"]) if n["geometry"]["y"] == 100)
    assert reader["props"]["pv"] == "loc://sum"
    assert any("internal" in w for w in reader["warnings"])


def test_local_soft_channel_without_operands(tmp_path):
    body = (
        f'<widget class="caCalc" name="set">{_geom(0, 0, 0, 0)}{_str("variable", "setpoint")}'
        f"{_double('initialValue', 2.5)}</widget>" + _readout("r", "setpoint")
    )
    ctx = _collect(tmp_path, body)
    assert ctx.soft == {"setpoint": "loc://setpoint"}
    assert ctx.soft_computed == set() and ctx.soft_uncarried == set()
    wire = _convert(tmp_path, body)
    declarer = next(n for n in _nodes(wire["root"]) if n.get("type") == "pv-label" and n["geometry"]["y"] == 0)
    assert declarer["props"]["pv"] == "loc://setpoint?type=float&init=2.5&precision=3"
    assert declarer["geometry"] == {"x": 0, "y": 0, "width": 0, "height": 0}
    assert "visible" not in declarer["props"]
    reader = next(n for n in _nodes(wire["root"]) if n["geometry"]["y"] == 100)
    assert reader["props"]["pv"] == "loc://setpoint"


@pytest.mark.requirement(5)
def test_readout_with_area_shows_value_at_precision(tmp_path):
    body = (
        f'<widget class="caCalc" name="sum">{_geom(10, 10, 80, 20)}{_str("variable", "sum")}'
        f"{_str('calc', 'A*2')}{_str('channel', 'SR:a')}{_num('precision', 3)}</widget>"
    )
    wire = _convert(tmp_path, body)
    node = next(n for n in _nodes(wire["root"]) if n.get("type") == "pv-label")
    assert node["props"]["precision"] == 3
    assert node["props"]["precisionFromPV"] is False
    assert node["props"]["pv"].startswith("formula://")
    assert node["geometry"]["width"] == 80


# --------------------------------------------------------------------------
# Resolution
# --------------------------------------------------------------------------
def test_calc_in_frame_resolves_with_screen_macros(tmp_path):
    inner = _calc("sum", "$(P):sum", "A+1", channel="$(P):a")
    frame = (
        f'<widget class="caFrame" name="f">{_geom(0, 0, 200, 200)}{_str("macro", "P=FRAME")}'
        f"{_enum('visibility', 'caFrame::StaticV')}{inner}</widget>"
    )
    ctx = _collect(tmp_path, frame)
    assert set(ctx.soft) == {"${P}:sum"}
    assert parse_calc_url(ctx.soft["${P}:sum"]) == ("{0} + 1", {"0": "${P}:a"})


def test_forward_referenced_chain_resolves(tmp_path):
    body = (
        _calc("total", "total", "A+B", channel="part", channelB="SR:b")
        + _calc("part", "part", "A*2", channel="SR:a")
        + _readout("r", "total")
    )
    ctx = _collect(tmp_path, body)
    assert parse_calc_url(ctx.soft["total"]) == ("({0} * 2) + {1}", {"0": "SR:a", "1": "SR:b"})
    assert parse_calc_url(ctx.soft["part"]) == ("{0} * 2", {"0": "SR:a"})
    assert ctx.soft_computed == {ctx.soft["total"], ctx.soft["part"]}
    assert ctx.soft_uncarried == set()


def test_chain_through_local_channel_binds_it(tmp_path):
    body = _calc("k", "gain") + _calc("out", "out", "A*B", channel="SR:a", channelB="gain")
    ctx = _collect(tmp_path, body)
    assert parse_calc_url(ctx.soft["out"]) == ("{0} * {1}", {"0": "SR:a", "1": "loc://gain"})


def test_self_reference_is_a_formula_over_its_last_answer(tmp_path):
    body = _calc("count", "count", "A+1", channel="count")
    ctx = _collect(tmp_path, body)
    assert parse_calc_url(ctx.soft["count"]) == ("{prev} + 1", {})
    assert ctx.soft_computed == {ctx.soft["count"]}
    assert ctx.soft_uncarried == set()
    assert ctx.local_channels == []


def test_two_calc_cycle_is_local_for_both(tmp_path):
    body = _calc("a", "a", "A+1", channel="b") + _calc("b", "b", "A+1", channel="a")
    ctx = _collect(tmp_path, body)
    assert ctx.soft == {"a": "loc://a", "b": "loc://b"}
    assert ctx.soft_uncarried == {"loc://a", "loc://b"}


def test_connection_receiver_is_not_carried(tmp_path):
    body = _calc("src", "src", "A", channel="SR:a") + _calc("dst", "dst", "A*2", channel="SR:b")
    connection = (
        "<connection><sender>src</sender><signal>emitSignal(double)</signal>"
        "<receiver>dst</receiver><slot>setValue(double)</slot></connection>"
    )
    ctx = _collect(tmp_path, body, connection)
    assert ctx.soft["dst"] == "loc://dst"
    assert "loc://dst" in ctx.soft_uncarried
    assert ctx.soft["src"] in ctx.soft_computed


def test_uncarried_calc_is_local_with_warning(tmp_path):
    body = _calc("st", "st", "J", channel="SR:a")
    ctx = _collect(tmp_path, body)
    assert ctx.soft == {"st": "loc://st"}
    assert ctx.soft_uncarried == {"loc://st"}
    wire = _convert(tmp_path, body)
    node = next(n for n in _nodes(wire["root"]) if n.get("type") == "unknown-widget")
    assert any("cannot be carried: operand J (channel A's severity)" in w for w in node["warnings"])


def test_vector_calc_is_local_and_not_carried(tmp_path):
    body = (
        f'<widget class="caCalc" name="v">{_geom(0, 0, 0, 0)}{_str("variable", "vec")}'
        f"{_enum('variableType', 'caCalc::vector')}{_str('calc', 'A')}{_str('channel', 'SR:a')}</widget>"
    )
    ctx = _collect(tmp_path, body)
    assert ctx.soft == {"vec": "loc://vec"} and ctx.soft_uncarried == {"loc://vec"}


def test_event_signal_leaves_the_value_carried(tmp_path):
    """caQtDM stores the value before it looks at eventSignal (cacalc.cpp:69-125)."""
    body = (
        f'<widget class="caCalc" name="e">{_geom(0, 0, 0, 0)}{_str("variable", "ev")}'
        f"{_enum('eventSignal', 'caCalc::onAnyChange')}{_str('calc', 'A')}{_str('channel', 'SR:a')}</widget>"
    )
    ctx = _collect(tmp_path, body)
    assert ctx.soft["ev"] in ctx.soft_computed
    assert ctx.soft_uncarried == set()
    # Nothing listens to the signal, so nothing is lost and nothing warns.
    assert "eventSignal" not in str(_convert(tmp_path, body))


@pytest.mark.parametrize("signal", ["emitSignal", "reduced_emitSignal"])
def test_event_signal_warns_when_a_connection_listens(tmp_path, signal):
    """Both signals wait on eventSignal (cacalc.cpp:81-121)."""
    body = (
        f'<widget class="caCalc" name="e">{_geom(0, 0, 50, 20)}{_str("variable", "ev")}'
        f"{_enum('eventSignal', 'caCalc::onAnyChange')}{_str('calc', 'A')}{_str('channel', 'SR:a')}</widget>"
        + _readout("r", "ev")
    )
    connection = (
        f"<connection><sender>e</sender><signal>{signal}(double)</signal>"
        "<receiver>r</receiver><slot>hideObject(double)</slot></connection>"
    )
    assert "eventSignal onAnyChange is not carried" in str(_convert(tmp_path, body, connection))
    assert _collect(tmp_path, body, connection).soft_uncarried == set()


def test_duplicate_variable_first_wins_second_warns(tmp_path):
    body = _calc("one", "dup", "A", channel="SR:a") + _calc("two", "dup", "A", channel="SR:b")
    ctx = _collect(tmp_path, body)
    assert parse_calc_url(ctx.soft["dup"]) == ("{0}", {"0": "SR:a"})
    wire = _convert(tmp_path, body)
    labels = [n for n in _nodes(wire["root"]) if n.get("type") == "pv-label"]
    assert len(labels) == 2
    assert not any("already defined" in w for w in labels[0].get("warnings", []))
    assert any("already defined" in w for w in labels[1]["warnings"])
    assert labels[0]["props"]["pv"] == labels[1]["props"]["pv"]


def test_variable_prefix_is_stripped(tmp_path):
    body = _calc("p", "ca://$(P):x", "A", channel="SR:a")
    ctx = _collect(tmp_path, body)
    assert set(ctx.soft) == {"${P}:x"}


def test_empty_screen_collects_nothing(tmp_path):
    ctx = _collect(tmp_path, _readout("r", "SR:a"))
    assert ctx.soft == {} and ctx.soft_computed == set() and ctx.soft_uncarried == set()


# --------------------------------------------------------------------------
# Default colours
# --------------------------------------------------------------------------
def test_readout_without_colours_is_black_on_light_gray_and_centred(tmp_path):
    """caCalc sets setForeAndBackground(Qt::black, Qt::lightGray) (caQtDM_QtControls/src/cacalc.cpp:51) and
    ESimpleLabel centres its text (esimplelabel.cpp:38): includetest w-030 was drawn #f4f4f4, left-aligned."""
    wire = _convert(tmp_path, _calc("c", "v", "A+1", _geom(10, 10, 80, 20), channel="SR:a"))
    node = next(n for n in _nodes(wire["root"]) if n.get("type") == "pv-label")
    assert node["props"]["foregroundColor"] == "#000000"
    assert node["props"]["backgroundColor"] == "#c0c0c0"
    assert node["props"]["align"] == "center"


def test_readout_keeps_its_ui_colours(tmp_path):
    colour = '<property name="background"><color><red>255</red><green>0</green><blue>0</blue></color></property>'
    body = _calc("c", "v", "A+1", _geom(10, 10, 80, 20), channel="SR:a").replace("</widget>", colour + "</widget>")
    wire = _convert(tmp_path, body)
    node = next(n for n in _nodes(wire["root"]) if n.get("type") == "pv-label")
    assert node["props"]["backgroundColor"].lower().startswith("#ff0000")
    assert node["props"]["foregroundColor"] == "#000000"


def test_computed_calc_carries_its_initial_value_on_the_formula(tmp_path):
    """includetest.ui cacalc_35/40 (initialValue 50/75, channel $(PV3):X/Y): caCalc's setInitialValue
    sets the value it starts from (caQtDM_QtControls/src/cacalc.h:116). The formula declaration carries
    it as ``initialValue`` and takes the variable as its name; nothing warns about it."""
    body = (
        f'<widget class="caCalc" name="cacalc_35">{_geom(10, 10, 80, 20)}{_str("variable", "x35")}'
        f"{_str('calc', 'A')}{_str('channel', 'SR:X')}{_double('initialValue', 50.0)}</widget>"
    )
    wire = _convert(tmp_path, body)
    node = next(n for n in _nodes(wire["root"]) if n.get("type") == "pv-label")
    assert node["props"]["pv"] == "formula://x35"
    formula = _formula(wire, node["props"]["pv"])
    assert formula["initialValue"] == 50
    assert formula["bindings"] == {"0": "SR:X"}
    assert not any("initialValue" in w for w in node.get("warnings", []))


def test_computed_calc_initial_value_defaults_to_zero(tmp_path):
    """caQtDM's caCalc starts from 0 when initialValue is not set (cacalc.h:116)."""
    wire = _convert(tmp_path, _calc("c", "v", "A+1", _geom(0, 0, 80, 20), channel="SR:a"))
    assert _formula(wire, "formula://v")["initialValue"] == 0


def test_macro_bearing_variable_names_nothing(tmp_path):
    """A soft variable holding a macro reference gives no formula name: the formula keeps an f-NNN name."""
    wire = _convert(tmp_path, _calc("c", "$(P):v", "A+1", _geom(0, 0, 80, 20), channel="SR:a"))
    (formula,) = wire["formulas"]
    assert formula["name"].startswith("f-")
    assert formula["initialValue"] == 0


def test_calc_and_a_visibility_rule_reading_it_share_one_declaration(tmp_path):
    """Every calc:// URL of one caCalc is built by :func:`softpv.soft_url`, so the readout and a rule
    reading the variable carry identical name/initialValue keys and intern to one formula."""
    label = (
        f'<widget class="caLabel" name="lbl">{_geom(0, 50, 80, 20)}{_str("text", "hi")}'
        f"{_enum('visibility', 'caLabel::IfNotZero')}{_str('channel', 'v')}</widget>"
    )
    body = _calc("c", "v", "A+1", _geom(0, 0, 80, 20), channel="SR:a").replace(
        "</widget>", _double("initialValue", 3.0) + "</widget>"
    )
    wire = _convert(tmp_path, body + label)
    assert len(wire["formulas"]) == 1
    (formula,) = wire["formulas"]
    assert formula["name"] == "v" and formula["initialValue"] == 3
    rule_pvs = [pv["name"] for n in _nodes(wire["root"]) for rule in n.get("rules", []) for pv in rule["pvs"]]
    assert rule_pvs and all(pv == "formula://v" for pv in rule_pvs)


def test_two_calc_chain_takes_the_outer_initial_value(tmp_path):
    """A caCalc reading another computed one inlines its formula and carries its own initialValue."""
    body = (
        _calc("outer", "total", "A+1", _geom(0, 0, 80, 20), channel="part").replace(
            "</widget>", _double("initialValue", 7.0) + "</widget>"
        )
        + _calc("inner", "part", "A*2", channel="SR:a").replace("</widget>", _double("initialValue", 2.0) + "</widget>")
        + _readout("r", "total")
    )
    wire = _convert(tmp_path, body)
    outer = _formula(wire, "formula://total")
    assert outer["expression"] == "({0} * 2) + 1"
    assert outer["bindings"] == {"0": "SR:a"}
    assert outer["initialValue"] == 7


def test_local_calc_initial_value_is_carried_without_a_warning(tmp_path):
    """A caCalc with no operand channel is a local channel whose init= carries the
    initialValue (caqtdm_lib.cpp:1622-1626), so nothing warns about it."""
    body = (
        f'<widget class="caCalc" name="set">{_geom(10, 10, 80, 20)}{_str("variable", "setpoint")}'
        f"{_double('initialValue', 2.5)}</widget>"
    )
    node = next(n for n in _nodes(_convert(tmp_path, body)["root"]) if n.get("type") == "pv-label")
    assert node["props"]["pv"] == "loc://setpoint?type=float&init=2.5&precision=3"
    assert not any("initialValue" in w for w in node.get("warnings", []))


# --------------------------------------------------------------------------
# A caCalc whose computed value is not carried shows no number
# --------------------------------------------------------------------------
def _tab_ui(pages: list[str], current: int = 0) -> str:
    body = "".join(
        f'<widget class="QWidget" name="page{i}"><attribute name="title"><string>P{i}</string></attribute>{page}</widget>'
        for i, page in enumerate(pages)
    )
    return (
        f'<widget class="QTabWidget" name="tabs">{_geom(0, 0, 400, 300)}{_num("currentIndex", current)}{body}</widget>'
    )


def _warnings_of(wire: dict, name_part: str) -> list[str]:
    """The reader warnings on ``name_part``'s node (other steps warn on readouts too)."""
    marks = ("starts at", "which is not converted")
    return [
        w
        for n in _nodes(wire["root"])
        for w in n.get("warnings", [])
        if w.startswith(name_part + ":") and any(mark in w for mark in marks)
    ]


@pytest.mark.parametrize(
    ("calc", "channels", "why"),
    [
        # SINH has no Formula Engine counterpart (SIN has one, so MAIN cacalc_16 is carried).
        ("SINH(A*3.1416/180)", {"channel": "SR:a"}, "the function SINH has no counterpart in the formula language"),
        ("A+B", {"channel": "SR:a"}, "reads operand B, which is not set"),
    ],
)
def test_calc_value_not_carried_is_the_placeholder_with_a_reason(tmp_path, calc, channels, why):
    """caQtDM computes a caCalc with operand channels from its calc (cacalc.h:43-85, caQtDM_Lib.cpp:1523-1668)
    and shows the result. A local channel in its place showed initialValue 0 as if it were that result
    (15 MAIN caCalc). The node is now the not-converted placeholder: no number is shown."""
    body = _calc("c", "ang", calc, _geom(10, 10, 80, 20), **channels)
    wire = _convert(tmp_path, body)
    nodes = _nodes(wire["root"])
    assert not any(n["type"] == "pv-label" for n in nodes)
    node = next(n for n in nodes if n["type"] == "unknown-widget")
    assert node["geometry"] == {"x": 10, "y": 10, "width": 80, "height": 20}
    reason = next(w for w in node["warnings"] if "is not converted" in w)
    assert reason.startswith("c: caCalc 'ang' is not converted: ")
    assert why in reason and repr(calc) in reason
    assert "No value is shown" in reason
    assert not any("is a local channel" in w for w in node["warnings"])


def test_two_calc_cycle_names_the_cycle(tmp_path):
    """A cycle through two caCalc: each recomputes from the other's last value (caQtDM_Lib.cpp:1523-1668)."""
    body = _calc("a", "a", "A+1", _geom(0, 0, 50, 20), channel="b") + _calc(
        "b", "b", "A+1", _geom(0, 30, 50, 20), channel="a"
    )
    wire = _convert(tmp_path, body)
    reasons = [w for n in _nodes(wire["root"]) for w in n.get("warnings", []) if "is not converted" in w]
    assert any("through 'a' -> 'b' -> 'a'" in w for w in reasons)
    assert any("through 'b' -> 'a' -> 'b'" in w for w in reasons)


def test_zero_size_calc_value_not_carried_keeps_its_reason(tmp_path):
    """A caCalc with no area still carries its reason (on a zero-size placeholder), never a declarer."""
    body = _calc("c", "ang", "SINH(A)", channel="SR:a")
    wire = _convert(tmp_path, body)
    node = next(n for n in _nodes(wire["root"]) if n["type"] == "unknown-widget")
    assert node["geometry"]["width"] == 0 and any("is not converted" in w for w in node["warnings"])
    assert "init=" not in str(wire)


def test_reader_of_a_calc_value_not_carried_warns(tmp_path):
    """caLineEdit and caStripPlot readers of that value (MAIN catextentry_37, castripplot_2) show no value;
    each says which caCalc and why."""
    body = _calc("cacalc_16", "calcVarY", "SINH(A*3.1416/180)", _geom(0, 0, 80, 20), channel="SR:a") + _readout(
        "ro", "calcVarY"
    )
    wire = _convert(tmp_path, body)
    reader = next(n for n in _nodes(wire["root"]) if n["type"] == "pv-label")
    assert reader["props"]["pv"] == "loc://calcVarY"
    (warning,) = [w for w in reader["warnings"] if "not converted" in w]
    assert warning.startswith("ro: loc://calcVarY is the value of caCalc cacalc_16, which is not converted (its calc")
    assert "the function SINH" in warning and "shows no value" in warning


def test_local_calc_without_operands_is_still_a_declarer(tmp_path):
    """No operand channels: caQtDM's value is initialValue (cacalc.h:116), which the local channel carries."""
    body = _calc("k", "gain", geom=_geom(0, 0, 50, 20)) + _readout("ro", "gain")
    wire = _convert(tmp_path, body)
    assert not any(n["type"] == "unknown-widget" for n in _nodes(wire["root"]))
    assert _warnings_of(wire, "ro") == []


def test_signal_only_loss_keeps_the_computed_value(tmp_path):
    """eventSignal is not carried, but the value is (it is not a placeholder)."""
    body = (
        f'<widget class="caCalc" name="e">{_geom(0, 0, 50, 20)}{_str("variable", "ev")}'
        f"{_enum('eventSignal', 'caCalc::onAnyChange')}{_str('calc', 'A')}{_str('channel', 'SR:a')}</widget>"
    )
    wire = _convert(tmp_path, body)
    assert any(n["type"] == "pv-label" for n in _nodes(wire["root"]))


# --------------------------------------------------------------------------
# A local initial value declared on a page that is not shown
# --------------------------------------------------------------------------
def _local(name: str, variable: str, value: float) -> str:
    return f'<widget class="caCalc" name="{name}">{_geom(0, 0, 50, 20)}{_str("variable", variable)}{_double("initialValue", value)}</widget>'


def test_reader_on_another_page_than_the_declarer_reads_the_declared_local(tmp_path):
    """tests.ui canumeric_21 reads changeStart, declared by cacalc_27 on another tab: caQtDM creates every
    caCalc with the screen and shows its initialValue (cacalc.h:116). The channel is in localChannels, so
    the viewer declares it when the screen starts and the reader needs no warning."""
    body = _tab_ui(["", _local("cacalc_27", "changeStart", 50.0), _readout("canumeric_21", "changeStart")])
    wire = _convert(tmp_path, body)
    assert wire["localChannels"] == ["loc://changeStart?type=float&init=50.0&precision=3"]
    assert _warnings_of(wire, "canumeric_21") == []
    assert all("hoverLabel" not in n["props"] for n in _nodes(wire["root"]))


@pytest.mark.parametrize(
    "pages",
    [
        [_local("c", "v", 5.0), _readout("ro", "v")],  # the declarer's page is the current page: mounted at load
        ["", _local("c", "v", 5.0) + _readout("ro", "v")],  # the same page: they mount together
    ],
)
def test_reader_that_sees_the_declarer_mounted_does_not_warn(tmp_path, pages):
    wire = _convert(tmp_path, _tab_ui(pages, current=0))
    assert _warnings_of(wire, "ro") == []


def test_placeholder_with_a_visibility_mode_says_it_always_shows(tmp_path):
    """The visibility step does not apply to a placeholder (visibility.py skips them)."""
    body = (
        f'<widget class="caCalc" name="c">{_geom(0, 0, 50, 20)}{_str("variable", "v")}{_str("calc", "SINH(A)")}'
        f"{_str('channel', 'SR:a')}{_enum('visibility', 'caCalc::IfNotZero')}</widget>"
    )
    wire = _convert(tmp_path, body)
    node = next(n for n in _nodes(wire["root"]) if n["type"] == "unknown-widget")
    assert softpv.VISIBILITY_WARNING.format(widget="c", mode="IfNotZero") in node["warnings"]


# --------------------------------------------------------------------------
# Calc values that must become the placeholder too
# --------------------------------------------------------------------------
_MONITOR = '.{"caqtdm_monitor":{"maxdisplayrate":1}}'


def test_monitor_suffix_on_the_variable_does_not_hide_a_self_reference(tmp_path):
    """tests.ui caCalc "cacalc" (variable ``mycalc.{"caqtdm_monitor":...}``, calc A+0.5, channel
    mycalc). caQtDM takes the JSON group off a channel name (caqtdm_lib.cpp:4554-4567, 10221-10231), so the
    soft variable is ``mycalc`` and the caCalc reads its own result (SoftPVusesItsself, caqtdm_lib.cpp:1606):
    a formula over its last answer, never one over a Channel Access channel named ``mycalc``. The
    maxdisplayrate of 1 Hz makes caQtDM refresh it every 2 s (mutexKnobData.cpp:713)."""
    body = _calc("cacalc", "mycalc" + _MONITOR, "A+0.5", _geom(10, 10, 71, 21), channel="mycalc")
    body += _readout("ro", "mycalc")
    wire = _convert(tmp_path, body)
    reader = next(n for n in _nodes(wire["root"]) if n["type"] == "pv-label" and n["geometry"]["width"] == 100)
    formula = _formula(wire, reader["props"]["pv"])
    assert formula["name"] == "mycalc"
    assert formula["expression"] == "{prev} + 0.5"
    assert formula["periodMs"] == 2000
    assert "bindings" not in formula or formula["bindings"] == {}
    assert not _warnings_of(wire, "ro")


def test_monitor_suffix_on_an_operand_still_finds_the_soft_variable(tmp_path):
    """An operand ``src.{"caqtdm_monitor":...}`` is the soft variable ``src`` (caqtdm_lib.cpp:4554-4567)."""
    body = _calc("s", "src", geom=_geom(0, 0, 50, 20)) + _calc("d", "dst", "A*2", channel="src" + _MONITOR)
    ctx = _collect(tmp_path, body)
    assert parse_calc_url(ctx.soft["dst"]) == ("{0} * 2", {"0": "loc://src"})


def test_no_soft_variable_keeps_a_json_suffix(tmp_path):
    """No soft-channel name keeps caQtDM channel decoration (check every calc channel)."""
    body = _calc("a", "ca://one" + _MONITOR) + _calc("b", "two.{}")
    ctx = _collect(tmp_path, body)
    assert set(ctx.soft) == {"one", "two"}


def test_vector_calc_shows_its_name_and_its_non_table_reader_warns(tmp_path):
    """tests.ui cacalc_66: a vector caCalc composes its array from the ``channels`` list
    (caqtdm_lib.cpp:1581-1602), never from channel..channelD. Its node shows the variable's name as text
    (caqtdm_lib.cpp:1603, cacalc.cpp:133) and its channel is not declared. The array is carried only to a soft
    caWaveTable; any other reader (here a caLineEdit) shows no value, warns and says why on hover."""
    body = (
        f'<widget class="caCalc" name="cacalc_66">{_geom(192, 14, 68, 20)}{_str("variable", "vec_Calc1")}'
        f"{_enum('variableType', 'caCalc::varType::vector')}{_str('channel', 'SR:ignored')}"
        f"{_str('channels', 'calcarray1;calcarray2;calcarray0;;')}</widget>"
    ) + _readout("ro", "vec_Calc1")
    ctx = _collect(tmp_path, body)
    assert ctx.soft == {"vec_Calc1": "loc://vec_Calc1"} and "loc://vec_Calc1" in ctx.soft_uncarried
    wire = _convert(tmp_path, body)
    assert validate_screen_json(wire) == []
    nodes = _nodes(wire["root"])
    assert not any(n["type"] == "unknown-widget" for n in nodes)
    # A caCalc is an ESimpleLabel that fits its text (cacalc.cpp:50): a readout label with text and no channel.
    (label,) = [n for n in nodes if n["type"] == "pv-label" and "pv" not in n["props"]]
    assert label["props"]["text"] == "vec_Calc1"
    assert not any("vector" in w for w in label.get("warnings", []))
    assert "init=" not in str(wire) and "SR:ignored" not in str(wire)
    (warning,) = [w for n in nodes for w in n.get("warnings", []) if "vector caCalc" in w]
    assert warning == softpv.VECTOR_READER_WARNING.format(widget="ro", address="loc://vec_Calc1", calc="cacalc_66")
    reader = next(n for n in nodes if n is not label and "vec_Calc1" in str(n["props"]))
    assert "No value: caQtDM composes vec_Calc1 in vector caCalc cacalc_66" in reader["props"]["hoverLabel"]


def test_vector_calc_array_is_carried_to_a_cartesian_plot_curve(tmp_path):
    """multisoftpv.ui cacartesianplot: a caCartesianPlot reads an X or a Y channel through the same monitor
    (caqtdm_lib.cpp:3205-3240), so a vector caCalc's soft variable on either side is drawn from its array. The
    curve carries the members (``yElementChannels``, ``xElementChannels``) as a soft caWaveTable carries
    ``elementChannels``, an empty entry each (``SR:a;SR:b;;`` is four); the viewer composes the array, and the plot
    neither warns nor says "No value"."""
    body = (
        f'<widget class="caCalc" name="cacalc_66">{_geom(192, 14, 68, 20)}{_str("variable", "vec_Calc1")}'
        f"{_enum('variableType', 'caCalc::varType::vector')}{_str('channels', 'SR:a;SR:b;;')}</widget>"
        f'<widget class="caCartesianPlot" name="plot">{_geom(0, 100, 300, 200)}'
        f"{_str('channels_1', ';vec_Calc1')}{_str('channels_2', 'vec_Calc1;SR:y')}</widget>"
    )
    wire = _convert(tmp_path, body)
    assert validate_screen_json(wire) == []
    (plot,) = [n for n in _nodes(wire["root"]) if n["type"] == "xy-plot"]
    first, second = plot["props"]["curves"]
    assert first["y_channel"] == "loc://vec_Calc1"
    assert first["yElementChannels"] == ["SR:a", "SR:b", None, None]
    assert "xElementChannels" not in first
    assert second["x_channel"] == "loc://vec_Calc1"
    assert second["xElementChannels"] == ["SR:a", "SR:b", None, None]
    assert second["y_channel"] == "SR:y" and "yElementChannels" not in second
    assert not any("vector caCalc" in w for w in plot.get("warnings", []))
    assert "No value" not in plot["props"].get("hoverLabel", "")


def test_vector_calc_name_fits_its_box_and_is_cut_marked(tmp_path):
    """tests.ui cacalc_75: a vector caCalc's name is drawn as ESimpleLabel draws it, shrunk into the box
    (cacalc.cpp:50 WidthAndHeight, esimplelabel.cpp:49-52): the node fits its text (``fitText``), so the viewer
    shrinks it and marks what still does not fit with an ellipsis, the whole name in the hover (ND-71)."""
    body = (
        f'<widget class="caCalc" name="cacalc_75">{_geom(10, 10, 70, 20)}{_str("variable", "caCartesianPlot:curveY")}'
        f"{_enum('variableType', 'caCalc::varType::vector')}{_str('channels', 'a;b')}</widget>"
    )
    wire = _convert(tmp_path, body)
    assert validate_screen_json(wire) == []
    (label,) = [n for n in _nodes(wire["root"]) if n["props"].get("text") == "caCartesianPlot:curveY"]
    assert label["type"] == "pv-label"
    assert "pv" not in label["props"]
    assert label["props"]["fitText"] is True
    assert label["props"]["fontSize"] == 8
    assert label["props"]["align"] == "center"
    assert label["props"]["backgroundColor"] == softpv.CALC_DEFAULT_BACKGROUND


def test_vector_calc_member_resolves_like_an_operand(tmp_path):
    """Each member is resolved as an operand: a local soft variable gives its loc:// channel, a computed one
    its formula, the vector itself its own (never-declared) loc:// channel, anything else the CA channel."""
    body = (
        _calc("loc1", "held")
        + _calc("c1", "twice", "A*2", channel="SR:a")
        + f'<widget class="caCalc" name="v">{_geom(0, 0, 0, 0)}{_str("variable", "vec")}'
        f"{_enum('variableType', 'caCalc::vector')}{_str('channels', ' held ; twice;vec;SR:b')}</widget>"
    )
    ctx = _collect(tmp_path, body)
    members = softpv.vector_members(ctx, "loc://vec")
    assert members is not None
    assert members[0] == "loc://held" and members[1] == ctx.soft["twice"] and members[1].startswith("calc://")
    assert members[2:] == ["loc://vec", "SR:b"]
    assert softpv.vector_members(ctx, "loc://held") is None
    assert not any(c.startswith("loc://vec?") for c in ctx.local_channels)


def test_vector_calc_without_channels_stays_a_declarer(tmp_path):
    """A vector caCalc with no channel at all computes nothing; its value is initialValue (cacalc.h:116)."""
    body = (
        f'<widget class="caCalc" name="v">{_geom(0, 0, 50, 20)}{_str("variable", "vec")}'
        f"{_enum('variableType', 'caCalc::varType::vector')}{_str('channels', ';')}</widget>"
    )
    wire = _convert(tmp_path, body)
    assert not any(n["type"] == "unknown-widget" for n in _nodes(wire["root"]))


def test_calc_fed_by_a_calc_not_converted_is_the_placeholder(tmp_path):
    """A caCalc over the value of a caCalc not converted: caQtDM computes it from that value
    (caqtdm_lib.cpp:1523-1668); here nothing computes it, so a formula would show a number caQtDM never
    shows. It is the placeholder, and the reason names the caCalc it depends on."""
    body = _calc("c1", "x", "SINH(A)", channel="SR:a")
    body += _calc("c2", "", "a>5", _geom(0, 40, 50, 20), channel="x")
    wire = _convert(tmp_path, body)
    assert wire.get("formulas", []) == []
    reasons = [w for n in _nodes(wire["root"]) for w in n.get("warnings", []) if w.startswith("c2:")]
    reason = next(w for w in reasons if "is not converted" in w)
    assert "its operand A is 'x', the value of caCalc c1, which is not converted" in reason
    assert "No value is shown" in reason


def test_chain_of_calcs_on_a_lost_value_are_all_placeholders(tmp_path):
    """Each caCalc downstream of a value not carried is a placeholder; its readers warn."""
    body = _calc("c1", "x", "SINH(A)", channel="SR:a") + _calc("c2", "y", "A+1", channel="x")
    body += _calc("c3", "z", "A*2", channel="y") + _readout("ro", "z")
    ctx = _collect(tmp_path, body)
    assert ctx.soft == {"x": "loc://x", "y": "loc://y", "z": "loc://z"}
    wire = _convert(tmp_path, body)
    (warning,) = _warnings_of(wire, "ro")
    assert "caCalc c3, which is not converted (its operand A is 'y', the value of caCalc c2" in warning


# --------------------------------------------------------------------------
# Every consumer of a calc result not carried, or of a local value held on another page,
# says why where the operator sees it (hoverLabel), and the warning is true for an input on it
# --------------------------------------------------------------------------
_FIXTURES = Path(__file__).parent / "fixtures"
_CONSUMER_MARKS = ("is the value of caCalc", "(the initialValue of caCalc")


def _node_of(wire: dict, name: str) -> dict:
    """The node whose own warnings name ``name`` (the reader warnings start with the widget's name)."""
    return next(n for n in _nodes(wire["root"]) if any(w.startswith(name + ":") for w in n.get("warnings", [])))


def _entry(name: str, channel: str, y: int = 100) -> str:
    return (
        f'<widget class="caTextEntry" name="{name}">{_geom(0, y, 100, 20)}{_str("channel", channel)}'
        f"{_enum('colorMode', 'caLineEdit::Static')}</widget>"
    )


def test_entry_on_a_calc_value_not_carried_says_it_writes_nothing_until_written(tmp_path):
    """tests.ui w-804 / MAIN catextentry_37: the entry writes nothing while its channel has no value, so
    "unless a widget writes one" cannot mean the entry itself; its label names the caCalc. The
    wording holds before and after another widget
    writes the channel, so it does not say "disabled"."""
    body = _calc("cacalc_22", "calcVarX", "SINH(A*3.1416/180)", _geom(0, 0, 80, 20), channel="SR:a")
    wire = _convert(tmp_path, body + _entry("catextentry_37", "calcVarX"))
    node = _node_of(wire, "catextentry_37")
    assert node["type"] == "pv-text-input"
    assert node["props"]["hoverLabel"] == (
        "No value until another widget writes one, and this writes nothing until then: caQtDM computes "
        "calcVarX in caCalc cacalc_22, which is not converted"
    )
    assert node["props"]["hoverLabelAlways"] is True
    (warning,) = _warnings_of(wire, "catextentry_37")
    assert "writes nothing (it cannot write the channel itself) until another widget writes one" in warning
    assert "disabled" not in warning
    assert "so this shows no value unless a widget writes one" not in warning


def test_readout_on_a_calc_value_not_carried_names_the_calc(tmp_path):
    body = _calc("cacalc_16", "calcVarY", "SINH(A*3.1416/180)", _geom(0, 0, 80, 20), channel="SR:a")
    wire = _convert(tmp_path, body + _readout("ro", "calcVarY"))
    node = _node_of(wire, "ro")
    assert (
        node["props"]["hoverLabel"] == "No value: caQtDM computes calcVarY in caCalc cacalc_16, which is not converted"
    )
    (warning,) = _warnings_of(wire, "ro")
    assert "this shows no value unless a widget writes one" in warning  # a readout writes nothing: true as is


def test_consumer_of_two_calc_values_names_both_once(tmp_path):
    """castripplot_2 reads calcVarX and calcVarY: one short sentence, not one per channel."""
    body = (
        _calc("cx", "calcVarX", "SINH(A)", _geom(0, 0, 80, 20), channel="SR:a")
        + _calc("cy", "calcVarY", "SINH(A)", _geom(0, 30, 80, 20), channel="SR:b")
        + f'<widget class="caStripPlot" name="strip">{_geom(0, 100, 200, 100)}{_str("channels", "calcVarX;calcVarY")}</widget>'
    )
    node = _node_of(_convert(tmp_path, body), "strip")
    assert node["props"]["hoverLabel"] == (
        "No value: caQtDM computes calcVarX and calcVarY in caCalcs cx and cy, which are not converted"
    )


def test_input_on_a_local_held_on_another_page_is_plain(tmp_path):
    """tests.ui canumeric_21 (w-212): changeStart is declared by cacalc_27 on a page not shown at load. The
    channel is in localChannels, so the spin box shows 50 and writes from the start: no warning, no label."""
    numeric = f'<widget class="caNumeric" name="canumeric_21">{_geom(0, 100, 100, 30)}{_str("channel", "changeStart")}</widget>'
    wire = _convert(tmp_path, _tab_ui(["", _local("cacalc_27", "changeStart", 50.0), numeric]))
    node = next(n for n in _nodes(wire["root"]) if n["type"] == "pv-spinbox")
    assert node["props"]["pv"] == "loc://changeStart"
    assert "hoverLabel" not in node["props"]
    assert node["props"].get("enabled", True) is True
    assert _warnings_of(wire, "canumeric_21") == []


def test_spinbox_on_a_calc_value_not_carried_says_what_holds_before_and_after_a_write(tmp_path):
    """tests.ui canumeric_17 (w-877) on hideit of the not-converted cacalc_41: the spin
    box gets the same two-state wording as a text entry, never "disabled"."""
    body = _calc("cacalc_41", "hideit", "SINH(A)", _geom(0, 0, 80, 20), channel="SR:a")
    numeric = (
        f'<widget class="caNumeric" name="canumeric_17">{_geom(0, 100, 100, 30)}{_str("channel", "hideit")}</widget>'
    )
    wire = _convert(tmp_path, body + numeric)
    node = _node_of(wire, "canumeric_17")
    assert node["type"] == "pv-spinbox"
    assert node["props"]["hoverLabel"] == (
        "No value until another widget writes one, and this writes nothing until then: caQtDM computes "
        "hideit in caCalc cacalc_41, which is not converted"
    )
    assert not any("disabled" in w for w in _warnings_of(wire, "canumeric_17"))


def _corpus_tests_ui() -> Path | None:
    import os

    path = Path(os.environ.get("CAQTDM_REPO", "")) / "caQtDM_Tests" / "tests.ui"
    return path if path.is_file() else None


@pytest.mark.skipif(_corpus_tests_ui() is None, reason="caQtDM checkout (CAQTDM_REPO) not available")
def test_tests_ui_writers_without_a_value_never_say_disabled():
    """On the real ``tests`` conversion: the text entries on a channel without a value say
    that they write nothing until the channel is written, a wording true before and after that write; no
    such label says "disabled". canumeric_21/_22/_3 read local channels declared in localChannels, and so
    does canumeric_17 (hideit of cacalc_41, calc ``A`` over its own variable, which holds initialValue), so
    they hold their value and carry no such label."""
    wire = to_wire_dict(caqtdm_file_to_ir(_corpus_tests_ui()))
    labelled = {}
    for node in _nodes(wire["root"]):
        for name in ("canumeric_21", "canumeric_22", "canumeric_3", "canumeric_17"):
            if any(w.startswith(name + ":") for w in node.get("warnings", [])):
                labelled[name] = node
    assert sorted(labelled) == []
    for name, node in labelled.items():
        assert node["type"] == "pv-spinbox", name
        assert node["props"]["hoverLabel"].startswith("No value until "), name
        assert "and this writes nothing until then: " in node["props"]["hoverLabel"], name
    writers = [n for n in _nodes(wire["root"]) if "writes nothing until then" in n["props"].get("hoverLabel", "")]
    # The tests.ui text entries on calcVarX and calcVarY read the formula over the angleVar counter now: they
    # are read-only on a computed channel, as on any other.
    assert writers == []
    entries = [n for n in _nodes(wire["root"]) if n["type"] == "pv-text-input"]
    for variable in ("calcVarX", "calcVarY"):
        (entry,) = [n for n in entries if n["props"]["pv"] == f"formula://{variable}"]
        assert entry["props"]["hoverLabel"].startswith("Read-only: it writes " + variable)
    for node in _nodes(wire["root"]):
        label = node["props"].get("hoverLabel", "")
        assert not label.startswith("No value, disabled"), (node["id"], label)
        assert not any("stays disabled" in w for w in node.get("warnings", [])), node["id"]


def test_readout_on_a_local_held_on_another_page_has_no_label(tmp_path):
    wire = _convert(tmp_path, _tab_ui(["", _local("c", "v", 5.0), _readout("ro", "v")]))
    readout = next(n for n in _nodes(wire["root"]) if n["type"] == "pv-label" and n["props"]["pv"] == "loc://v")
    assert "hoverLabel" not in readout["props"]
    assert wire["localChannels"] == ["loc://v?type=float&init=5.0&precision=3"]


@pytest.mark.parametrize("fixture", sorted(p.name for p in _FIXTURES.glob("*.ui")))
def test_every_calc_consumer_in_every_fixture_says_why(fixture):
    """Every consumer of a calc result or of an init-held local channel, in every fixture,
    carries a specific hoverLabel naming the caCalc behind it."""
    wire = to_wire_dict(caqtdm_file_to_ir(_FIXTURES / fixture))
    for node in _nodes(wire["root"]):
        consumed = [w for w in node.get("warnings", []) if any(mark in w for mark in _CONSUMER_MARKS)]
        if not consumed:
            continue
        label = node.get("props", {}).get("hoverLabel", "")
        assert "No value" in label and "caCalc" in label, (fixture, node["id"], label)
        assert node["props"].get("hoverLabelAlways") is True


def test_the_fixture_sweep_sees_calc_consumers():
    """softpv-local's readout of a not-converted caCalc keeps the sweep above from being empty (the counter
    ``count`` is a formula over its last answer now, so its readout has a value)."""
    wire = to_wire_dict(caqtdm_file_to_ir(_FIXTURES / "softpv-local.ui"))
    labels = [n["props"].get("hoverLabel", "") for n in _nodes(wire["root"]) if n["type"] == "pv-label"]
    assert sum(label.startswith("No value: caQtDM computes") for label in labels) == 1


# --------------------------------------------------------------------------
# Local channels declared up front (localChannels)
# --------------------------------------------------------------------------
def test_operand_less_calc_is_declared_in_local_channels(tmp_path):
    """An operand-less caCalc's loc:// init is listed in localChannels, so it holds whether or not the
    declaring node is drawn; its init is the channel's value, never a formula initialValue."""
    body = _local("set", "setpoint", 2.5) + _readout("r", "setpoint")
    wire = _convert(tmp_path, body)
    assert wire["localChannels"] == ["loc://setpoint?type=float&init=2.5&precision=3"]
    assert wire.get("formulas", []) == []


def test_computed_and_not_converted_calcs_declare_no_local_channel(tmp_path):
    """A computed caCalc is a formula; a not-converted one stays undeclared."""
    body = _calc("c", "v", "A+1", channel="SR:a") + _calc("st", "st", "J", channel="SR:a")
    assert _convert(tmp_path, body).get("localChannels", []) == []


# --------------------------------------------------------------------------
# Connections into a caCalc (the calc follows the sender's channel)
# --------------------------------------------------------------------------
def _numeric(name: str, channel: str, y: int = 200) -> str:
    return f'<widget class="caNumeric" name="{name}">{_geom(0, y, 100, 30)}{_str("channel", channel)}</widget>'


def test_value_connection_makes_the_calc_follow_the_sender_read_only(tmp_path):
    """A caNumeric ``ca://X`` valueChanged -> setValue of an operand-less caCalc: the calc becomes formula
    ``{0}`` bound to the sender's channel with the caCalc's initialValue, recorded in soft_computed; a
    caTextEntry on the soft variable is read-only, and no node but the sender has the sender's channel."""
    body = _local("cacalc_1", "soft", 4.0) + _entry("catextentry_1", "soft") + _numeric("canumeric_1", "ca://X")
    connection = _connection("canumeric_1", "valueChanged(double)", "cacalc_1", "setValue(double)")
    ctx = _collect(tmp_path, body, connection)
    address = ctx.soft["soft"]
    assert address in ctx.soft_computed and address not in ctx.soft_uncarried
    assert parse_calc_url(address)[:2] == ("{0}", {"0": "X"})

    wire = _convert(tmp_path, body, connection)
    formula = _formula(wire, "formula://soft")
    assert formula["expression"] == "{0}" and formula["bindings"] == {"0": "X"}
    assert formula["initialValue"] == 4
    entry = next(n for n in _nodes(wire["root"]) if n["type"] == "pv-text-input")
    assert entry["props"]["pv"] == "formula://soft"
    assert entry["props"]["enabled"] is False
    assert "catextentry_1: it writes soft, a computed soft channel; made read-only" in entry["warnings"]
    sender = next(n for n in _nodes(wire["root"]) if n["type"] == "pv-spinbox")
    assert [n["id"] for n in _nodes(wire["root"]) if n["props"].get("pv") == sender["props"]["pv"]] == [sender["id"]]
    assert wire.get("localChannels", []) == []
    assert not any("connection" in w for n in _nodes(wire["root"]) for w in n.get("warnings", []))


def test_sender_on_the_calcs_own_variable_adds_nothing(tmp_path):
    """tests.ui canumeric_15 (myDouble3) valueChanged -> cacalc_33 (variable myDouble3) setValue: the shared
    channel already carries the connection, so the calc stays the declared local channel, with no warning."""
    body = _local("cacalc_33", "myDouble3", 0.0) + _numeric("canumeric_15", "myDouble3")
    connection = _connection("canumeric_15", "valueChanged(double)", "cacalc_33", "setValue(double)")
    ctx = _collect(tmp_path, body, connection)
    assert ctx.soft == {"myDouble3": "loc://myDouble3"}
    assert ctx.soft_computed == set() and ctx.soft_uncarried == set()
    wire = _convert(tmp_path, body, connection)
    assert wire["localChannels"] == ["loc://myDouble3?type=float&init=0.0&precision=3"]
    assert not any("connection" in w for n in _nodes(wire["root"]) for w in n.get("warnings", []))
    spin = next(n for n in _nodes(wire["root"]) if n["type"] == "pv-spinbox")
    assert spin["props"].get("enabled", True) is True


@pytest.mark.parametrize(
    ("sender", "signal"),
    [
        # tests.ui caclock_5 valueChanged(double) -> cacalc_18 setValue(double): a clock has no channel.
        (f'<widget class="caClock" name="snd">{_geom(0, 200, 50, 50)}</widget>', "valueChanged(double)"),
        # a calc-to-calc relay
        (_calc("snd", "other", "A", channel="SR:a"), "emitSignal(double)"),
        # a message button's click
        (
            f'<widget class="caMessageButton" name="snd">{_geom(0, 200, 50, 20)}{_str("channel", "SR:b")}</widget>',
            "clicked()",
        ),
    ],
)
def test_other_senders_stay_warned_naming_sender_signal_and_slot(tmp_path, sender, signal):
    body = _local("dst", "dst", 1.0) + sender
    connection = _connection("snd", signal, "dst", "setValue(double)")
    ctx = _collect(tmp_path, body, connection)
    assert ctx.soft["dst"] == "loc://dst"
    assert "loc://dst" in ctx.soft_uncarried
    wire = _convert(tmp_path, body, connection)
    expected = softpv.CONNECTION_WARNING.format(
        widget="dst", sender="snd", signal=signal, slot="setValue(double)", key="dst"
    )
    assert any(expected in n.get("warnings", []) for n in _nodes(wire["root"]))


# Whether each of these classes is a channel sender once lowered, from caQtDM's signals. Each carries its
# channel property here, so NOT_CHANNEL_SENDERS, not a missing channel, keeps its valueChanged from being followed
# (caTable's is ``channels``, which the follow never reads).
_NOT_SENDER_CASES = {
    # catable.h:123-124: caTable's only signal is TableDoubleClickedSignal(QString), never a channel value.
    "caTable": _str("channels", "SR:x;SR:y"),
    # caclock.h:103-104: updateTime(QTime); the valueChanged(double) inherited from QwtAbstractSlider is the
    # clock's hand position, not a channel value (tests.ui caclock_5 -> cacalc_18).
    "caClock": _str("channel", "SR:x"),
    # cabitnames.h:32: caBitnames (an EFlag QWidget) declares no signal.
    "caBitnames": _str("channel", "SR:x"),
    # camimedisplay.h:60-61, carowcolmenu.h:109-111: clicked(int), triggered(int), triggerURLWeb(QString).
    "caMimeDisplay": _str("channel", "SR:x"),
}


@pytest.mark.parametrize("cls", sorted(_NOT_SENDER_CASES))
def test_display_classes_are_not_channel_senders(tmp_path, cls):
    assert cls in softpv.NOT_CHANNEL_SENDERS
    sender = f'<widget class="{cls}" name="snd">{_geom(0, 200, 50, 50)}{_NOT_SENDER_CASES[cls]}</widget>'
    body = _local("dst", "dst", 1.0) + sender
    connection = _connection("snd", "valueChanged(double)", "dst", "setValue(double)")
    ctx = _collect(tmp_path, body, connection)
    assert ctx.soft["dst"] == "loc://dst"
    assert "loc://dst" in ctx.soft_uncarried and "loc://dst" not in ctx.soft_computed


def test_not_channel_senders_is_explicit_and_keeps_every_current_exclusion():
    """The list names its classes itself, so a class lowered out of PLACEHOLDER_CLASSES stays excluded; today it
    holds caCalc and every placeholder."""
    assert isinstance(softpv.NOT_CHANNEL_SENDERS, frozenset)
    assert {"caCalc", *PLACEHOLDER_CLASSES} <= softpv.NOT_CHANNEL_SENDERS


def test_calc_with_operands_receiving_set_value_stays_warned(tmp_path):
    body = _calc("dst", "dst", "A*2", _geom(0, 0, 80, 20), channel="SR:b") + _numeric("snd", "SR:x")
    connection = _connection("snd", "valueChanged(double)", "dst", "setValue(double)")
    wire = _convert(tmp_path, body, connection)
    node = next(n for n in _nodes(wire["root"]) if n["type"] == "unknown-widget")
    reason = next(w for w in node["warnings"] if "is not converted" in w)
    assert "it receives the connection snd.valueChanged(double) -> setValue(double), which is not carried" in reason


# --------------------------------------------------------------------------
# GenSoftPV and internal://
# --------------------------------------------------------------------------
def _gensoftpv(name: str, variable: str, extra: str = "") -> str:
    return (
        f'<widget class="genSoftPV" name="{name}">{_geom(300, 0, 50, 20)}{_str("variable", variable)}{extra}</widget>'
    )


def test_gensoftpv_declares_its_internal_channel(tmp_path):
    body = _gensoftpv("gen", "SETPOINT", _str("value", "2.5")) + _readout("r", "internal://SETPOINT")
    wire = _convert(tmp_path, body)
    assert wire["localChannels"] == ["loc://SETPOINT?type=float&init=2.5&precision=3"]
    reader = next(n for n in _nodes(wire["root"]) if n["geometry"]["y"] == 100)
    assert reader["props"]["pv"] == "loc://SETPOINT"
    assert not any("internal" in w for w in reader.get("warnings", []))


def test_gensoftpv_types_and_defaults(tmp_path):
    body = (
        _gensoftpv("a", "I", _enum("dataType", "genSoftPV::Long") + _str("value", "7"))
        + _gensoftpv("b", "S", _enum("dataType", "genSoftPV::String") + _str("value", "a b"))
        + _gensoftpv("c", "D")
    )
    assert _convert(tmp_path, body)["localChannels"] == [
        "loc://I?type=int&init=7&precision=3",
        "loc://S?type=str&init=a%20b&precision=3",
        "loc://D?type=float&init=0.0&precision=3",
    ]


def test_internal_channel_not_carried_warns_with_its_reason(tmp_path):
    """internalplugintest.ui: a counter generator, an alarm field and a name no genSoftPV defines."""
    body = (
        _gensoftpv("gen", "COUNT", _enum("mode", "genSoftPV::Counter"))
        + _readout("count", "internal://COUNT", 100)
        + _readout("hihi", "internal://COUNT.HIHI", 130)
        + _readout("ramp", "internal://RAMP", 160)
    )
    wire = _convert(tmp_path, body)
    warnings = {
        n["geometry"]["y"]: [w for w in n.get("warnings", []) if "internal plugin" in w] for n in _nodes(wire["root"])
    }
    (count,) = warnings[100]
    assert "generates its value (mode Counter), which is not carried" in count
    (hihi,) = warnings[130]
    assert "its field HIHI" in hihi
    (ramp,) = warnings[160]
    assert "no genSoftPV on this screen defines it" in ramp


# --- caQtDM soft channels carry precision 3 (mutexKnobData.cpp:333, 390) ------------------------


def test_every_soft_channel_declaration_states_precision_3(tmp_path):
    """A caCalc's and a genSoftPV's declaration ends with ``&precision=3``, whatever their type; a
    reader keeps the bare ``loc://name``, so the query is stated once, by the declaration."""
    body = (
        f'<widget class="caCalc" name="set">{_geom(0, 0, 0, 0)}{_str("variable", "setpoint")}'
        f"{_double('initialValue', 2.5)}</widget>"
        + _gensoftpv("a", "I", _enum("dataType", "genSoftPV::Long") + _str("value", "7"))
        + _gensoftpv("b", "S", _enum("dataType", "genSoftPV::String"))
        + _readout("r", "setpoint")
        + _readout("i", "internal://I", 130)
    )
    wire = _convert(tmp_path, body)
    assert wire["localChannels"] == [
        "loc://I?type=int&init=7&precision=3",
        "loc://S?type=str&init=&precision=3",
        "loc://setpoint?type=float&init=2.5&precision=3",
    ]
    assert all(c.endswith(softpv.SOFT_PRECISION) for c in wire["localChannels"])
    readers = {n["props"]["pv"] for n in _nodes(wire["root"]) if n["geometry"]["y"] in (100, 130)}
    assert readers == {"loc://setpoint", "loc://I"}


# --------------------------------------------------------------------------
# caCalc label look, self-holding calcs, regex and %QRect calcs
# --------------------------------------------------------------------------
def _label_of(wire: dict) -> dict:
    return next(n for n in _nodes(wire["root"]) if n.get("type") == "pv-label")


def test_readout_without_precision_shows_two_decimals_and_fits_its_text(tmp_path):
    """caCalc's constructor: precision 2 and WidthAndHeight font scaling (cacalc.cpp:50-52)."""
    body = _calc("sum", "sum", "A*2", geom=_geom(10, 10, 80, 20), channel="SR:a")
    node = _label_of(_convert(tmp_path, body))
    assert node["props"]["precision"] == 2
    assert node["props"]["precisionFromPV"] is False
    assert node["props"]["fitText"] is True


def test_readout_with_height_scaling_does_not_fit_its_text(tmp_path):
    body = (
        f'<widget class="caCalc" name="sum">{_geom(10, 10, 80, 20)}{_str("variable", "sum")}'
        f"{_str('calc', 'A*2')}{_str('channel', 'SR:a')}{_enum('fontScaleMode', 'caCalc::Height')}</widget>"
    )
    assert "fitText" not in _label_of(_convert(tmp_path, body))["props"]


def test_calc_that_is_its_own_value_holds_its_initial_value(tmp_path):
    """tests.ui hideit: calc ``A`` over its own variable; caQtDM starts it at initialValue
    (caqtdm_lib.cpp:1622-1626) and each recompute gives that back."""
    body = (
        f'<widget class="caCalc" name="hideit">{_geom(10, 10, 80, 20)}{_str("variable", "hideit")}'
        f"{_str('calc', 'A')}{_str('channel', 'hideit')}{_double('initialValue', 1.0)}</widget>"
    )
    wire = _convert(tmp_path, body)
    assert wire["localChannels"] == ["loc://hideit?type=float&init=1.0&precision=3"]
    node = _label_of(wire)
    assert node["props"]["pv"].startswith("loc://hideit")
    assert not any("cycle" in w.lower() or "own" in w for w in node.get("warnings", []))


def _counter(name: str, variable: str, calc: str, y: int = 10, init: float | None = None, **channels: str) -> str:
    props = _str("variable", variable) + _str("calc", calc)
    props += "".join(_str(prop, value) for prop, value in channels.items())
    props += _double("initialValue", init) if init is not None else ""
    return f'<widget class="caCalc" name="{name}">{_geom(10, y, 76, 21)}{props}</widget>'


def _pv_at(wire: dict, y: int) -> str:
    """The channel of the counter node drawn at ``y`` (see :func:`_counter`)."""
    return next(n for n in _nodes(wire["root"]) if n.get("geometry") == {"x": 10, "y": y, "width": 76, "height": 21})[
        "props"
    ]["pv"]


def test_counter_with_wrap_reads_its_last_answer(tmp_path):
    """tests.ui angleVar (cacalc_21), TST-CAQTDM-MAIN ANG: calc ``A>=360?A=0:A+5`` over its own variable.
    caQtDM recomputes it from its own last value on each refresh of its soft channel, every 2/5 s
    (mutexKnobData.cpp:713, caqtdm_lib.cpp:9354), starting from initialValue (caqtdm_lib.cpp:1622-1626)."""
    wire = _convert(tmp_path, _counter("cacalc_21", "angleVar", "A&gt;=360?A=0:A+5", init=10.0, channel="angleVar"))
    node = next(n for n in _nodes(wire["root"]) if n.get("geometry", {}).get("width") == 76)
    assert node["type"] == "pv-label"
    assert node["props"]["precision"] == 2 and node["props"]["fitText"] is True
    formula = _formula(wire, node["props"]["pv"])
    assert "{prev}" in formula["expression"] and "{0}" not in formula["expression"]
    assert formula.get("bindings", {}) == {}
    assert formula["initialValue"] == 10.0
    assert formula["periodMs"] == 400
    assert not wire.get("localChannels")
    assert not any("not converted" in w or "itself" in w for w in node.get("warnings", []))


def test_counter_with_channel_operands_binds_them(tmp_path):
    """TST-CAQTDM-MAIN testVAR: ``A>=C?A=0:A+B`` over itself, a step channel and a limit channel."""
    body = _counter("cacalc", "testVAR", "A&gt;=C?A=0:A+B", channel="testVAR", channelB="SR:inc", channelC="SR:hopr")
    formula = _formula(wire := _convert(tmp_path, body), _pv_at(wire, 10))
    assert sorted(formula["bindings"].values()) == ["SR:hopr", "SR:inc"]
    assert "{prev}" in formula["expression"] and formula["periodMs"] == 400


def test_calc_over_a_counter_binds_the_counter(tmp_path):
    """tests.ui calcVarX (cacalc_22): ``SIN(A*3.1416/180)`` over angleVar. The counter is bound, never
    inlined: inlined, its last answer would be the reader's own."""
    body = _counter("cacalc_21", "angleVar", "A&gt;=360?A=0:A+5", channel="angleVar")
    body += _counter("cacalc_22", "calcVarX", "SIN(A*3.1416/180)", y=40, channel="angleVar")
    wire = _convert(tmp_path, body)
    counter = _pv_at(wire, 10)
    formula = _formula(wire, _pv_at(wire, 40))
    assert formula["bindings"] == {"0": counter}
    assert "{prev}" not in formula["expression"] and "periodMs" not in formula
    assert _formula(wire, counter)["periodMs"] == 400


def test_chain_of_dependents_on_a_counter(tmp_path):
    """tests.ui angleVariation -> calcVariationX -> QRectDrive shape, and cacalc_68 (a>5 over testtest): each
    dependent reads the counter's formula; a counter over another counter reads both its own last answer
    and the other's formula."""
    body = _counter("c0", "base", "A&lt;100?a+1:a", channel="base")
    body += _counter("c1", "step", "A+1", y=40, channel="base")
    body += _counter("c2", "out", "A*2", y=70, channel="step")
    body += _counter("c3", "acc", "A+B", y=100, channel="acc", channelB="base")
    wire = _convert(tmp_path, body)
    base = _pv_at(wire, 10)
    out = _formula(wire, _pv_at(wire, 70))
    assert out["bindings"] == {"0": base} and out["expression"] == "({0} + 1) * 2"
    acc = _formula(wire, _pv_at(wire, 100))
    assert acc["bindings"] == {"0": base} and acc["expression"] == "{prev} + {0}" and acc["periodMs"] == 400
    assert len([f for f in wire["formulas"] if f.get("periodMs")]) == 2
    assert not any(n.get("type") == "unknown-widget" for n in _nodes(wire["root"]))


@pytest.mark.parametrize(("rate", "period"), [(1, 2000), (10, 200), (0, 2000), (50, 100)])
def test_monitor_rate_sets_the_counter_period(tmp_path, rate, period):
    """2000/maxdisplayrate ms (a rate below 1 counts as 1), never under the 100 ms a formula period allows."""
    variable = 'n.{"caqtdm_monitor":{"maxdisplayrate":' + str(rate) + "}}"
    wire = _convert(tmp_path, _counter("c", variable, "A+1", channel="n"))
    assert _formula(wire, _pv_at(wire, 10))["periodMs"] == period


def test_regex_calc_over_a_channel_is_a_formula_of_its_text(tmp_path):
    """tests.ui cacalc on mystring ``%/RESET/``: 1 while channel A's text is RESET, else 0."""
    body = _calc("r", "r", "%/RESET/", geom=_geom(10, 10, 80, 20), channel="SR:state")
    wire = _convert(tmp_path, body)
    formula = _formula(wire, _label_of(wire)["props"]["pv"])
    assert formula["expression"] == "1 if label({0}) == 'RESET' else 0"
    assert list(formula["bindings"].values()) == ["SR:state"]


def test_regex_calc_over_a_computed_calc_stays_uncarried(tmp_path):
    body = _calc("s", "s", "A+1", channel="SR:a") + _calc("r", "r", "%/RESET/", geom=_geom(10, 10, 80, 20), channel="s")
    wire = _convert(tmp_path, body)
    assert not any(n.get("type") == "pv-label" and "label(" in str(n) for n in _nodes(wire["root"]))
    assert all("label(" not in f["expression"] for f in wire.get("formulas", []))


def test_qrect_calc_over_soft_channels_shows_its_text(tmp_path):
    """wmsignal_toolbox_resize: a %QRect calc over soft variables shows ``QRect=ok`` once they update
    (cacalc.cpp:162-165, caqtdm_lib.cpp:5072-5121); the geometry it sets is not carried."""
    body = _calc("w", "w", "", channel="") + _calc(
        "q", "q", "%QRect{A,10,100,50}", geom=_geom(10, 10, 120, 20), channel="w"
    )
    wire = _convert(tmp_path, body)
    # Drawn as caCalc draws any text, a fitted label (cacalc.cpp:50).
    node = next(n for n in _nodes(wire["root"]) if n["props"].get("text") == softpv.QRECT_TEXT)
    assert node["type"] == "pv-label" and node["props"]["fitText"] is True
    assert any("%QRect" in w for w in node.get("warnings", []))


def test_qrect_calc_over_a_hardware_channel_stays_a_placeholder(tmp_path):
    body = _calc("q", "q", "%QRect{A,10,100,50}", geom=_geom(10, 10, 120, 20), channel="SR:w")
    wire = _convert(tmp_path, body)
    assert not any(n["props"].get("text") == softpv.QRECT_TEXT for n in _nodes(wire["root"]))


def test_strip_chart_trace_of_a_computed_calc_is_a_formula_reference(tmp_path):
    """tests.ui caStripPlot on a caCalc: the trace channel is interned like any other."""
    plot = f'<widget class="caStripPlot" name="plot">{_geom(0, 50, 300, 200)}{_str("channels", "sum")}</widget>'
    wire = _convert(tmp_path, _calc("sum", "sum", "A+1", channel="SR:a") + plot)
    chart = next(n for n in _nodes(wire["root"]) if n.get("type") == "strip-chart")
    pv = chart["props"]["traces"][0]["pv"]
    assert pv.startswith("formula://")
    _formula(wire, pv)


def test_readout_font_is_fitted_to_the_value_it_starts_from(tmp_path):
    """tests.ui cacalc_3 (31x16, WidthAndHeight): the start font fits ``50.00``, not an empty text."""
    from pydmconverter.caqtdm.fonts import fitted_font_px

    body = (
        f'<widget class="caCalc" name="cacalc_3">{_geom(10, 10, 31, 16)}{_str("variable", "mySoft1")}'
        f"{_double('initialValue', 50.0)}</widget>"
    )
    node = _label_of(_convert(tmp_path, body))
    assert node["props"]["fontSize"] == fitted_font_px(None, 31, 16, "50.00")
    assert node["props"]["fitText"] is True


@pytest.mark.parametrize(
    ("channel_a", "channel_b", "plugin"),
    [("bsread://CHANNEL-1", "bsread://CHANNEL-2", "bsread"), ("demo://BIDON1", "ACM:TEST:AO", "demo")],
)
def test_calc_over_a_plugin_channel_warns_as_a_plain_reader(tmp_path, channel_a, channel_b, plugin):
    """bsreadtest.ui SUB1 (``B-A`` over bsread://), tests.ui divide (``A*B`` over demo://BIDON1): a calc over
    a channel of a plugin CANOPY has no counterpart for keeps the address in its formula, as a plain reader
    keeps it in its ``pv``, and the caCalc's own node carries the same plugin warning (ND-73)."""
    body = _calc("sub", "SUB1", "B-A", channel=channel_a, channelB=channel_b)
    body += _readout("plain", channel_a, y=150)
    wire = _convert(tmp_path, body)
    (formula,) = wire["formulas"]
    assert channel_a in formula["bindings"].values()
    nodes = {n["props"].get("pv"): n for n in _nodes(wire["root"]) if n["type"] != "absolute-canvas"}
    expected = f"caQtDM channel {channel_a!r} has the prefix {plugin!r}, which CANOPY does not serve"
    assert any(w.startswith(expected) for w in nodes[f"formula://{formula['name']}"].get("warnings", []))
    assert any(w.startswith(expected) for w in nodes[channel_a].get("warnings", []))
