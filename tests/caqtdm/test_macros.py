"""Tests for caQtDM macro text normalisation and macro definition parsing.

Behaviour follows caQtDM_Lib treatMacro (caQtDM_Lib.cpp:4107-4230), createMap
(caQtDM_Lib.cpp:1372) and the special macro list (caQtDM_Lib.cpp:1452-1505).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.caqtdm import macros as _m
from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.caqtdm.macros import macro_scope, normalize_label_text, normalize_text, parse_macro_definitions
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("$(P)", "${P}"),
        ("$(P):$(R).VAL", "${P}:${R}.VAL"),
        ("$(DEV=SR01)", "${DEV=SR01}"),
        ("Title $(A) and $(B=x y)", "Title ${A} and ${B=x y}"),
        ("plain text", "plain text"),
        ("", ""),
    ],
)
@pytest.mark.requirement(9)
def test_plain_and_default_macros_become_ir_form(text: str, expected: str) -> None:
    """treatMacro (lib:4107-4230): $(K) and $(K=default) are the forms caQtDM substitutes."""
    assert normalize_text(text) == (expected, [])


@pytest.mark.requirement(9)
def test_regex_macro_becomes_a_derived_macro() -> None:
    """treatMacro step 3: $(K{"regex":..,"value":..}) applies the regex to the value the caller passes, so it
    becomes a generated macro derived from K; its default is the text as written (caQtDM shows that)."""
    text = 'X$(DEV{"regex":"^SR","value":"BR"}):$(P)'
    with macro_scope() as scope:
        out, warnings = normalize_text(text)
    assert (out, warnings) == ("X${DEV__RE1}:${P}", [])
    (decl,) = scope.declarations.values()
    assert decl.name == "DEV__RE1"
    assert decl.default == '$(DEV{"regex":"^SR","value":"BR"})'
    assert (decl.derived_from.macro, decl.derived_from.pattern, decl.derived_from.replacement) == ("DEV", "^SR", "BR")
    assert decl.host_value is None


@pytest.mark.parametrize("name", ["PID", "EXEPATH", "HOSTNAME", "DESKTOP_WIDTH"])
def test_internal_macro_left_in_place_with_warning(name: str) -> None:
    """lib:1452-1505: CAQTDM_INTERNAL_* values come from the running caQtDM and are not carried."""
    text = f"$(CAQTDM_INTERNAL_{name}) on $(P)"
    out, warnings = normalize_text(text)
    assert out == f"$(CAQTDM_INTERNAL_{name}) on ${{P}}"
    assert len(warnings) == 1
    assert f"CAQTDM_INTERNAL_{name}" in warnings[0]


def test_repeated_unsupported_macro_warns_once() -> None:
    """One warning per distinct unsupported macro, however often it appears in the text."""
    out, warnings = normalize_text("$(CAQTDM_INTERNAL_PID)-$(CAQTDM_INTERNAL_PID)")
    assert out == "$(CAQTDM_INTERNAL_PID)-$(CAQTDM_INTERNAL_PID)"
    assert len(warnings) == 1


def test_ir_brace_form_untouched() -> None:
    """caQtDM has no ${K} form; text already in brace form passes through unchanged."""
    assert normalize_text("${P}") == ("${P}", [])


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("A=1,B=2", {"A": "1", "B": "2"}),
        (" A = 1 , B=2 ", {"A": "1", "B": "2"}),
        ("A=1,,B=2,", {"A": "1", "B": "2"}),
        ("", {}),
        (None, {}),
        ("  ,  ", {}),
        ("A=", {"A": ""}),
        ("A=x=y", {"A": "x=y"}),
        ("A=1,A=2", {"A": "2"}),
        ("NOEQUALS,B=2", {"B": "2"}),
        ("=1,B=2", {"B": "2"}),
        ("P=$(P),R=r", {"P": "$(P)", "R": "r"}),
    ],
)
def test_parse_macro_definitions(text: str | None, expected: dict[str, str]) -> None:
    """createMap (lib:1372): split on ',' then on the first '='; spaces and empty items are tolerated."""
    assert parse_macro_definitions(text) == expected


def test_parse_macro_definitions_keeps_order() -> None:
    """The mapping keeps the order the definitions are written in."""
    assert list(parse_macro_definitions("Z=1,A=2,M=3")) == ["Z", "A", "M"]


# --------------------------------------------------------------------------
# Displayed text


def test_label_text_keeps_plain_macro_in_caqtdm_spelling() -> None:
    """caQtDM leaves a macro it has no value for as written (treatMacro, caQtDM_Lib.cpp:4107-4230)."""
    text, warnings = normalize_label_text("Name: $(NAME) / $(NAME)")
    assert text == "Name: $(NAME) / $(NAME)"
    assert warnings == [
        "text macro $(NAME) is kept as written: it shows as $(NAME) unless the caller passes NAME (as in caQtDM)"
    ]


def test_label_text_default_macro_becomes_ir_form() -> None:
    assert normalize_label_text("$(A=x) $(B)") == (
        "${A=x} $(B)",
        ["text macro $(B) is kept as written: it shows as $(B) unless the caller passes B (as in caQtDM)"],
    )


def test_label_text_builtin_and_regex_macros_as_in_normalize_text() -> None:
    with macro_scope() as scope:
        text, warnings = normalize_label_text(
            '$(CAQTDM_INTERNAL_PID) $(R{"regex":"a","value":"b"}) $(CAQTDM_INTERNAL_UIFILENAME)'
        )
    assert text == "$(CAQTDM_INTERNAL_PID) ${R__RE1} ${CAQTDM_INTERNAL_UIFILENAME}"
    assert len(warnings) == 1 and "CAQTDM_INTERNAL_PID" in warnings[0]
    assert set(scope.declarations) == {"R__RE1", "CAQTDM_INTERNAL_UIFILENAME"}


def test_label_text_brace_form_untouched() -> None:
    assert normalize_label_text("${P}") == ("${P}", [])


# --------------------------------------------------------------------------
# Regex and built-in macros, unresolved defaults (caqtdm_lib.cpp treatMacro 4107-4230)
# --------------------------------------------------------------------------
REGEX_A1 = '$(TEST{"regex":"([1,2]+)([3])","value":"A\\\\1"})'


def test_regex_macro_applied_when_value_is_static():
    """caqtdm_lib.cpp:4160-4172: NAME's value with each regex match replaced, \\1 the first group
    (macrotest row "A45"-style: TEST=1234 gives A124)."""
    assert _m.normalize_text(REGEX_A1, values={"TEST": "1234"}) == ("A124", [])


def test_regex_macro_with_runtime_value_is_derived_from_the_caller_value():
    """The JSON's value keeps \\1 as a back-reference for the runtime (schema derivedFrom)."""
    with macro_scope() as scope:
        assert _m.normalize_text(REGEX_A1) == ("${TEST__RE1}", [])
    derived = scope.declarations["TEST__RE1"].derived_from
    assert (derived.macro, derived.pattern, derived.replacement) == ("TEST", "([1,2]+)([3])", "A\\1")
    assert scope.declarations["TEST__RE1"].default == REGEX_A1


