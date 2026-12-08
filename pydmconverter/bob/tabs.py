"""Phoebus ``tabs`` -> header buttons and one group per tab, switched by a local PV.

A Phoebus tabs widget holds pages (``<tabs><tab><name/><children>``) and shows one at a
time; a click on a tab header selects that tab (``TabsWidget``, drawn by a JavaFX
``TabPane`` in ``TabsRepresentation``). The IR has no tab container that switches pages,
so the widget becomes a ``tabs`` node (drawn as a plain group) holding:

* a 0x0 ``pv-label`` declarer for the screen-local channel ``loc://__tabs_<n>`` (an
  ``int``), initialised to ``active_tab``;
* one ``rectangle`` for the page body, in the widget's ``background_color`` (Phoebus
  ``BACKGROUND`` when none is set) with the white border Phoebus draws;
* per page, a ``group`` whose ``visible`` rule shows it while the channel holds the
  page's index, with the page's widgets lowered as anywhere else, their ``x``/``y``
  relative to the page body;
* per page, a ``regular-button`` header that writes the page's index to the channel,
  and a thin bar under it shown while the page is selected.

Geometry follows ``TabsWidget``: ``direction`` 0 HORIZONTAL (the default) puts the
headers in a row above the body, 1 VERTICAL in a column left of it; the header band is
``tab_height`` (default 30) thick and the body takes the rest of the widget. A header's
length along the band is estimated from its text and the widget's font size (JavaFX
sizes a tab to its label).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from pydmconverter.bob.coercion import font_size
from pydmconverter.bob.parser import BobWidget, prop_text
from pydmconverter.ir.macros import normalize_macro_syntax
from pydmconverter.ir.source import RuleSpec, SourceNode

__all__ = ["TABS_WARNING", "active_tab", "tab_channel", "tab_nodes"]

TABS_WARNING = (
    "{widget}: tabs converted to one group per tab, shown by header buttons that write {channel}; "
    "the header layout is estimated"
)
_DEFAULT_TAB_HEIGHT = 30
_DEFAULT_FONT_SIZE = 14
_HEADER_GAP = 2
# Header length: per character of text, as a fraction of the font size, plus padding.
_CHAR_WIDTH = 0.6
_HEADER_PADDING = 20
_SELECTED_BAR = 3
_SELECTED_COLOR = "#000000"
_BODY_BORDER = "#ffffff"
_VERTICAL = {"1", "VERTICAL"}

Geometry = tuple[Any, Any, Any, Any]
LowerChildren = Callable[[list[BobWidget], tuple[Any, Any]], list[SourceNode]]


def _int(value: object, default: int) -> int:
    try:
        return int(float(prop_text(value).strip()))
    except (ValueError, OverflowError):  # text, nan / inf
        return default


def active_tab(widget: BobWidget) -> int:
    """The page shown at load: ``active_tab`` (default 0), clamped to the pages there are."""
    index = _int(widget.props.get("active_tab"), 0)
    return max(0, min(index, len(widget.tabs) - 1))


def tab_channel(number: int) -> str:
    """The screen-local channel holding the selected page of the ``number``-th tabs widget."""
    return f"loc://__tabs_{number}"


def _header_length(text: str, size: float) -> int:
    return math.ceil(len(text) * size * _CHAR_WIDTH) + _HEADER_PADDING


def tab_nodes(
    widget: BobWidget,
    geometry: Geometry,
    number: int,
    lower_children: LowerChildren,
    background: Any,
) -> list[SourceNode]:
    """The children of a lowered ``tabs`` node, at absolute ``geometry`` (the widget's box).

    ``number`` makes the channel unique in the screen; ``lower_children(widgets, origin)``
    lowers a page's widgets with ``origin`` as the absolute corner of the page body;
    ``background`` is the body colour as the adapter coerced it.
    """
    x, y, width, height = geometry
    channel = tab_channel(number)
    band = max(0, _int(widget.props.get("tab_height"), _DEFAULT_TAB_HEIGHT))
    vertical = prop_text(widget.props.get("direction")).strip().upper() in _VERTICAL
    size = font_size(widget.props.get("font")) or _DEFAULT_FONT_SIZE
    body: Geometry = (x + band, y, width - band, height) if vertical else (x, y + band, width, height - band)

    nodes: list[SourceNode] = [
        SourceNode(
            qt_class="PyDMLabel",
            qt_props={"channel": f"{channel}?type=int&init={active_tab(widget)}"},
            registry_id="pv-label",
            geometry=(0, 0, 0, 0),
            raw_class="PyDMLabel",
            raw_props={"name": f"{widget.name}.tab"},
        ),
        SourceNode(
            qt_class="PyDMDrawingRectangle",
            qt_props={"brushFill": True, "brushColor": background, "penColor": _BODY_BORDER, "penWidth": 1},
            registry_id="rectangle",
            geometry=body,
            raw_class="tabs",
        ),
    ]
    headers: list[SourceNode] = []
    offset = 0
    for index, tab in enumerate(widget.tabs):
        name = normalize_macro_syntax(tab.name) or f"Tab {index + 1}"
        shown = (f"{{0}} == {index}", True)
        nodes.append(
            SourceNode(
                qt_class=None,
                qt_props={"layoutMode": "absolute"},
                registry_id="group",
                geometry=body,
                rules=[RuleSpec("visible", f"tab {name}", [(channel, True)], [shown], False)],
                raw_class="tabs",
                children=lower_children(tab.children, (body[0], body[1])),
            )
        )
        length = _header_length(name, size)
        if vertical:
            header: Geometry = (x, y + offset, band, length)
            bar: Geometry = (x, y + offset, _SELECTED_BAR, length)
        else:
            header = (x + offset, y, length, band)
            bar = (x + offset, y + band - _SELECTED_BAR, length, _SELECTED_BAR)
        offset += length + _HEADER_GAP
        headers.append(
            SourceNode(
                qt_class="QPushButton",
                qt_props={
                    "text": name,
                    "fontSize": size,
                    "actions": [{"type": "write_pv", "pvName": channel, "value": index}],
                },
                registry_id="regular-button",
                geometry=header,
                raw_class="tabs",
            )
        )
        headers.append(
            SourceNode(
                qt_class="PyDMDrawingRectangle",
                qt_props={"brushFill": True, "brushColor": _SELECTED_COLOR, "penWidth": 0},
                registry_id="rectangle",
                geometry=bar,
                rules=[RuleSpec("visible", f"tab {name} selected", [(channel, True)], [shown], False)],
                raw_class="tabs",
            )
        )
    return nodes + headers
