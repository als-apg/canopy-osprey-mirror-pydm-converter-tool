"""Helpers the orchestrator, the widget modules and the post-lowering steps (colours, visibility, guards) share."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from pydmconverter.caqtdm.parser import CaWidget
from pydmconverter.ir.source import SourceNode


_EXTENSION_RE = re.compile(r"\.[A-Za-z0-9_]+$")
_MACRO_ONLY_RE = re.compile(r"(\$\{[^{}]*\})+")
_UNCONVERTED_KINDS = {".adl": "MEDM", ".edl": "EDM"}


def walk(widget: CaWidget) -> Iterator[CaWidget]:
    """Every descendant of ``widget``, depth first, in source order; ``widget`` itself excluded."""
    for child in widget.children:
        yield child
        yield from walk(child)


def enum(value: Any, default: str) -> str:
    """The name of a Qt enum value (``caFrame::Background`` -> ``Background``); ``default`` when unset."""
    return str(value).split("::")[-1].strip() if value is not None and str(value).strip() else default


def number(value: Any, default: float = 0.0) -> float:
    """The number a property value or its text is; ``default`` when it is none (a bool is none)."""
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return default


def warn(node: SourceNode, message: str) -> None:
    """Add ``message`` to the node's warnings unless it is already there."""
    if message not in node.warnings:
        node.warnings.append(message)


def background_frame(widget: CaWidget) -> bool:
    """True for a caFrame whose ``visibilityMode`` is ``Background``."""
    return widget.cls == "caFrame" and enum(widget.props.get("visibilityMode"), "All") == "Background"


def opened_file(text: str) -> tuple[str, str | None]:
    """The file caQtDM opens for the sub-screen name ``text``, and what other kind of screen ``text`` names
    (``MEDM``, ``EDM``) or ``None``.

    caQtDM strips any extension and appends ``.ui``, but keeps ``.prc``, which it tests case-sensitively. A name
    that is only a macro keeps its value's own extension, which the runtime resolves.
    """
    text = text.replace("\\", "/")
    head, _, last = text.rpartition("/")
    match = _EXTENSION_RE.search(last)
    kind = None
    if match is not None:
        if match.group(0) == ".prc":
            return text, None
        kind = _UNCONVERTED_KINDS.get(match.group(0).lower())
        last = last[: match.start()]
    if last and not _MACRO_ONLY_RE.fullmatch(last):
        last += ".ui"
    return (f"{head}/{last}" if head or text.startswith("/") else last), kind
