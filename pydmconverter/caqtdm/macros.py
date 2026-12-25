"""caQtDM macro text to IR macro syntax.

caQtDM substitutes ``$(NAME)`` forms (caqtdm_lib.cpp treatMacro, lines 4107-4230); see
:func:`normalize_text`:

- ``$(NAME)`` and ``$(NAME=default)`` become the IR forms ``${NAME}`` and ``${NAME=default}``
  through :func:`pydmconverter.ir.macros.normalize_macro_syntax`. A constant (the ``=default``) ends at the
  next ``=`` of its own text, as caQtDM ends it (:func:`cut_constants`); a passed value holding ``=`` is cut
  there too where its reference ends the constant (:func:`cut_values`). Constants nested in one another or
  written with a different constant at each place stay in the text: each reads the macros passed when the
  screen is opened, and the viewer resolves them in caQtDM's order (a passed macro's value, else the
  constant, innermost first).
- The regex form ``$(NAME{"regex":"..","value":".."})`` is applied when NAME's value is known at convert
  time and is the plain macro when its JSON names no value. Otherwise it becomes a generated screen macro
  ``NAME__RE<n>`` whose declaration ``derivedFrom`` NAME (the runtime applies the regex to the value the
  caller passes), defaulting to its ``=default`` or else to the text as written. A pattern that may not mean
  the same as an ECMAScript regex (:func:`ecmascript_pattern`) is left as written with a warning.
- The built-in ``$(CAQTDM_INTERNAL_*)`` macros (caqtdm_lib.cpp:1452-1505): the file name, path, full file
  name, start time and start date (:data:`HOSTED_MACROS`) are screen macros with a ``hostValue`` the viewer
  fills; the rest are values of the running caQtDM with no meaning in a browser, left in place with a
  warning naming each.

The declarations these forms need are gathered by :func:`macro_scope`, which the orchestrator opens around
a file's conversion; :func:`normalize_text` called outside one still writes the same text.

Displayed text (:func:`normalize_label_text`) differs in one point: caQtDM shows a ``$(NAME)`` it has no
value for as written (treatMacro leaves it in place), so the label of a screen opened without ``NAME``
reads ``$(NAME)``. The plain reference is kept in its ``$(NAME)`` spelling, which the runtime substitutes
when the caller passes ``NAME`` and otherwise shows verbatim, and it is not declared. A warning names it.
When the same name is also used as ``${NAME}`` elsewhere it is declared, and a declared default of ``""``
would blank the label: :func:`unresolved_macro_defaults` gives the defaults that keep caQtDM's behaviour
(each name's own reference, which the runtime leaves as written).

A macro definition string (``A=1,B=2``, as written in a ``caFrame``, ``caInclude`` or
``caRelatedDisplay`` macro property) is split on ``,`` and then on the first ``=``, as caQtDM's
createMap does (caQtDM_Lib.cpp:1372); :func:`parse_macro_definitions` returns it in order.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from pydmconverter.ir.macros import normalize_macro_syntax
from pydmconverter.ir.model import HostValue, MacroDeclaration, MacroDerivation

# caQtDM's built-in macros (caqtdm_lib.cpp:1452-1505) and what a running caQtDM fills in.
INTERNAL_MACROS: dict[str, str] = {
    "CAQTDM_INTERNAL_UIFULLFILE": "the full path of the display file",
    "CAQTDM_INTERNAL_UIPATH": "the directory of the display file",
    "CAQTDM_INTERNAL_UIFILENAME": "the display file name",
    "CAQTDM_INTERNAL_STARTTIME": "the start time",
    "CAQTDM_INTERNAL_STARTDATE": "the start date",
    "CAQTDM_INTERNAL_VERSION": "the caQtDM version",
    "CAQTDM_INTERNAL_QTVERSION": "the Qt version",
    "CAQTDM_INTERNAL_EXEPATH": "the caQtDM executable path",
    "CAQTDM_INTERNAL_PID": "the process id",
    "CAQTDM_INTERNAL_HOSTNAME": "the host name",
    "CAQTDM_INTERNAL_SCREENCOUNT": "the number of screens",
    "CAQTDM_INTERNAL_DPI": "the screen DPI",
    "CAQTDM_INTERNAL_REFRESHRATE": "the screen refresh rate",
    "CAQTDM_INTERNAL_DESKTOP_WIDTH": "the desktop width",
    "CAQTDM_INTERNAL_DESKTOP_HEIGHT": "the desktop height",
    "CAQTDM_INTERNAL_CA_ADDRLIST": "$EPICS_CA_ADDR_LIST",
    "CAQTDM_INTERNAL_BS_ADDRLIST": "$BSREAD_ZMQ_ADDR_LIST",
    "CAQTDM_INTERNAL_BS_DISPATCHER": "$BSREAD_DISPATCHER",
    "CAQTDM_INTERNAL_ARCHIVESF_URL": "$CAQTDM_ARCHIVERSF_URL",
}
# The built-ins with a browser meaning: the viewer fills them (``MacroDeclaration.hostValue``).
HOSTED_MACROS: dict[str, HostValue] = {
    "CAQTDM_INTERNAL_UIFILENAME": "file-name",
    "CAQTDM_INTERNAL_UIPATH": "file-path",
    "CAQTDM_INTERNAL_UIFULLFILE": "file",
    "CAQTDM_INTERNAL_STARTTIME": "start-time",
    "CAQTDM_INTERNAL_STARTDATE": "start-date",
}

INTERNAL_WARNING = (
    "caQtDM built-in macro $({name}) is {what} of the running caQtDM, which has no meaning in a browser; "
    "it shows as written"
)
REGEX_RUNTIME_WARNING = (
    "caQtDM regex macro $({name}{{...}}) has a pattern a browser may read differently; it stays as written, where "
    "caQtDM applies the pattern to {name}"
)
REGEX_PLAIN_WARNING = "caQtDM regex macro $({name}{{...}}) names no replacement value; it is the plain macro {name}"

_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_INTERNAL_RE = re.compile(r"\$\((CAQTDM_INTERNAL_[A-Za-z0-9_]*)(?:=([^()]*))?\)")
_BACKREF_RE = re.compile(r"\\(\d)")
# The IR macro references a replacement text holds, once in IR form.
_IR_REF_RE = re.compile(r"(?<!\\)\$\{([A-Za-z_][A-Za-z0-9_]*)(?:=[^{}]*)?\}")

# ``(?`` openings ECMAScript does not share: Python/PCRE named groups, atomic groups, inline flags.
_FOREIGN_GROUP_RE = re.compile(r"\(\?(?:P|>|#|\(|<(?![=!])|[aiLmsux-]+[):])")


def ecmascript_pattern(pattern: str) -> bool:
    """Whether ``pattern`` can be handed to the runtime as an ECMAScript regex.

    Conservative: Python's ``re`` compiles it and it holds none of the Python/PCRE-only constructs (named
    groups ``(?P..``/``(?<name>..``, ``\\A``, ``\\Z``, inline flags, possessive quantifiers, atomic groups,
    comments and conditionals).
    caQtDM's QRegularExpression is PCRE, so a pattern that fails here may still work in caQtDM; it is left
    as written rather than risk a different meaning in the browser.
    """
    try:
        re.compile(pattern)
    except re.error:
        return False
    if _FOREIGN_GROUP_RE.search(pattern):
        return False
    in_class = False
    i = 0
    while i < len(pattern):
        c = pattern[i]
        if c == "\\":
            if pattern[i + 1 : i + 2] in ("A", "Z"):
                return False
            i += 2
            continue
        if in_class:
            in_class = c != "]"
        elif c == "[":
            in_class = True
            if pattern[i + 1 : i + 2] == "]" or pattern[i + 1 : i + 3] == "^]":
                i += 2 if pattern[i + 1] == "]" else 3  # a leading ] is literal
                continue
        elif c in "*+?}" and pattern[i + 1 : i + 2] == "+" and not (c == "?" and pattern[i - 1 : i] == "("):
            return False  # a possessive quantifier
        i += 1
    return True


class MacroScope:
    """The screen-macro declarations one file's macro text needs (hosted built-ins, derived regex macros).

    A derived macro is named ``<MACRO>__RE<n>``, the first ``n`` from 1 whose name is not ``reserved``
    (every name in the file) or already taken; the same form written twice shares one name.
    """

    def __init__(self, reserved: Iterable[str] = ()) -> None:
        self.reserved: set[str] = set(reserved)
        self.declarations: dict[str, MacroDeclaration] = {}
        self._derived: dict[tuple[str, str, str, str], str] = {}

    def hosted(self, name: str, default: str) -> str:
        if name not in self.declarations:
            self.declarations[name] = MacroDeclaration(name=name, default=default, host_value=HOSTED_MACROS[name])
        return name

    def derived(self, macro: str, pattern: str, replacement: str, default: str) -> str:
        key = (macro, pattern, replacement, default)
        if key in self._derived:
            return self._derived[key]
        n = 1
        while f"{macro}__RE{n}" in self.reserved or f"{macro}__RE{n}" in self.declarations:
            n += 1
        name = f"{macro}__RE{n}"
        self._derived[key] = name
        self.declarations[name] = MacroDeclaration(
            name=name,
            default=default,
            derived_from=MacroDerivation(macro=macro, pattern=pattern, replacement=replacement),
        )
        return name

    def referenced(self, names: Iterable[str]) -> set[str]:
        """The macros the declarations of ``names`` reference: each derived macro's source and the macros
        in its replacement, which the runtime expands."""
        found: set[str] = set()
        for name in names:
            declaration = self.declarations[name]
            if declaration.derived_from is not None:
                found.add(declaration.derived_from.macro)
                found.update(_IR_REF_RE.findall(declaration.derived_from.replacement))
        return found


# :func:`normalize_label_text` marks a kept ``$(`` and its ``)`` while the rest of the text is normalised.
_KEEP = "\ue002"
_KEEP_END = "\ue003"


def _unmark(value: str) -> str:
    return value.replace("$" + _KEEP, "$(").replace(_KEEP_END, ")")


_SCOPE: ContextVar[MacroScope | None] = ContextVar("caqtdm_macro_scope", default=None)


@contextmanager
def macro_scope(reserved: Iterable[str] = ()) -> Iterator[MacroScope]:
    """Gather, for the duration, the declarations :func:`normalize_text` calls need."""
    scope = MacroScope(reserved)
    token = _SCOPE.set(scope)
    try:
        yield scope
    finally:
        _SCOPE.reset(token)


def _json_end(text: str, start: int) -> int:
    """The index of the ``}`` closing the JSON object that opens at ``start``, or -1."""
    depth = 0
    quoted = False
    i = start
    while i < len(text):
        c = text[i]
        if quoted:
            if c == "\\":
                i += 1
            elif c == '"':
                quoted = False
        elif c == '"':
            quoted = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _paren_end(text: str, start: int) -> int:
    """The index of the ``)`` that closes a parenthesis opened before ``start``, or -1."""
    depth = 1
    for i in range(start, len(text)):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return i
    return -1


def _regex_spec(body: str) -> tuple[str, str | None]:
    """The ``regex`` and ``value`` of a regex macro's JSON (caqtdm_lib.cpp:4138-4152); bad JSON has neither."""
    try:
        spec = json.loads(body)
    except ValueError:
        return "", None
    if not isinstance(spec, dict):
        return "", None
    regex = spec.get("regex") if isinstance(spec.get("regex"), str) else ""
    value = spec.get("value") if isinstance(spec.get("value"), str) else None
    return regex, value