def test_regex_macro_pattern_ecmascript_lacks_keeps_the_text_and_reason():
    """A pattern the browser might read differently is left as written with today's reason, undeclared."""
    text = '$(TEST{"regex":"(?P<a>1)","value":"x"})'
    with macro_scope() as scope:
        out, warnings = _m.normalize_text(text)
    assert out == text
    assert warnings == [_m.REGEX_RUNTIME_WARNING.format(name="TEST")]
    assert scope.declarations == {}


def test_regex_macro_bad_pattern_with_default_keeps_the_text():
    text = '$(TEST{"regex":"(","value":"x"}=D)'
    with macro_scope() as scope:
        out, warnings = _m.normalize_text(text)
    assert out == text and scope.declarations == {}
    assert warnings == [_m.REGEX_RUNTIME_WARNING.format(name="TEST")]


@pytest.mark.parametrize(
    "pattern",
    [
        "(?P<n>a)",
        "(?<n>a)",
        "\\Aa",
        "a\\Z",
        "(?i)a",
        "(?i:a)",
        "a++",
        "a*+",
        "a?+",
        "a{2}+",
        "(?>a)",
        "(?#c)a",
        "(",
        "a)",
    ],
)
def test_macro_patterns_outside_ecmascript_are_rejected(pattern):
    assert not _m.ecmascript_pattern(pattern)


