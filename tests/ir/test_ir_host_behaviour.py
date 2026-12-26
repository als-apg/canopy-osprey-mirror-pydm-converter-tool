"""The IR layer for spec 0.4.0-als.4 (caQtDM host behaviour): the screen, macro and formula
fields, the window actions, the hover props, the macro-chooser and the calc URL's reserved keys.

The caQtDM lowerers write through these; nothing here sets them from a source file.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from pydmconverter.ir.builder import IRBuilder
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.formula import (
    CALC_INITIAL_VALUE_KEY,
    CALC_NAME_KEY,
    CALC_PERIOD_KEY,
    calc_url_keys,
    parse_calc,
    parse_calc_url,
)
from pydmconverter.ir.ids import FormulaPool, IdAllocator
from pydmconverter.ir.model import (
    MACRO_CHOOSER_TYPE,
    FormulaDeclaration,
    MacroDeclaration,
    MacroDerivation,
    MaximizeDisplayAction,
    PrintDisplayAction,
    ReloadDisplayAction,
    ScreenIR,
    action_dict,
)
from pydmconverter.ir.registry import VendoredRegistry
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.ir.source import NODE_PROPS, SourceNode


def _builder() -> IRBuilder:
    return IRBuilder(VendoredRegistry())


def _build(builder: IRBuilder | None = None, top_level=(), **kw) -> ScreenIR:
    kw.setdefault("screen_id", "s")
    kw.setdefault("title", "S")
    kw.setdefault("source_type", "caqtdm-converter")
    kw.setdefault("size", (200, 100))
    return (builder or _builder()).build_screen(top_level=list(top_level), **kw)


def _label(channel: str) -> SourceNode:
    return SourceNode(qt_class="PyDMLabel", qt_props={"channel": channel}, geometry=(0, 0, 50, 20))


# --- screen metadata and local channels -------------------------------------------------------


def test_source_file_and_color_mode_reach_the_wire():
    wire = to_wire_dict(_build(source_file="/ops/screens/main.ui", color_mode="light"))
    assert wire["metadata"]["source"] == {"type": "caqtdm-converter", "sourceFile": "/ops/screens/main.ui"}
    assert wire["metadata"]["colorMode"] == "light"
    assert validate_screen_json(wire) == []


def test_absent_new_fields_leave_the_wire_unchanged():
    """No caller sets them: the wire has no new key, so the Phoebus, EDM and PyDM goldens hold."""
    wire = to_wire_dict(_build())
    assert "localChannels" not in wire
    assert set(wire["metadata"]) == {"title", "source", "size"}
    assert wire["metadata"]["source"] == {"type": "caqtdm-converter"}


def test_color_mode_accepts_only_light():
    with pytest.raises(ValidationError):
        _build(color_mode="dark")


def test_local_channels_emitter_dedupes_in_first_sight_order():
    builder = _builder()
    builder.add_local_channel("loc://b?type=float&init=1")
    builder.add_local_channel("loc://a?type=float&init=0")
    builder.add_local_channel("loc://b?type=float&init=1")
    screen = _build(builder, local_channels=["loc://c", "loc://a?type=float&init=0"])
    wire = to_wire_dict(screen)
    assert wire["localChannels"] == ["loc://b?type=float&init=1", "loc://a?type=float&init=0", "loc://c"]
    assert validate_screen_json(wire) == []


def test_local_channel_must_be_a_loc_address():
    with pytest.raises(ValueError, match="loc://"):
        _builder().add_local_channel("ca://X:1")
    with pytest.raises(ValidationError):
        ScreenIR.model_validate(
            {**to_wire_dict(_build()), "localChannels": ["X:1"]},
        )


def test_local_channel_macros_are_declared_and_renamed():
    builder = _builder()
    builder.add_local_channel("loc://${P}gain?type=float&init=2")
    builder.add_local_channel("loc://${6X}v")
    screen = _build(builder)
    assert {m.name for m in screen.macros} == {"P", "M_6X"}
    assert screen.local_channels == ["loc://${P}gain?type=float&init=2", "loc://${M_6X}v"]


# --- macros ---------------------------------------------------------------------------------


def test_macro_host_value_and_derived_from_reach_the_wire():
    macros = [
        MacroDeclaration(name="FILE", default="", host_value="file-name"),
        MacroDeclaration(
            name="DEV",
            default="X",
            derived_from=MacroDerivation(macro="FILE", pattern=r"(\w+)\.ui", replacement=r"\1"),
        ),
    ]
    wire = to_wire_dict(_build(macros=macros))
    assert wire["macros"] == [
        {"name": "FILE", "default": "", "hostValue": "file-name"},
        {
            "name": "DEV",
            "default": "X",
            "derivedFrom": {"macro": "FILE", "pattern": r"(\w+)\.ui", "replacement": r"\1"},
        },
    ]
    assert validate_screen_json(wire) == []


@pytest.mark.parametrize("value", ["file-name", "file-path", "file", "start-time", "start-date"])
def test_every_host_value_is_accepted(value):
    assert MacroDeclaration(name="M", default="", host_value=value).host_value == value


def test_unknown_host_value_is_rejected():
    with pytest.raises(ValidationError):
        MacroDeclaration(name="M", default="", host_value="hostname")


# --- formulas: initial value and name hint ----------------------------------------------------


def test_formula_initial_value_reaches_the_wire_even_when_zero():
    pool = FormulaPool(IdAllocator())
    pool.intern("{0} + 1", {"0": "X:1"}, initial_value=0)
    decl = pool.declarations[0]
    assert decl.initial_value == 0
    builder = _builder()
    builder.formulas.intern("{0} + 1", {"0": "X:1"}, initial_value=0)
    wire = to_wire_dict(_build(builder))
    assert wire["formulas"][0]["initialValue"] == 0
    assert validate_screen_json(wire) == []


def test_calcs_differing_only_in_initial_value_stay_apart():
    pool = FormulaPool(IdAllocator())
    a = pool.intern("{0} * 2", {"0": "X:1"}, initial_value=0)
    b = pool.intern("{0} * 2", {"0": "X:1"}, initial_value=5)
    c = pool.intern("{0} * 2", {"0": "X:1"}, initial_value=5)
    assert a != b
    assert b == c
    assert [d.initial_value for d in pool.declarations] == [0, 5]


def test_identical_expressions_under_two_names_give_two_declarations():
    pool = FormulaPool(IdAllocator())
    a = pool.intern("{0} + {1}", {"0": "X:1", "1": "X:2"}, name="sum")
    b = pool.intern("{0} + {1}", {"0": "X:1", "1": "X:2"}, name="total")
    again = pool.intern("{0} + {1}", {"0": "X:1", "1": "X:2"}, name="sum")
    assert (a, b, again) == ("sum", "total", "sum")
    assert [d.name for d in pool.declarations] == ["sum", "total"]


@pytest.mark.parametrize("hint", ["${P}sum", "$(P)sum", "a${P}"])
def test_a_macro_bearing_hint_gives_an_allocated_name(hint):
    pool = FormulaPool(IdAllocator())
    assert pool.intern("{0}", {"0": "X:1"}, name=hint) == "f-001"


def test_a_hint_is_used_only_while_free():
    pool = FormulaPool(IdAllocator())
    assert pool.intern("{0}", {"0": "X:1"}, name="calc") == "calc"
    assert pool.intern("{0} + 1", {"0": "X:1"}, name="calc") == "f-001"


def test_a_hint_shaped_like_an_allocated_name_is_not_taken():
    """``f-NNN`` belongs to the allocator, which may hand it out later."""
    pool = FormulaPool(IdAllocator())
    assert pool.intern("{0}", {"0": "X:1"}, name="f-002") == "f-001"
    assert pool.intern("{0} + 1", {"0": "X:1"}) == "f-002"
    assert [d.name for d in pool.declarations] == ["f-001", "f-002"]


def test_a_json_suffix_is_stripped_from_the_hint():
    pool = FormulaPool(IdAllocator())
    assert pool.intern("{0}", {"0": "X:1"}, name='calc1.{"type":"float","init":0}') == "calc1"
    assert pool.intern("{0} + 1", {"0": "X:1"}, name='.{"type":"float"}') == "f-001"


def test_a_hint_without_a_name_behaves_as_before():
    pool = FormulaPool(IdAllocator())
    assert pool.intern("{0}", {"0": "X:1"}) == "f-001"
    assert pool.intern("{0}", {"0": "X:1"}, name=None) == "f-001"


# --- calc:// reserved keys ------------------------------------------------------------------


def test_reserved_key_names():
    assert (CALC_INITIAL_VALUE_KEY, CALC_NAME_KEY, CALC_PERIOD_KEY) == ("~initialValue", "name", "~periodMs")


@pytest.mark.parametrize("variable", ["initialValue", "periodMs"])
def test_a_pydm_variable_named_like_a_formula_field_is_an_input(variable):
    """PyDM reserves only ``expr``, ``update`` and ``name``: a calc may call its variable either of these."""
    parsed = parse_calc(f"calc://c?{variable}=ca://X&expr={variable}*2")
    assert (parsed.expression, parsed.bindings) == (f"{variable}*2", {variable: "X"})
    assert (parsed.initial_value, parsed.period_ms) == (None, None)
    assert parse_calc_url(f"calc://c?{variable}=5&A=ca://X&expr=A*{variable}") == ("A*5", {"A": "X"})


@pytest.mark.parametrize("initial", [0, 5, -1.5, "idle"])
def test_calc_url_keys_round_trip(initial):
    url = "calc://c?0=ca://X:1&1=loc://g&expr={0}%2B{1}" + calc_url_keys(initial_value=initial, name="SR:sum&x")
    parsed = parse_calc(url)
    assert parsed.expression == "{0}+{1}"
    assert parsed.bindings == {"0": "X:1", "1": "loc://g"}
    assert parsed.initial_value == initial
    assert type(parsed.initial_value) is type(initial)
    assert parsed.name == "SR:sum&x"


def test_reserved_keys_are_never_bindings_or_inlined():
    url = "calc://c?A=ca://X&expr=A+initialValue" + calc_url_keys(initial_value=5, name="n")
    assert parse_calc_url(url) == ("A+initialValue", {"A": "X"})


def test_calc_url_keys_is_empty_without_values():
    assert calc_url_keys() == ""
    parsed = parse_calc("calc://c?A=ca://X&expr=A")
    assert (parsed.initial_value, parsed.name) == (None, None)


def test_hoist_copies_initial_value_and_name_onto_the_declaration():
    """A calc URL with the reserved keys, through the builder, becomes a named formula with its
    initial value; a rule reading the same calc shares the declaration."""
    from pydmconverter.ir.source import RuleSpec

    url = "calc://c?0=ca://X:1&expr={0}*2" + calc_url_keys(initial_value=5, name="SR:dbl")
    node = _label(url)
    node.rules = [
        RuleSpec(target_property="visible", name="v", pvs=[(url, True)], conditions=[("{0} > 0", True)], default=False)
    ]
    screen = _build(top_level=[node])
    assert screen.formulas == [
        FormulaDeclaration(name="SR:dbl", expression="{0}*2", bindings={"0": "X:1"}, initial_value=5)
    ]
    label = screen.root.children[0]
    assert label.props["pv"] == "formula://SR:dbl"
    assert label.rules[0].pvs[0].name == "formula://SR:dbl"
    assert validate_screen_json(to_wire_dict(screen)) == []


def test_hoist_in_a_nested_prop_carries_the_keys():
    builder = _builder()
    url = "calc://c?0=ca://X&expr={0}" + calc_url_keys(initial_value=1)
    assert builder._hoist_formulas({"pageChannel": {"channel": url}}) == {"pageChannel": {"channel": "formula://f-001"}}
    assert builder.formulas.declarations[0].initial_value == 1


def test_period_round_trips_keeps_formulas_apart_and_reaches_the_wire():
    url = "calc://c?expr={prev}%2B1" + calc_url_keys(initial_value=0, name="n", period_ms=400)
    parsed = parse_calc(url)
    assert (parsed.expression, parsed.bindings, parsed.period_ms) == ("{prev}+1", {}, 400)
    assert parse_calc("calc://c?A=ca://X&expr=A").period_ms is None
    pool = FormulaPool(IdAllocator())
    assert pool.intern("{prev}+1", {}, period_ms=400) != pool.intern("{prev}+1", {}, period_ms=200)
    builder = _builder()
    assert builder._hoist_formulas({"pv": url}) == {"pv": "formula://n"}
    wire = to_wire_dict(_build(builder))
    assert wire["formulas"][0]["periodMs"] == 400
    assert validate_screen_json(wire) == []


def test_a_calc_bound_in_a_calc_is_its_formula():
    """A binding that is itself a calc:// URL names that formula, so a reader shares the declaration."""
    inner = "calc://i?expr={prev}%2B1" + calc_url_keys(name="count", period_ms=400)
    outer = "calc://o?0=" + inner.replace("%", "%25").replace("&", "%26") + "&expr={0}*2"
    builder = _builder()
    assert builder._hoist_formulas({"a": inner, "b": outer}) == {"a": "formula://count", "b": "formula://f-001"}
    outer_decl = builder.formulas.declarations[1]
    assert outer_decl.bindings == {"0": "formula://count"}
    assert len(builder.formulas.declarations) == 2


