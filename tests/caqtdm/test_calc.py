"""Tests for ``pydmconverter.caqtdm.calc.translate_calc``.

The rules come from caQtDM's ``CalcVisibility`` (caQtDM_Lib.cpp:4933-5295): an empty calc is visible; ``%/regex/``,
``%QRect`` and ``%P`` are special forms; otherwise EPICS ``postfix()``/``calcPerform()`` runs over A-D (the channel
values) and E-L (fixed or channel-A metadata: E=0, F=0, G=count, H=hopr, I=status, J=severity, K=prec, L=lopr).
"""

from __future__ import annotations

import math

import ast

import pytest

from pydmconverter.bob.gates import CALC_FUNCTIONS, PYEXPR_FUNCTIONS, expression_allowed
from pydmconverter.caqtdm.calc import (
    MACRO_REASON,
    PYTHON_BODIES,
    REGEX_REASON,
    translate_calc,
    untranslatable_reason,
)
from pydmconverter.caqtdm.widgets.graphics import IMAGE_CALC_UNCARRIED_WARNING
from pydmconverter.ir.formula import _CALC_TO_FORMULA_FUNCTIONS


@pytest.mark.parametrize(
    ("calc", "expected"),
    [
        # arithmetic
        ("A+B", "{0} + {1}"),
        ("A-B*C/D", "{0} - {1} * {2} / {3}"),
        ("(A+B)*C", "({0} + {1}) * {2}"),
        ("-A+1", "-{0} + 1"),
        # exponent, both EPICS spellings
        ("A^2", "{0} ** 2"),
        ("A**2", "{0} ** 2"),
        # comparison; a lone = is equality and # is not-equal in EPICS calc
        ("A=2", "{0} == 2"),
        ("A==2", "{0} == 2"),
        ("A#2", "{0} != 2"),
        ("A!=2", "{0} != 2"),
        ("A<1", "{0} < 1"),
        ("A<=1", "{0} <= 1"),
        ("A>1", "{0} > 1"),
        ("A>=1", "{0} >= 1"),
        # logical
        ("A>0&&A<=1", "{0} > 0 and {0} <= 1"),
        ("A||B", "{0} or {1}"),
        ("!A", "not {0}"),
        ("!A&&B", "not {0} and {1}"),
        # conditional
        ("A?1:0", "1 if {0} else 0"),
        ("A=1?B:C", "{1} if {0} == 1 else {2}"),
        # functions the allow-list keeps
        ("ABS(A)>1", "abs({0}) > 1"),
        ("FLOOR(A/2)=1", "floor({0} / 2) == 1"),
        # EPICS calc is case-insensitive
        ("a+b", "{0} + {1}"),
        ("abs(d)", "abs({3})"),
        # numbers
        ("A>1.5E3", "{0} > 1500.0"),
    ],
)
def test_carried_operators(calc: str, expected: str) -> None:
    """EPICS calc operators (calcPerform, CAQTDM-SEMANTICS sec 2) map onto the rule language."""
    result = translate_calc(calc)
    assert result == expected
    assert expression_allowed(result, 4, status_calls=True)


@pytest.mark.parametrize("calc", ["", "   ", "\t"])
def test_empty_calc_is_always_true(calc: str) -> None:
    """CalcVisibility step 1 (caQtDM_Lib.cpp:4933): an empty calc means visible."""
    assert translate_calc(calc) == "True"
    assert translate_calc(calc, formula=True) == "True"


def test_j_is_severity_in_a_rule() -> None:
    """Operand J is channel A's severity (caQtDM_Lib.cpp:5254-5263); a rule carries it."""
    result = translate_calc("J>1")
    assert result == "severity({0}) > 1"
    assert expression_allowed(result, 4, status_calls=True)


def test_j_is_not_carried_in_a_formula() -> None:
    """A computed channel has no status calls, so a calc reading J is not carried."""
    assert translate_calc("J>1", formula=True) is None


@pytest.mark.parametrize("operand", ["E", "F", "G", "H", "I", "K", "L", "e", "l"])
def test_metadata_operands_are_not_carried(operand: str) -> None:
    """E-I, K and L are fixed or channel-A metadata values (caQtDM_Lib.cpp:5254-5263)."""
    assert translate_calc(f"A+{operand}>0") is None
    assert translate_calc(f"A+{operand}>0", formula=True) is None