_CONSTANT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")


def _constant_cut(text: str) -> tuple[int, int] | None:
    """The first span of ``text`` that ends a ``$(NAME=c)`` constant early, or None.

    caQtDM pairs each ``)`` with the last open ``$(`` and gives an unresolved ``$(NAME=c)`` the second part of
    its text split on ``=`` (handle_Macro_Constants, caqtdm_lib.cpp:4042-4068), so the constant ends at the
    next ``=`` of its own text: one inside a nested ``$(...)`` belongs to that form. The span runs from that
    ``=`` to the form's ``)``.
    """
    opened: list[int] = []
    for i in range(1, len(text)):
        if text[i - 1] == "$" and text[i] == "(":
            opened.append(i)
        elif text[i] == ")" and opened:
            start = opened.pop() + 1
            name = _CONSTANT_RE.match(text, start)
            if name is None:
                continue
            depth = 0
            for j in range(name.end(), i):
                if text[j - 1] == "$" and text[j] == "(":
                    depth += 1
                elif text[j] == ")":
                    depth -= 1
                elif text[j] == "=" and depth == 0:
                    return j, i
    return None


def cut_constants(text: str) -> str:
    """``text`` with each ``$(NAME=c)`` constant ending where caQtDM's ends it (:func:`_constant_cut`).

    A passed NAME replaces the whole form either way, so the cut is the same whether the screen is opened
    with NAME or not.
    """
    while (cut := _constant_cut(text)) is not None:
        text = text[: cut[0]] + text[cut[1] :]
    return text