@pytest.mark.parametrize(
    "pattern",
    ["^SR", "([1,2]+)([3])", "\\S+", "(?:a)", "(?=a)", "(?!a)", "(?<=a)b", "(?<!a)b", "\\++", "[+]+", "[]+]+", "\\\\A"],
)
def test_macro_patterns_ecmascript_shares_are_accepted(pattern):
    assert _m.ecmascript_pattern(pattern)


def test_derived_macro_names_are_deterministic_and_avoid_file_names():
    """The same form shares one name; a new form takes the next n; a name in the file is never taken."""
    a = '$(P{"regex":"a","value":"b"})'
    b = '$(P{"regex":"c","value":"d"})'
    with macro_scope({"P__RE1", "P__RE3"}) as scope:
        assert _m.normalize_text(f"{a}{b}{a}")[0] == "${P__RE2}${P__RE4}${P__RE2}"
    assert list(scope.declarations) == ["P__RE2", "P__RE4"]


def test_regex_replacement_keeps_its_macro_references():
    """The replacement's $(Q) is expanded by the runtime: it is carried in IR form and Q is referenced."""
    with macro_scope() as scope:
        _m.normalize_text('$(P{"regex":"a","value":"$(Q)-x"})')
    assert scope.declarations["P__RE1"].derived_from.replacement == "${Q}-x"
    assert scope.referenced(["P__RE1"]) == {"P", "Q"}


def test_regex_macro_without_scope_writes_the_same_text():
    assert _m.normalize_text(REGEX_A1) == ("${TEST__RE1}", [])


def test_regex_macro_without_value_is_the_plain_macro():
    """caqtdm_lib.cpp:4174-4178: no "value" in the JSON (here not JSON at all, ``$(TEST{Bla})``) gives the plain
    value."""
    text, warnings = _m.normalize_text("$(TEST{Bla})$(TEST1)")
    assert text == "${TEST}${TEST1}"
    assert any("plain macro TEST" in w for w in warnings)


def test_regex_macro_with_default_is_derived_with_that_default():
    """caqtdm_lib.cpp handle_Macro_Constants (4042-4068): ``$(NAME{...}=const)`` is const when NAME has no
    value (macrotest "RegExConst"); a passed NAME goes through the regex, so no warning is left."""
    with macro_scope() as scope:
        text, warnings = _m.normalize_text('$(TEST5{"regex":"\\\\S+","value":"$(TEST1)"}=RegExConst)')
    assert (text, warnings) == ("${TEST5__RE1}", [])
    decl = scope.declarations["TEST5__RE1"]
    assert decl.default == "RegExConst"
    assert (decl.derived_from.pattern, decl.derived_from.replacement) == ("\\S+", "${TEST1}")


@pytest.mark.parametrize("name", sorted(_m.HOSTED_MACROS))
def test_hosted_internal_macros_become_host_value_declarations(name):
    """caqtdm_lib.cpp:1452-1465: the file and start-time built-ins have a browser meaning; the viewer fills
    them, so they are screen macros with a hostValue, defaulting to the text as written."""
    with macro_scope() as scope:
        assert _m.normalize_text(f"x $({name})") == (f"x ${{{name}}}", [])
    decl = scope.declarations[name]
    assert (decl.host_value, decl.default, decl.derived_from) == (_m.HOSTED_MACROS[name], f"$({name})", None)


def test_hosted_internal_macro_keeps_its_written_default():
    with macro_scope() as scope:
        assert _m.normalize_text("$(CAQTDM_INTERNAL_UIPATH=here)")[0] == "${CAQTDM_INTERNAL_UIPATH}"
    assert scope.declarations["CAQTDM_INTERNAL_UIPATH"].default == "here"


@pytest.mark.parametrize("name", sorted(set(_m.INTERNAL_MACROS) - set(_m.HOSTED_MACROS)))
def test_runtime_internal_macros_are_warned_by_name(name):
    with macro_scope() as scope:
        text, warnings = _m.normalize_text(f"x $({name})")
    assert text == f"x $({name})" and scope.declarations == {}
    assert len(warnings) == 1 and f"$({name})" in warnings[0] and _m.INTERNAL_MACROS[name] in warnings[0]
    assert "no meaning in a browser" in warnings[0]


def test_label_text_keeps_plain_refs_inside_a_regex_default():
    with macro_scope() as scope:
        text, warnings = _m.normalize_label_text('$(TEST5{"regex":"x","value":"y"}=$(TEST))')
    assert (text, warnings) == ("${TEST5__RE1}", [])
    assert scope.declarations["TEST5__RE1"].default == "$(TEST)"