@pytest.mark.parametrize("calc", ["%/^ON$/", "%QRect", '%QRect{"valueconst":[1,2]}', "%P/PythonCalc/"])
def test_special_forms_are_not_carried(calc: str) -> None:
    """The %/regex/, %QRect and %P forms (CalcVisibility steps 2-4) have no equivalent."""
    assert translate_calc(calc) is None
    assert translate_calc(calc, formula=True) is None


@pytest.mark.parametrize(
    "calc",
    [
        "SINH(A)>1",  # EPICS functions the Formula Engine lacks
        "ISNAN(A)",
        "NINT(A)",  # an EPICS function with no mapping
        "ATAN2(A,B)",  # EPICS ATAN2(a, b) is atan2(b, a)
        "A&1",  # bitwise
        "A|B",
        "A>>1",
        "~A",
        "A AND B",
        "A XOR B",
        "PI>A",  # EPICS constant
        "A1>0",  # not an operand
        "A%2=1",  # EPICS truncates both operands to integers before %
        "A:=1",  # assignment
        "A;B",
        'A="ON"',  # string literal
        "$(P)>1",  # macro
        "A+",  # malformed
        "A" + "+A" * 200,  # over caQtDM's 256-character limit
    ],
)
def test_unsupported_calcs_are_not_carried(calc: str) -> None:
    """Anything the rule language cannot evaluate identically is not carried."""
    assert translate_calc(calc) is None


@pytest.mark.parametrize(
    "calc",
    [
        "A<B<C",  # EPICS compares left to right; Python chains
        "A=B#C",
        "-A^2",  # EPICS unary minus binds tighter than ^
        "A^B^C",  # EPICS ^ is left-associative; Python ** is right-associative
    ],
)
def test_precedence_differences_are_not_carried(calc: str) -> None:
    """Where EPICS and Python group operators differently, the calc is not carried."""
    assert translate_calc(calc) is None


@pytest.mark.parametrize(
    ("calc", "expected"),
    [
        ("A||B&&C", "{0} or ({1} and {2})"),
        ("A&&B||C", "({0} and {1}) or {2}"),
        ("A=1&&B#4||C=1&&D#4", "({0} == 1 and {1} != 4) or ({2} == 1 and {3} != 4)"),
        ("A=1&B=2|C=3", "({0} == 1 and {1} == 2) or {2} == 3"),
    ],
)
def test_and_binds_tighter_than_or(calc: str, expected: str) -> None:
    """EPICS gives && priority 2 and || priority 1 (postfix.c), the grouping Python uses."""
    result = translate_calc(calc)
    assert result is not None
    assert ast.dump(ast.parse(result.format(*"abcd"))) == ast.dump(ast.parse(expected.format(*"abcd")))


#: Values EPICS base's own postfix() and calcPerform() give, for A, B, C, D = 0/1 counted in binary (A highest).
#: Made by calling both through ctypes in the libCom that the pyepics wheel ships; not a test dependency.
_EPICS_TRUTH = {
    "A||B&&C": "0000001111111111",
    "A&&B||C": "0011001100111111",
    "A||B&&C||D": "0101011111111111",
    "A&&B||C&&D": "0001000100011111",
    "!A&&B||C": "0011111100110011",
}


@pytest.mark.parametrize(("calc", "truth"), _EPICS_TRUTH.items())
def test_mixed_logic_gives_the_values_epics_gives(calc: str, truth: str) -> None:
    result = translate_calc(calc, formula=True)
    assert result is not None
    values = [eval(result.format(*(n >> bit & 1 for bit in (3, 2, 1, 0)))) for n in range(16)]
    assert "".join(str(value) for value in values) == truth


@pytest.mark.parametrize(
    ("calc", "expected"),
    [
        ("(A||B)&&C", "({0} or {1}) and {2}"),
        ("A&&B?C||D:E=0", None),  # E is not carried
        ("A&&B?C||D:0", "{2} or {3} if {0} and {1} else 0"),
        ("(-A)^2", "(-{0}) ** 2"),
    ],
)
def test_explicit_grouping_is_carried(calc: str, expected: str | None) -> None:
    """Parentheses and ternary branches separate the operators, so these are identical."""
    assert translate_calc(calc) == expected