# caQtDM splices a passed value into a constant before it ends the constant at its next ``=``
# (treatMacro, caqtdm_lib.cpp:4116-4117 then 4185-4202; handle_Macro_Constants, 4053-4056), so a passed value
# holding ``=`` is cut there: ``$(A=$(B))`` opened with ``B=x=y`` and without A shows ``x``. When the reference
# ends the constant, the cut is the value up to its first ``=``: the reference becomes a regex macro with that
# cut, which the viewer applies to the value passed (a derived macro), and which is the reference as written
# when B is not passed, as in caQtDM. Text after the reference is shown only when the value holds no ``=``,
# which no regex replacement can state, so that form, and a reference that is itself a constant or a regex
# form, keep the whole value (a named difference).
VALUE_CUT_PATTERN = "=[\\s\\S]*"
# The plain reference that ends a constant's text, in caQtDM's spelling or marked by normalize_label_text.
_TRAILING_REF_RE = re.compile(
    r"\$(?:\(([A-Za-z_][A-Za-z0-9_]*)\)|" + _KEEP + r"([A-Za-z_][A-Za-z0-9_]*)" + _KEEP_END + r")$"
)


def cut_values(text: str) -> str:
    """``text`` with the plain reference that ends a ``$(NAME=c)`` constant's ``c`` replaced by the regex form
    that cuts its value at the first ``=`` (``$(B{"regex":"=[\\s\\S]*","value":""}=$(B))``), as caQtDM cuts a
    passed value there; :func:`normalize_text` turns that form into a derived macro. Run after
    :func:`cut_constants`, so ``c`` holds no ``=`` of its own."""
    found: list[tuple[int, int, str]] = []
    opened: list[int] = []
    for i in range(1, len(text)):
        if text[i - 1] == "$" and text[i] == "(":
            opened.append(i)
        elif text[i] == ")" and opened:
            start = opened.pop() + 1
            name = _CONSTANT_RE.match(text, start)
            if name is None:
                continue
            ref = _TRAILING_REF_RE.search(text, name.end(), i)
            if ref is None or (ref.group(1) or ref.group(2)).startswith("CAQTDM_INTERNAL_"):
                continue
            found.append((ref.start(), ref.end(), ref.group(1) or ref.group(2)))
    for start, end, macro in sorted(found, reverse=True):
        spec = json.dumps({"regex": VALUE_CUT_PATTERN, "value": ""}, separators=(",", ":"))
        text = f"{text[:start]}$({macro}{spec}={text[start:end]}){text[end:]}"
    return text