def test_unresolved_macro_defaults_are_self_references():
    """caQtDM leaves an unresolved macro as written (caqtdm_lib.cpp:4203-4221), never "": each default is its
    own reference, which the runtime cannot resolve and so shows as written."""
    assert _m.unresolved_macro_defaults({"NAME", "P"}) == {"NAME": "${NAME}", "P": "${P}"}


# --------------------------------------------------------------------------
# A converted file: screen macro declarations and metadata.source.sourceFile
# --------------------------------------------------------------------------
def _ui_file(path: Path, text: str, title: str = "") -> Path:
    title_prop = f'<property name="windowTitle"><string>{title}</string></property>' if title else ""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        '<widget class="QWidget" name="Form"><property name="geometry"><rect><x>0</x><y>0</y>'
        f"<width>200</width><height>100</height></rect></property>{title_prop}"
        '<widget class="caLabel" name="l"><property name="geometry"><rect><x>0</x><y>0</y><width>100</width>'
        f'<height>20</height></rect></property><property name="text"><string>{text}</string></property></widget>'
        "</widget>\n</ui>\n",
        encoding="utf-8",
    )
    return path


def _wire(path: Path, **kwargs) -> dict:
    wire = to_wire_dict(caqtdm_file_to_ir(path, **kwargs))
    assert validate_screen_json(wire) == []
    return wire


def test_converted_file_declares_host_and_derived_macros(tmp_path):
    text = "$(CAQTDM_INTERNAL_UIFILENAME) $(DEV{&quot;regex&quot;:&quot;^SR&quot;,&quot;value&quot;:&quot;BR&quot;})"
    wire = _wire(_ui_file(tmp_path / "screen.ui", text))
    (label,) = wire["root"]["children"]
    assert label["props"]["text"] == "${CAQTDM_INTERNAL_UIFILENAME} ${DEV__RE1}"
    assert not any("CAQTDM_INTERNAL" in w or "regex" in w for w in label.get("warnings", []))
    macros = {m["name"]: m for m in wire["macros"]}
    assert macros["CAQTDM_INTERNAL_UIFILENAME"] == {
        "name": "CAQTDM_INTERNAL_UIFILENAME",
        "default": "$(CAQTDM_INTERNAL_UIFILENAME)",
        "hostValue": "file-name",
    }
    assert macros["DEV__RE1"] == {
        "name": "DEV__RE1",
        "default": '$(DEV{"regex":"^SR","value":"BR"})',
        "derivedFrom": {"macro": "DEV", "pattern": "^SR", "replacement": "BR"},
    }
    # the source macro is declared as caQtDM leaves it: unresolved, shown as written
    assert macros["DEV"]["default"] == "${DEV}"
    assert wire["metadata"]["source"]["sourceFile"] == "screen.ui"


def test_derived_macro_name_avoids_a_name_in_the_file(tmp_path):
    text = "$(DEV__RE1) $(DEV{&quot;regex&quot;:&quot;a&quot;,&quot;value&quot;:&quot;b&quot;})"
    wire = _wire(_ui_file(tmp_path / "screen.ui", text))
    (label,) = wire["root"]["children"]
    assert label["props"]["text"] == "$(DEV__RE1) ${DEV__RE2}"
    assert {m["name"] for m in wire["macros"]} >= {"DEV__RE2", "DEV"}


def test_source_file_is_relative_to_the_first_display_root_holding_it(tmp_path):
    path = _ui_file(tmp_path / "root" / "sub" / "screen.ui", "x")
    other = tmp_path / "other"
    other.mkdir()
    wire = _wire(path, display_roots=[str(other), str(tmp_path / "root"), str(tmp_path)])
    assert wire["metadata"]["source"]["sourceFile"] == "sub/screen.ui"
    assert _wire(path, display_roots=[str(other)])["metadata"]["source"]["sourceFile"] == "screen.ui"


def test_source_file_display_roots_default_to_the_environment(tmp_path, monkeypatch):
    path = _ui_file(tmp_path / "root" / "sub" / "screen.ui", "x")
    monkeypatch.setenv("PYDMCONVERTER_DISPLAY_ROOTS", str(tmp_path / "root"))
    assert _wire(path)["metadata"]["source"]["sourceFile"] == "sub/screen.ui"


