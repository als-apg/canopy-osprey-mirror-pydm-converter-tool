"""Tests for the alarm-colour script whose value picks the colour and whose severity overrides it.

The script reads the severity of ``pvs[0]`` and the value of ``pvs[1]``, sets a constant
colour from an ``if/elif/else`` over the value, then, when the severity is not ``OK``,
sets the severity's named colour. It lowers to one rule: severity arms, value arms, the
``else`` colour as the default.
"""

from __future__ import annotations

import re

import pytest

from pydmconverter.bob.coercion import BUILTIN_NAMED_COLORS, rgba_to_hex
from pydmconverter.bob.parser import BobScript, BobWidget
from pydmconverter.bob.rules import RuleContext
from pydmconverter.bob.scripts import match_alarm_boilerplate
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.react import convert_bytes

VALUE_ALARM = """# EDM Alarm-sensitive color
from org.csstudio.display.builder.runtime.script import PVUtil
from org.csstudio.display.builder.model.properties import WidgetColor
from org.csstudio.display.builder.model.persist import WidgetColorService

sevr = PVUtil.getSeverity(pvs[0])
pv1 = PVUtil.getDouble(pvs[1])

if pv1 >= 0.0  and  pv1 < 1.0:
\twidget.setPropertyValue('background_color', WidgetColor(255, 0, 0, 255))
elif pv1 == 1.0:
\twidget.setPropertyValue('background_color', WidgetColor(0, 255, 0, 255))
else:
\twidget.setPropertyValue('background_color', WidgetColor(255, 0, 255, 255))

cn = ( 'OK', 'MINOR', 'MAJOR', 'INVALID', 'DISCONNECTED' )[sevr]
if cn != 'OK':
\twidget.setPropertyValue('background_color', WidgetColorService.getColor(cn))"""

RED, GREEN, MAGENTA = "#ff0000", "#00ff00", "#ff00ff"


def _hex(name: str) -> str:
    return rgba_to_hex(BUILTIN_NAMED_COLORS[name])


def _widget(text: str, pvs: list[str], *, name: str = "Circle") -> BobWidget:
    script = BobScript(name="", file="EmbeddedPy", text=text, pvs=[(pv, True) for pv in pvs])
    return BobWidget(type="ellipse", name=name, props={}, scripts=[script])


def _evaluate(conditions, default, severities: list[int], values: list[float]):
    """The value the rule writes for these bindings (first true condition wins)."""

    def substitute(expression: str) -> str:
        expression = re.sub(r"severity\(\{(\d+)\}\)", lambda m: str(severities[int(m.group(1))]), expression)
        return re.sub(r"\{(\d+)\}", lambda m: f"float('{values[int(m.group(1))]}')", expression)

    for expression, value in conditions:
        if eval(substitute(expression)):  # noqa: S307 - test-built expression over numbers
            return value
    return default


def test_value_ladder_with_severity_override_lowers_to_one_rule() -> None:
    widget = _widget(VALUE_ALARM, ["DEV:FLOW", "DEV:FLOW_OK"])
    ctx = RuleContext()
    rule = match_alarm_boilerplate(widget.scripts[0], widget, ctx)
    assert rule is not None
    assert ctx.warnings == []
    assert rule.target_property == "fillColor"
    assert rule.pvs == [("DEV:FLOW", True), ("DEV:FLOW_OK", True)]
    assert rule.conditions == [
        ("severity({0})==1", _hex("MINOR")),
        ("severity({0})==2", _hex("MAJOR")),
        ("severity({0})>=3", _hex("INVALID")),
        ("{1} >= 0.0 and {1} < 1.0", RED),
        ("{1} == 1.0", GREEN),
    ]
    assert rule.default == MAGENTA


@pytest.mark.parametrize(
    ("severity", "value", "colour"),
    [
        (0, 0.0, RED),  # no alarm, the interlock reads 0: the value's red
        (0, 1.0, GREEN),
        (0, 2.0, MAGENTA),
        (0, float("nan"), MAGENTA),
        (1, 1.0, _hex("MINOR")),  # a severity other than OK wins over the value
        (2, 0.0, _hex("MAJOR")),
        (3, 1.0, _hex("INVALID")),
    ],
)
def test_rule_paints_what_the_script_paints(severity: int, value: float, colour: str) -> None:
    widget = _widget(VALUE_ALARM, ["DEV:FLOW", "DEV:FLOW_OK"])
    rule = match_alarm_boilerplate(widget.scripts[0], widget, RuleContext())
    assert rule is not None
    assert _evaluate(rule.conditions, rule.default, [severity, 0], [0.0, value]) == colour