@pytest.mark.parametrize(
    ("calc", "expected"),
    [
        ("A+B", "{0} + {1}"),
        ("A>B", "1 if {0} > {1} else 0"),
        ("A&&B", "1 if {0} and {1} else 0"),
        ("!A", "1 if not {0} else 0"),
        ("(A||B)+1", "(1 if {0} or {1} else 0) + 1"),
        ("A>1?B:C", "{1} if {0} > 1 else {2}"),
        ("ABS(A)", "abs({0})"),
    ],
)
def test_formula_values_are_numeric(calc: str, expected: str) -> None:
    """calcPerform yields 1.0/0.0 for logic; a computed channel must carry the same number."""
    result = translate_calc(calc, formula=True)
    assert result == expected
    assert expression_allowed(result, 4)


# The warning on a caCalc whose calc is not carried says why.
@pytest.mark.parametrize(
    ("calc", "why"),
    [
        ("SINH(A*3.1416/180)", "the function SINH has no counterpart in the formula language"),
        ("G+1", "operand G (channel A's element count) has no counterpart in the formula language"),
        ("A%2", "'%' (EPICS truncates both operands to integers) has no counterpart"),
        ("A>B>C", "EPICS calc groups it differently from Python"),
        ("%QRect", "the special form %QRect sets geometry"),
        ("%/^ON$/", "needs a regex function the Formula Engine does not have"),
        ("%P/PythonCalc/", "a Python body the converter does not lower"),
        ("$(DEVICE):caCalc_Calc", "holds a macro; calcs are not expanded at run time"),
        ("A=0?$(index):0", "holds a macro; calcs are not expanded at run time"),
        ("ATAN2(A,B)", "EPICS evaluates ATAN2(a, b) as atan2(b, a)"),
    ],
)
def test_untranslatable_reason_names_what_is_refused(calc, why):
    """caQtDM_Lib.cpp:4933-5295 (CalcVisibility) and 5254-5263 (operands E-L): the refused parts."""
    assert translate_calc(calc, formula=True) is None
    assert why in untranslatable_reason(calc, formula=True)


# --------------------------------------------------------------------------
# The corpus calc forms within the grammar both evaluators share
# --------------------------------------------------------------------------
_FALLBACK_TEXT = IMAGE_CALC_UNCARRIED_WARNING.split("{reason}")[0].split("{calc!r}")[1]  # " cannot be carried ("


def test_calc_functions_are_the_shared_grammar():
    """One authority: the Formula Engine names (ir/formula.py) intersected with pyExpr.ts FUNCTIONS; no round
    or pow (round differs between JS and Python, pow is not a Formula Engine name)."""
    assert CALC_FUNCTIONS == frozenset(_CALC_TO_FORMULA_FUNCTIONS.values()) & PYEXPR_FUNCTIONS
    assert {"sin", "cos", "sqrt", "max", "min", "log10"} <= CALC_FUNCTIONS
    assert not {"round", "pow"} & CALC_FUNCTIONS


def test_phoebus_and_edm_expressions_keep_the_narrow_function_list():
    """Only caQtDM calcs pass CALC_FUNCTIONS; the default gate (Phoebus, EDM) is unchanged."""
    assert expression_allowed("sin({0})", 1) is False
    assert expression_allowed("sin({0})", 1, functions=CALC_FUNCTIONS) is True
    assert expression_allowed("round({0})", 1, functions=CALC_FUNCTIONS) is False


@pytest.mark.parametrize(
    ("calc", "expected"),
    [
        # TST-CAQTDM-MAIN cacalc_14..24, tests.ui cacalc_17, cacalc_22-26, archiveTest cacalc_22-26
        ("SIN(A*3.1416/180)", "sin({0} * 3.1416 / 180)"),
        ("SIN(A*3.1416/180)+1", "sin({0} * 3.1416 / 180) + 1"),
        ("SIN(A/5.0)", "sin({0} / 5.0)"),
        # tests.ui / includetest.ui / Include_Test_Raw.ui / macrotest2.ui
        ("B*(150+100*COS(A*3.1416/180))", "{1} * (150 + 100 * cos({0} * 3.1416 / 180))"),
        ("100+SIN((A+90)/360*2*3.41)*100", "100 + sin(({0} + 90) / 360 * 2 * 3.41) * 100"),
        ("COS(A)*200", "cos({0}) * 200"),
        ("MAX(A,B)", "max({0}, {1})"),
        ("SQR(A)", "sqrt({0})"),
    ],
)
def test_shared_calc_functions_are_carried(calc, expected):
    for formula in (True, False):
        result = translate_calc(calc, formula=formula)
        assert result == expected
        assert expression_allowed(result, 4, functions=CALC_FUNCTIONS)


