"""The gates every ``.bob`` value passes before it reaches the emitted screen.

A display file is untrusted input, and some of what it names is later evaluated or
followed: expressions go to the Formula Engine, URLs and files to the browser and the
runtime. Each kind has one gate here, and every sink calls it:

* :func:`expression_allowed` -- rule conditions, formula PVs and lowered formula
  scripts: the Formula Engine's expression subset over ``{N}`` bindings, no macros.
* :func:`web_url` -- ``open_webpage``: ``http``, ``https`` or relative, never
  protocol-relative (``//host/...``).
* :func:`file_reference` -- every file a display names (``open_file``, picture files,
  button images, ``file`` rule values): a relative or absolute path, nothing else.
  :func:`screen_reference` -- a screen it opens or embeds (``open_display``, navigation
  tabs, embedded display and template files): the same, or a path that starts with a
  macro.

All scans are linear in the input, no expression over :data:`MAX_EXPRESSION_CHARS` or
script over :data:`MAX_SCRIPT_CHARS` is parsed, and every parse goes through
:func:`parse_python`, which gives the parser a stack it cannot overflow.
"""

from __future__ import annotations

import ast
import re
import threading
from collections.abc import Callable

from pydmconverter.ir.formula import _CALC_TO_FORMULA_FUNCTIONS
from pydmconverter.ir.macros import LITERAL_BRACE, LITERAL_PAREN, normalize_macro_syntax
from pydmconverter.ir.transforms import screen_ref

__all__ = [
    "CALC_FUNCTIONS",
    "FILE_REFERENCE_WARNING",
    "MAX_EXPRESSION_CHARS",
    "MAX_SCRIPT_CHARS",
    "PARSE_ERRORS",
    "WEB_URL_WARNING",
    "expression_allowed",
    "file_reference",
    "has_macro",
    "parse_python",
    "screen_reference",
    "web_url",
]

FILE_REFERENCE_WARNING = "{widget}: {what} {reference!r} is not a file path; dropped"
WEB_URL_WARNING = "{widget}: open_webpage URL {reference!r} is not http, https or relative; dropped"

# --- expressions -----------------------------------------------------------------------

_BINDING_RE = re.compile(r"\{(\d+)\}")
_MACRO_CLOSERS = {"{": "}", "(": ")"}
#: The longest expression the gate passes: the Formula Engine's default maximum
#: expression length (``max_expression_len``, configurable there, 2048 by default).
#: An expression over it would be interned and then refused at evaluation time. For
#: a rule the engine compiles every condition into one ladder, so a per-condition
#: cap is an approximation of that limit, not the limit itself.
MAX_EXPRESSION_CHARS = 2048
#: The longest script text :func:`parse_python` parses. Longer text is unparseable
#: (``ValueError``), so the script stays tier 2 and the writer census finds nothing in
#: it. Together with :data:`PARSE_STACK_BYTES` this bounds the parser's stack use.
MAX_SCRIPT_CHARS = 256 * 1024
#: The C stack :func:`parse_python` gives the parser. Python 3.10's parser has no depth
#: guard: a chain of a few thousand terms overflows a 1 MB main-thread stack (Windows)
#: and kills the process instead of raising. 64 MB is address space, not memory, and
#: eight times the 8 MB Linux main stack that parses a 60k-term chain (what
#: :data:`MAX_SCRIPT_CHARS` allows at most). It stays under the 256 MB Windows caps
#: thread stacks at: ``threading.stack_size`` refuses 256 MB there with ``ValueError``.
PARSE_STACK_BYTES = 64 * 1024 * 1024
#: What ``ast.parse`` raises on text it cannot turn into a tree: a syntax error, a null
#: byte or over-long text (``ValueError``), or an expression nested past the interpreter's
#: recursion limit (``RecursionError``, historically ``MemoryError``). Every parse of
#: display text catches these.
PARSE_ERRORS: tuple[type[BaseException], ...] = (SyntaxError, ValueError, RecursionError, MemoryError)

