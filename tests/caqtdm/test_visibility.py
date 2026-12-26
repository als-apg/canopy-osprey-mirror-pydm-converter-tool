"""caQtDM visibility -> ``visible`` rules.

StaticV adds nothing; IfNotZero / IfZero test channel A, and are not carried with channels B to D
set; Calc goes through ``translate_calc`` (J is severity). A hide condition that is not carried
leaves the widget visible, warns, and enters it in ``ctx.uncarried_hide``; a background-mode
caFrame toggles only its background and is never entered there.
"""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from pydmconverter.caqtdm import visibility
from pydmconverter.caqtdm.ir_adapter import Context, caqtdm_file_to_ir
from pydmconverter.caqtdm.parser import CaWidget
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.test_calc import REGEX_SHAPES_NOT_CARRIED
from tests.caqtdm.ui_xml import enum as _enum, geom as _geom


def _str(name: str, value: str) -> str:
    return f'<property name="{name}"><string>{escape(value)}</string></property>'


def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "screen.ui"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 400, 300)}\n{body}\n</widget>\n</ui>\n',
        encoding="utf-8",
    )
    return path


def _widget(cls: str, mode: str, props: str = "", name: str = "w", inner: str = "") -> str:
    # Fixtures rule: colour classes say colorMode Static, so the colours step leaves them be.
    colour = _enum("colorMode", f"{cls}::Static") if cls in ("caGraphics", "caPolyLine", "caLabel") else ""
    vis = _enum("visibility", f"{cls}::{mode}")
    return f'<widget class="{cls}" name="{name}">{_geom(10, 10, 100, 40)}{colour}{vis}{props}{inner}</widget>'


def _calc_widget(variable: str, calc: str, channel: str = "SR:a", name: str = "soft") -> str:
    return (
        f'<widget class="caCalc" name="{name}">{_geom(0, 0, 0, 0)}{_str("variable", variable)}'
        f"{_str('calc', calc)}{_str('channel', channel)}{_enum('visibility', 'caCalc::StaticV')}</widget>"
    )


@pytest.fixture
def converted(tmp_path, monkeypatch):
    """Convert a body; return (wire, ctx) with the Context the visibility step saw."""
    seen: dict[str, Context] = {}
    original = visibility.run

    def spy(ctx: Context) -> None:
        seen["ctx"] = ctx
        original(ctx)

    monkeypatch.setattr(visibility, "run", spy)

    def convert(body: str) -> tuple[dict, Context]:
        wire = to_wire_dict(caqtdm_file_to_ir(_write(tmp_path, body)))
        assert validate_screen_json(wire) == []
        return wire, seen["ctx"]

    return convert


def _node(wire: dict, name: str) -> dict:
    """The widget under test: the last top-level node (wire nodes carry no source name)."""
    return wire["root"]["children"][-1]


def _widget_named(ctx: Context, name: str) -> CaWidget:
    def walk(widget: CaWidget):
        for child in widget.children:
            yield child
            yield from walk(child)

    (found,) = [w for w in walk(ctx.screen.root) if w.name == name]
    return found


def _visible_rules(node: dict) -> list[dict]:
    return [rule for rule in node.get("rules", []) if rule.get("targetProperty") == "visible"]


def _warnings(node: dict) -> list[str]:
    return [w if isinstance(w, str) else w.get("message", str(w)) for w in node.get("warnings", [])]


def _pv_names(rule: dict) -> list[str]:
    return [pv["name"] if isinstance(pv, dict) else pv for pv in rule.get("pvs", [])]


def _single_condition(rule: dict) -> tuple[str, object]:
    (condition,) = rule["conditions"]
    return condition["expression"], condition["value"]


# --------------------------------------------------------------------------
# Modes
# --------------------------------------------------------------------------
def test_static_adds_nothing(converted):
    wire, ctx = converted(_widget("caLabel", "StaticV", _str("channel", "SR:a") + _str("text", "x")))
    node = _node(wire, "w")
    assert _visible_rules(node) == []
    assert ctx.uncarried_hide == set()


def test_missing_visibility_is_static(converted):
    body = '<widget class="caLabel" name="w">' + _geom(10, 10, 100, 40) + _enum("colorMode", "caLabel::Static")
    wire, _ = converted(body + _str("text", "x") + "</widget>")
    assert _visible_rules(_node(wire, "w")) == []


