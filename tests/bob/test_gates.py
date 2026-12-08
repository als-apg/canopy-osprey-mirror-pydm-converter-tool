"""The shared gates (``pydmconverter.bob.gates``) every ``.bob`` sink calls."""

from __future__ import annotations

import pytest

from pydmconverter.bob import gates
from pydmconverter.bob.formula_pv import lower_formula_pv
from pydmconverter.bob.rules import syntax_check
from pydmconverter.ir.ids import FormulaPool, IdAllocator


class _Ctx:
    def __init__(self) -> None:
        self.builder = type("B", (), {"formulas": FormulaPool(IdAllocator())})()
        self.warnings: list[str] = []


@pytest.mark.parametrize(
    "expression, ok",
    [
        ("{0} * 2 + abs({1})", True),
        ("floor({0}) == 1 and not {1}", True),
        ("(1 if {0} > 0 else 2) == 1", True),
        ("{0} == ${M}", False),
        ("{0} == '$(M)'", False),
        ("__import__('os').system('x') == 0", False),
        ("{0}.real", False),
        ("{0} // 2", False),
    ],
)
def test_rule_conditions_and_formula_pvs_share_one_gate(expression, ok):
    assert gates.expression_allowed(expression, 2) is ok
    assert syntax_check(expression, 2) is ok


@pytest.mark.parametrize(
    "text, lowered",
    [
        ('=pv("$(P):A") * 2', True),  # a macro inside a PV name is a binding, not code
        ('=pv("A") * ${GAIN}', False),
        ('=pv("A") * $(GAIN)', False),
        ('=pv("A") == "${M}"', False),  # a substituted value could close the literal
        ('=pv("A").real', False),
    ],
)
def test_formula_pvs_pass_the_expression_gate(text, lowered):
    ctx = _Ctx()
    assert (lower_formula_pv(text, ctx) is not None) is lowered
    assert (ctx.warnings == []) is lowered


@pytest.mark.parametrize(
    "text, reference",
    [
        ("a.png", "a.png"),
        ("../x/$(DEV).bob", "../x/${DEV}.bob"),
        ("/opt/ops/${IOC}", "/opt/ops/${IOC}"),
        ("sub\\panel.bob", "sub/panel.bob"),
        (" \tdocs/manual.pdf\n", "docs/manual.pdf"),
    ],
)
def test_file_references_that_pass(text, reference):
    assert gates.file_reference(text) == reference


@pytest.mark.parametrize(
    "text",
    [
        "//evil.example/x.bob",
        "\\\\evil.example\\share\\x.bob",
        "/\\evil.example/x.bob",
        "\\/evil.example/x.bob",
        " //evil.example/x.bob",
        "/\t/evil.example/x.bob",
        "https://evil.example/x.bob",
        "file:///etc/passwd",
        "C:\\data\\x.bob",
        "${F}",
        "$(DIR)/x.bob",
    ],
)
def test_file_references_that_are_refused(text):
    assert gates.file_reference(text) is None


@pytest.mark.parametrize(
    "text, url",
    [
        ("https://${HOST}/x", "https://${HOST}/x"),
        ("docs/a.html", "docs/a.html"),
        ("docs/${X}.html", "docs/${X}.html"),
        ("/abs/path.html", "/abs/path.html"),
        (" \thttp://a.example/x\n", "http://a.example/x"),
    ],
)
def test_web_urls_that_pass(text, url):
    assert gates.web_url(text) == url


@pytest.mark.parametrize(
    "text",
    [
        "javascript:alert(1)",
        "java\tscript:alert(1)",
        "data:text/html,x",
        "${BASE}/x",
        # Protocol-relative: a browser reads the authority under the page's scheme.
        "//evil.example/x",
        "\\\\evil.example\\x",
        "/\\evil.example/x",
        "\\/evil.example/x",
        " //evil.example/x",
        "/\t/evil.example/x",
    ],
)
def test_web_urls_that_are_refused(text):
    assert gates.web_url(text) is None


