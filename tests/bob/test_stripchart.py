"""Phoebus ``stripchart`` -> ``strip-chart`` with its span, traces and axes."""

from __future__ import annotations

import pytest

from pydmconverter.bob.stripchart import time_span
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes


def _node(widget: str) -> dict:
    data = ('<display version="2.0.0"><name>S</name>' + widget + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    (node,) = wire["root"]["children"]
    return node


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("1 minute", 60),
        ("5 days", 5 * 86400),
        ("-1 hour", 3600),
        ("1 h 30 min", 5400),
        ("30 sec", 30),
        ("2 weeks", 14 * 86400),
        ("soon", None),
        ("", None),
    ],
)
def test_time_span(text, seconds):
    assert time_span(text) == seconds


def test_a_strip_chart_keeps_its_span_traces_and_axes():
    node = _node(
        '<widget type="stripchart"><name>C</name><title>Beam</title><start>10 minutes</start>'
        "<show_legend>true</show_legend><y_axes>"
        "<y_axis><title>mA</title><autoscale>true</autoscale><minimum>0</minimum><maximum>500</maximum></y_axis>"
        "<y_axis><title>V</title><log_scale>true</log_scale><visible>false</visible></y_axis></y_axes>"
        "<traces><trace><name>$(traces[0].y_pv)</name><y_pv>Dev:Cur</y_pv><axis>0</axis><trace_type>1</trace_type>"
        '<color><color red="255" green="0" blue="0"/></color><line_width>3</line_width></trace>'
        "<trace><y_pv>Dev:Volt</y_pv><axis>1</axis><visible>false</visible></trace>"
        "<trace><y_pv></y_pv></trace></traces></widget>"
    )
    assert node["type"] == "strip-chart"
    props = node["props"]
    assert (props["title"], props["timeRange"], props["showLegend"]) == ("Beam", 600, True)
    assert props["traces"] == [
        {"pv": "Dev:Cur", "name": "Dev:Cur", "axis": 0, "traceType": "line", "lineWidth": 3, "color": "#ff0000"},
        {"pv": "Dev:Volt", "name": "Dev:Volt", "axis": 1, "traceType": "step", "lineWidth": 2, "visible": False},
    ]
    assert props["yAxes"][0] == {
        "title": "mA",
        "autoscale": True,
        "logScale": False,
        "minimum": 0,
        "maximum": 500,
        "grid": False,
        "visible": True,
    }
    assert (props["yAxes"][1]["logScale"], props["yAxes"][1]["visible"]) == (True, False)
    assert any("archived history" in w for w in node["warnings"])


def test_a_bare_strip_chart_spans_a_minute_on_one_axis():
    props = _node('<widget type="stripchart"><name>C</name></widget>')["props"]
    assert (props["timeRange"], "traces" in props, len(props["yAxes"])) == (60, False, 1)
    legacy = _node('<widget type="stripchart"><name>C</name><time_range>30 second</time_range></widget>')
    assert legacy["props"]["timeRange"] == 30
