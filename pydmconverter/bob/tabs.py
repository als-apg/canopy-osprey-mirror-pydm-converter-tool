"""Phoebus ``tabs`` -> a ``tabs`` node that names its pages, one ``group`` child per page.

A Phoebus tabs widget holds pages (``<tabs><tab><name/><children>``) and shows one at a
time; a click on a tab header selects that tab (``TabsWidget``, drawn by a JavaFX
``TabPane`` in ``TabsRepresentation``). The runtime draws a ``tabs`` node that carries
``tabs`` (the page titles, in child order) as such a container: the headers, one page at
a time, and which page shows held per rendered instance. So the widget becomes:

* a ``tabs`` node with ``tabs`` (titles), ``activeTab`` (``active_tab``, clamped),
  ``tabHeight`` (``tab_height``, default 30), ``tabDirection`` (``direction`` 1 is
  ``vertical``, else ``horizontal``), ``fontSize`` and ``backgroundColor`` (the page body:
  the widget's ``background_color``, Phoebus ``BACKGROUND`` when none is set);
* per page, a ``group`` at the page body, with the page's widgets lowered as anywhere
  else, their ``x``/``y`` relative to the page body: under the ``tab_height`` header band,
  or beside it for a vertical widget.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pydmconverter.bob.bob_qt import default_font_size
from pydmconverter.bob.coercion import font_size
from pydmconverter.bob.parser import BobWidget, prop_text
from pydmconverter.ir.macros import normalize_macro_syntax
from pydmconverter.ir.source import SourceNode

__all__ = ["TABS_WARNING", "active_tab", "tab_nodes", "tab_props"]

TABS_WARNING = "{widget}: tabs converted to a tab container, one group per page; the header layout differs"
_DEFAULT_TAB_HEIGHT = 30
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


def _band(widget: BobWidget) -> int:
    return max(0, _int(widget.props.get("tab_height"), _DEFAULT_TAB_HEIGHT))


def _vertical(widget: BobWidget) -> bool:
    return prop_text(widget.props.get("direction")).strip().upper() in _VERTICAL


def tab_props(widget: BobWidget, background: Any) -> dict[str, Any]:
    """The Qt props of the ``tabs`` node (see the ``tabs`` registry ``qtPropMap``)."""
    props: dict[str, Any] = {
        "tabNames": [normalize_macro_syntax(tab.name) or f"Tab {i + 1}" for i, tab in enumerate(widget.tabs)],
        "activeTab": active_tab(widget),
        "tabHeight": _band(widget),
        "tabDirection": "vertical" if _vertical(widget) else "horizontal",
        "backgroundColor": background,
    }
    size = font_size(widget.props.get("font"))
    props["fontSize"] = size if size is not None else default_font_size("tabs")
    return props


def tab_nodes(widget: BobWidget, geometry: Geometry, lower_children: LowerChildren) -> list[SourceNode]:
    """One ``group`` per page of ``widget``, at the page body of absolute ``geometry``.

    ``lower_children(widgets, origin)`` lowers a page's widgets with ``origin`` as the
    absolute corner of the page body.
    """
    x, y, width, height = geometry
    band = _band(widget)
    body: Geometry = (x + band, y, width - band, height) if _vertical(widget) else (x, y + band, width, height - band)
    return [
        SourceNode(
            qt_class=None,
            qt_props={"layoutMode": "absolute"},
            registry_id="group",
            geometry=body,
            raw_class="tabs",
            children=lower_children(tab.children, (body[0], body[1])),
        )
        for tab in widget.tabs
    ]