def test_over_deep_expressions_are_refused():
    """A tree too deep for the parser is refused, never raised.

    The length cap turns a 60k-term chain away before any parse; ``PARSE_ERRORS`` also
    covers ``RecursionError`` for whatever ``ast.parse`` cannot build, and the parser's
    own "too many nested parentheses" ``SyntaxError``.
    """
    assert gates.expression_allowed(" + ".join(["{0}"] * 60_000), 1) is False
    assert gates.expression_allowed("(" * 300 + "{0}" + ")" * 300, 1) is False


def test_parse_python_survives_a_deep_chain():
    """A 60k-term chain parses on every platform.

    Python 3.10's parser has no depth guard; on a 1 MB main-thread stack (Windows) this
    text overflowed the C stack and killed the test process. ``parse_python`` runs the
    parser on a thread with :data:`gates.PARSE_STACK_BYTES` of stack instead.
    """
    import ast

    tree = gates.parse_python("x = " + " + ".join(["1"] * 60_000))
    assert isinstance(tree, ast.Module) and len(tree.body) == 1


def test_parse_stack_size_is_accepted_on_this_platform():
    """``PARSE_STACK_BYTES`` must be a size ``threading.stack_size`` takes here.

    Windows caps thread stacks below 256 MB and refuses larger with ``ValueError``; that
    is in ``PARSE_ERRORS``, so a refused size would silently fail every parse.
    """
    import threading

    previous = threading.stack_size(gates.PARSE_STACK_BYTES)
    threading.stack_size(previous)
    assert gates.parse_python("{0} * 2", mode="eval") is not None


def test_parse_python_raises_what_the_parser_raises_and_caps_length():
    with pytest.raises(SyntaxError):
        gates.parse_python("x = (")
    with pytest.raises(ValueError):
        gates.parse_python("x" * (gates.MAX_SCRIPT_CHARS + 1))
    assert all(issubclass(exc, gates.PARSE_ERRORS) for exc in (SyntaxError, ValueError))


def test_expressions_over_the_formula_engine_limit_are_refused():
    assert gates.MAX_EXPRESSION_CHARS == 2048
    assert gates.expression_allowed("{0} + " * 300 + "1", 1) is True  # 1801 characters
    assert gates.expression_allowed("{0} + " * 400 + "1", 1) is False  # 2401 characters


@pytest.mark.parametrize(
    "text, reference",
    [
        ("$(dir_bob)panel.bob", "${dir_bob}panel.bob"),
        ("${F}", "${F}"),
        ("$(DIR)/x.bob", "${DIR}/x.bob"),
        ("../x/$(DEV).bob", "../x/${DEV}.bob"),
    ],
)
def test_screen_references_may_start_with_a_macro(text, reference):
    assert gates.screen_reference(text) == reference
    assert gates.file_reference(text) is None or text == "../x/$(DEV).bob"


@pytest.mark.parametrize(
    "text", ["//evil.example/x.bob", "https://evil.example/x.bob", "C:\\data\\x.bob", "${H}:8080/x.bob", "/\\h/x"]
)
def test_screen_references_still_refuse_a_scheme_or_host(text):
    assert gates.screen_reference(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "$(F=https://evil.example/x.bob)",
        "${F=//evil.example/x.bob}",
        "$(D=//evil)/x.bob",
        "$(D=C:)/x.bob",
        "$(D=./https:)/x.bob",
        "./$(D=https:)/x.bob",
        "$(D=a/../https:)/x.bob",
    ],
)
def test_screen_references_refuse_a_scheme_or_host_a_macro_default_makes(text):
    assert gates.screen_reference(text) is None