def _lowered_value(expression: str, *args: float) -> float:
    names = {f"_pv{i}": value for i, value in enumerate(args)}
    text = expression
    for i in range(4):
        text = text.replace(f"{{{i}}}", f"_pv{i}")
    return eval(text, {"floor": math.floor, "ceil": math.ceil, "__builtins__": {}}, names)  # noqa: S307


def _python_value(body: str, *args: float) -> float:
    scope: dict = {}
    exec(body, scope)  # noqa: S102 - the corpus body, run as caQtDM runs it
    return scope["PythonCalc"](*args)


def _corpus_body(source: str) -> str:
    return source[source.index("def ") : source.rindex("/")]


_CAMERA = (
    "%P/\n#!/usr/bin/python\ndef PythonCalc(a, b, c, d):\n\timport decimal, math, sys\n\te = pow(int(c-a),2)\n"
    "\tf =  pow(int(d-b),2)\n\ttry:\n\t\treturn  pow(e+f, 0.5)\n\texcept:\n\t\treturn float('NaN')\n/\n"
)
_TIMES = "%P/def PythonCalc(a, b, c, d):\n\treturn (a*b)\n/\n"
_RATIO = (
    "%P/\n#!/usr/bin/python\ndef PythonCalc(a, b, c, d):\n\timport decimal\n\ttry:\n\t\treturn (2 * a / b)\n"
    "\texcept:\n\t\treturn float('NaN')\n/\n"
)
# Each lowered body with sample inputs (negative ones for the int() lowering), for 4.1's shared vector table.
_PYTHON_CASES = [
    (
        _CAMERA,
        "((floor({2} - {0}) if {2} - {0} >= 0 else ceil({2} - {0})) ** 2 + "
        "(floor({3} - {1}) if {3} - {1} >= 0 else ceil({3} - {1})) ** 2) ** 0.5",
        [(0, 0, 3.7, 4.2), (1.5, -2.5, -1.9, 1.9), (5, 5, -0.5, 4.5), (-3.2, -7.9, 0, 0)],
    ),
    (_TIMES, "{0} * {1}", [(2, 3, 0, 0), (-1.5, 4, 0, 0)]),
    (_RATIO, "2 * {0} / {1}", [(3, 4, 0, 0), (-1, 0.5, 0, 0)]),
]


@pytest.mark.parametrize(("calc", "expected", "samples"), _PYTHON_CASES)
def test_corpus_python_calc_bodies_are_lowered(calc, expected, samples):
    """camera.ui/softImage.ui/tests.ui cacalc_16, tests.ui cacalc_5/_29 and cacalc_7: the %P bodies the pinned
    corpus holds are lowered with shared functions and the conditional, and give the body's answer."""
    for formula in (True, False):
        assert translate_calc(calc, formula=formula) == expected
    assert expression_allowed(expected, 4, functions=CALC_FUNCTIONS)
    assert "round" not in expected and "%" not in expected
    body = _corpus_body(calc).replace("\t", " ")
    for args in samples:
        assert _lowered_value(expected, *args) == pytest.approx(_python_value(body, *args))


def test_every_python_body_lowering_is_in_the_shared_grammar():
    assert len(PYTHON_BODIES) == 3
    for lowered in PYTHON_BODIES.values():
        assert expression_allowed(lowered, 4, functions=CALC_FUNCTIONS)


def test_python_calc_that_catches_its_own_error_gives_no_answer():
    """tests.ui cacalc_7 returns NaN on b == 0; the lowering raises there, so the formula has no answer."""
    with pytest.raises(ZeroDivisionError):
        _lowered_value(translate_calc(_RATIO, formula=True), 1, 0)


@pytest.mark.parametrize(
    "calc",
    [
        "%P/def PythonCalc(a, b, c, d):\n\treturn (a+b)\n/",  # not a corpus body
        "%P/def PythonCalc(a, b, c, d):\n\timport math\n\treturn a*b\n/",
        "%P",
        "%P/def PythonCalc(a, b, c, d):\n\treturn (a*b)  # $(X)\n/",
    ],
)
def test_other_python_calc_bodies_stay_warned(calc):
    assert translate_calc(calc, formula=True) is None
    assert "the special form %P" in untranslatable_reason(calc, formula=True) or (
        untranslatable_reason(calc, formula=True) == MACRO_REASON
    )


