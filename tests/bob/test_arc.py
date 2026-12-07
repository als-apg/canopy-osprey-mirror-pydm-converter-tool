"""Phoebus ``arc`` -> the registry ``arc`` widget, with its angles, defaults and angle rules."""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes

_ARCS = b"""<display version="2.0.0"><name>Arcs</name>
<widget type="arc" version="2.0.0">
  <name>Sweep</name><x>1</x><y>2</y><width>50</width><height>40</height>
  <start_angle>45</start_angle><total_angle>180</total_angle><transparent>true</transparent>
  <line_color><color red="255" green="0" blue="0"/></line_color>
  <rules>
    <rule name="grow" prop_id="total_angle" out_exp="false">
      <exp bool_exp="pv0 &gt; 1"><value>270</value></exp>
      <pv_name>Dev:Level</pv_name>
    </rule>
  </rules>
</widget>
<widget type="arc" version="2.0.0"><name>Bare</name></widget>
</display>"""


def _arcs() -> list[dict]:
    wire = to_wire_dict(convert_bytes(_ARCS, kind="bob"))
    assert validate_screen_json(wire) == []
    return wire["root"]["children"]


def test_an_arc_keeps_its_angles_and_colours():
    sweep, _bare = _arcs()
    assert sweep["type"] == "arc"
    assert sweep["props"] == {
        "lineColor": "#ff0000",
        "lineWidth": 3,
        "startAngle": 45,
        "spanAngle": 180,
        "fill": False,
        "fillColor": "#1e90ff",
    }


def test_a_bare_arc_takes_the_phoebus_defaults():
    _sweep, bare = _arcs()
    assert bare["props"] == {
        "lineColor": "#0000ff",
        "lineWidth": 3,
        "spanAngle": 90,
        "fill": True,
        "fillColor": "#1e90ff",
    }
    assert bare["geometry"] == {"x": 0, "y": 0, "width": 100, "height": 100}


def test_a_rule_on_the_arc_angle_is_lowered():
    sweep, _bare = _arcs()
    (rule,) = sweep["rules"]
    assert rule["targetProperty"] == "spanAngle"
    assert rule["conditions"] == [{"expression": "{0} > 1", "value": 270}]
    assert rule["default"] == 180