@pytest.mark.parametrize(
    "text, reference",
    [
        ("$(REPOS)/$(VAC_COMMON)/vac/x.bob", "${REPOS}/${VAC_COMMON}/vac/x.bob"),
        ("/$(D)/x.bob", "/${D}/x.bob"),
        ("$(D)//x.bob", "${D}//x.bob"),
        ("$(D)\\\\x.bob", "${D}//x.bob"),
        ("$(A)$(B)//x.bob", "${A}${B}//x.bob"),
    ],
)
def test_what_a_macro_value_makes_of_a_screen_file_is_left_to_the_viewer(text, reference):
    # Empty, these make a host (``//vac/x.bob``); the viewer checks the expanded name
    # when it opens or embeds the screen, as it does for every name written with a macro.
    assert gates.screen_reference(text) == reference


@pytest.mark.parametrize("text", ["$(D=a/..)/x.bob", "$(D=..)/x.bob", "$(D=%2e%2E)/x.bob", "$(F=./x.bob)"])
def test_a_macro_default_adds_no_dot_segment_to_a_screen_file(text):
    # The viewer refuses an expanded name whose ``.``/``..`` segments are not the
    # template's own, so a default cannot climb out of the screens.
    assert gates.screen_reference(text) is None


@pytest.mark.parametrize("text", ["./https:/x.bob", "a/../https:/x.bob", "$(D)/../../https:/x.bob"])
def test_a_screen_file_whose_first_folded_segment_holds_a_colon_is_refused(text):
    assert gates.screen_reference(text) is None


@pytest.mark.parametrize("text", ["$(D)/a b.bob", "$(F=a.bob )", "$(D)/a\x01.bob", "$(D)/a\x7f.bob"])
def test_a_screen_file_written_with_a_macro_holds_no_space_or_control_character(text):
    assert gates.screen_reference(text) is None


def test_a_literal_screen_file_may_hold_a_space():
    assert gates.screen_reference("Waveforms for pulsed magnets.bob") == "Waveforms for pulsed magnets.bob"
    assert gates.screen_reference("a\x01.bob") is None


@pytest.mark.parametrize(
    "text, reference",
    [
        ("$(F=panel.bob)", "${F=panel.bob}"),
        ("$(DIR=ops/)panel.bob", "${DIR=ops/}panel.bob"),
        ("$(DIR)/x//y.bob", "${DIR}/x//y.bob"),
        ("$(F=)", "${F=}"),
    ],
)
def test_screen_references_keep_a_plain_macro_default(text, reference):
    assert gates.screen_reference(text) == reference


@pytest.mark.parametrize(
    "condition, allowed",
    [
        ("severity({0}) >= 2", True),
        ("not connected({1})", True),
        ("severity({0} + 1) > 1", False),  # a status call takes one binding
        ("severity(2) > 1", False),
        ("severity({0}, {1}) > 1", False),
    ],
)
def test_status_calls_pass_only_in_rule_conditions(condition, allowed):
    assert gates.expression_allowed(condition, status_calls=True) is allowed
    assert gates.expression_allowed(condition) is False


@pytest.mark.parametrize(
    "text",
    [
        "$(F=\\\\evil.example\\x.bob)",
        "$(F= //evil.example/x.bob)",
        "$(F=\t//evil.example/x.bob)",
        "$(F= \\\\evil.example\\x.bob)",
        "$(D) //evil/x.bob",
        "\\\\host\\x.bob",
    ],
)
def test_a_screen_file_led_to_a_host_by_whitespace_or_backslashes_is_refused(text):
    assert gates.screen_reference(text) is None
    assert gates.screen_file(text) is None


@pytest.mark.parametrize(
    "text, file",
    [
        ("$(F=sub\\panel.bob)", "${F=sub/panel.screen.json}"),
        ("$(DIR)panel.bob", "${DIR}panel.screen.json"),
        ("panel", "panel.screen.json"),
    ],
)
def test_a_screen_file_is_emitted_as_the_gate_checked_it(text, file):
    assert gates.screen_file(text) == file
    assert gates.screen_reference(file) == file