_PARSE_STACK_LOCK = threading.Lock()


def _set_parse_stack() -> int:
    """Set the stack size for the next thread to :data:`PARSE_STACK_BYTES`, or the largest
    size at or below it the platform accepts; return the previous setting to restore.

    A platform that refuses every size leaves the default, and the parser then has the
    same stack it had before, no worse.
    """
    size = PARSE_STACK_BYTES
    while size >= 1024 * 1024:
        try:
            return threading.stack_size(size)
        except ValueError:
            size //= 2
    return threading.stack_size()


def parse_python(text: str, *, mode: str = "exec") -> ast.AST:
    """``ast.parse(text, mode=mode)`` on a thread whose stack is :data:`PARSE_STACK_BYTES`.

    Raises what ``ast.parse`` raises (see :data:`PARSE_ERRORS`), plus ``ValueError`` for
    text over :data:`MAX_SCRIPT_CHARS`, before any parse. The thread stack size is
    process-wide state, so it is set and restored under a lock around the thread's start.
    """
    if len(text) > MAX_SCRIPT_CHARS:
        raise ValueError(f"text is {len(text)} characters, over the {MAX_SCRIPT_CHARS} the parser accepts")
    outcome: list[object] = []

    def run() -> None:
        try:
            outcome.append(ast.parse(text, mode=mode))
        except BaseException as exc:  # re-raised on the caller's thread below
            outcome.append(exc)

    with _PARSE_STACK_LOCK:
        previous = _set_parse_stack()
        try:
            worker = threading.Thread(target=run, name="bob-parse", daemon=True)
            worker.start()
        finally:
            threading.stack_size(previous)
    worker.join()
    if not outcome:
        raise RecursionError("the parser thread ended without a result")
    if isinstance(outcome[0], BaseException):
        raise outcome[0]
    return outcome[0]  # type: ignore[return-value]


_ALLOWED_NODES: tuple[type, ...] = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.BoolOp,
    ast.Compare,
    ast.IfExp,
    ast.Call,
    ast.Name,
    ast.Constant,
    ast.Load,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.Mod,
    ast.Pow,
    ast.UAdd,
    ast.USub,
    ast.Not,
    ast.And,
    ast.Or,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
)
_ALLOWED_FUNCTIONS = frozenset({"abs", "floor"})
#: The functions of the runtime's expression evaluator (``FUNCTIONS`` in canopy-screen-runtime's
#: ``packages/runtime/src/rules/pyExpr.ts``), mirrored here: the browser evaluates rule conditions
#: with it, so a function it lacks would leave a rule with no answer.
PYEXPR_FUNCTIONS = frozenset(
    {"max", "min", "abs", "sqrt", "floor", "ceil", "round", "exp", "log", "log10", "pow"}
    | {"sin", "cos", "tan", "asin", "acos", "atan", "atan2"}
)
#: The functions a caQtDM calc may use (``expression_allowed(..., functions=CALC_FUNCTIONS)``): the
#: grammar both evaluators share, with one authority -- the Formula Engine namespace names the EPICS
#: calc functions map to (:mod:`pydmconverter.ir.formula`), intersected with :data:`PYEXPR_FUNCTIONS`.
#: ``round`` and ``pow`` are not Formula Engine names (and ``round`` differs between JS and Python).
#: Phoebus and EDM expressions keep the narrower default.
CALC_FUNCTIONS = frozenset(_CALC_TO_FORMULA_FUNCTIONS.values()) & PYEXPR_FUNCTIONS
# Calls a rule condition may apply to one ``{N}`` binding that is a plain channel: the
# channel's alarm severity (0 to 3) and whether it is connected (the runtime's rule
# language; a formula expression has neither).
STATUS_FUNCTIONS = frozenset({"severity", "connected"})
_ALLOWED_CONSTANTS = (bool, int, float, str)


