"""Translate a caQtDM visibility/caCalc calc string into a rule or formula expression.

caQtDM evaluates a calc in ``CalcVisibility`` (caQtDM_Lib.cpp:4933-5295): an empty calc is
visible; ``%/regex/``, ``%QRect`` and ``%P`` are special forms; anything else is an EPICS calc
(``postfix()`` + ``calcPerform()``, at most 256 characters, lib:285) over A-D, the values of
the four channels, and E-L, which are fixed or describe channel A (E=0, F=0, G=count, H=hopr,
I=status, J=severity, K=precision, L=lopr; lib:5254-5263).

:func:`translate_calc` turns that calc into an expression over ``{0}``..``{3}`` (A..D) in the
runtime's rule and formula language, or returns ``None`` when it cannot do so identically. It
reuses the converter's existing pieces rather than parsing EPICS calc a second time:

1. ``edm.parser_helpers.reformat_calc_expression`` rewrites the operators
   (``^``, ``#``, ``=``, ``&&``, ``||``, ``!``, ``?:``);
2. ``ir.formula.to_formula_expression`` rewrites the function names;
3. the operands are mapped by name (the calc is upper-cased first: EPICS calc is
   case-insensitive) and every other upper-case name — E-I, K, L, ``PI``, ``AND``,
   an unmapped function — means "not carried";
4. ``bob.gates.expression_allowed`` with :data:`~pydmconverter.bob.gates.CALC_FUNCTIONS` is the
   final allow-list: the functions both evaluators share (``MAX``, ``MIN``, ``ABS``, ``SQR``/``SQRT``,
   ``EXP``, ``LOG``, ``LN``/``LOGE``, ``CEIL``, ``FLOOR``, ``SIN``, ``COS``, ``TAN``, ``ASIN``,
   ``ACOS``, ``ATAN``); an EPICS function the Formula Engine lacks fails, and so does a bitwise operator on numbers.
   ``ATAN2`` is refused: EPICS evaluates ``ATAN2(a, b)`` as ``atan2(b, a)``.

Special forms. ``%P`` runs a Python body (``PythonCalc(a, b, c, d)`` over channels A-D): only the
bodies the pinned caQtDM corpus holds are lowered (:data:`PYTHON_BODIES`), with shared functions and
the conditional (``int(x)`` as ``floor(x) if x >= 0 else ceil(x)``); a body that raises gives no
answer, as any formula error does, so a body that catches its own error and returns NaN gives none
either. ``%/regex/`` matches channel A's text (a string channel's value, an enum channel's state
string; caQtDM_Lib.cpp:4993-5070): with ``regex=True`` a pattern of plain words (letters, digits,
``_``, ``-``) joined by ``|`` is lowered to ``label({0}) == 'WORD' or ...``, the match Qt 5's
``exactMatch`` makes (Qt 6's ``match`` also accepts a word inside a longer text); any other pattern
needs a regex function the Formula Engine does not have. ``%QRect`` sets geometry and is not carried. A calc that
still holds a macro is not carried either: calcs are not expanded at run time.

The bitwise ``&`` and ``|`` have the priority of ``&&`` and ``||`` in EPICS calc (postfix.c: ``&`` and
``&&`` 2, ``|`` and ``||`` 1) and give the same value on operands that are 0 or 1, so a calc whose
every ``&``/``|`` operand is a comparison or a logical result is carried as if it were written with
``&&``/``||``; any other operand (a number, a channel value) is not carried.

Where EPICS and Python group or evaluate the same text differently the calc is not carried:
``&&`` mixed with ``||`` in one group (EPICS gives them one priority), chained comparisons
(EPICS compares left to right), a sign applied to a power or a power of a power (EPICS binds
unary minus tighter than ``^`` and groups ``^`` from the left), and ``%`` (EPICS truncates both
operands to integers). Division by zero is not modelled (EPICS yields inf/NaN).

Operand J is channel A's severity: ``severity({0})`` in a rule (``formula=False``). A formula
(``formula=True``) has no status calls, so J is not carried there. calcPerform yields 1.0/0.0
for logic, so in a formula every logical or comparison result used as a value is written
``1 if ... else 0`` (Python's ``or``/``and`` would yield an operand instead).
"""

from __future__ import annotations

import ast
import re

from pydmconverter.bob.gates import CALC_FUNCTIONS, PARSE_ERRORS, expression_allowed, has_macro, parse_python
from pydmconverter.edm.parser_helpers import reformat_calc_expression
from pydmconverter.ir.formula import to_formula_expression

# caQtDM refuses a longer calc (caQtDM_Lib.cpp:285).
MAX_CALC_CHARS = 256

