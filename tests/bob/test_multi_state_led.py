"""Phoebus ``multi_state_led`` -> ``pv-multi-state-led`` with its states and fallback."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _node(widget: str) -> dict:
    data = ('<display version="2.0.0"><name>S</name>' + widget + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    return node


def test_states_fallback_and_shape_are_kept():
    node = _node(
        '<widget type="multi_state_led"><name>M</name><pv_name>Dev:Mode</pv_name><states>'
        '<state><value>2</value><label>Ready</label><color><color red="0" green="128" blue="0"/></color></state>'
        "<state><value>7</value><label>Fault</label>"
        '<color><color name="MAJOR" red="255" green="0" blue="0"/></color></state>'
        "</states><fallback_label>?</fallback_label><square>true</square><border_alarm_sensitive>false"
        "</border_alarm_sensitive></widget>"
    )
    assert node["type"] == "pv-multi-state-led"
    props = node["props"]
    assert props["pv"] == "Dev:Mode"
    assert props["states"] == [
        {"value": 2, "label": "Ready", "color": "#008000"},
        {"value": 7, "label": "Fault", "color": "#ff0000"},
    ]
    assert (props["fallbackLabel"], props["fallbackColor"], props["square"]) == ("?", "#ff00ff", True)
    assert props["alarmBorder"] is False


def test_unwritten_fields_take_the_phoebus_defaults():
    node = _node(
        '<widget type="multi_state_led"><name>M</name><pv_name>Dev:Mode</pv_name><states>'
        "<state></state><state><label>Go</label></state><state><value>9</value></state>"
        "</states></widget>"
    )
    props = node["props"]
    assert props["states"] == [
        {"value": 0, "label": "State 1", "color": "#3c643c"},
        {"value": 1, "label": "Go", "color": "#00ff00"},
        {"value": 9, "label": "State 3", "color": "#0a0050"},
    ]
    assert (props["fallbackLabel"], props["foregroundColor"], props["alarmBorder"]) == ("Err", "#000000", True)
    bare = _node('<widget type="multi_state_led"><name>M</name><pv_name>Dev:Mode</pv_name></widget>')
    assert [s["value"] for s in bare["props"]["states"]] == [0, 1]


def test_a_bare_multi_state_led_is_round():
    node = _node('<widget type="multi_state_led"><name>M</name><pv_name>Dev:Mode</pv_name></widget>')
    assert node["props"]["square"] is False


def test_named_state_colours_become_roles_under_a_scheme():
    from pydmconverter.scheme import SchemeResult

    roles = {"MINOR": "#ff8000", "On": "#00ff00"}
    flat = {"roles": list(roles), "light": list(roles.values()), "dark": ["#101010"] * len(roles)}
    scheme = SchemeResult(flat=flat, imports={"phoebus": {n: n for n in roles}}, meta={})
    data = (
        '<display version="2.0.0"><name>S</name><widget type="multi_state_led"><name>M</name>'
        "<pv_name>Dev:Mode</pv_name><states><state><value>0</value>"
        '<color><color name="MINOR" red="255" green="128" blue="0"/></color></state><state/></states></widget>'
        "</display>"
    ).encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob", scheme=scheme))
    assert validate_screen_json(wire) == []
    states = wire["root"]["children"][0]["props"]["states"]
    assert [s["color"] for s in states] == [
        {"$role": "MINOR", "fallback": "#ff8000"},
        {"$role": "On", "fallback": "#00ff00"},
    ]


def test_a_highest_severity_formula_becomes_severity_channels():
    node = _node(
        '<widget type="multi_state_led"><name>M</name>'
        "<pv_name>=highestSeverity(`$(P)A`, 'Dev:B', pv(\"Dev:C\"))</pv_name></widget>"
    )
    assert node["type"] == "pv-multi-state-led"
    assert node["props"]["severity_channels"] == ["${P}A", "Dev:B", "Dev:C"]
    assert "pv" not in node["props"]
    assert not any("not lowered" in w for w in node.get("warnings", []))


def test_a_highest_severity_of_an_expression_is_not_lowered():
    node = _node('<widget type="multi_state_led"><name>M</name><pv_name>=highestSeverity(`A` + 1)</pv_name></widget>')
    assert node["type"] == "unknown-widget"