@pytest.mark.parametrize(("mode", "expression"), [("IfNotZero", "{0} != 0"), ("IfZero", "{0} == 0")])
def test_if_zero_modes_test_channel_a(converted, mode, expression):
    wire, ctx = converted(_widget("caGraphics", mode, _str("channel", "SR:a")))
    (rule,) = _visible_rules(_node(wire, "w"))
    assert _pv_names(rule) == ["SR:a"]
    assert _single_condition(rule) == (expression, True)
    assert rule["default"] is False
    assert ctx.uncarried_hide == set()


def test_if_zero_without_channel_adds_nothing(converted):
    wire, ctx = converted(_widget("caGraphics", "IfZero"))
    assert _visible_rules(_node(wire, "w")) == []
    assert ctx.uncarried_hide == set()


def test_if_zero_with_channel_b_is_not_carried(converted):
    wire, ctx = converted(_widget("caPolyLine", "IfZero", _str("channel", "SR:a") + _str("channelB", "SR:b")))
    node = _node(wire, "w")
    assert _visible_rules(node) == []
    assert any("channels B to D" in w for w in _warnings(node))
    assert id(_widget_named(ctx, "w")) in ctx.uncarried_hide


@pytest.mark.requirement(3)
def test_calc_mode_maps_operands(converted):
    props = _str("channel", "SR:a") + _str("channelB", "SR:b") + _str("visibilityCalc", "A>1&&B=2")
    wire, ctx = converted(_widget("caLabel", "Calc", props + _str("text", "x")))
    (rule,) = _visible_rules(_node(wire, "w"))
    assert _pv_names(rule) == ["SR:a", "SR:b"]
    expression, value = _single_condition(rule)
    assert value is True
    assert "{0} > 1" in expression and "{1} == 2" in expression
    assert ctx.uncarried_hide == set()


def test_calc_reads_only_the_slots_it_names(converted):
    """B unread: no binding for it; C read and set: renumbered onto the rule's second PV."""
    props = (
        _str("channel", "SR:a") + _str("channelB", "SR:b") + _str("channelC", "SR:c") + _str("visibilityCalc", "A+C>0")
    )
    wire, _ = converted(_widget("caGraphics", "Calc", props))
    (rule,) = _visible_rules(_node(wire, "w"))
    assert _pv_names(rule) == ["SR:a", "SR:c"]
    expression, _ = _single_condition(rule)
    assert "{0}" in expression and "{1}" in expression and "{2}" not in expression


def test_calc_unset_slot_reads_zero(converted):
    props = _str("channel", "SR:a") + _str("visibilityCalc", "A+B>0")
    wire, _ = converted(_widget("caGraphics", "Calc", props))
    (rule,) = _visible_rules(_node(wire, "w"))
    assert _pv_names(rule) == ["SR:a"]
    expression, _ = _single_condition(rule)
    assert "{1}" not in expression and "0" in expression


@pytest.mark.requirement(3)
def test_calc_with_j_is_severity(converted):
    props = _str("channel", "SR:a") + _str("visibilityCalc", "J>0")
    wire, ctx = converted(_widget("caLabel", "Calc", props + _str("text", "x")))
    (rule,) = _visible_rules(_node(wire, "w"))
    assert _pv_names(rule) == ["SR:a"]
    expression, _ = _single_condition(rule)
    assert "severity({0})" in expression
    assert ctx.uncarried_hide == set()


def test_calc_with_j_and_no_channel_a_is_not_carried(converted):
    wire, ctx = converted(_widget("caLabel", "Calc", _str("visibilityCalc", "J>0") + _str("text", "x")))
    assert _visible_rules(_node(wire, "w")) == []
    assert id(_widget_named(ctx, "w")) in ctx.uncarried_hide


def test_empty_calc_is_visible(converted):
    wire, ctx = converted(_widget("caImage", "Calc", _str("channel", "SR:a")))
    assert _visible_rules(_node(wire, "w")) == []
    assert ctx.uncarried_hide == set()