_OPERANDS = {"A": 0, "B": 1, "C": 2, "D": 3}
_SEVERITY_OPERAND = "J"
_SPECIAL_FORM_RE = re.compile(r"^%(?:/|QRECT|P)")
_REGEX_FORM = "%/"
_QRECT_FORM = "%QRECT"
_PYTHON_FORM = "%P"

#: Why a special form or a macro-bearing calc is not carried; each is its own named gap, distinct
#: from the image-calc fallback text.
REGEX_REASON = "it needs a regex function the Formula Engine does not have"
MACRO_REASON = "it holds a macro; calcs are not expanded at run time"
QRECT_REASON = "the special form %QRect sets geometry, which has no counterpart"
PYTHON_REASON = "the special form %P runs a Python body the converter does not lower"
ATAN2_REASON = "the function ATAN2 is not carried: EPICS evaluates ATAN2(a, b) as atan2(b, a)"


def _python_body(text: str) -> str:
    """A ``%P/.../`` calc's Python body, normalised for lookup: the text between ``%P/`` and the last
    ``/``, each line stripped with its inner whitespace collapsed, blank and ``#!`` lines dropped."""
    body = text.strip()[3:]
    body = body[: body.rfind("/")] if "/" in body else body
    lines = (" ".join(line.split()) for line in body.splitlines())
    return "\n".join(line for line in lines if line and not line.startswith("#!"))


def _truncated(x: str) -> str:
    """Python's ``int(x)`` on a float (truncation toward zero), in the shared grammar."""
    return f"(floor({x}) if {x} >= 0 else ceil({x}))"


#: The ``%P`` bodies of the pinned caQtDM corpus (bf3df34) and their lowerings over ``{0}``..``{3}``
#: (a..d). ``pow(x, y)`` is written ``x ** y``; no ``round`` and no ``%`` (JS and Python differ).
PYTHON_BODIES: dict[str, str] = {
    # tests.ui cacalc_5, cacalc_29
    "def PythonCalc(a, b, c, d):\nreturn (a*b)": "{0} * {1}",
    # tests.ui cacalc_7: the body catches ZeroDivisionError and returns NaN; converted, b == 0 gives
    # no answer (a named difference).
    "def PythonCalc(a, b, c, d):\nimport decimal\ntry:\nreturn (2 * a / b)\nexcept:\nreturn float('NaN')": (
        "2 * {0} / {1}"
    ),
    # camera.ui, softImage.ui, tests.ui cacalc_16: the distance from (a, b) to (c, d) after int().
    (
        "def PythonCalc(a, b, c, d):\nimport decimal, math, sys\ne = pow(int(c-a),2)\nf = pow(int(d-b),2)\n"
        "try:\nreturn pow(e+f, 0.5)\nexcept:\nreturn float('NaN')"
    ): f"({_truncated('{2} - {0}')} ** 2 + {_truncated('{3} - {1}')} ** 2) ** 0.5",
}
# Text with no counterpart: modulo, string literals, assignment and statement separator,
# EPICS min/max operators (>? <?), macros.
_UNCARRIED_TEXT = ("%", '"', "'", ":=", ";", ">?", "<?", "$")
_NAME_RE = re.compile(r"\b[A-Za-z_]\w*")
_PLACEHOLDER_RE = re.compile(r"\b_pv(\d)\b")
# A single & or | (not part of && or ||): EPICS calc's bitwise operators.
_BITWISE_RE = re.compile(r"(?<![&|])[&|](?![&|])")
# A %/regex/ calc whose pattern is plain words joined by |: no other character Qt reads as a regex operator.
_WORD_REGEX_RE = re.compile(r"%/([A-Za-z0-9_-]+(?:\|[A-Za-z0-9_-]+)*)/")


def regex_words(calc: str) -> list[str] | None:
    """The words of a ``%/WORD/`` or ``%/WORD|WORD/`` calc (as written: a pattern is case-sensitive),
    else ``None``."""
    match = _WORD_REGEX_RE.fullmatch(calc.strip())
    return match.group(1).split("|") if match else None