def apply_regex(value: str, regex: str, replacement: str) -> str | None:
    """caQtDM's ``value.replace(QRegularExpression(regex), replacement)``: every match replaced, ``\\N``
    the N-th group. None when the regex does not compile (caQtDM then leaves the macro as written)."""
    try:
        pattern = re.compile(regex)
    except re.error:
        return None

    def expand(match: re.Match[str]) -> str:
        return _BACKREF_RE.sub(lambda ref: match.group(int(ref.group(1))) or "", replacement)

    return pattern.sub(expand, value)


def normalize_text(text: str, *, values: dict[str, str] | None = None) -> tuple[str, list[str]]:
    """Return ``text`` with its caQtDM macros in IR form, and the warnings for those left as written.

    caQtDM's treatMacro (caqtdm_lib.cpp:4107-4230) handles three forms beyond ``$(NAME)``:

    - the regex form ``$(NAME{"regex":"..","value":".."})``: NAME's value with every match of the regex
      replaced. With ``values`` (a static macro map, such as an enclosing caFrame's) holding NAME it is
      applied here; a form whose JSON names no ``value`` is the plain macro (caQtDM replaces it by the value
      as is); otherwise the regex needs the runtime value: the form becomes ``${NAME__RE<n>}``, declared
      ``derivedFrom`` NAME with the default the text as written. A pattern :func:`ecmascript_pattern`
      rejects is left as written, with a warning;
    - ``$(NAME{...}=default)`` (handle_Macro_Constants): as above, the derived macro's default being
      ``default`` (used when NAME has no value);
    - the built-ins ``$(CAQTDM_INTERNAL_*)``: those in :data:`HOSTED_MACROS` become ``${NAME}``, declared with
      their ``hostValue`` and the default their ``=default`` or else the text as written; the others are
      values of the running caQtDM and stay as written, each warned by name.

    The declarations go to the open :func:`macro_scope`, or are dropped when there is none.
    """
    scope = _SCOPE.get() or MacroScope()
    text = cut_values(cut_constants(text))
    warnings: list[str] = []

    def warn(message: str) -> None:
        if message not in warnings:
            warnings.append(message)

    parts: list[str] = []
    pending = ""  # text still to normalise
    pos = 0
    while True:
        start = text.find("$(", pos)
        if start < 0:
            break
        name_match = _NAME_RE.match(text, start + 2)
        internal = _INTERNAL_RE.match(text, start)
        if internal is not None:
            name = internal.group(1)
            pending += text[pos:start]
            parts.append(normalize_macro_syntax(pending))
            pending = ""
            if name in HOSTED_MACROS:
                default = internal.group(2)
                parts.append("${" + scope.hosted(name, default if default is not None else internal.group(0)) + "}")
            else:
                parts.append(internal.group(0))
                warn(INTERNAL_WARNING.format(name=name, what=INTERNAL_MACROS.get(name, "a value")))
            pos = internal.end()
            continue
        if name_match is None or not text.startswith("{", name_match.end()):
            pending += text[pos : start + 2]
            pos = start + 2
            continue
        name = name_match.group(0)
        body_start = name_match.end()
        body_end = _json_end(text, body_start)
        after = body_end + 1
        if body_end < 0 or after >= len(text) or text[after] not in ")=":
            pending += text[pos : start + 2]
            pos = start + 2
            continue
        regex, replacement = _regex_spec(text[body_start:after])
        pending += text[pos:start]
        default: str | None = None
        end = after
        if text[after] == "=":
            end = _paren_end(text, after + 1)
            if end < 0:
                pending += text[start : after + 1]
                pos = after + 1
                continue
            default = text[after + 1 : end]
        whole = text[start : end + 1]
        pos = end + 1
        if values is not None and name in values:
            applied = values[name] if replacement is None else apply_regex(values[name], regex, replacement)
            if applied is not None:
                pending += applied
                continue
            if default is not None:
                pending += whole  # caQtDM leaves a form whose regex does not compile as written
                continue
        if replacement is None:
            pending += f"$({name})" if default is None else f"$({name}={default})"
            warn(REGEX_PLAIN_WARNING.format(name=name))
            continue
        parts.append(normalize_macro_syntax(pending))
        pending = ""
        if ecmascript_pattern(regex):
            derived = scope.derived(
                name,
                regex,
                normalize_macro_syntax(_unmark(replacement)),
                _unmark(default if default is not None else whole),
            )
            parts.append("${" + derived + "}")
        else:
            parts.append(whole)
            warn(REGEX_RUNTIME_WARNING.format(name=name))
    pending += text[pos:]
    parts.append(normalize_macro_syntax(pending))
    return "".join(parts), warnings


