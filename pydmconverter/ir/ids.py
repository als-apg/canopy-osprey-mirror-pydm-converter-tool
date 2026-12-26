"""Deterministic id allocation for the Screen IR (D3).

Ids are short, prefixed, and stable across re-runs: ``w-001`` for widgets,
``r-001`` for rules, ``f-001`` for formulas. Because the converter walks each
source tree in a deterministic order, sequential allocation yields identical ids
on every run of the same input — which is what makes round-trip output stable.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from pydmconverter.ir.model import FormulaDeclaration, FormulaKind

# A caQtDM channel name may end in a ``.{...}`` JSON suffix (its channel options); the
# formula is named without it.
_JSON_SUFFIX_RE = re.compile(r"\.\{.*\}$", re.DOTALL)
# The names the allocator hands out: a hint of this shape could be allocated later.
_ALLOCATED_NAME_RE = re.compile(r"^f-\d+$")


class IdAllocator:
    """Per-screen sequential id allocator.

    One counter per prefix. Construct a fresh allocator per screen so ids restart
    at ``001`` and stay deterministic.
    """

    def __init__(self, width: int = 3) -> None:
        self._counters: dict[str, int] = {}
        self._width = width

    def next(self, prefix: str) -> str:
        n = self._counters.get(prefix, 0) + 1
        self._counters[prefix] = n
        return f"{prefix}-{n:0{self._width}d}"

    def widget(self) -> str:
        return self.next("w")

    def rule(self) -> str:
        return self.next("r")

    def formula(self) -> str:
        return self.next("f")


def _formula_key(
    kind: str,
    expression: str,
    bindings: Mapping[str, str],
    initial_value: int | float | str | None = None,
    name: str | None = None,
    period_ms: int | None = None,
) -> tuple:
    """Order-independent identity for a formula (handoff 6.3 dedupe).

    The initial value and the name hint are part of it: two calcs that differ only in
    either are two channels with their own value before their first answer, or their own name.
    The value's type is too, so ``5`` and ``"5"`` stay apart.
    """
    return (
        kind,
        expression,
        tuple(sorted(bindings.items())),
        type(initial_value).__name__,
        initial_value,
        name,
        period_ms,
    )


def formula_name_from_hint(hint: str | None) -> str | None:
    """The formula name a hint gives, or ``None`` when it gives none: a hint holding a macro
    reference (``${`` or ``$(``) names nothing, and a ``.{...}`` JSON suffix is dropped."""
    if not hint or "${" in hint or "$(" in hint:
        return None
    name = _JSON_SUFFIX_RE.sub("", hint)
    if not name or _ALLOCATED_NAME_RE.match(name):
        return None
    return name


class FormulaPool:
    """Interns formulas so identical ``calc://`` expressions share one decl.

    A calc used by N widgets becomes a single screen-level declaration; every
    widget references it by the same ``formula://<name>``. Allocation order is
    preserved so the emitted ``formulas[]`` is deterministic.
    """

    def __init__(self, allocator: IdAllocator) -> None:
        self._alloc = allocator
        self._by_key: dict[tuple, str] = {}
        self._decls: list[FormulaDeclaration] = []
        self._names: set[str] = set()

    def intern(
        self,
        expression: str,
        bindings: Mapping[str, str],
        kind: FormulaKind = "scalar",
        *,
        initial_value: int | float | str | None = None,
        name: str | None = None,
        period_ms: int | None = None,
    ) -> str:
        """Return the formula name for this expression, allocating on first sight.

        ``initial_value`` is copied onto the declaration. ``name`` is a hint (a caQtDM
        calc's variable): the declaration takes it (see :func:`formula_name_from_hint`)
        while no other formula has, else the next ``f-NNN``.
        """
        key = _formula_key(kind, expression, bindings, initial_value, name, period_ms)
        found = self._by_key.get(key)
        if found is not None:
            return found
        chosen = formula_name_from_hint(name)
        if chosen is None or chosen in self._names:
            chosen = self._alloc.formula()
        self._by_key[key] = chosen
        self._names.add(chosen)
        self._decls.append(
            FormulaDeclaration(
                name=chosen,
                kind=kind,
                expression=expression,
                bindings=dict(bindings),
                initial_value=initial_value,
                period_ms=period_ms,
            )
        )
        return chosen

    @property
    def declarations(self) -> list[FormulaDeclaration]:
        """The interned formulas, in allocation order — assign to ``ScreenIR.formulas``."""
        return list(self._decls)
