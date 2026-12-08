"""Phoebus ``template`` -> a ``group`` holding one ``embedded-display`` per instance.

A Phoebus template widget (``TemplateInstanceWidget``) shows its ``file`` once per
``<instances><instance>``, each copy with that instance's ``<macros>`` on top of the
widget's effective macros. ``TemplateInstanceRepresentation`` places the copies in a
row (``horizontal``) or a column, ``gap`` pixels apart (default 10), starting a new row
or column after every ``wrap_count`` copies (0: never), and sizes the widget to them.
Each copy is the template display's size, at its natural size (not scaled).

The widget becomes a frameless ``group`` whose children are ``embedded-display`` nodes
at those places. The copy size is derived from the widget's saved size, which Phoebus
set to fit the copies, so no other file is read during the conversion.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from xml.etree import ElementTree as ET

from pydmconverter.bob.actions import display_macros
from pydmconverter.bob.gates import FILE_REFERENCE_WARNING, screen_file
from pydmconverter.bob.parser import BobWidget, _expand, handed_macros, prop_text
from pydmconverter.ir.source import SourceNode

__all__ = ["TEMPLATE_FILE_WARNING", "template_nodes"]

TEMPLATE_FILE_WARNING = "{widget}: template file {file!r} is not a file path; no instances shown"
_DEFAULT_GAP = 10

Geometry = tuple[Any, Any, Any, Any]


def _int(value: object, default: int) -> int:
    try:
        return int(float(prop_text(value).strip()))
    except (ValueError, OverflowError):  # text, nan / inf
        return default


def _instances(widget: BobWidget) -> list[dict[str, str]]:
    """Each instance's ``<macros>``; no ``<instances>`` is Phoebus's one instance without macros."""
    element = widget.props.get("instances")
    if not isinstance(element, ET.Element):
        return [{}]
    out: list[dict[str, str]] = []
    for instance in element.findall("instance"):
        macros = instance.find("macros")
        out.append({m.tag: (m.text or "").strip() for m in macros} if macros is not None else {})
    return out


def _grid(count: int, wrap: int, horizontal: bool) -> tuple[int, int]:
    """(columns, rows) of ``count`` copies, as ``TemplateInstanceRepresentation.sizesChanged``."""
    if count <= 0:
        return 1, 1
    if wrap <= 0:
        return (count, 1) if horizontal else (1, count)
    if horizontal:
        return min(count, wrap), (count + wrap - 1) // wrap
    return (count + wrap - 1) // wrap, min(count, wrap)


def _span(total: Any, parts: int, gap: int) -> int:
    """The size of one of ``parts`` copies ``gap`` apart that together fill ``total``."""
    return max(1, round((float(total) - gap * (parts - 1)) / parts))


def template_nodes(widget: BobWidget, geometry: Geometry, warn: Callable[[str], None]) -> list[SourceNode]:
    """One ``embedded-display`` per instance of ``widget``, placed within absolute ``geometry``."""
    raw_file = prop_text(widget.props.get("file")).strip()
    file = screen_file(raw_file) if raw_file else None
    if file is None:
        if raw_file:
            warn(TEMPLATE_FILE_WARNING.format(widget=widget.name, file=raw_file))
        return []
    instances = _instances(widget)
    gap = max(0, _int(widget.props.get("gap"), _DEFAULT_GAP))
    wrap = _int(widget.props.get("wrap_count"), 0)
    horizontal = prop_text(widget.props.get("horizontal")).strip().lower() == "true"
    x0, y0, width, height = geometry
    cols, rows = _grid(len(instances), wrap, horizontal)
    w, h = _span(width, cols, gap), _span(height, rows, gap)
    # The widget's effective macros, then each instance's (Phoebus expands the instance
    # macros against the widget's when it builds the copies).
    effective = {**widget.macro_scope, **widget.macros}
    nodes: list[SourceNode] = []
    x = y = 0
    for i, own in enumerate(instances):
        macros = handed_macros(widget, {**widget.macros, **{k: _expand(v, effective) for k, v in own.items()}})
        values, formed = display_macros(macros, raw_file, widget.name, warn)
        # A refused instance keeps its place, so the others stay where Phoebus puts them.
        if not formed:
            warn(
                FILE_REFERENCE_WARNING.format(widget=widget.name, what=f"template instance {i + 1}", reference=raw_file)
            )
        else:
            nodes.append(
                SourceNode(
                    qt_class="PyDMEmbeddedDisplay",
                    qt_props={
                        "filename": file,
                        **({"macros": values} if values else {}),
                    },
                    registry_id="embedded-display",
                    geometry=(x0 + x, y0 + y, w, h),
                    raw_class="template",
                )
            )
        if horizontal:
            x += w + gap
        else:
            y += h + gap
        if wrap > 0 and (i + 1) % wrap == 0:
            if horizontal:
                x, y = 0, y + h + gap
            else:
                x, y = x + w + gap, 0
    return nodes