def translate_calc(calc: str, *, formula: bool = False, regex: bool = False) -> str | None:
    """Return the calc as an expression over ``{0}``..``{3}``, or ``None`` if not carried.

    ``formula=False`` gives a rule condition (J becomes ``severity({0})``); ``formula=True``
    gives a computed-channel expression (J is not carried, logic yields 1/0). An empty calc
    is "always true" and gives ``"True"``. ``regex=True`` lowers a ``%/WORD|...|WORD/`` calc to a test of
    ``label({0})``, which reads ``{0}`` itself, so the caller must bind ``{0}`` to a channel (never
    to 0, never to an inlined formula).
    """
    text = calc.strip().upper()
    if not text:
        return "True"
    if len(text) > MAX_CALC_CHARS:
        return None
    words = regex_words(calc) if regex else None
    if words is not None:
        test = " or ".join(f"label({{0}}) == {word!r}" for word in words)
        return f"1 if {test} else 0" if formula else test
    if text.startswith(_PYTHON_FORM) and not text.startswith(_REGEX_FORM):
        lowered = PYTHON_BODIES.get(_python_body(calc)) if not has_macro(text) else None
        if lowered is None or not expression_allowed(lowered, len(_OPERANDS), functions=CALC_FUNCTIONS):
            return None
        return lowered
    if _SPECIAL_FORM_RE.match(text) or re.search(r"\bATAN2\s*\(", text):
        return None
    if any(token in text for token in _UNCARRIED_TEXT):
        return None
    # EPICS gives & the priority of && and | that of || (postfix.c), so the rewrite keeps the grouping;
    # the value is the same only on 0/1 operands, which _logical_operands checks below.
    bitwise = _BITWISE_RE.search(text) is not None
    if bitwise:
        text = _BITWISE_RE.sub(lambda match: match.group(0) * 2, text)
    if _mixes_and_or(text):
        return None

    python = to_formula_expression(reformat_calc_expression(text))
    python = _map_operands(python, formula)
    if python is None:
        return None
    try:
        tree = parse_python(python.strip(), mode="eval")
    except PARSE_ERRORS:
        return None
    if not _same_grouping(tree) or (bitwise and not _logical_operands(tree)):
        return None
    body = tree.body
    if formula:
        body = _numeric(body, bool_context=False)
    expression = _PLACEHOLDER_RE.sub(r"{\1}", ast.unparse(body))
    if not expression_allowed(expression, len(_OPERANDS), status_calls=not formula, functions=CALC_FUNCTIONS):
        return None
    return expression


# Why each kind of text in ``_UNCARRIED_TEXT`` is not carried, for :func:`untranslatable_reason`.
_TEXT_REASONS = {
    "%": "'%' (EPICS truncates both operands to integers) has no counterpart",
    '"': "string literals have no counterpart",
    "'": "string literals have no counterpart",
    ":=": "assignment (':=') has no counterpart",
    ";": "a statement separator (';') has no counterpart",
    ">?": "the EPICS maximum operator ('>?') has no counterpart",
    "<?": "the EPICS minimum operator ('<?') has no counterpart",
    "$": MACRO_REASON,
}
# caQtDM's operands E-L describe channel A (caQtDM_Lib.cpp:5254-5263).
_OPERAND_MEANINGS = {
    "E": "always 0",
    "F": "always 0",
    "G": "channel A's element count",
    "H": "channel A's high operating range",
    "I": "channel A's status",
    "J": "channel A's severity",
    "K": "channel A's precision",
    "L": "channel A's low operating range",
}


def untranslatable_reason(calc: str, *, formula: bool = False) -> str:
    """Why :func:`translate_calc` returns ``None`` for ``calc``, as a clause for a warning.

    It retraces the steps of :func:`translate_calc` and names the first that refuses the calc: the
    length limit, a special form, a token with no counterpart, ``&&`` mixed with ``||``, a function
    or operand that is not carried, or a grouping Python reads differently. Call it only for a calc
    :func:`translate_calc` refuses.
    """
    text = calc.strip().upper()
    if has_macro(text):
        return MACRO_REASON
    if len(text) > MAX_CALC_CHARS:
        return f"it is longer than the {MAX_CALC_CHARS} characters caQtDM accepts"
    if text.startswith(_REGEX_FORM):
        return REGEX_REASON
    if text.startswith(_QRECT_FORM):
        return QRECT_REASON
    if text.startswith(_PYTHON_FORM):
        return PYTHON_REASON
    if re.search(r"\bATAN2\s*\(", text):
        return ATAN2_REASON
    for token, reason in _TEXT_REASONS.items():
        if token in text:
            return reason
    if _mixes_and_or(text):
        return "it mixes && and || in one group, which EPICS and Python group differently"
    names: list[str] = []
    for match in _NAME_RE.finditer(text):
        name = match.group(0)
        if name in _OPERANDS or (name == _SEVERITY_OPERAND and not formula) or name in names:
            continue
        rest = text[match.end() :].lstrip()
        if rest.startswith("("):
            if translate_calc(f"{name}(A)", formula=formula) is None:
                names.append(f"the function {name}")
        elif translate_calc(name, formula=formula) is None:
            meaning = _OPERAND_MEANINGS.get(name)
            names.append(f"operand {name} ({meaning})" if meaning else name)
    if names:
        return f"{' and '.join(names)} {'has' if len(names) == 1 else 'have'} no counterpart in the formula language"
    try:
        tree = parse_python(
            _map_operands(to_formula_expression(reformat_calc_expression(text)), formula) or "", mode="eval"
        )
    except PARSE_ERRORS:
        return "it does not parse as an expression"
    if not _same_grouping(tree):
        return "EPICS calc groups it differently from Python (a chained comparison, or a sign or power on a power)"
    if _BITWISE_RE.search(text):
        return "a bitwise '&' or '|' on an operand that is not a comparison or a logical result has no counterpart"
    return "it uses an operator the formula language does not allow"