@pytest.mark.parametrize("calc", ["%/RESET/", "%/PYLON|PCO|PCOHS/"])
def test_regex_calc_names_the_missing_regex_function(calc):
    """tests.ui cacalc_2/_6, CameraExpert caframe*: the reason names the regex, not the image-calc fallback text."""
    assert translate_calc(calc) is None and translate_calc(calc, formula=True) is None
    reason = untranslatable_reason(calc, formula=True)
    assert reason == REGEX_REASON
    assert "needs a regex function the Formula Engine does not have" in reason
    assert _FALLBACK_TEXT not in reason


@pytest.mark.parametrize("calc", ["A=0?$(index):0", "$(DEVICE):caCalc_Calc", "A<0.9*$(SPAVAL)", "%/$(X)/"])
def test_macro_calc_is_a_named_gap(calc):
    """tests.ui cacalc_51, MAIN cacalc_5, object_halo imageCalc: nothing expanded at run time."""
    assert translate_calc(calc) is None and translate_calc(calc, formula=True) is None
    reason = untranslatable_reason(calc, formula=True)
    assert "holds a macro; calcs are not expanded at run time" in reason
    assert _FALLBACK_TEXT not in reason


@pytest.mark.parametrize(
    ("calc", "expected"),
    [
        # EPICS gives & the precedence of && (postfix.c), so on comparisons it is a logical and.
        ("(A==0)&(B==0)", "{0} == 0 and {1} == 0"),
        ("(A>1)|(B<2)", "{0} > 1 or {1} < 2"),
        ("(A=1)&!(B=1)", "{0} == 1 and (not {1} == 1)"),
    ],
)
def test_bitwise_operator_on_logical_operands_is_the_logical_one(calc, expected):
    """CameraExpert caFrame visibility ``(A==0)&(B==0)``: each operand is 0 or 1, where & and && agree."""
    assert translate_calc(calc) == expected


@pytest.mark.parametrize("calc", ["A&B", "A&1", "A|2", "(A==0)&B"])
def test_bitwise_operator_on_numbers_stays_uncarried(calc):
    assert translate_calc(calc) is None and translate_calc(calc, formula=True) is None
    assert "bitwise" in untranslatable_reason(calc)


@pytest.mark.parametrize(
    ("calc", "expected"),
    [
        ("%/PYLON/", "label({0}) == 'PYLON'"),
        ("%/RESET/", "label({0}) == 'RESET'"),
        ("%/PCOHS|PYLON/", "label({0}) == 'PCOHS' or label({0}) == 'PYLON'"),
    ],
)
def test_plain_word_regex_is_a_test_of_channel_a_text(calc, expected):
    """caQtDM matches channel A's text against the pattern (caQtDM_Lib.cpp:4993-5070)."""
    assert translate_calc(calc, regex=True) == expected
    assert translate_calc(calc, regex=True, formula=True) == f"1 if {expected} else 0"


#: Every pattern shape beyond plain words joined by ``|``: anchors, the any-character dot, classes,
#: quantifiers, escapes, groups, empty alternatives, an empty pattern, a macro, a space, a second slash
#: and text after the closing slash.
REGEX_SHAPES_NOT_CARRIED = [
    "%/^ON$/",
    "%/^ON/",
    "%/ON$/",
    "%/PY.ON/",
    "%/[PY]LON/",
    "%/[^X]/",
    "%/A+/",
    "%/A*/",
    "%/A?/",
    "%/A{2}/",
    "%/A\\.B/",
    "%/\\d/",
    "%/(PCOHS|PYLON)/",
    "%/PCOHS||PYLON/",
    "%/PCOHS|/",
    "%/|PYLON/",
    "%//",
    "%/$(X)/",
    "%/PY LON/",
    "%/PY/LON/",
    "%/PYLON/ extra",
]


@pytest.mark.parametrize("calc", REGEX_SHAPES_NOT_CARRIED)
def test_regex_with_metacharacters_stays_uncarried(calc):
    assert translate_calc(calc, regex=True) is None
    assert translate_calc(calc, regex=True, formula=True) is None


def test_regex_words_keep_their_case():
    """QRegExp and QRegularExpression match case-sensitively by default (caqtdm_lib.cpp:5054, 5061)."""
    assert translate_calc("%/pylon/", regex=True) == "label({0}) == 'pylon'"
