"""An ``open_webpage`` URL that is one macro is carried; the runtime checks the substituted URL."""

from __future__ import annotations

import pytest

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.react import convert_bytes


def _button(url: str) -> dict:
    data = (
        '<display version="2.0.0"><name>D</name><widget type="action_button" version="3.0.0"><name>B</name>'
        f'<actions><action type="open_webpage"><url>{url}</url><description>Docs</description></action>'
        "</actions></widget></display>"
    ).encode()
    (node,) = to_wire_dict(convert_bytes(data, kind="bob"))["root"]["children"]
    return node


@pytest.mark.parametrize(
    "url, carried",
    [
        ("$(DOC_URL)", "${DOC_URL}"),
        ("$(DOC_URL=)", "${DOC_URL=}"),
        ("${DOC_URL}", "${DOC_URL}"),
        ("$(DOC_URL=https://example.org/doc)", "${DOC_URL=https://example.org/doc}"),
    ],
)
def test_a_url_that_is_one_macro_is_carried(url, carried):
    node = _button(url)
    assert [(a["type"], a["url"]) for a in node["props"]["actions"]] == [("open_webpage", carried)]
    assert not any("open_webpage URL" in w for w in node.get("warnings", []))


@pytest.mark.parametrize("url", ["javascript:alert(1)", "$(DOC_URL=javascript:alert(1))", "${BASE}/doc.html"])
def test_a_bad_literal_scheme_or_a_leading_macro_is_still_refused(url):
    node = _button(url)
    assert node["props"].get("actions", []) == []
    assert any("open_webpage URL" in w for w in node.get("warnings", []))