def _map_operands(python: str, formula: bool) -> str | None:
    """Replace A-D (and J in a rule) by placeholders; ``None`` for any other upper-case name.

    The rewrites only introduce lower-case names (``and``, ``not``, ``abs``...), which are
    left for the allow-list to judge.
    """
    uncarried = False

    def replace(match: re.Match[str]) -> str:
        nonlocal uncarried
        name = match.group(0)
        if name.islower():
            return name
        if name in _OPERANDS:
            return f"_pv{_OPERANDS[name]}"
        if name == _SEVERITY_OPERAND and not formula:
            return "severity(_pv0)"
        uncarried = True
        return name

    mapped = _NAME_RE.sub(replace, python)
    return None if uncarried else mapped


def _mixes_and_or(text: str) -> bool:
    """Whether ``&&`` and ``||`` meet in one group, where EPICS and Python group them differently.

    A group is a parenthesis level between ``?``/``:``/``,`` separators: the conditional has the
    lowest priority in both languages, and arguments are separate expressions.
    """
    seen: list[set[str]] = [set()]
    i = 0
    while i < len(text):
        pair = text[i : i + 2]
        ch = text[i]
        if pair in ("&&", "||"):
            seen[-1].add(pair)
            if len(seen[-1]) == 2:
                return True
            i += 2
            continue
        if ch == "(":
            seen.append(set())
        elif ch == ")" and len(seen) > 1:
            seen.pop()
        elif ch in "?:,":
            seen[-1] = set()
        i += 1
    return False


def _same_grouping(tree: ast.AST) -> bool:
    """Reject the shapes Python groups differently from EPICS calc (see module docstring)."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and len(node.ops) > 1:
            return False
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)) and _is_power(node.operand):
            return False
        if _is_power(node) and _is_power(node.right):
            return False
    return True


def _is_logical(node: ast.AST) -> bool:
    """Whether ``node`` yields 0 or 1 in EPICS calc: a comparison, ``&&``/``||`` or ``!``."""
    return isinstance(node, (ast.Compare, ast.BoolOp)) or (
        isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not)
    )


def _logical_operands(tree: ast.AST) -> bool:
    """Whether every operand of every ``and``/``or`` in ``tree`` is logical, so a bitwise ``&``/``|``
    written as ``&&``/``||`` gives the value EPICS gives (an ``&&`` of numbers is refused with it)."""
    return all(
        all(_is_logical(value) for value in node.values) for node in ast.walk(tree) if isinstance(node, ast.BoolOp)
    )


def _is_power(node: ast.AST) -> bool:
    return isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow)


def _numeric(node: ast.expr, bool_context: bool) -> ast.expr:
    """Wrap logic used as a value in ``1 if ... else 0``, as calcPerform yields 1.0/0.0."""
    logical = isinstance(node, (ast.BoolOp, ast.Compare)) or (
        isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not)
    )
    if isinstance(node, ast.BoolOp):
        node.values = [_numeric(value, True) for value in node.values]
    elif isinstance(node, ast.UnaryOp):
        node.operand = _numeric(node.operand, isinstance(node.op, ast.Not))
    elif isinstance(node, ast.IfExp):
        node.test = _numeric(node.test, True)
        node.body = _numeric(node.body, bool_context)
        node.orelse = _numeric(node.orelse, bool_context)
    elif isinstance(node, ast.Compare):
        node.left = _numeric(node.left, False)
        node.comparators = [_numeric(value, False) for value in node.comparators]
    elif isinstance(node, ast.BinOp):
        node.left = _numeric(node.left, False)
        node.right = _numeric(node.right, False)
    elif isinstance(node, ast.Call):
        node.args = [_numeric(arg, False) for arg in node.args]
    if logical and not bool_context:
        return ast.IfExp(test=node, body=ast.Constant(1), orelse=ast.Constant(0))
    return node
