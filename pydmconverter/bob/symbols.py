"""Phoebus ``symbol`` and ``text-symbol`` -> an image or a label whose content a rule picks.

Both widgets show one of their ``<symbols>`` chosen by the value of their PV: the
number's integer part (``intValue``), an enum's index, a boolean as 0/1.

* ``symbol`` (``SymbolRepresentation``) shows the image file at that index; an index
  outside the list shows no image, and the ``initial_index`` symbol shows until the PV
  has a value. It becomes an ``image-view`` whose ``src`` is the initial symbol, with a
  rule on ``src``: one arm per symbol, the default no image.
* ``text-symbol`` (``TextSymbolRepresentation``) clamps the index into the list and
  shows that text, a smiley before any value. It becomes a ``text-label`` with a rule
  on ``text``: an arm per symbol but the last, which is the default.
"""

from __future__ import annotations

from xml.etree import ElementTree as ET

from pydmconverter.bob.parser import prop_text
from pydmconverter.ir.source import RuleSpec

__all__ = ["NO_VALUE_TEXT", "image_symbol", "symbol_list", "text_symbol"]

# What a text-symbol shows before its PV has a value (TextSymbolRepresentation).
NO_VALUE_TEXT = "\u263a"


def symbol_list(value: object) -> list[str]:
    """The ``<symbols><symbol>`` texts, in order."""
    if not isinstance(value, ET.Element):
        return []
    return [prop_text(symbol).strip() for symbol in value.findall("symbol")]


def _image_index(i: int) -> str:
    """The condition under which a value's integer part (toward zero) is ``i``."""
    return "{0} > -1 and {0} < 1" if i == 0 else f"{{0}} >= {i} and {{0}} < {i + 1}"


def image_symbol(
    files: list[str | None], initial: int, channel: str | None, target: str
) -> tuple[str | None, RuleSpec | None]:
    """The static image and the rule on ``target`` of a ``symbol`` over ``channel``.

    ``files`` holds each symbol's file, ``None`` where it is not a file path (that arm
    is left out, so the value shows no image there).
    """
    start = files[initial] if 0 <= initial < len(files) else None
    if channel is None or not any(files):
        return start, None
    conditions = [(_image_index(i), file) for i, file in enumerate(files) if file is not None]
    return start, RuleSpec(
        target_property=target, name="symbol", pvs=[(channel, True)], conditions=conditions, default=""
    )


def text_symbol(texts: list[str], channel: str | None, target: str) -> tuple[str, RuleSpec | None]:
    """The static text and the rule on ``target`` of a ``text-symbol`` over ``channel``."""
    if channel is None or not texts:
        return NO_VALUE_TEXT, None
    conditions = [(f"{{0}} < {i + 1}", text) for i, text in enumerate(texts[:-1])]
    return NO_VALUE_TEXT, RuleSpec(
        target_property=target, name="symbol", pvs=[(channel, True)], conditions=conditions, default=texts[-1]
    )