def test_value_pv_before_severity_pv_is_renumbered() -> None:
    text = VALUE_ALARM.replace("pvs[0]", "pvs[9]").replace("pvs[1]", "pvs[0]").replace("pvs[9]", "pvs[1]")
    widget = _widget(text, ["DEV:FLOW_OK", "DEV:FLOW"])
    rule = match_alarm_boilerplate(widget.scripts[0], widget, RuleContext())
    assert rule is not None
    assert rule.pvs == [("DEV:FLOW", True), ("DEV:FLOW_OK", True)]
    assert rule.conditions[3] == ("{1} >= 0.0 and {1} < 1.0", RED)


def test_named_colours_come_from_the_colour_table() -> None:
    named = dict(BUILTIN_NAMED_COLORS)
    named["MINOR"] = (255, 255, 0, 255)
    text = VALUE_ALARM.replace("WidgetColor(0, 255, 0, 255)", "WidgetColorService.getColor('OK')")
    widget = _widget(text, ["DEV:FLOW", "DEV:FLOW_OK"])
    rule = match_alarm_boilerplate(widget.scripts[0], widget, RuleContext(named_colors=named))
    assert rule is not None
    assert rule.conditions[0] == ("severity({0})==1", "#ffff00")
    assert rule.conditions[4] == ("{1} == 1.0", _hex("OK"))


def test_non_gateway_value_pv_warns() -> None:
    widget = _widget(VALUE_ALARM, ["DEV:FLOW", "sim://noise"], name="C7")
    ctx = RuleContext()
    assert match_alarm_boilerplate(widget.scripts[0], widget, ctx) is None
    assert len(ctx.warnings) == 1
    assert ctx.warnings[0].startswith("C7: alarm-colour script not lowered: sim://noise")


@pytest.mark.parametrize(
    "text",
    [
        # No else: the widget would keep the colour of an earlier run.
        VALUE_ALARM.replace(
            "else:\n\twidget.setPropertyValue('background_color', WidgetColor(255, 0, 255, 255))\n", ""
        ),
        # The override writes another prop than the ladder.
        VALUE_ALARM.replace(
            "\twidget.setPropertyValue('background_color', WidgetColorService.getColor(cn))",
            "\twidget.setPropertyValue('line_color', WidgetColorService.getColor(cn))",
        ),
        # No override: the severity is read and never used.
        VALUE_ALARM.split("\ncn = ")[0],
        # The override tests another name than OK.
        VALUE_ALARM.replace("if cn != 'OK':", "if cn != 'MINOR':"),
        # A colour computed from the value is not a constant.
        VALUE_ALARM.replace("WidgetColor(0, 255, 0, 255)", "WidgetColor(int(pv1), 255, 0, 255)"),
        # A statement after the override.
        VALUE_ALARM + "\nwidget.setPropertyValue('visible', False)",
    ],
    ids=["no-else", "other-prop", "no-override", "not-ok-test", "computed-colour", "trailing-stmt"],
)
def test_near_miss_does_not_match(text: str) -> None:
    widget = _widget(text, ["DEV:FLOW", "DEV:FLOW_OK"])
    ctx = RuleContext()
    assert match_alarm_boilerplate(widget.scripts[0], widget, ctx) is None
    assert ctx.warnings == []


def test_converted_ellipse_carries_the_rule_and_no_script_warning() -> None:
    script = VALUE_ALARM.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    data = f"""<display version="2.0.0"><name>D</name>
  <widget type="ellipse" version="2.0.0">
    <name>Circle</name><x>0</x><y>0</y><width>14</width><height>14</height>
    <scripts><script file="EmbeddedPy"><text>{script}</text>
      <pv_name>$(P):FLOW</pv_name><pv_name>$(P):FLOW_OK</pv_name>
    </script></scripts>
  </widget>
</display>""".encode()
    node = to_wire_dict(convert_bytes(data, kind="bob"))["root"]["children"][0]
    assert node.get("warnings", []) == []
    (rule,) = node["rules"]
    assert rule["targetProperty"] == "fillColor"
    assert [p["name"] for p in rule["pvs"]] == ["${P}:FLOW", "${P}:FLOW_OK"]
    conditions = [(c["expression"], c["value"]) for c in rule["conditions"]]
    assert _evaluate(conditions, rule["default"], [0, 0], [0.0, 0.0]) == RED