@pytest.mark.requirement(3)
def test_calc_not_carried(converted):
    props = _str("channel", "SR:a") + _str("visibilityCalc", "A%2")
    wire, ctx = converted(_widget("caLabel", "Calc", props + _str("text", "x")))
    node = _node(wire, "w")
    assert _visible_rules(node) == []
    assert any("A%2" in w and "not carried" in w for w in _warnings(node))
    assert id(_widget_named(ctx, "w")) in ctx.uncarried_hide


def test_include_not_carried_enters_uncarried_hide(converted):
    props = _str("channel", "SR:a") + _str("visibilityCalc", "A%2")
    _, ctx = converted(_widget("caInclude", "Calc", props, name="inc"))
    assert id(_widget_named(ctx, "inc")) in ctx.uncarried_hide


# --------------------------------------------------------------------------
# caFrame background mode
# --------------------------------------------------------------------------
def test_frame_background_mode_warns_and_never_hides(converted):
    child = _widget("caLabel", "StaticV", _str("text", "x"), name="kid")
    props = _enum("visibilityMode", "caFrame::Background") + _str("channel", "SR:a")
    wire, ctx = converted(_widget("caFrame", "IfNotZero", props, name="frame", inner=child))
    frame = _node(wire, "frame")
    assert _visible_rules(frame) == []
    assert any("Background" in w for w in _warnings(frame))
    assert ctx.uncarried_hide == set()


def test_frame_background_mode_not_carried_is_never_entered(converted):
    props = _enum("visibilityMode", "caFrame::Background") + _str("channel", "SR:a") + _str("visibilityCalc", "A%2")
    _, ctx = converted(_widget("caFrame", "Calc", props, name="frame"))
    assert ctx.uncarried_hide == set()


def test_frame_all_mode_is_a_visible_rule(converted):
    wire, _ = converted(_widget("caFrame", "IfNotZero", _str("channel", "SR:a"), name="frame"))
    (rule,) = _visible_rules(_node(wire, "frame"))
    assert _pv_names(rule) == ["SR:a"]


# --------------------------------------------------------------------------
# Soft-variable operands
# --------------------------------------------------------------------------
def test_soft_operand_is_carried(converted):
    body = _calc_widget("flag", "A*2") + _widget(
        "caLabel", "IfNotZero", _str("channel", "flag") + _str("text", "x"), name="w"
    )
    wire, ctx = converted(body)
    (rule,) = _visible_rules(_node(wire, "w"))
    (pv,) = _pv_names(rule)
    # The computed soft channel is hoisted by the builder into a screen formula.
    assert ctx.soft["flag"] in ctx.soft_computed
    assert pv.startswith("formula://")
    assert ctx.uncarried_hide == set()


def test_soft_operand_not_carried(converted):
    body = _calc_widget("flag", "A%2") + _widget(
        "caLabel", "Calc", _str("channel", "flag") + _str("visibilityCalc", "A>0") + _str("text", "x"), name="w"
    )
    wire, ctx = converted(body)
    assert ctx.soft["flag"] in ctx.soft_uncarried
    node = _node(wire, "w")
    assert _visible_rules(node) == []
    assert any("soft channel" in w for w in _warnings(node))
    assert id(_widget_named(ctx, "w")) in ctx.uncarried_hide


@pytest.mark.parametrize("signal", ["onAnyChange", "onFirstChange", "TriggerZeroToOne", "TriggerOneToZero"])
def test_soft_operand_with_an_event_signal_is_carried(converted, signal):
    """A lamp that blinks on a caCalc: eventSignal only emits a Qt signal after the value is stored
    (cacalc.cpp:69-125), so the lamp's rule reads the same value with and without it."""
    lamp = _widget("caLabel", "IfNotZero", _str("channel", "flag") + _str("text", "x"), name="w")
    plain, _ = converted(_calc_widget("flag", "A>2") + lamp)
    calc = _calc_widget("flag", "A>2").replace("</widget>", _enum("eventSignal", f"caCalc::{signal}") + "</widget>")
    wire, ctx = converted(calc + lamp)
    assert _visible_rules(_node(wire, "w")) == _visible_rules(_node(plain, "w")) != []
    assert _warnings(_node(wire, "w")) == []
    assert ctx.uncarried_hide == set()