def replace_macros(text: str, replacement: str | Callable[[str], str]) -> str:
    """Replace every ``${...}``/``$(...)`` (no nesting, leftmost first) in one linear pass.

    ``replacement`` is the text, or a function of the reference's body (``NAME=default``).
    An opener with no closer after it can never close later, so its kind is not searched again.
    """
    out: list[str] = []
    unclosed: set[str] = set()
    i = 0
    while (j := text.find("$", i)) != -1 and j + 1 < len(text):
        closer = _MACRO_CLOSERS.get(text[j + 1])
        k = -1 if closer is None or closer in unclosed else text.find(closer, j + 2)
        if k == -1:
            if closer is not None:
                unclosed.add(closer)
            out.append(text[i : j + 1])
            i = j + 1
            continue
        out.append(text[i:j])
        out.append(replacement if isinstance(replacement, str) else replacement(text[j + 2 : k]))
        i = k + 1
    out.append(text[i:])
    return "".join(out)


def has_macro(text: str) -> bool:
    """Whether ``text`` holds a ``${...}`` or ``$(...)`` macro reference."""
    return replace_macros(text, "") != text


def _allowed_tree(
    tree: ast.AST, names: set[str], status_calls: bool = False, allowed: frozenset[str] = _ALLOWED_FUNCTIONS
) -> bool:
    functions = allowed | STATUS_FUNCTIONS if status_calls else allowed
    callees: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            return False
        if isinstance(node, ast.Constant) and type(node.value) not in _ALLOWED_CONSTANTS:
            return False
        if isinstance(node, ast.Call):
            if not (isinstance(node.func, ast.Name) and node.func.id in functions) or node.keywords:
                return False
            if node.func.id in STATUS_FUNCTIONS and not (
                len(node.args) == 1 and isinstance(node.args[0], ast.Name) and node.args[0].id in names
            ):
                return False  # a status call takes exactly one binding
            callees.add(id(node.func))
    # Function names may only appear as the callee; other names must be bindings.
    return all(
        node.id in names or (node.id in functions and id(node) in callees)
        for node in ast.walk(tree)
        if isinstance(node, ast.Name)
    )


def expression_allowed(
    expression: str,
    binding_count: int | None = None,
    *,
    status_calls: bool = False,
    functions: frozenset[str] = _ALLOWED_FUNCTIONS,
) -> bool:
    """Whether ``expression`` stays inside the subset the Formula Engine evaluates.

    Arithmetic, comparisons, ``and``/``or``/``not``, conditional expressions, number,
    string and bool constants, ``abs``/``floor`` calls (positional arguments) and
    ``{N}`` bindings; no attributes, subscripts, other names or calls. With
    ``status_calls`` (a rule condition) also ``severity({N})`` and ``connected({N})``. ``functions``
    widens the calls allowed: a caQtDM calc passes :data:`CALC_FUNCTIONS`. A macro anywhere
    fails: the check would see its name, while a consumer that substitutes it could
    run its value as code (in code position, or after closing a string literal).
    ``binding_count`` limits the bindings to ``{0}``..``{binding_count - 1}``; ``None``
    accepts any index. Text over :data:`MAX_EXPRESSION_CHARS` fails before any parse.
    """
    if len(expression) > MAX_EXPRESSION_CHARS or has_macro(expression):
        return False
    indices = [int(m.group(1)) for m in _BINDING_RE.finditer(expression)]
    if binding_count is not None and any(n >= binding_count for n in indices):
        return False
    text = _BINDING_RE.sub(lambda m: f"_pv{m.group(1)}", expression)
    try:
        tree = parse_python(text.strip(), mode="eval")
    except PARSE_ERRORS:
        return False
    return _allowed_tree(tree, {f"_pv{n}" for n in indices}, status_calls, functions)


# --- references --------------------------------------------------------------------------

