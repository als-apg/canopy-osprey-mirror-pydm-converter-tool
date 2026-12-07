"""Phoebus ``stripchart`` -> ``strip-chart``: its time span, traces and value axes.

A Phoebus strip chart (``StripchartWidget``) plots each trace's PV against time over
the span its ``start`` names, relative to now (``"1 minute"``, ``"5 days"``; older
files write ``time_range``). The span is a sum of ``<number> <unit>`` terms, as
Phoebus's ``TimeParser.parseTemporalAmount`` reads them.
"""

from __future__ import annotations

import re

__all__ = ["DEFAULT_SPAN_S", "STRIPCHART_HISTORY_WARNING", "time_span", "trace_type"]

DEFAULT_SPAN_S = 60.0
STRIPCHART_HISTORY_WARNING = (
    "{widget}: strip chart shows values from when the screen opens; Phoebus also loads archived history"
)

# Unit prefixes as TimeParser matches them (longest first); seconds per unit.
_UNITS = (
    ("mill", 0.001),
    ("ms", 0.001),
    ("mon", 30 * 86400.0),
    ("min", 60.0),
    ("y", 365 * 86400.0),
    ("w", 7 * 86400.0),
    ("d", 86400.0),
    ("h", 3600.0),
    ("m", 60.0),
    ("s", 1.0),
)
_TERM_RE = re.compile(r"([+-]?\d+(?:\.\d*)?|\.\d+)\s*([a-zA-Z]+)")

# Phoebus PlotWidgetTraceType ordinal -> the strip-chart trace type.
_TRACE_TYPES = {0: "none", 2: "step"}


def time_span(text: str) -> float | None:
    """Seconds named by ``text`` (``"1 minute"``, ``"1 h 30 min"``; a sign is ignored), or ``None``."""
    terms = _TERM_RE.findall(text)
    if not terms or _TERM_RE.sub("", text).strip(" ,-+"):
        return None
    total = 0.0
    for number, unit in terms:
        seconds = next((s for prefix, s in _UNITS if unit.lower().startswith(prefix)), None)
        if seconds is None:
            return None
        total += abs(float(number)) * seconds
    return total if total > 0 else None


def trace_type(ordinal: int) -> str:
    """A Phoebus trace type -> ``none`` (no line), ``step`` or ``line``."""
    return _TRACE_TYPES.get(ordinal, "line")
