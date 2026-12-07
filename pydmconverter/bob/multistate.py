"""Phoebus ``multi_state_led`` -> ``pv-multi-state-led`` ``states``.

A multi-state LED (``MultiStateLEDWidget``) lists ``<states><state>``, each with a
``value``, a ``label`` and a ``color``, and shows the state whose value equals the PV's
integer value (else ``fallback_label`` on ``fallback_color``). Phoebus writes a state's
field only when it differs from that state's default: value N, label ``State N+1``,
colour Off (60, 100, 60) for the first, On (0, 255, 0) for the second, else
(10, 0, min(255, 40 * N)); a file with no ``<states>`` has the first two.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from xml.etree import ElementTree as ET

from pydmconverter.bob.parser import prop_text

__all__ = ["led_states"]


def _default_color(index: int) -> tuple[str, tuple[int, int, int, int]]:
    if index == 0:
        return "Off", (60, 100, 60, 255)
    if index == 1:
        return "On", (0, 255, 0, 255)
    return f"State {index}", (10, 0, min(255, 40 * index), 255)


def _number(element: ET.Element | None, default: int) -> int:
    try:
        return int(float(prop_text(element).strip())) if element is not None else default
    except (ValueError, OverflowError):
        return default


def led_states(
    value: object, color: Callable[[ET.Element], Any], default_color: Callable[[str, tuple[int, int, int, int]], Any]
) -> list[dict[str, Any]]:
    """The ``states`` prop: ``{"value", "label", "color"}`` per state, in order.

    ``color`` coerces a state's ``<color>`` element; ``default_color(name, rgba)`` gives
    the IR value of a default state colour.
    """
    elements = value.findall("state") if isinstance(value, ET.Element) else [None, None]
    states: list[dict[str, Any]] = []
    for i, state in enumerate(elements):
        label = state.find("label") if state is not None else None
        # <color><color red=.../></color>: the field wraps the colour itself.
        color_el = state.find("color") if state is not None else None
        if color_el is not None and color_el.find("color") is not None:
            color_el = color_el.find("color")
        states.append(
            {
                "value": _number(state.find("value") if state is not None else None, i),
                "label": prop_text(label) if label is not None else f"State {i + 1}",
                "color": color(color_el) if color_el is not None else default_color(*_default_color(i)),
            }
        )
    return states