# --------------------------------------------------------------------------
# Macro constants combined in one text
# --------------------------------------------------------------------------
# Where caQtDM resolves each form (treatMacro, caqtdm_lib.cpp:4107-4230, on a map that always holds the
# built-ins, 1450-1505): ``$(K)`` and ``$(K=...)`` take K's value when the screen is opened with K
# (handle_Macro_Scan, 4071-4099); every ``$(K=c)`` left takes its constant, innermost first, until nothing
# changes (handle_Macro_Constants, 4042-4068, looped at 4191-4202). Every one of these reads the macros passed
# at open time, so the converter keeps them in the text and the viewer resolves them in the same order.


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("$(A=x=y)", "${A=x}"),
        ("$(A=x==y)", "${A=x}"),
        ("$(A==x)", "${A=}"),
        ("$(A=$(B=1)=2)", "$(A=${B=1})"),
        ("$(A=$(B=1=3)=2):$(C=p=q)", "$(A=${B=1}):${C=p}"),
        ("$(A=x)=y", "${A=x}=y"),
        ("$(A=x) $(A=y)", "${A=x} ${A=y}"),
    ],
)
def test_constant_ends_at_its_second_equals(text: str, expected: str) -> None:
    """handle_Macro_Constants (caqtdm_lib.cpp:4053-4056) splits the form on ``=`` and takes the second part, so a
    constant ends at the next ``=`` of its own text; a ``=`` inside a nested form is that form's."""
    assert normalize_text(text) == (expected, [])


def test_constant_cut_leaves_a_regex_form_whole() -> None:
    """The ``=`` of a regex form's JSON or of its own constant is not the enclosing constant's."""
    with macro_scope() as scope:
        text, warnings = normalize_text('$(A=$(DEV{"regex":"a=b","value":"c"}=d=e))')
    assert (text, warnings) == ("$(A=${DEV__RE1})", [])
    assert scope.declarations["DEV__RE1"].derived_from.pattern == "a=b"


@pytest.mark.parametrize(
    ("text", "expected", "macro"),
    [
        ("$(A=$(B))", "$(A=${B__RE1})", "B"),
        ("pre $(A=x$(B)) post", "pre $(A=x${B__RE1}) post", "B"),
        ("$(A=$(K=$(B)))", "$(A=$(K=${B__RE1}))", "B"),
    ],
)
def test_a_reference_ending_a_constant_is_cut_at_its_first_equals(text: str, expected: str, macro: str) -> None:
    """caQtDM splices the passed value in, then ends the constant at its next ``=`` (treatMacro,
    caqtdm_lib.cpp:4116-4117, 4185-4202; handle_Macro_Constants, 4053-4056): ``$(A=$(B))`` opened with ``B=x=y``
    shows ``x``. The reference becomes a derived macro, the passed value with ``=`` and all after it removed,
    which is the reference as written when nothing is passed."""
    with macro_scope() as scope:
        converted, warnings = normalize_text(text)
    derived = scope.declarations[f"{macro}__RE1"]
    assert (converted, warnings) == (expected, [])
    assert derived.derived_from.macro == macro
    assert (derived.derived_from.pattern, derived.derived_from.replacement) == (_m.VALUE_CUT_PATTERN, "")
    assert derived.default == f"$({macro})"
    assert _m.apply_regex("x=y=z", derived.derived_from.pattern, "") == "x"
    assert _m.apply_regex("x", derived.derived_from.pattern, "") == "x"
    assert _m.apply_regex("=x", derived.derived_from.pattern, "") == ""


def test_a_known_value_ending_a_constant_is_cut_at_convert_time() -> None:
    """A caFrame's own macro value is applied where the text is converted, cut as caQtDM cuts it."""
    assert normalize_text("$(A=$(B))", values={"B": "x=y"}) == ("${A=x}", [])
    assert normalize_text("$(A=p$(B))", values={"B": "x"}) == ("${A=px}", [])


@pytest.mark.parametrize(
    "text",
    [
        "$(A=$(B)y)",  # text after the reference shows only when the value holds no =: no regex states that
        "$(A=$(B=c))",  # a reference with its own constant: its passed value is not cut (ND-83)
        "$(A=$(CAQTDM_INTERNAL_FILENAME))",  # a built-in: no passed value
        "$(B)",  # no constant
    ],
)
def test_a_reference_not_ending_a_constant_is_not_cut(text: str) -> None:
    with macro_scope() as scope:
        normalize_text(text)
    assert not [d for d in scope.declarations.values() if d.derived_from is not None]


