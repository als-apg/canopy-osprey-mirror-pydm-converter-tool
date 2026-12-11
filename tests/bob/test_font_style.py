"""A ``<font>`` style is kept: BOLD and ITALIC become ``fontWeight`` and ``fontStyle``
on every type whose IR node carries a font size, except the tab headers of ``tabs`` and
``navtabs``; REGULAR, or no ``<font>``, writes neither (the IR default is normal)."""

from __future__ import annotations

import pytest

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.react import convert_bytes
from tests.bob.test_default_font import CARRIES_FONT_SIZE


def _props(widget_type: str, style: str | None) -> dict:
    font = (
        ""
        if style is None
        else f'<font><font name="Default" family="Liberation Sans" style="{style}" size="14.0"/></font>'
    )
    data = (
        f'<display version="2.0.0"><name>d</name><widget type="{widget_type}" version="2.0.0">'
        f"<name>W</name><pv_name>p</pv_name>{font}</widget></display>"
    ).encode()
    return to_wire_dict(convert_bytes(data, kind="bob"))["root"]["children"][0]["props"]


#: Tab headers carry a font size only: the IR's ``tabs`` type takes no weight or style.
TEXT_TYPES = sorted(set(CARRIES_FONT_SIZE) - {"navtabs", "tabs"})

STYLES = {
    "BOLD": {"fontWeight": "bold"},
    "ITALIC": {"fontStyle": "italic"},
    "BOLD_ITALIC": {"fontWeight": "bold", "fontStyle": "italic"},
    "REGULAR": {},
    None: {},
}


@pytest.mark.parametrize("widget_type", TEXT_TYPES)
@pytest.mark.parametrize("style", list(STYLES), ids=lambda s: str(s))
def test_the_font_style_is_kept(widget_type, style):
    props = _props(widget_type, style)
    assert {k: props[k] for k in ("fontWeight", "fontStyle") if k in props} == STYLES[style]


def test_a_type_without_a_font_size_gets_no_style():
    props = _props("rectangle", "BOLD")
    assert "fontWeight" not in props
    assert "fontStyle" not in props