# What a browser ignores in a URL: leading/trailing C0 controls and spaces, and tab/LF/CR anywhere.
_EDGE = "".join(chr(c) for c in range(0x21))
_NEWLINE_TAB_RE = re.compile(r"[\t\n\r]")
_WEB_SCHEMES = frozenset({"http", "https"})


def _clean(text: str) -> str:
    """``text`` with macros normalised, as a browser reads it."""
    return _NEWLINE_TAB_RE.sub("", normalize_macro_syntax(text).strip(_EDGE))


def _relative_or_scheme(reference: str, schemes: frozenset[str]) -> bool:
    """Whether ``reference`` is relative (or absolute-path) or uses one of ``schemes``.

    The scheme is read from the part before the first ``/``, ``?`` or ``#``: a colon
    there must follow an allowed scheme. A macro there with no colon could expand to
    a scheme, so it is refused too. That head is empty for a protocol-relative
    reference, so :func:`_names_host` is checked first by every caller.
    """
    head = re.split(r"[/?#]", reference, maxsplit=1)[0]
    if ":" in head:
        return head.split(":", 1)[0].lower() in schemes
    return "${" not in head


def _names_host(reference: str) -> bool:
    """Whether ``reference`` opens with two slash-like characters (``//``, ``/\\``, ``\\\\``, ``\\/``).

    A browser reads each of those as an authority, so ``//evil.example/x`` is a
    different host under the page's scheme, not a relative URL.
    """
    return len(reference) >= 2 and reference[0] in "/\\" and reference[1] in "/\\"


# A URL that is one macro reference, with an optional default: ``${URL}``, ``${URL=text}``.
_WHOLE_MACRO_RE = re.compile(r"\$\{(\w+)(?:=([^{}$]*))?\}")


def web_url(text: str) -> str | None:
    """``text`` cleaned when it is an ``http``/``https`` or relative URL, else ``None``.

    ``https://${HOST}/x``, ``docs/${X}.html`` and ``/abs/path.html`` pass;
    ``javascript:``, ``data:``, ``file:``, ``${BASE}/x`` and a protocol-relative
    ``//host/x`` (in any mix of ``/`` and ``\\``, after the browser's cleaning) do not.
    A URL that is one macro and nothing else (``$(URL)``, ``$(URL=)``) passes.
    """
    url = _clean(text)
    whole = _WHOLE_MACRO_RE.fullmatch(url)
    if whole is not None:
        # The whole URL is one macro (``${URL}``, ``${URL=default}``): carried, since the
        # runtime checks the substituted URL when the action runs; a default must pass
        # on its own.
        default = whole.group(2)
        return url if not default or web_url(default) is not None else None
    if _names_host(url) or not _relative_or_scheme(url, _WEB_SCHEMES):
        return None
    return url


#: An escaped reference, as written (``\\$(``, ``\\${``) or as the parser marks it.
_ESCAPED_REFERENCE_RE = re.compile(r"\\\$[({]|\$[" + LITERAL_PAREN + LITERAL_BRACE + "]")


def screen_reference(text: str) -> str | None:
    """:func:`file_reference` for a screen the display opens or embeds, which may also start with a macro.

    One rule for an embedded display, a template, a navigation tab and an
    ``open_display`` action. A name with no macro must be a plain path (no scheme, no
    host, no control character). A name written with a macro is checked as the viewer
    checks it (``isPlainScreenPath`` and the dot-segment rule in the runtime's
    ``collectPVs.ts``) with each macro as some text and with each default it writes:
    no space or control character, no scheme or host, no ``:`` in the first segment
    once ``.``/``..`` fold away, and a default adds no ``.``/``..`` segment.
    ``${DIR}panel.bob``, ``${F}`` and ``${A}/${B}/x.bob`` pass; a literal scheme or host
    (``https://...``, ``C:/x``, ``//host/x``) and one a default makes
    (``${F=https://h/x.bob}``) do not. What a macro's value makes of the name (an empty
    one included: ``${A}/${B}/x.bob`` with both empty is ``//x.bob``) is judged by the
    viewer at open time, which refuses an expanded name that is not a plain path or whose
    values add a dot segment; ``tests/phoebus_oracle/test_contract.py`` checks that with
    the viewer's own code for all four kinds. An escaped reference (``\\$(M)``, text in
    Phoebus) is refused: the runtime refuses a backslash in an embedded screen's file.
    """
    if _ESCAPED_REFERENCE_RE.search(text):
        return None
    reference = _clean(text).replace("\\", "/")
    if not has_macro(reference):
        return reference if _plain_screen_path(reference, spaces=True) else None
    template = replace_macros(reference, "m")
    with_defaults = replace_macros(reference, lambda body: _macro_default(body) if "=" in body else "m")
    for expanded in (template, with_defaults):
        if not _plain_screen_path(expanded, spaces=False):
            return None
    return reference if _dot_segments(with_defaults) == _dot_segments(template) else None