def test_a_label_reference_ending_a_constant_is_cut_too() -> None:
    """Displayed text keeps a plain reference as written, and the cut reaches it there as well."""
    with macro_scope() as scope:
        converted, warnings = normalize_label_text("$(A=$(B))")
    assert scope.declarations["B__RE1"].default == "$(B)"
    assert "B__RE1" in converted and warnings == []


# macrotest.ui (caQtDM_Tests, opened with TEST=12345, TEST1=abcd, TESTLEER=) and what its labels show.
_MACROTEST_TEST5 = {
    "calabel_25": (
        "$(TEST5=This) $(TEST5=is) $(TEST5=a) $(TEST5=macro) $(TEST5=test)",
        "${TEST5=This} ${TEST5=is} ${TEST5=a} ${TEST5=macro} ${TEST5=test}",
    ),
    "calabel_35": (
        "$(TEST5=$(TEST4=$(TEST3=chain constant test)))",
        "$(TEST5=$(TEST4=${TEST3=chain constant test}))",
    ),
    "calabel_37": ("$(TEST5=$(TEST4=$(TEST3=$(TEST1))))", "$(TEST5=$(TEST4=$(TEST3=${TEST1__RE1})))"),
    "calabel_40": ("$(TEST5=-&gt;$(TEST=$(TEST3=$(TEST4)))&lt;-)", "$(TEST5=->$(TEST=$(TEST3=${TEST4__RE1}))<-)"),
    "calabel_29": (
        "$(TEST5{&quot;regex&quot;:&quot;\\\\S+&quot;,&quot;value&quot;:&quot;$(TEST1)&quot;}=RegExConst)",
        "${TEST5__RE1}",
    ),
}


def _labels_file(path: Path, texts: dict[str, str]) -> Path:
    labels = "".join(
        f'<widget class="caLabel" name="{name}"><property name="geometry"><rect><x>0</x><y>{20 * i}</y>'
        f'<width>300</width><height>20</height></rect></property><property name="text"><string>{text}</string>'
        "</property></widget>"
        for i, (name, text) in enumerate(texts.items())
    )
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        '<widget class="QWidget" name="Form"><property name="geometry"><rect><x>0</x><y>0</y>'
        f"<width>300</width><height>200</height></rect></property>{labels}</widget>\n</ui>\n",
        encoding="utf-8",
    )
    return path


def test_macrotest_test5_lines_keep_their_constants(tmp_path):
    """macrotest.ui's TEST5 lines: every constant stays in the text, nested and repeated, for the viewer to
    resolve with the macros the screen is opened with (it shows ``This is a macro test``, ``chain constant
    test``, ``abcd``, ``->12345<-`` and ``RegExConst`` as caQtDM does: the runtime's macros.test.ts reads
    these texts and declarations). TEST5 is declared, for its regex form, with its own reference as default,
    which is no value: it does not override a constant. No constant is warned."""
    wire = _wire(_labels_file(tmp_path / "macrotest.ui", {name: raw for name, (raw, _) in _MACROTEST_TEST5.items()}))
    texts = [child["props"]["text"] for child in wire["root"]["children"]]
    assert texts == [converted for _, converted in _MACROTEST_TEST5.values()]
    macros = {m["name"]: m for m in wire["macros"]}
    assert macros["TEST5"] == {"name": "TEST5", "default": "${TEST5}"}
    assert macros["TEST5__RE1"]["default"] == "RegExConst"
    assert "TEST3" not in macros  # only ever written with a constant: never declared
    # The references that end a constant are cut at their first = (a derived macro): each reads its macro, which
    # is declared with its own reference as default, no value.
    for name in ("TEST1", "TEST4"):
        assert macros[name] == {"name": name, "default": "${" + name + "}"}
        assert macros[f"{name}__RE1"]["derivedFrom"]["macro"] == name
        assert macros[f"{name}__RE1"]["default"] == f"$({name})"
    warnings = [w for child in wire["root"]["children"] for w in child.get("warnings", [])]
    assert not any("TEST5" in w or "TEST3" in w for w in warnings)
