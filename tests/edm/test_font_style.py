"""An EDM font's weight and slant are kept: ``helvetica-bold-r-12.0`` is bold,
an ``i`` or ``o`` slant is italic; ``medium`` and ``r`` write neither."""

from __future__ import annotations

import pytest

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.react import convert_bytes

HEADER = """4 0 0
beginScreenProperties
major 4
minor 0
release 0
x 0
y 0
w 200
h 100
endScreenProperties
"""


def _props(edm_class: str, font: str, extra: str = "") -> dict:
    data = f"""{HEADER}
object {edm_class}
beginObjectProperties
major 4
minor 1
release 1
x 10
y 20
w 120
h 18
font "{font}"
{extra}
endObjectProperties
""".encode()
    return to_wire_dict(convert_bytes(data, kind="edl"))["root"]["children"][0]["props"]


FONTS = {
    "helvetica-bold-r-12.0": {"fontWeight": "bold"},
    "helvetica-medium-i-12.0": {"fontStyle": "italic"},
    "helvetica-medium-o-12.0": {"fontStyle": "italic"},
    "helvetica-bold-i-12.0": {"fontWeight": "bold", "fontStyle": "italic"},
    "helvetica-medium-r-12.0": {},
}

CLASSES = {
    "activeXTextClass": 'value {\n  "Label"\n}',
    "activeXTextDspClass": 'controlPv "A:B"',
    "activeMessageButtonClass": 'controlPv "A:B"\nonLabel "Go"',
}


@pytest.mark.parametrize("edm_class", sorted(CLASSES))
@pytest.mark.parametrize("font", list(FONTS))
def test_the_font_weight_and_slant_are_kept(edm_class, font):
    props = _props(edm_class, font, CLASSES[edm_class])
    assert props["fontSize"] == 12
    assert {k: props[k] for k in ("fontWeight", "fontStyle") if k in props} == FONTS[font]


def test_a_malformed_font_writes_no_style():
    props = _props("activeXTextClass", "bold", CLASSES["activeXTextClass"])
    assert "fontWeight" not in props
    assert "fontStyle" not in props