# A control character or DEL; with a space, what the viewer refuses in a name written with a macro.
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_CONTROL_OR_SPACE_RE = re.compile(r"[\x00-\x20\x7f]")


def _dot_segment(segment: str) -> str | None:
    """``.`` or ``..`` when ``segment`` is one (``%2e`` decoded), else ``None``."""
    decoded = re.sub("%2e", ".", segment, flags=re.IGNORECASE)
    return decoded if decoded in (".", "..") else None


def _dot_segments(reference: str) -> list[str]:
    """The ``.``/``..`` segments of ``reference``'s path, in order."""
    path = re.split(r"[?#]", reference, maxsplit=1)[0]
    return [dot for dot in map(_dot_segment, path.split("/")) if dot is not None]


def _plain_screen_path(reference: str, *, spaces: bool) -> bool:
    """Whether ``reference`` is a relative or root-relative path, as the viewer's
    ``isPlainScreenPath`` reads one: no control character (nor space unless ``spaces``),
    no host, and once dot segments fold away no ``:`` in the first segment that is not
    ``..`` (``./https:/x``, ``a/../https:/x``)."""
    if (_CONTROL_RE if spaces else _CONTROL_OR_SPACE_RE).search(reference) or "\\" in reference:
        return False
    if _names_host(reference) or _names_host(reference.lstrip()):
        return False
    folded: list[str] = []
    for segment in re.split(r"[?#]", reference, maxsplit=1)[0].split("/"):
        dot = _dot_segment(segment)
        if segment == "" or dot == ".":
            continue
        if dot == ".." and folded and folded[-1] != "..":
            folded.pop()
        else:
            folded.append(dot or segment)
    return ":" not in next((segment for segment in folded if segment != ".."), "")


def screen_file(text: str) -> str | None:
    """The converted screen a display opens or embeds (:func:`screen_reference`, then
    ``.bob`` -> ``.screen.json``), or ``None`` when the gate refuses it.

    The gate runs again on the rewritten name, the one emitted, and refuses it unless
    it passes unchanged.
    """
    checked = screen_reference(text)
    if checked is None:
        return None
    emitted = screen_ref(checked)
    return emitted if isinstance(emitted, str) and screen_reference(emitted) == emitted else None


def _macro_default(body: str) -> str:
    """The default of a macro reference's body (``NAME=default``), else empty."""
    return body.split("=", 1)[1].replace("\\", "/") if "=" in body else ""


def file_reference(text: str) -> str | None:
    """``text`` cleaned when it is a relative or absolute file path, else ``None``.

    Backslashes read as ``/``. No scheme, no host (``//host/...``, ``\\\\host\\...``)
    and no macro before the first ``/`` that could expand to either: ``a.png``,
    ``../x/${DEV}.bob`` and ``/opt/ops/${IOC}`` pass; ``${F}``, ``C:/x`` and
    ``https://...`` do not.
    """
    reference = _clean(text).replace("\\", "/")
    if _names_host(reference) or not _relative_or_scheme(reference, frozenset()):
        return None
    return reference
