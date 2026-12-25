"""The reason a read-only or not-converted node gives where the operator sees it.

The viewer draws a disabled node faded and titles it only "Disabled on this screen"; a not-converted
placeholder is a bare box. Every place that makes a node read-only (a lowerer, the write guards) or
turns a widget into a placeholder records its specific reason here, as a short operator-facing label.
The label goes out through the props the Screen IR declares on every widget node
(``screen-ir.schema.json`` ``hoverLabel`` / ``hoverLabelAlways``): ``hoverLabelAlways`` is set because
the label is the only place the reason appears, so it shows even where hover details are switched off.

:func:`add` is the one way to record a reason. A node with several reasons lists them all. The
orchestrator (``ir_adapter``) gives a placeholder and any read-only node no lowerer labelled the reason
from its warnings (:func:`fallback`). The label is the reason alone: a ``.ui`` ``toolTip`` is never put in
it; a tooltip is not carried and warns, as on every other node.

Every label is one short, complete line: it is never cut, and it never quotes source
code. A warning keeps the whole calc expression (a caCalc can hold a multi-line Python script), but the
label refers to it as "its calc", drops a quoted "own result" name the label already gives, and leaves out
the nested reason of an upstream caCalc ("which is not converted (...)"); that caCalc's own placeholder
states it. Line breaks and tabs become single spaces.
"""

from __future__ import annotations

import re
from typing import Any

__all__ = ["NOT_CONVERTED", "READ_ONLY", "UI_DISABLED", "add", "fallback", "has", "tidy"]

READ_ONLY = "Read-only: "
NOT_CONVERTED = "Not converted: "
UI_DISABLED = READ_ONLY + "disabled in the .ui file (Qt enabled is false)"

_SEPARATOR = "; "
_READ_ONLY_WARNING_RE = re.compile(r"^[^:]*:\s*(?P<reason>.+?);\s*made read-only")
_PLACEHOLDER_TAIL_RE = re.compile(r";\s*rendering placeholder\s*$")
_NO_ENTRY_RE = re.compile(r"^No registry entry for (?P<cls>\S+)$")
_NAME_PREFIX_RE = re.compile(r"^[A-Za-z_][\w.-]*:\s+")
# The sentence a placeholder warning adds after its reason; the label keeps the reason.
_NO_VALUE_TAIL = ". No value is shown"
# A quoted Python string literal (``repr`` form, either quote).
_QUOTED = r"""(?:'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")"""
# "its calc '<expression>'": the label says "its calc" and leaves the expression to the warning.
_CALC_SOURCE_RE = re.compile(r"\b(its calc) " + _QUOTED)
# "reads its own result '<name>'": the label already names the caCalc.
_OWN_RESULT_RE = re.compile(r"\b(reads its own result) " + _QUOTED)
# A quoted literal starts after a non-word character ("the GIF's frame" is no quote).
_SOURCE_RE = re.compile(r"(?<!\w)" + _QUOTED)
# Quoted text that is source code: an escaped line break or tab, or a Python keyword.
_SOURCE_TOKENS_RE = re.compile(r"\\[nt]|\bdef |\bimport |\blambda\b")
_NOT_CONVERTED_NESTED = ", which is not converted ("


def add(node_props: dict[str, Any], label: str) -> None:
    """Record ``label`` as (one of) the node's reasons; a label already recorded is not repeated."""
    label = tidy(label)
    if not label:
        return
    current = node_props.get("hoverLabel")
    if isinstance(current, str) and current:
        if label in current or _bare(label) in current:
            return
        # One "Read-only: " in front of several reasons.
        if current.startswith(READ_ONLY) and label.startswith(READ_ONLY):
            label = _bare(label)
        label = current + _SEPARATOR + label
    node_props["hoverLabel"] = label
    node_props["hoverLabelAlways"] = True


def tidy(label: str) -> str:
    """``label`` as one complete line without source code; never cut."""
    text = _drop_nested_reasons(label)
    text = _CALC_SOURCE_RE.sub(r"\1", text)
    text = _OWN_RESULT_RE.sub(r"\1", text)
    text = _SOURCE_RE.sub(lambda m: "a script" if _SOURCE_TOKENS_RE.search(m.group(0)) else m.group(0), text)
    return " ".join(text.split())


def _drop_nested_reasons(text: str) -> str:
    """Remove each "(...)" after ", which is not converted": the upstream caCalc's own label gives it."""
    start = text.find(_NOT_CONVERTED_NESTED)
    while start >= 0:
        index = start + len(_NOT_CONVERTED_NESTED) - 1  # at the "("
        depth, end = 0, len(text)
        while index < len(text):
            quoted = _SOURCE_RE.match(text, index) if text[index] in "'\"" else None
            if quoted:  # a quoted literal can hold brackets of its own
                index = quoted.end()
                continue
            if text[index] == "(":
                depth += 1
            elif text[index] == ")":
                depth -= 1
                if depth == 0:
                    end = index + 1
                    break
            index += 1
        cut = start + len(_NOT_CONVERTED_NESTED) - 2  # keep ", which is not converted"
        text = text[:cut] + text[end:]
        start = text.find(_NOT_CONVERTED_NESTED, cut)
    return text


def _bare(label: str) -> str:
    return label.removeprefix(READ_ONLY)


def has(node_props: dict[str, Any]) -> bool:
    """True when a reason is recorded."""
    return bool(node_props.get("hoverLabel"))


def fallback(warnings: list[str], placeholder: str | None = None, ui_disabled: bool = False) -> str | None:
    """A label from the node's own warnings, for a node no lowerer labelled.

    ``placeholder``: the placeholder warning of a not-converted node. Otherwise the reasons of the
    node's "made read-only" warnings, or :data:`UI_DISABLED` when the ``.ui`` disables it.
    """
    if placeholder is not None:
        text = _PLACEHOLDER_TAIL_RE.sub("", placeholder.strip())
        match = _NO_ENTRY_RE.match(text)
        if match:
            return f"{NOT_CONVERTED}the Screen IR has no widget for {match.group('cls')}"
        text = _NAME_PREFIX_RE.sub("", text, count=1).replace(" is not converted: ", ": ", 1)
        cut = text.find(_NO_VALUE_TAIL)
        if cut > 0:
            text = text[:cut]
        return tidy(NOT_CONVERTED + text)
    reasons = [m.group("reason") for m in (_READ_ONLY_WARNING_RE.match(w) for w in warnings) if m]
    if reasons:
        return tidy(READ_ONLY + _SEPARATOR.join(dict.fromkeys(reasons)))
    return UI_DISABLED if ui_disabled else None
