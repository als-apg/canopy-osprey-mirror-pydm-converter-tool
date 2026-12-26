"""Lower PyDM ``calc://`` channels to Canopy Formula Engine formulas.

The EDM parser rewrites EDM ``CALC\\`` PVs into PyDM ``calc://`` URLs of the form
``calc://<id>?A=channel://pv1&B=ca://pv2&expr=A+B`` (the EPICS operators ``^``/``#``
are already converted to ``**``/``!=``). This module parses that URL back into a
Formula Engine ``(expression, bindings)`` pair: the expression in Formula Engine grammar
(asteval/numexpr) and ``bindings`` mapping each variable to its PV name. Numeric-literal
args are inlined into the expression rather than bound (the Formula Engine binds variables
to PVs, not constants).

The builder hoists each distinct calc into the screen-level ``formulas[]`` (deduped)
and references it from the channel prop as ``formula://<name>`` — the same value-sourcing
seam the Formula Engine uses, reused from the converter side.
"""

from __future__ import annotations

import json
import re
from typing import NamedTuple
from urllib.parse import quote, unquote

from pydmconverter.ir.macros import normalize_macro_syntax

_CHANNEL_PREFIXES = ("channel://", "ca://", "pva://")

#: Reserved ``calc://`` query keys, never a binding variable: the formula channel's value
#: until its first answer (JSON, so a number and a string stay apart) and a hint for the
#: formula's name (see :func:`pydmconverter.ir.ids.formula_name_from_hint`). PyDM reserves
#: ``name`` too; the ``~`` of the other keys keeps them apart from every variable a PyDM calc can use.
CALC_INITIAL_VALUE_KEY = "~initialValue"
CALC_NAME_KEY = "name"
#: The formula's re-evaluation period in ms (a self-reading formula's ``periodMs``).
CALC_PERIOD_KEY = "~periodMs"
_RESERVED_KEYS = frozenset({CALC_INITIAL_VALUE_KEY, CALC_NAME_KEY, CALC_PERIOD_KEY})


class ParsedCalc(NamedTuple):
    """A ``calc://`` URL read back: the formula and what its reserved keys say."""

    expression: str
    bindings: dict[str, str]
    initial_value: int | float | str | None = None
    name: str | None = None
    period_ms: int | None = None


def calc_url_keys(
    *, initial_value: int | float | str | None = None, name: str | None = None, period_ms: int | None = None
) -> str:
    """The reserved query keys for a ``calc://`` URL, as ``&key=value`` pairs to append to its
    query (``""`` when none is given). Values are percent-encoded, as :func:`parse_calc` reads them."""
    out = ""
    if initial_value is not None:
        out += f"&{CALC_INITIAL_VALUE_KEY}=" + quote(json.dumps(initial_value), safe="")
    if name is not None:
        out += f"&{CALC_NAME_KEY}=" + quote(name, safe="")
    if period_ms is not None:
        out += f"&{CALC_PERIOD_KEY}={int(period_ms)}"
    return out


def _initial_value(raw: str) -> int | float | str:
    """A JSON-encoded initial value; a value that is not JSON is kept as its text."""
    try:
        value = json.loads(raw)
    except ValueError:
        return raw
    return value if isinstance(value, (int, float, str)) and not isinstance(value, bool) else raw


_NUMERIC = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)$")

# EPICS CALC function names -> Formula Engine namespace names (Canopy
# src/canopy/formula_engine/language/namespace.py). EPICS SQR is square ROOT; LOG is
# log10 and LOGE/LN the natural log. Unknown names pass through and surface
# via Formula Engine validation instead of being guessed at.
_CALC_TO_FORMULA_FUNCTIONS = {
    "MAX": "max",
    "MIN": "min",
    "ABS": "abs",
    "SQR": "sqrt",
    "SQRT": "sqrt",
    "EXP": "exp",
    "LOG": "log10",
    "LOGE": "log",
    "LN": "log",
    "CEIL": "ceil",
    "FLOOR": "floor",
    "SIN": "sin",
    "COS": "cos",
    "TAN": "tan",
    "ASIN": "asin",
    "ACOS": "acos",
    "ATAN": "atan",
    "ATAN2": "atan2",
}
_CALC_FUNCTION_RE = re.compile(r"\b(" + "|".join(_CALC_TO_FORMULA_FUNCTIONS) + r")\s*\(")


def to_formula_expression(expression: str) -> str:
    """Convert EPICS calc operators/functions to Formula Engine/Python. Idempotent (the
    parser already applies the operator conversions; function names are only
    rewritten as call sites, so single-letter variables are never touched)."""
    expression = expression.replace("^", "**").replace("#", "!=")
    return _CALC_FUNCTION_RE.sub(lambda m: _CALC_TO_FORMULA_FUNCTIONS[m.group(1)] + "(", expression)


def _strip_channel(value: str) -> str:
    for prefix in _CHANNEL_PREFIXES:
        if value.startswith(prefix):
            return value[len(prefix) :]
    return value


def parse_calc_url(url: str) -> tuple[str, dict[str, str]] | None:
    """Parse a ``calc://`` URL into ``(formula_expression, bindings)``, or None.

    The reserved keys are left out; :func:`parse_calc` reads them too.
    """
    parsed = parse_calc(url)
    return None if parsed is None else (parsed.expression, parsed.bindings)


def parse_calc(url: str) -> ParsedCalc | None:
    """Parse a ``calc://`` URL into a :class:`ParsedCalc`, or None.

    The query is split manually (not via ``parse_qs``) so a ``+`` in ``expr`` stays an
    operator rather than decoding to a space. Each value is then percent-decoded
    (``unquote``, not ``unquote_plus``), as PyDM's calc plugin reads it: the parser
    escapes ``%`` and ``&`` in the expression and in each argument, e.g. a nested
    ``loc://`` address.
    """
    if not isinstance(url, str) or not url.startswith("calc://") or "?" not in url:
        return None
    query = url.split("?", 1)[1]
    expression = ""
    raw_args: dict[str, str] = {}
    reserved: dict[str, str] = {}
    for pair in query.split("&"):
        if "=" not in pair:
            continue
        key, value = pair.split("=", 1)
        value = unquote(value)
        if key == "expr":
            expression = value
        elif key in _RESERVED_KEYS:
            reserved[key] = value
        else:
            raw_args[key] = value

    expression = to_formula_expression(expression)
    bindings: dict[str, str] = {}
    for var, value in raw_args.items():
        if _NUMERIC.match(value):
            # Inline a constant arg as a whole-word token (vars are single letters A-L).
            expression = re.sub(rf"\b{re.escape(var)}\b", value, expression)
        else:
            bindings[var] = normalize_macro_syntax(_strip_channel(value))
    initial = reserved.get(CALC_INITIAL_VALUE_KEY)
    period = reserved.get(CALC_PERIOD_KEY)
    return ParsedCalc(
        expression,
        bindings,
        None if initial is None else _initial_value(initial),
        reserved.get(CALC_NAME_KEY),
        int(period) if period is not None and period.isdigit() else None,
    )