def test_calc_mixing_and_with_or_is_a_rule(converted):
    props = _str("channel", "SR:a") + _str("channelB", "SR:b") + _str("visibilityCalc", "A=1||B=1&&A#2")
    wire, ctx = converted(_widget("caLabel", "Calc", props + _str("text", "x"), name="w"))
    (rule,) = _visible_rules(_node(wire, "w"))
    assert _pv_names(rule) == ["SR:a", "SR:b"]
    assert _warnings(_node(wire, "w")) == [] and ctx.uncarried_hide == set()


# --------------------------------------------------------------------------
# %/regex/ and bitwise calcs (caQtDM_Lib.cpp:4993-5070; EPICS postfix.c precedence)
# --------------------------------------------------------------------------
def test_plain_word_regex_is_a_rule_on_channel_a_text(converted):
    """CameraExpert caFrame ``%/PYLON/`` on ``$(NAME):QUERY``: shown while the text matches."""
    props = _str("channel", "SR:camera") + _str("visibilityCalc", "%/PCOHS|PYLON/")
    wire, ctx = converted(_widget("caFrame", "Calc", props))
    (rule,) = _visible_rules(_node(wire, "w"))
    assert _pv_names(rule) == ["SR:camera"]
    expression, value = _single_condition(rule)
    assert expression == "label({0}) == 'PCOHS' or label({0}) == 'PYLON'"
    assert value is True
    assert ctx.uncarried_hide == set()


def _regex_frame(pattern: str) -> str:
    entry = _widget("caTextEntry", "StaticV", _str("channel", "SR:w"), name="entry")
    props = _str("channel", "SR:camera") + _str("visibilityCalc", pattern)
    return _widget("caFrame", "Calc", props, name="frame", inner=entry)


def _entry_node(wire: dict) -> dict:
    return next(n for n in _all_nodes(wire["root"]) if n["type"] == "pv-text-input")


def _all_nodes(node: dict) -> list[dict]:
    found = [node]
    for child in node.get("children", []):
        found.extend(_all_nodes(child))
    return found


@pytest.mark.parametrize("pattern", REGEX_SHAPES_NOT_CARRIED)
def test_regex_beyond_plain_words_keeps_the_frame_writers_inert(converted, pattern):
    """A pattern beyond plain words is not carried: the frame stays shown with no rule, and a writer in it
    is read-only (fail-closed), never writable on a match the converter cannot check."""
    wire, ctx = converted(_regex_frame(pattern))
    assert _visible_rules(_node(wire, "frame")) == []
    assert id(_widget_named(ctx, "frame")) in ctx.uncarried_hide
    entry = _entry_node(wire)
    assert entry["props"]["enabled"] is False
    assert entry["props"]["hoverLabel"].startswith("Read-only: it sits in frame")


def test_plain_word_regex_frame_leaves_its_writer_to_the_rule(converted):
    """The carried counterpart: the frame's rule decides; the writer is not made read-only."""
    wire, _ = converted(_regex_frame("%/PYLON/"))
    (rule,) = _visible_rules(_node(wire, "frame"))
    assert rule["default"] is False
    assert "enabled" not in _entry_node(wire)["props"]


def test_regex_without_channel_a_is_not_carried(converted):
    wire, ctx = converted(_widget("caLabel", "Calc", _str("visibilityCalc", "%/PYLON/") + _str("text", "x")))
    assert _visible_rules(_node(wire, "w")) == []
    assert id(_widget_named(ctx, "w")) in ctx.uncarried_hide


def test_regex_on_a_computed_soft_channel_is_not_carried(converted):
    body = _calc_widget("flag", "A*2") + _widget(
        "caLabel", "Calc", _str("channel", "flag") + _str("visibilityCalc", "%/ON/") + _str("text", "x"), name="w"
    )
    wire, ctx = converted(body)
    assert _visible_rules(_node(wire, "w")) == []
    assert id(_widget_named(ctx, "w")) in ctx.uncarried_hide


def test_bitwise_and_of_comparisons_is_a_rule(converted):
    """CameraExpert ``(A==0)&(B==0)``."""
    props = _str("channel", "SR:a") + _str("channelB", "SR:b") + _str("visibilityCalc", "(A==0)&(B==0)")
    wire, ctx = converted(_widget("caLabel", "Calc", props + _str("text", "x")))
    (rule,) = _visible_rules(_node(wire, "w"))
    expression, _ = _single_condition(rule)
    assert expression == "{0} == 0 and {1} == 0"
    assert ctx.uncarried_hide == set()