# --- actions, hover props, macro-chooser ----------------------------------------------------


def test_window_actions_dump_to_their_wire_form():
    assert action_dict(ReloadDisplayAction()) == {"type": "reload_display"}
    assert action_dict(PrintDisplayAction()) == {"type": "print_display"}
    assert action_dict(MaximizeDisplayAction()) == {"type": "maximize_display"}
    assert action_dict(MaximizeDisplayAction(full_screen=True)) == {"type": "maximize_display", "fullScreen": True}


def test_window_actions_on_a_node_validate():
    node = _label("ca://X")
    node.node_props["actions"] = [
        action_dict(ReloadDisplayAction()),
        action_dict(PrintDisplayAction()),
        action_dict(MaximizeDisplayAction(full_screen=False)),
    ]
    screen = _build(top_level=[node])
    assert [a["type"] for a in screen.root.children[0].props["actions"]] == [
        "reload_display",
        "print_display",
        "maximize_display",
    ]
    assert validate_screen_json(to_wire_dict(screen)) == []


def test_hover_props_are_node_props():
    assert {"hoverText", "hoverShowsChannels", "hoverDisplay"} <= NODE_PROPS


def test_hover_props_reach_any_node_and_validate():
    node = _label("ca://X")
    node.node_props.update(
        hoverText="Beam current",
        hoverShowsChannels=True,
        hoverDisplay={"file": "detail.ui", "macros": {"P": "SR"}, "delayMs": 300},
    )
    screen = _build(top_level=[node])
    props = screen.root.children[0].props
    assert props["hoverText"] == "Beam current"
    assert props["hoverShowsChannels"] is True
    assert props["hoverDisplay"] == {"file": "detail.ui", "macros": {"P": "SR"}, "delayMs": 300}
    assert validate_screen_json(to_wire_dict(screen)) == []


def test_macro_chooser_builds_from_its_registry_entry():
    assert MACRO_CHOOSER_TYPE == "macro-chooser"
    node = SourceNode(
        qt_class=None,
        registry_id=MACRO_CHOOSER_TYPE,
        qt_props={
            "caMacroName": "DEV",
            "caEntry": "list",
            "caChoices": ["", "a", "b"],
            "caReloadOnChange": True,
            "caAddsMissingMacro": False,
            "channel": "ca://SR:enum",
            "caNameChannel": "ca://SR:name",
            "caValueChannel": "loc://v",
            "caIndexChannel": "ca://SR:index",
        },
        geometry=(0, 0, 100, 20),
    )
    screen = _build(top_level=[node])
    chooser = screen.root.children[0]
    assert chooser.type == "macro-chooser"
    assert chooser.props == {
        "macroName": "DEV",
        "entry": "list",
        "choices": ["", "a", "b"],
        "reloadOnChange": True,
        "addsMissingMacro": False,
        "pv": "SR:enum",
        "nameChannel": "SR:name",
        "valueChannel": "loc://v",
        "indexChannel": "SR:index",
    }
    assert validate_screen_json(to_wire_dict(screen)) == []