# A ``$(NAME)`` reference without a default (the regex and default forms do not match).
_PLAIN_REF_RE = re.compile(r"\$\(([A-Za-z_][A-Za-z0-9_]*)\)")

LITERAL_MACRO_WARNING = (
    "text macro $({name}) is kept as written: it shows as $({name}) unless the caller passes {name} (as in caQtDM)"
)


def static_text(value: Any, warnings: list[str]) -> str:
    """A static string with its macros in IR form (``""`` when it is no string); their warnings join ``warnings``."""
    if not isinstance(value, str):
        return ""
    text, found = normalize_text(value)
    warnings.extend(found)
    return text


def normalize_label_text(text: str, *, values: dict[str, str] | None = None) -> tuple[str, list[str]]:
    """Normalise the macros of displayed text, keeping each plain ``$(NAME)`` in caQtDM's spelling.

    ``$(NAME=default)`` becomes ``${NAME=default}`` and the regex and built-in forms are handled as in
    :func:`normalize_text`; a plain ``$(NAME)`` stays ``$(NAME)`` (never declared as a screen macro),
    with one warning per name.
    """

    def keep(match: re.Match[str]) -> str:
        if match.group(1).startswith("CAQTDM_INTERNAL_"):
            return match.group(0)  # a built-in: normalize_text warns about it
        return "$" + _KEEP + match.group(1) + _KEEP_END

    names = [n for n in dict.fromkeys(_PLAIN_REF_RE.findall(text)) if not n.startswith("CAQTDM_INTERNAL_")]
    converted, warnings = normalize_text(_PLAIN_REF_RE.sub(keep, text), values=values)
    # A reference inside a regex form went into its declaration, not the shown text.
    warnings.extend(
        LITERAL_MACRO_WARNING.format(name=name) for name in names if "$" + _KEEP + name + _KEEP_END in converted
    )
    return _unmark(converted), [_unmark(message) for message in warnings]


