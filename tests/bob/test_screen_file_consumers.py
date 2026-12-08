"""Every kind that names a screen (an embedded display, a template, a navigation tab and
an ``open_display`` action) keeps or drops the same screen files: the one
``gates.screen_file`` decides."""

from __future__ import annotations

from xml.sax.saxutils import escape

import pytest

from pydmconverter.bob import gates
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.react import convert_bytes

REFERENCES = [
    "panel.bob",
    "sub/panel.bob",
    "../up/panel.bob",
    "Waveforms for pulsed magnets.bob",
    "$(F)",
    "$(DIR)panel.bob",
    "$(A)/panel.bob",
    "$(REPOS)/$(SUB)/panel.bob",
    "$(A)/../panel.bob",
    "$(A)$(B)//panel.bob",
    "/$(A)/panel.bob",
    "$(F=panel.bob)",
    "sub\\panel.bob",
    "//host.invalid/panel.bob",
    "\\\\host.invalid\\panel.bob",
    "https://host.invalid/panel.bob",
    "C:/panel.bob",
    "./https:/panel.bob",
    "$(H):8080/panel.bob",
    "$(F=https://host.invalid/panel.bob)",
    "$(D=//host.invalid)/panel.bob",
    "$(D=..)/panel.bob",
    "$(D=%2e%2e)/panel.bob",
    "$(D) //host.invalid/panel.bob",
    "$(D)/a b.bob",
    "\\$(A)/panel.bob",
    "\\${A}/panel.bob",
    "sub/\\$(A).bob",
]

_WIDGETS = {
    "embedded": '<widget type="embedded" version="2.0.0"><name>W</name><file>{file}</file></widget>',
    "template": (
        '<widget type="template" version="2.0.0"><name>W</name><file>{file}</file>'
        "<instances><instance><X>1</X></instance></instances></widget>"
    ),
    "navtabs": (
        '<widget type="navtabs" version="2.0.0"><name>W</name><tabs><tab><name>t</name>'
        "<file>{file}</file><macros/><group_name></group_name></tab></tabs></widget>"
    ),
    "open_display": (
        '<widget type="action_button" version="3.0.0"><name>W</name><text>W</text><actions>'
        '<action type="open_display"><file>{file}</file><target>tab</target><description>o</description>'
        "</action></actions></widget>"
    ),
}


def _files(node: dict) -> list[str]:
    """Every screen file a node and its children name."""
    out = [node["props"]["file"]] if isinstance(node.get("props", {}).get("file"), str) else []
    for action in node.get("props", {}).get("actions") or []:
        if action.get("type") == "open_display":
            out.append(action["file"])
    for child in node.get("children") or []:
        out.extend(_files(child))
    return out


def _emitted(kind: str, reference: str) -> str | None:
    widget = _WIDGETS[kind].format(file=escape(reference))
    data = f'<display version="2.0.0"><name>D</name>{widget}</display>'.encode()
    root = to_wire_dict(convert_bytes(data, kind="bob"))["root"]
    files = _files(root)
    assert len(files) <= 1, files
    return files[0] if files else None


@pytest.mark.parametrize("reference", REFERENCES)
def test_every_kind_that_names_a_screen_keeps_or_drops_it_alike(reference):
    verdicts = {kind: _emitted(kind, reference) for kind in _WIDGETS}
    assert verdicts == dict.fromkeys(_WIDGETS, gates.screen_file(reference))


@pytest.mark.parametrize("reference", ["\\$(A)/panel.bob", "sub/\\${A}.bob"])
def test_an_escaped_reference_in_a_screen_file_is_refused(reference):
    """The runtime refuses a backslash in an embedded screen's file; every kind does the same."""
    assert gates.screen_file(reference) is None
