"""Phoebus ``navtabs`` (Navigation Tabs) -> a ``tabs`` node whose pages embed the tab displays.

A navtabs widget shows one button per ``<tab>`` and, beside the buttons, the display
file of the selected tab, expanded with the widget's macros joined by that tab's own
``<macros>`` (``NavigationTabsWidget.getEffectiveMacros``); ``active_tab`` (default 0)
is selected when the panel opens. The runtime's ``tabs`` node draws the buttons and one
page at a time, so the widget becomes:

* a ``tabs`` node with ``tabs`` (the tab names), ``activeTab``, ``tabDirection``
  (``direction`` 0 HORIZONTAL, else ``vertical``: the Phoebus default is VERTICAL),
  ``tabWidth``/``tabHeight`` (100 x 30 by default; a ``tabWidth`` makes the runtime draw
  each button at that size, its text not turned), ``tabSpacing`` (2), ``selectedColor``
  (236, 236, 236), ``deselectedColor`` (200, 200, 200) and ``fontSize``;
* per tab, a page: an ``embedded-display`` of the tab's file with the tab's macros, at
  the body beside the buttons less its 1 px border and 4 px padding
  (``NavigationTabs``, ``opibuilder.css`` ``.navtab_body``). The body scrolls a larger
  display, so the page is ``resize: scroll``. A tab with no file, or a file that is not
  a path, is an empty ``group``.

A tab file may start with a macro (``$(ROOT)/panel.bob``), as an embedded display's
may: the runtime loads it only when the expanded name is still a plain path.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Callable
from typing import Any

from pydmconverter.bob.actions import display_macros
from pydmconverter.bob.bob_qt import default_font_size
from pydmconverter.bob.coercion import font_size
from pydmconverter.bob.gates import FILE_REFERENCE_WARNING, screen_file
from pydmconverter.bob.parser import BobWidget, _expand, handed_macros, prop_text
from pydmconverter.ir.macros import normalize_macro_syntax
from pydmconverter.ir.source import SourceNode

__all__ = ["NAVTABS_COLORS_WARNING", "navtab_pages", "navtab_props"]

NAVTABS_COLORS_WARNING = "{widget}: per-tab colours not carried; every tab takes the widget's colours"
_DEFAULT_TAB_SIZE = (100, 30)
_DEFAULT_SPACING = 2
_DEFAULT_SELECTED = "#ececec"
_DEFAULT_DESELECTED = "#c8c8c8"
_HORIZONTAL = {"0", "HORIZONTAL"}
# ``.navtab_body``: a 1 px border and 4 px padding around the embedded display.
_BODY_INSET = 5

Geometry = tuple[Any, Any, Any, Any]


def _int(value: object, default: int) -> int:
    try:
        return int(float(prop_text(value).strip()))
    except (ValueError, OverflowError):  # text, nan / inf
        return default


def _tabs(widget: BobWidget) -> list[ET.Element]:
    tabs = widget.props.get("tabs")
    return list(tabs.findall("tab")) if isinstance(tabs, ET.Element) else []


def _tab_macros(tab: ET.Element) -> dict[str, str]:
    macros = tab.find("macros")
    if macros is None:
        return {}
    return {m.tag: (m.text or "").strip() for m in macros if m.tag != "include_parent_macros"}


def _horizontal(widget: BobWidget) -> bool:
    return prop_text(widget.props.get("direction")).strip().upper() in _HORIZONTAL


def _tab_size(widget: BobWidget) -> tuple[int, int]:
    width = max(0, _int(widget.props.get("tab_width"), _DEFAULT_TAB_SIZE[0]))
    height = max(0, _int(widget.props.get("tab_height"), _DEFAULT_TAB_SIZE[1]))
    return width, height


def navtab_props(widget: BobWidget, color: Callable[[Any], Any], warn: Callable[[str], None]) -> dict[str, Any]:
    """The Qt props of the ``tabs`` node (see the ``tabs`` registry ``qtPropMap``).

    ``color`` coerces a ``.bob`` colour prop. A tab without a ``<name>`` is called
    ``Tab N`` (the Phoebus default); an empty name stays empty (Phoebus hides its button).
    """
    tabs = _tabs(widget)
    width, height = _tab_size(widget)
    active = _int(widget.props.get("active_tab"), 0)
    props: dict[str, Any] = {
        "tabNames": [
            f"Tab {index + 1}" if tab.find("name") is None else normalize_macro_syntax(tab.findtext("name") or "")
            for index, tab in enumerate(tabs)
        ],
        "activeTab": max(0, min(active, len(tabs) - 1)),
        "tabDirection": "horizontal" if _horizontal(widget) else "vertical",
        "tabWidth": width,
        "tabHeight": height,
        "tabSpacing": max(0, _int(widget.props.get("tab_spacing"), _DEFAULT_SPACING)),
    }
    for prop, key, default in (
        ("selected_color", "selectedColor", _DEFAULT_SELECTED),
        ("deselected_color", "deselectedColor", _DEFAULT_DESELECTED),
    ):
        value = widget.props.get(prop)
        props[key] = (color(value) if value is not None else None) or default
    size = font_size(widget.props.get("font"))
    props["fontSize"] = size if size is not None else default_font_size("navtabs")
    if prop_text(widget.props.get("enable_per_tab_colors")).strip().lower() == "true":
        warn(NAVTABS_COLORS_WARNING.format(widget=widget.name))
    return props


def navtab_pages(widget: BobWidget, geometry: Geometry, warn: Callable[[str], None]) -> list[SourceNode]:
    """One page per ``<tab>`` of ``widget``, at the body of absolute ``geometry``.

    A tab's macros are the group macros in scope at the widget, then the widget's
    ``<macros>``, then the tab's own, expanded against the two before.
    """
    x, y, width, height = geometry
    tab_width, tab_height = _tab_size(widget)
    if _horizontal(widget):
        body: Geometry = (x, y + tab_height, width, height - tab_height)
    else:
        body = (x + tab_width, y, width - tab_width, height)
    page: Geometry = (
        body[0] + _BODY_INSET,
        body[1] + _BODY_INSET,
        max(0, body[2] - 2 * _BODY_INSET),
        max(0, body[3] - 2 * _BODY_INSET),
    )
    effective = {**widget.macro_scope, **widget.macros}
    pages: list[SourceNode] = []
    for index, tab in enumerate(_tabs(widget)):
        name = (tab.findtext("name") or "").strip() or f"Tab {index + 1}"
        raw = (tab.findtext("file") or "").strip()
        file = screen_file(raw) if raw else None
        macros = handed_macros(
            widget, {**widget.macros, **{k: _expand(v, effective) for k, v in _tab_macros(tab).items()}}
        )
        values, formed = display_macros(macros, raw, widget.name, warn) if macros else ({}, True)
        if file is not None and not formed:
            file = None
        if raw and file is None:
            warn(FILE_REFERENCE_WARNING.format(widget=widget.name, what=f"navigation tab {name!r}", reference=raw))
        elif not raw:
            warn(f"{widget.name}: navigation tab {name!r} has no file")
        if file is None:
            pages.append(
                SourceNode(
                    qt_class=None,
                    qt_props={"layoutMode": "absolute"},
                    registry_id="group",
                    geometry=page,
                    raw_class="navtabs",
                )
            )
            continue
        props: dict[str, Any] = {"filename": file, "resize": "scroll"}
        if values:
            props["macros"] = values
        pages.append(
            SourceNode(
                qt_class="PyDMEmbeddedDisplay",
                qt_props=props,
                registry_id="embedded-display",
                geometry=page,
                raw_class="navtabs",
            )
        )
    return pages