def parse_macro_definitions(text: str | None) -> dict[str, str]:
    """Parse a caQtDM macro definition string (``A=1,B=2``) into an ordered mapping.

    Keys and values are stripped; empty items, items without ``=`` and items with an empty
    name are skipped. A value may itself contain ``=``. A repeated name keeps its last value.
    """
    macros: dict[str, str] = {}
    if not text:
        return macros
    for item in text.split(","):
        name, sep, value = item.partition("=")
        name = name.strip()
        if not sep or not name:
            continue
        macros[name] = value.strip()
    return macros


def unresolved_macro_defaults(names: list[str] | set[str]) -> dict[str, str]:
    """Screen-macro defaults for a caQtDM screen: each name defaults to its own ``${NAME}``.

    caQtDM leaves a macro it has no value for as written (treatMacro collects it as unresolved,
    caqtdm_lib.cpp:4203-4221); it never substitutes an empty string. The runtime substitutes a declared
    default, and a default that is the reference itself never resolves, so the text is shown as written,
    as the shell-only defaults of the ``.ui`` front-end already do (``_shell_only_macros``). A caller that
    passes ``NAME`` still replaces it. The runtime reads such a self-reference as no value, so a
    ``${NAME=constant}`` elsewhere in the screen still shows its constant, as caQtDM shows it.
    """
    return {name: f"${{{name}}}" for name in sorted(names)}
