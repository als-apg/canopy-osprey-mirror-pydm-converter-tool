"""A Phoebus label's text block sits where Phoebus puts it and wraps as Phoebus wraps it.

``LabelWidget``: ``vertical_alignment`` defaults to TOP and ``wrap_words`` to true;
``TextSymbolWidget``: MIDDLE and true. The IR's ``text-label`` defaults are ``middle``
and no wrap, so the conversion writes ``verticalAlign`` unless it is middle and
``wordWrap`` unless it is false.
"""

from __future__ import annotations

import pytest

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.react import convert_bytes


def _props(widget_type: str, body: str = "") -> dict:
    data = (
        f'<display version="2.0.0"><name>d</name><widget type="{widget_type}" version="2.0.0">'
        f"<name>W</name><text>Orbit feedback</text>{body}</widget></display>"
    ).encode()
    node = to_wire_dict(convert_bytes(data, kind="bob"))["root"]["children"][0]
    assert node["type"] == "text-label"
    return node["props"]


def _layout(props: dict) -> dict:
    return {k: props[k] for k in ("verticalAlign", "wordWrap") if k in props}


def test_a_label_by_default_sits_at_the_top_and_wraps():
    assert _layout(_props("label")) == {"verticalAlign": "top", "wordWrap": True}


@pytest.mark.parametrize(
    ("authored", "expected"),
    [("0", "top"), ("TOP", "top"), ("1", None), ("MIDDLE", None), ("2", "bottom"), ("BOTTOM", "bottom")],
)
def test_the_authored_vertical_alignment_is_kept(authored, expected):
    props = _props("label", f"<vertical_alignment>{authored}</vertical_alignment>")
    assert props.get("verticalAlign") == expected


def test_wrap_words_false_writes_no_wrap():
    assert _layout(_props("label", "<wrap_words>false</wrap_words>")) == {"verticalAlign": "top"}


def test_a_text_symbol_by_default_is_centred_and_wraps():
    assert _layout(_props("text-symbol", "<pv_name>p</pv_name>")) == {"wordWrap": True}


def test_horizontal_alignment_is_unchanged():
    props = _props("label", "<horizontal_alignment>1</horizontal_alignment><vertical_alignment>2</vertical_alignment>")
    assert props["align"] == "center"
    assert props["verticalAlign"] == "bottom"
