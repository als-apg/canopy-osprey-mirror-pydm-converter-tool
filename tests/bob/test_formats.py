"""Phoebus ``format`` on a textupdate -> the IR ``format`` vocabulary."""

from __future__ import annotations

import pytest

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.react import convert_bytes


def _readout(fmt: str) -> dict:
    data = (
        '<display version="2.0.0"><name>F</name><widget type="textupdate"><name>T</name>'
        f"<pv_name>Dev:V</pv_name><format>{fmt}</format></widget></display>"
    ).encode()
    (node,) = to_wire_dict(convert_bytes(data, kind="bob"))["root"]["children"]
    return node


@pytest.mark.parametrize(
    "fmt, expected",
    [
        ("0", "default"),
        ("1", "decimal"),
        ("2", "exponential"),
        ("3", "engineering"),
        ("4", "hex"),
        ("5", "compact"),
        ("6", "string"),
        ("10", "binary"),
        ("11", "significant"),
        ("DECIMAL", "decimal"),
        ("ENGINEERING", "engineering"),
        ("HEX", "hex"),
        ("COMPACT", "compact"),
    ],
)
def test_format_maps_to_the_closest_ir_format(fmt, expected):
    assert _readout(fmt)["props"]["format"] == expected


@pytest.mark.parametrize("fmt", ["7", "8", "9", "SEXAGESIMAL_HMS"])
def test_sexagesimal_formats_keep_the_pv_format_and_warn(fmt):
    node = _readout(fmt)
    assert node["props"]["format"] == "default"
    assert any("sexagesimal format has no equivalent" in w for w in node["warnings"])


def test_a_text_entry_keeps_its_format():
    data = (
        b'<display version="2.0.0"><name>F</name><widget type="textentry"><name>E</name>'
        b"<pv_name>Dev:V</pv_name><format>4</format><precision>4</precision></widget></display>"
    )
    (node,) = to_wire_dict(convert_bytes(data, kind="bob"))["root"]["children"]
    assert node["type"] == "pv-text-input"
    assert (node["props"]["format"], node["props"]["precision"]) == ("hex", 4)
