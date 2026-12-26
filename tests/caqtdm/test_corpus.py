"""Opt-in sweep of every ``.ui`` file of a caQtDM checkout.

Run with ``pytest -m caqtdm_corpus -s`` and ``CAQTDM_REPO`` set to a caQtDM checkout at commit
``bf3df34d02be08ba5c61a938ba1448c1d49803c3`` (``git clone https://github.com/caqtdm/caqtdm`` and
check that commit out, anywhere outside this repo). A missing variable or a checkout at another
commit fails the run; it is never a skip. Nothing from the checkout is copied into this repo.

Each file goes through :func:`pydmconverter.react.convert_to_ir`, so the content dispatch decides
the front-end, exactly as for a user. The sweep checks:

* every file converts without raising and its output validates against the Screen IR schema;
* the files that hold no class of ``CAQTDM_CLASSES`` are exactly :data:`NOT_CAQTDM` and keep
  the plain ``.ui`` source type; every other file is stamped ``caqtdm-converter``;
* every instance of an in-scope class (``IN_SCOPE_CLASSES``) is a non-placeholder node;
* every ``unknown-widget`` placeholder is a ``PLACEHOLDER_CLASSES`` class or a class outside
  ``CAQTDM_CLASSES``, which the orchestrator hands to the plain ``.ui`` path unchanged;
* no warning or hover label the front end stopped emitting comes back (:data:`_REMOVED_WARNINGS`, :data:`_REMOVED_LABELS`), no
  connection warning names a connection the converter carries, and every softpv/macro warning still emitted
  is listed with its reason (:data:`_STILL_EMITTED`);
* every read-only instance of a writer class (``enabled: false`` on its node or on a caByteController bit
  cell; a caWaveTable with a channel and no ``editable``; a caCamera or caScan2D carrying ``writesBlockedReason``)
  is read-only for one of the converter README's write guards (:data:`_WRITE_GUARD_REASONS`);
* data widgets: no caWaveTable, caCamera, caScan2D or caWaterfallPlot is a placeholder; exactly
  the two ROI writers of the corpus outcome write ROI; the read-only tables are exactly
  :data:`_READ_ONLY_TABLES`, each under a reason the README's write guards cite.

A per-class table (instances, converted, placeholders, warnings, dropped properties) is printed;
its warnings and dropped properties are the front-end's, from each instance's ``SourceNode``.
A failure is fixed in the owning module with a test there, never by loosening this check.
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from jsonschema import Draft7Validator

from pydmconverter.caqtdm import guards, ir_adapter, macros, reasons, softpv
from pydmconverter.caqtdm.calc import translate_calc
from pydmconverter.caqtdm.classes import CAQTDM_CLASSES, IN_SCOPE_CLASSES, PLACEHOLDER_CLASSES, WRITING_CLASSES
from pydmconverter.caqtdm.guards import WRITES_BLOCKED_REASON
from pydmconverter.caqtdm.ir_adapter import SOURCE_TYPE, Context
from pydmconverter.caqtdm.parser import CaWidget
from pydmconverter.caqtdm.passes import walk
from pydmconverter.caqtdm.softpv import NOT_COMPUTED_REASON
from pydmconverter.caqtdm.widgets import buttons, images, indicators, inputs, plots, tables, window
from pydmconverter.caqtdm.widgets import text as text_widgets
from pydmconverter.caqtdm.widgets.graphics import IMAGE_CALC_UNCARRIED_WARNING
from pydmconverter.caqtdm.widgets.macro_chooser import SLOT_PROPS
from pydmconverter.ir.builder import UNKNOWN_WIDGET_TYPE
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_to_ir
from tests.caqtdm import census

pytestmark = pytest.mark.caqtdm_corpus

REPO_ENV = "CAQTDM_REPO"
PINNED_COMMIT = "bf3df34d02be08ba5c61a938ba1448c1d49803c3"
SETUP = f"set {REPO_ENV} to a caQtDM checkout (github.com/caqtdm/caqtdm) at {PINNED_COMMIT[:7]}"
TODAYS_SOURCE_TYPE = "ui-converter"
EXPECTED_FILE_COUNT = 66
#: The vendored spec widget definitions (byte copies of the released ones, pinned in tests/ir/test_spec_widget_keys.py).
SPEC_WIDGETS = Path(__file__).parents[1] / "ir" / "data" / "spec-widgets"
STATUS_FIDELITY_FIXTURE = Path(__file__).parent / "fixtures" / "status-fidelity.ui"
#: In-repo witnesses of the controls: one writer of each class and mode, and the display classes beside them.
CONTROLS_FIXTURES = tuple(
    Path(__file__).parent / "fixtures" / f"{name}.ui" for name in ("writers-write-modes", "tables-clock-bitnames")
)
#: The plot and gauge construct files, the witnesses of :data:`_LOOKS_CARRIED_PROPS` without a checkout.
LOOKS_FIXTURES = tuple(
    Path(__file__).parent / "fixtures" / f"{name}.ui"
    for name in (
        "plots-styles",
        "plots-axes",
        "plots-trigger-erase",
        "plots-trigger-erase-sub",
        "gauges-value-peak",
        "gauges-formats",
    )
)

# Files at the pinned commit that hold no caQtDM class: they take the plain .ui path.
# A QMainWindow form with no PyDM class goes to the caQtDM front end (PyDM cannot open a QMainWindow
# form), so the viewer's own main.ui and the plain-Qt Level3A.ui are not among them.
NOT_CAQTDM = frozenset(
    {
        "caQtDM_Plugins/opcua/certificatedialog.ui",  # the opcua plugin's certificate dialog (a QDialog)
    }
)

# Window chrome: the orchestrator lowers nothing below it.
_CHROME = frozenset({"QMenuBar", "QMenu", "QStatusBar"})


@dataclass
class FileResult:
    """What one file of the checkout became."""

    rel: str
    error: str | None = None
    source_type: str | None = None
    schema_errors: list[str] = field(default_factory=list)
    wire: dict | None = None
    ctx: Context | None = None


def _require(condition: bool, message: str) -> None:
    if not condition:
        pytest.fail(f"caQtDM corpus: {message} ({SETUP})", pytrace=False)


@pytest.fixture(scope="module")
def checkout() -> Path:
    """The caQtDM checkout named by ``CAQTDM_REPO``, verified to be at the pinned commit."""
    value = os.environ.get(REPO_ENV)
    _require(bool(value), f"{REPO_ENV} is not set")
    root = Path(value).expanduser()
    _require(root.is_dir(), f"{REPO_ENV}={value} is not a directory")
    head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
    _require(head.returncode == 0, f"{REPO_ENV}={value} is not a git checkout: {head.stderr.strip()}")
    _require(head.stdout.strip() == PINNED_COMMIT, f"{REPO_ENV} is at {head.stdout.strip()}, not {PINNED_COMMIT}")
    return root


def _convert(path: Path, rel: str) -> FileResult:
    """Convert one ``.ui`` file as a user would, keeping the Context the last orchestrator step saw."""
    seen: dict[str, Context] = {}
    original = guards.run

    def spy(ctx: Context) -> None:
        seen["ctx"] = ctx
        original(ctx)

    result = FileResult(rel=rel)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(guards, "run", spy)
        try:
            screen = convert_to_ir(path)
        except Exception as exc:  # noqa: BLE001 - reported per file by the test
            result.error = f"{type(exc).__name__}: {exc}"
            return result
    result.wire = to_wire_dict(screen)
    result.source_type = screen.metadata.source.type
    result.schema_errors = validate_screen_json(result.wire)
    result.ctx = seen.get("ctx")
    return result


@pytest.fixture(scope="module")
def sweep(checkout: Path) -> list[FileResult]:
    """Convert every ``.ui`` file once."""
    files = sorted(checkout.rglob("*.ui"))
    _require(len(files) == EXPECTED_FILE_COUNT, f"expected {EXPECTED_FILE_COUNT} .ui files, found {len(files)}")
    return [_convert(path, path.relative_to(checkout).as_posix()) for path in files]


def _caqtdm_results(sweep: list[FileResult]) -> list[FileResult]:
    return [r for r in sweep if r.rel not in NOT_CAQTDM and r.ctx is not None]


def _lowered(root: CaWidget) -> list[CaWidget]:
    """Every widget the orchestrator lowers: all descendants of the root, chrome subtrees excluded."""
    found: list[CaWidget] = []

    def walk(widget: CaWidget) -> None:
        for child in widget.children:
            if child.cls in _CHROME:
                continue
            found.append(child)
            walk(child)

    walk(root)
    return found


def _wire_nodes(node: dict):
    yield node
    for child in node.get("children", []):
        yield from _wire_nodes(child)


def _is_placeholder(node) -> bool:
    return node.placeholder_reason is not None or (node.qt_class is None and node.registry_id is None)


#: An in-scope class lowered to the not-converted placeholder on purpose, so that no
#: wrong state is shown as right, keyed by class and matched on the fixed part of the reason text:
#: a caCalc whose value is not carried.
_KEPT_PLACEHOLDERS = {
    "caCalc": NOT_COMPUTED_REASON.split("{why}", 1)[1],
}


def _is_kept_placeholder(cls: str | None, reasons: list[str]) -> bool:
    fragment = _KEPT_PLACEHOLDERS.get(cls or "")
    return fragment is not None and any(fragment in reason for reason in reasons)


# --------------------------------------------------------------------------
# Tests
# --------------------------------------------------------------------------
def test_every_file_converts_and_validates(sweep):
    raised = [f"{r.rel}: {r.error}" for r in sweep if r.error]
    invalid = [f"{r.rel}: {r.schema_errors[:3]}" for r in sweep if r.schema_errors]
    assert raised == [], "conversion raised:\n" + "\n".join(raised)
    assert invalid == [], "output does not validate:\n" + "\n".join(invalid)


def test_corpus_prop_schema(sweep):
    """Every node of every converted corpus screen validates against its type's spec propSchema
    (plain Draft-7, as canopy's linter does), the corpus twin of tests/ir ``test_prop_schema``. A type with
    no spec definition is a failure. A file that does not convert is test_every_file_converts_and_validates's."""
    validators = {
        path.stem: Draft7Validator(json.loads(path.read_text(encoding="utf-8"))["propSchema"])
        for path in sorted(SPEC_WIDGETS.glob("*.json"))
    }
    problems: list[str] = []
    count = 0
    for result in sweep:
        if result.error or result.wire is None:
            continue
        for node in _wire_nodes(result.wire["root"]):
            count += 1
            validator = validators.get(node.get("type"))
            if validator is None:
                problems.append(f"{result.rel}#{node.get('id')}: type {node.get('type')!r} has no spec definition")
                continue
            for error in validator.iter_errors(node.get("props", {})):
                where = "/".join(map(str, error.absolute_path)) or "<props>"
                problems.append(f"{result.rel}#{node.get('id')} ({node['type']}) {where}: {error.message}")
    assert count, "no converted node was checked"
    assert problems == [], f"{len(problems)} prop rejections:\n" + "\n".join(problems)


def test_files_without_a_caqtdm_class_keep_todays_source_type(sweep):
    """The content decides the front-end: no caQtDM class, the plain ``.ui`` path."""
    not_caqtdm = {r.rel for r in sweep if r.ctx is None and r.error is None}
    assert not_caqtdm == set(NOT_CAQTDM)
    wrong = [
        (r.rel, r.source_type)
        for r in sweep
        if r.error is None and r.source_type != (TODAYS_SOURCE_TYPE if r.rel in NOT_CAQTDM else SOURCE_TYPE)
    ]
    assert wrong == []


def test_every_in_scope_instance_is_a_converted_node(sweep):
    missing: list[str] = []
    for result in _caqtdm_results(sweep):
        for widget in _lowered(result.ctx.screen.root):
            if widget.cls not in IN_SCOPE_CLASSES:
                continue
            node = result.ctx.nodes.get(id(widget))
            if node is None:
                missing.append(f"{result.rel}: {widget.cls} {widget.name!r} has no node")
            elif _is_placeholder(node):
                reason = node.placeholder_reason
                if _is_kept_placeholder(widget.cls, [reason or ""]):
                    continue
                missing.append(f"{result.rel}: {widget.cls} {widget.name!r} is a placeholder: {reason}")
    assert missing == [], f"{len(missing)} in-scope instances not converted:\n" + "\n".join(missing[:50])


def test_placeholders_are_placeholder_classes_or_unconverted_plain_qt(sweep):
    """No in-scope class falls back to ``unknown-widget``, not even in the builder."""
    bad: list[str] = []
    for result in sweep:
        if result.wire is None or result.rel in NOT_CAQTDM:
            continue
        for node in _wire_nodes(result.wire["root"]):
            if node["type"] != UNKNOWN_WIDGET_TYPE:
                continue
            cls = node["props"].get("originalClass")
            if cls in PLACEHOLDER_CLASSES or (cls is not None and cls not in CAQTDM_CLASSES):
                continue
            if _is_kept_placeholder(cls, [str(node["props"].get("reason", ""))] + node.get("warnings", [])):
                continue
            bad.append(f"{result.rel}: {cls} -> unknown-widget {node.get('warnings', [])[:2]}")
    assert bad == [], f"{len(bad)} unexpected placeholders:\n" + "\n".join(bad[:50])


def test_per_class_table(sweep):
    """Print instances, converted, placeholders, warnings and dropped properties per caQtDM class."""
    rows: dict[str, Counter] = defaultdict(Counter)
    dropped_names: dict[str, Counter] = defaultdict(Counter)
    plain_placeholders: Counter = Counter()
    for result in _caqtdm_results(sweep):
        for widget in _lowered(result.ctx.screen.root):
            node = result.ctx.nodes.get(id(widget))
            if widget.cls not in CAQTDM_CLASSES:
                if node is not None and _is_placeholder(node):
                    plain_placeholders[widget.cls] += 1
                continue
            row = rows[widget.cls]
            row["instances"] += 1
            if node is None:
                row["no node"] += 1
                continue
            row["placeholders" if _is_placeholder(node) else "converted"] += 1
            row["warnings"] += len(node.warnings)
            row["dropped"] += len(node.dropped_props)
            dropped_names[widget.cls].update(node.dropped_props)

    columns = ("instances", "converted", "placeholders", "no node", "warnings", "dropped")
    lines = [f"\n{'class':<22}" + "".join(f"{c:>13}" for c in columns)]
    for cls in sorted(rows):
        scope = "" if cls in IN_SCOPE_CLASSES else " (placeholder class)" if cls in PLACEHOLDER_CLASSES else " (?)"
        lines.append(f"{cls:<22}" + "".join(f"{rows[cls][c]:>13}" for c in columns) + scope)
    lines.append("\nmost-dropped properties per class:")
    for cls in sorted(dropped_names):
        top = ", ".join(f"{name} {count}" for name, count in dropped_names[cls].most_common(8))
        lines.append(f"  {cls}: {top}")
    plain = dict(sorted(plain_placeholders.items()))
    lines.append(f"\nplain Qt placeholders (the plain .ui path does not convert): {plain}")
    print("\n".join(lines))
    assert rows, "no caQtDM instance found in the checkout"


# --------------------------------------------------------------------------
# Write fields and carried page switches leave no read-only writer or receiver warning
# --------------------------------------------------------------------------
_TESTS_UI = "caQtDM_Tests/tests.ui"
_MAIN = "caQtDM_Tests/Display/TST-CAQTDM-MAIN.ui"

#: Writers that would be read-only without one of four fields the converter carries
#: (caTextEntry user limits, caSlider mixed or fallback range, caMenu channelMask, caChoice bit range)
#: and for no other reason, for both files at the pinned caQtDM commit.
_FORMERLY_READ_ONLY = {
    _TESTS_UI: {"cachoice", "cachoice_14", "caslider_2", "caslider_3", "caMenu_10", "camenu_3"},
    _MAIN: {"catextentry_24", "catextentry_25", "catextentry_26"}
    | {f"cachoice{suffix}" for suffix in ("", "_2", "_3", "_4", "_5", "_7", "_8", "_9", "_10", "_11", "_12")}
    | {f"cachoice_{n}" for n in range(17, 24)},
}
#: tests.ui's page-switch senders (caChoice clicked, caMenu activated, caMessageButton pressClicked).
_PAGE_SENDERS = {_TESTS_UI: {"caChoice_10", "caMenu_11", "camessagebutton_9"}}
#: tests.ui's receivers of carried page-switch connections.
_CARRIED_RECEIVERS = ("tabWidget_2", "myStackedWidget")
_CARRIED_WRITER_CLASSES = frozenset({"caChoice", "caMenu", "caTextEntry", "caSlider", "caMessageButton"})


def _result(sweep: list[FileResult], rel: str) -> FileResult:
    found = [r for r in sweep if r.rel == rel]
    assert len(found) == 1 and found[0].ctx is not None and found[0].wire is not None, rel
    return found[0]


def test_carried_write_fields_and_page_switches_leave_writers_writable(sweep):
    """In tests.ui and MAIN, a writer whose only former reason was one of the four fields, and every
    page-switch sender, has no ``enabled: false`` other than a carried disableChannel rule and no
    ``writesBlockedReason``; no warning names a receiver of a carried connection."""
    bad: list[str] = []
    for rel in (_TESTS_UI, _MAIN):
        result = _result(sweep, rel)
        names = _FORMERLY_READ_ONLY[rel] | _PAGE_SENDERS.get(rel, set())
        widgets = [w for w in _lowered(result.ctx.screen.root) if w.name in names]
        assert {w.name for w in widgets} == names, f"{rel}: widgets not found: {names - {w.name for w in widgets}}"
        for widget in widgets:
            assert widget.cls in _CARRIED_WRITER_CLASSES, (rel, widget.name, widget.cls)
            node = result.ctx.nodes.get(id(widget))
            assert node is not None, (rel, widget.name)
            if node.node_props.get("enabled") is False:
                bad.append(f"{rel}: {widget.name} has enabled false")
            if "writesBlockedReason" in node.node_props:
                bad.append(f"{rel}: {widget.name} has writesBlockedReason {node.node_props['writesBlockedReason']!r}")
            for rule in node.rules:
                if rule.target_property == "enabled" and rule.name != "disableChannel":
                    bad.append(f"{rel}: {widget.name} has an enabled rule {rule.name!r}")
            if any("made read-only" in warning for warning in node.warnings):
                bad.append(f"{rel}: {widget.name} warns {node.warnings}")
        # The same on the wire: no node is read-only or blocked on account of these widgets.
        for wire_node in _wire_nodes(result.wire["root"]):
            props = wire_node.get("props", {})
            if props.get("enabled") is False or "writesBlockedReason" in props:
                named = [n for n in names if any(w.startswith(f"{n}:") for w in wire_node.get("warnings", []))]
                if named:
                    bad.append(f"{rel}: {wire_node['id']} ({named}) is read-only or blocked on the wire")
    senders = [n for n in _wire_nodes(_result(sweep, _TESTS_UI).wire["root"]) if "selectsPage" in n.get("props", {})]
    if len(senders) != len(_PAGE_SENDERS[_TESTS_UI]):
        bad.append(f"{_TESTS_UI}: {len(senders)} wire nodes select a page, not {len(_PAGE_SENDERS[_TESTS_UI])}")
    for sender in senders:
        if sender["props"].get("enabled") is False or "writesBlockedReason" in sender["props"]:
            bad.append(f"{_TESTS_UI}: sender {sender['id']} is read-only or blocked on the wire")
    receiver_warnings = [
        f"{rel}: {warning}"
        for rel in (_TESTS_UI, _MAIN)
        for node in _wire_nodes(_result(sweep, rel).wire["root"])
        for warning in node.get("warnings", [])
        if "receives the connection" in warning and warning.split(":", 1)[0] in _CARRIED_RECEIVERS
    ]
    receiver_warnings += [
        f"{_TESTS_UI}: {warning}"
        for node in _result(sweep, _TESTS_UI).ctx.nodes.values()
        for warning in node.warnings
        if "receives the connection" in warning and warning.split(":", 1)[0] in _CARRIED_RECEIVERS
    ]
    assert bad + receiver_warnings == [], "\n".join(bad + receiver_warnings)


# --------------------------------------------------------------------------
# No removed warning comes back and no carried property is dropped
# --------------------------------------------------------------------------
#: The status-display warnings the converter no longer emits, by ``module.CONSTANT``, frozen as their text: most
#: constants no longer exist, and a reintroduced one must fail here whatever it is called.
#: A ``(constant, variant)`` key matches one message variant of a shared constant; see
#: :func:`_removed_warning`. The other groups are added below.
_REMOVED_WARNINGS: dict[str, str] = {
    "graphics.IMAGE_CALC_WARNING": (
        "{widget}: image frame selection by channel/calc is not carried (IR field missing); state not shown "
        "(imageCalc {calc!r} picks the GIF's frame in caQtDM)"
    ),
    "graphics.IMAGE_CYCLE_WARNING": (
        "{widget}: caQtDM cycles the GIF's frames every {delay} ms (delayMilliseconds); not carried: {play}"
    ),
    "graphics.IMAGE_STILL_WARNING": "{widget}: caQtDM shows the GIF's first frame (delayMilliseconds 0); not carried: {play}",
    "graphics.IMAGE_VISIBILITY_WARNING": (
        "{widget}: visibility {mode} is not applied to the not-converted placeholder; it always shows"
    ),
    "graphics.TILT_WARNING": "{widget}: tiltAngle {angle} is not carried; drawn unrotated",
    "colors.METER_SURROUND_WARNING": (
        "{widget}: colorMode {mode} colours the dial face, carried as the meter's background; "
        "the darker shade of it caQtDM draws around the dial is not carried"
    ),
    "colors.METER_SCALE_WARNING": (
        "{widget}: colorMode {mode} draws the scale text in a light shade of the alarm colour; "
        "not carried, the scale keeps the viewer's colour"
    ),
    "colors.METER_VALUE_WARNING": (
        "{widget}: caQtDM draws the value in {value}, a shade of baseColor other than the scale's; "
        "not carried, the value takes the scale's {scale}"
    ),
    "indicators.FILL_DIRECTION_WARNING": "{widget}: direction {direction} is not carried; the bar fills from the {origin}",
    # Shared: only the carried props (see _UNCARRIED_PROPS); reference and gradientEnabled are frozen
    # as their own variants (_REMOVED_LOOKS).
    "indicators.UNCARRIED_WARNING": "{widget}: {prop} {value} is not carried; {effect}",
    # {unreadable} is empty or STRIP_BAND_UNREADABLE (", so the scale text and titles cannot be read").
    "plots.STRIP_BAND_WARNING": (
        "{widget}: foreground {value} (the band around the canvas, behind the scales and titles) is not carried; "
        "the strip chart paints that band in the canvas colour {canvas}, under scale text in {scale}{unreadable}"
    ),
    "text.FORMAT_WARNING": "{widget}: formatType {format} has no equivalent; the value shows in the default format",
    # Both variants: "has no IR format; ..." and "prints the text {text} around the value; it is not shown".
    "text.FORMAT_STRING_WARNING": "{widget}: formatString {fmt!r} {problem}",
    "text.HEX_CASE_WARNING": "{widget}: caQtDM prints lower-case hex digits (0x3d); they show in upper case (0x3D)",
    "text.UPPER_EXPONENT_WARNING": (
        "{widget}: caQtDM prints formatString {fmt!r} with an upper-case E (5.66E+01); here the exponent is written with"
        " a lower-case e (5.66e+01)"
    ),
    "text.ENGINEERING_WARNING": (
        "{widget}: caQtDM's engineering notation counts its precision from the plain exponent, so it drops a decimal for"
        " each step down to the multiple of 3 (precision 2: 63.24 shows 63.2e+00, 632.4 shows 632e+00) and leaves a"
        " space before a positive value; here every mantissa keeps the full precision (63.24e+00, 632.40e+00)"
    ),
    "text.COMPACT_ZERO_WARNING": (
        "{widget}: caQtDM's compact format shows zero as a decimal (0.00); here zero shows in exponent form (0.00e+00)"
    ),
    "text.VERTICAL_WARNING": "{widget}: vertical text ({direction}) is not supported; the text is shown horizontally",
    "text.MULTILINE_VALIGN_WARNING": (
        "{widget}: a caMultiLineString draws its text from the top (a QPlainTextEdit); pv-label has no vertical"
        " alignment, so it is not carried and the text is centred vertically"
    ),
    "text.BORDER_WARNING": "{widget}: the {width}px {what} is not drawn; {target} has no border width or frame property",
    # Shared: only a monospace face (see _MONO_FACE); a named proportional face is deferred. Both wordings,
    # the old one and today's.
    "text.FONT_FAMILY_WARNING": (
        "{widget}: caQtDM draws this {noun} in the {face} face; {target} has no font family, so it is drawn in the"
        " screen's sans face{consequence}"
    ),
    "text.FONT_FAMILY_WARNING (names no)": (
        "{widget}: caQtDM draws this {noun} in the {face} face; {target} names no font family, so it is drawn in the"
        " screen's sans face"
    ),
    "ir_adapter.FRAME_LOSS_WARNING": (
        "{name}: the frame's {lost} not carried (the IR frame declares only shape and shadow); the viewer draws {drawn}"
    ),
    "ir_adapter.FRAME_SHAPE_WARNING": (
        "{name}: Qt draws a {qt} frame {how}; the IR frame has no such shape, so the viewer draws a 1 px {shadow} panel"
    ),
}
#: The removed warnings about host behaviour (hover, macros, calc values, window actions). A shared constant
#: still emitted for what is not carried is frozen per variant (see :data:`_VARIANTS`).
_REMOVED_HOST_BEHAVIOUR: dict[str, str] = {
    # Hover: tooltips and caqtdmPopupUI hover displays are carried.
    "ir_adapter.TOOLTIP_WARNING": (
        "{name}: the toolTip {text!r} is not carried (the IR declares no tooltip); hovering the widget does not show it"
    ),
    "ir_adapter.POPUP_WARNING": (
        "{name}: caqtdmPopupUI hover popup {value!r} is not carried (the IR has no hover display); dropped"
    ),
    # Macros: regex macros become derived screen macros; the built-ins with a browser meaning are host
    # macros. The other built-ins still warn, with today's wording (excused in _STILL_EMITTED).
    "macros.REGEX_DEFAULT_WARNING": (
        "caQtDM regex macro $({name}{{...}}={default}) is carried as {name} with the default; the regex is not "
        "applied to a {name} the caller passes"
    ),
    "macros.INTERNAL_WARNING (does not know)": (
        "caQtDM built-in macro $({name}) is {what} of the running caQtDM, which a converted screen does not know; "
        "it shows as written"
    ),
    "macros.INTERNAL_WARNING (hosted)": (
        "caQtDM built-in macro $({name}) is {what} of the running caQtDM, which has no meaning in a browser; "
        "it shows as written"
    ),
    # Calc values: initial values, local channels and internal:// channels are declared up front.
    "softpv.INITIAL_VALUE_WARNING": (
        "{widget}: caCalc initialValue {value} is not carried: a computed channel has no initial value, so its "
        "value is empty until its operand channels connect, where caQtDM starts from {value}"
    ),
    "softpv.PAGE_INIT_WARNING": (
        "{widget}: {address} starts at {value} in caQtDM (the initialValue of caCalc {calc}); here that initial value "
        "is set only once {page} has been shown, so until then this shows no value"
    ),
    "softpv.PAGE_INIT_WRITER_WARNING": (
        "{widget}: {address} starts at {value} in caQtDM (the initialValue of caCalc {calc}); here that initial value "
        "is set only once {page} has been shown, so until then (or until another widget writes it) this shows no "
        "value and writes nothing"
    ),
    "ir_adapter.INTERNAL_CHANNEL_WARNING": (
        "caQtDM channel {text!r} uses the internal plugin, which no caCalc feeds here; converted to a local channel"
    ),
    # The old text named no connection; today's names it and is checked by
    # test_no_connection_warning_names_a_carried_connection.
    "softpv.CONNECTION_WARNING (no connection named)": (
        "{widget}: caCalc receives a signal connection, which is not carried; {key!r} is a local channel"
    ),
    # Calc forms: the image-calc fallback for the forms carried (the corpus's %P bodies and
    # the functions of the shared grammar). A %/regex/ or macro-bearing imageCalc has its own named gap.
    "graphics.IMAGE_CALC_UNCARRIED_WARNING (%P)": (
        "{widget}: imageCalc {calc!r} cannot be carried ({reason}); the image shows its first frame"
    ),
    "graphics.IMAGE_CALC_UNCARRIED_WARNING (function)": (
        "{widget}: imageCalc {calc!r} cannot be carried ({reason}); the image shows its first frame"
    ),
    # caReplaceMacro and wmSignalPropagator are converted; the text stays for caAlarmTree,
    # QPlainTextEdit and the other placeholders.
    "builder.PLACEHOLDER_WARNING (replaceMacro)": "No registry entry for {cls}; rendering placeholder",
    "builder.PLACEHOLDER_WARNING (wmSignalPropagator)": "No registry entry for {cls}; rendering placeholder",
}
_REMOVED_WARNINGS |= _REMOVED_HOST_BEHAVIOUR
#: The removed warnings about controls and display classes, frozen as the texts the converter emitted, not as
#: bare constants: a read-only reason is composed into ``READ_ONLY_WARNING`` ("{widget}:
#: {reason}; made read-only"), so each removed reason is one variant of it (:data:`_VARIANTS`). The six "(IR field
#: missing)" reasons are now stated by the IR; the bit-31 cell writes the signed word; caApplyNumeric writes on
#: apply with no confirmation; caTable, caClock, caBitnames and caMimeDisplay are converted. ``{cap:g}`` and
#: ``{step:g}`` are written ``{cap}`` and ``{step}``: a field matches any text.
_REMOVED_CONTROLS: dict[str, str] = {
    "inputs.READ_ONLY_WARNING (TEXT_ENTRY_BASE_REASON)": (
        "{widget}: formatType {fmt}: caQtDM reads typed text in base {base}, but the text input reads it in base 10: "
        "pv-text-input input parsing (IR field missing); made read-only"
    ),
    "inputs.READ_ONLY_WARNING (NUMERIC_DIGIT_CAP_REASON)": (
        "{widget}: caQtDM caps writes at +-{cap}, the widest value its fixed integerDigits/decimalDigits can show, "
        "inside the channel's limits, and pv-spinbox cannot cut the channel's limits to a cap: pv-spinbox digit cap "
        "(IR field missing); made read-only"
    ),
    "inputs.READ_ONLY_WARNING (SLIDER_INCREMENT_REASON)": (
        "{widget}: caQtDM steps the slider by incrementValue {step}, but the slider node steps by 1: pv-slider "
        "increment (IR field missing); made read-only"
    ),
    "buttons.READ_ONLY_WARNING (RELEASE_ONLY_REASON)": (
        "{widget}: caQtDM writes nothing on press and releaseMessage {release} on release, but the button node writes "
        "a pressValue on every press and takes 1 when it is missing: pv-button release-only write (IR field "
        "missing); made read-only"
    ),
    "buttons.READ_ONLY_WARNING (NO_MESSAGE_REASON)": (
        "{widget}: pressMessage and releaseMessage are both empty, so caQtDM writes nothing, but the button node "
        "writes 1 on a click when it has no pressValue: pv-button no-write press (IR field missing); made read-only"
    ),
    "buttons.READ_ONLY_WARNING (TOGGLE_VALUES_REASON)": (
        "{widget}: caToggleButton is a check box that writes trueValue/falseValue ({true}/{false}), but the check "
        "box node writes only 1/0 and the toggle button writes only 0/1: pv-button toggle press/release values (IR "
        "field missing); drawn as a flat toggle button; made read-only"
    ),
    "indicators.SIGN_BIT_WARNING": (
        "{widget}: caQtDM sets bit 31 as a sign-extended negative 32-bit value (caqtdm_lib.cpp:8037), but the bit "
        "button writes it unsigned (2^31 + value) and pv-button cannot state the value it writes; the cell "
        "{cell} that writes bit 31 is made read-only"
    ),
    "inputs.CONFIRM_WARNING": (
        "{widget}: caApplyNumeric writes only when its apply button is pressed; the converted spinbox writes "
        "at once, so each write asks for confirmation"
    ),
    **{
        f"builder.PLACEHOLDER_WARNING ({cls})": "No registry entry for {cls}; rendering placeholder"
        for cls in ("caTable", "caClock", "caBitnames", "caMimeDisplay")
    },
}
_REMOVED_WARNINGS |= _REMOVED_CONTROLS
#: The data widgets: caWaveTable to ``waveform-table``, caCamera and caScan2D to
#: ``live-image``, caWaterfallPlot to ``waterfall-plot``.
_DATA_CLASSES: dict[str, str] = {
    "caWaveTable": tables.WAVE_TABLE_TYPE,
    "caCamera": images.IMAGE_TYPE,
    "caScan2D": images.IMAGE_TYPE,
    "caWaterfallPlot": "waterfall-plot",
}
#: The removed warnings about data widgets: the placeholder warning of each class.
_REMOVED_DATA: dict[str, str] = {
    f"builder.PLACEHOLDER_WARNING ({cls})": "No registry entry for {cls}; rendering placeholder"
    for cls in _DATA_CLASSES
}
_REMOVED_WARNINGS |= _REMOVED_DATA
#: The removed warnings about looks, frozen as the texts the converter emitted: caByte's reversed bit order (its setters clamp the range; caByteController keeps the warning), the
#: gauges' reference marker and caLed's gradient, now ``showReferenceMarker`` / ``reference`` and ``gradient``.
#: The valueFormat texts it now carries (``eng`` and no-conversion templates, as ``gaugeFormat``) are the shared
#: ``indicators.UNCARRIED_WARNING`` entry's, whose variant leaves the one it keeps (no defined output) alone.
_REMOVED_LOOKS: dict[str, str] = {
    "indicators.BIT_ORDER_WARNING (caByte)": (
        "{widget}: startBit {start} above endBit {end}; the reversed bit order is not carried"
    ),
    "indicators.UNCARRIED_WARNING (reference)": "{widget}: reference {value} is not carried; no reference marker is drawn",
    "indicators.UNCARRIED_WARNING (gradientEnabled)": (
        "{widget}: gradientEnabled {value} is not carried; the LED is drawn flat"
    ),
    # The plots' style, symbols, legend, x title and limits, and colours are carried,
    # and a caStripPlot axis carries its channel ends as minSource/maxSource. caCartesianPlot's
    # channel limits (rangeFromChannel, minChannel/maxChannel) and its time axis (timeScale, a time Y axis drawn
    # linear as caQtDM draws it) are carried too, so AXIS_CHANNEL_WARNING and AXIS_TYPE_WARNING are gone.
    "plots.STRIP_STYLE_WARNING": "{widget}: curve {index} Style {style} is not carried; drawn as a line",
    "plots.STYLE_WARNING": "{widget}: curve {index} Style {style} is not carried; drawn as {drawn}",
    "plots.SYMBOL_WARNING": "{widget}: curve {index} symbol {symbol} is not carried; drawn as {drawn}",
    "plots.LEGEND_WARNING": "{widget}: LegendEnabled is not carried; the waveform plot has no legend",
    "plots.LOOK_WARNING": "{widget}: {prop} {value!r} is not carried; the {target} has no place for it",
    "plots.CANVAS_WARNING": (
        "{widget}: the canvas colour {value} (background) and scale colour {scale} (scaleColor) are not carried; "
        "the {target} draws its own"
    ),
    "plots.FRAME_COLOUR_WARNING": (
        "{widget}: foreground {value} (the band around the plot canvas, behind the scales and titles) is not "
        "carried; the {target} has no place for it"
    ),
    "plots.AXIS_CHANNEL_WARNING": "{widget}: {axis} limits from the channel are not carried; the axis autoscales",
    "plots.AXIS_TYPE_WARNING": "{widget}: {axis} axis type {kind} is not carried; shown linear",
    # caCartesianPlot's trigger, erase and count channels are carried as
    # triggerChannel / eraseChannel / countChannel, so UNCARRIED_CHANNEL_WARNING is gone with all three variants.
    "plots.UNCARRIED_CHANNEL_WARNING (triggerChannel)": (
        "{widget}: triggerChannel {value!r} is not carried (when the plot updates); dropped"
    ),
    "plots.UNCARRIED_CHANNEL_WARNING (eraseChannel)": (
        "{widget}: eraseChannel {value!r} is not carried (clears the plot); dropped"
    ),
    "plots.UNCARRIED_CHANNEL_WARNING (countNumOrChannel)": (
        "{widget}: countNumOrChannel {value!r} is not carried (how many points each curve plots); dropped"
    ),
    # caChoice's border colour is buttonBorderColor, caMessageButton's raised border the 3 px outset
    # outline, and a caToggleButton's box its palette Base or sheet background. The check box's font is
    # carried since, fitted to the room beside the check box (buttons.CHECKBOX_FONT_WARNING below).
    "inputs.CHOICE_BORDER_WARNING": "{widget}: bordercolor {colour} is not carried; the radio group has no border colour",
    "buttons.MESSAGE_BORDER_WARNING": (
        "{widget}: caQtDM draws a 3 px raised (outset) border in a darker shade of the background; the button "
        "draws the 1 px push-button edge every caQtDM button gets, so the raised look is not carried"
    ),
    "buttons.CHECKBOX_COLOUR_WARNING": (
        "{widget}: {what} not carried; the check box node has no background or font props"
    ),
    # A caLabel's rich text is carried as runs; each style no run carries is warned by name
    # (text.RUNS_STYLE_WARNING). A plain QLabel or QTextEdit keeps the dropped-formatting warning.
    "text.RICH_TEXT_WARNING (caLabel)": (
        "{widget}: rich text formatting (fonts, colours, bold, lists) is dropped; the text is shown plain"
    ),
    # An unstated user limit of a caNumeric, caApplyNumeric or caSpinbox is caQtDM's constructor
    # default, -100000 or 100000, so no numeric is read-only for it; the hidden apply button's
    # reason names the difference (ND-26) instead of saying caQtDM never writes.
    "inputs.READ_ONLY_WARNING (USER_LIMITS_UNSTATED)": (
        "{widget}: user limits are selected but minValue/maxValue are not both stated; made read-only"
    ),
    "inputs.READ_ONLY_WARNING (APPLY_HIDDEN_REASON)": (
        "{widget}: buttonVisible is false: the apply button is hidden, so caQtDM never writes; made read-only"
    ),
    # A caMimeDisplay draws an original icon of mime.png's size, shipped with the
    # converter and written beside the output screen, so the button is no longer drawn without one.
    "misc_displays.MIME_ICON_WARNING": "{widget}: caQtDM draws its mime.png icon before the label; the button has no icon",
    # A Menu caRelatedDisplay of several entries states the related-display icon as its regular-button's
    # ``icon``, shipped with the converter and written beside the screen (tests w-638).
    "navigation.ICON_WARNING": (
        "{widget}: caQtDM draws the related-display icon before the label (stackingMode {mode}); "
        "the {target} target has no icon, so only the label shows"
    ),
    # A caToggleButton fits its font to the room beside the check box (catogglebutton.cpp:63, 177-185), carried as
    # the check box's fontSize.
    "buttons.CHECKBOX_FONT_WARNING": "{widget}: fontSize {size} is not carried; the check box draws in the viewer's font",
    # A caSlider's scale and value text are carried as pv-slider scalePosition, valueColor, format and precision.
    "inputs.SLIDER_SCALE_WARNING": "{widget}: scalePosition {position} is not carried; the slider draws no scale",
    # A caDoubleTabWidget's row tabs take itemsVertical as tabs pageGrid.rowTitles, the first row's included.
    "graphics.ROW_TITLE_WARNING": (
        "{widget}: the first row's tab reads {shown!r}, the first column's name, in place of {name!r}: the screen IR"
        " titles both tabs from the page at row 0, column 0"
    ),
}
_REMOVED_WARNINGS |= _REMOVED_LOOKS
#: The removed hover labels about host behaviour (a local channel holds its initial value whether or
#: not its page has been shown). A label is one part of a node's ``hoverLabel``, so these are searched for.
_REMOVED_LABELS: dict[str, str] = {
    "softpv.PAGE_INIT_LABEL": "No value until {page} is shown: caCalc {calc} there sets {name} to {value}",
    "softpv.PAGE_INIT_WRITER_LABEL": (
        "No value until {page} is shown or another widget writes one, and this writes nothing until then: "
        "caCalc {calc} there sets {name} to {value}"
    ),
}
#: The removed hover labels of the controls and display classes: the read-only labels of the reasons above, without their
#: "Read-only: " prefix (a second reason on one node loses it, see :func:`reasons.add`), and the not-converted
#: label of each class now lowered.
_REMOVED_CONTROLS_LABELS: dict[str, str] = {
    "inputs.TEXT_ENTRY_BASE_LABEL": (
        "caQtDM reads typed text as {fmt} (base {base}); the Screen IR text input reads it in base 10"
    ),
    "inputs.NUMERIC_DIGIT_CAP_LABEL": (
        "caQtDM caps writes at +-{cap}, what its fixed digits can show; the Screen IR spin box cannot cap them yet"
    ),
    "inputs.SLIDER_INCREMENT_LABEL": "caQtDM steps by {step}; the Screen IR slider steps by 1",
    "buttons.RELEASE_ONLY_LABEL": (
        "caQtDM writes nothing on press; the Screen IR cannot state a release-only button yet"
    ),
    "buttons.NO_MESSAGE_LABEL": "caQtDM writes nothing from this button; the Screen IR button would write 1",
    "buttons.TOGGLE_VALUES_LABEL": "caQtDM writes {true}/{false}; the Screen IR toggle can write only 1/0",
    "indicators.SIGN_BIT_LABEL": (
        "caQtDM writes bit 31 as a negative 32-bit value; the Screen IR bit button would write it unsigned"
    ),
    **{
        f"reasons.fallback ({cls})": f"Not converted: the Screen IR has no widget for {cls}"
        for cls in ("caTable", "caClock", "caBitnames", "caMimeDisplay")
    },
}
_REMOVED_LABELS |= _REMOVED_CONTROLS_LABELS
#: The removed hover labels of the data widgets: the not-converted label of each class.
_REMOVED_DATA_LABELS: dict[str, str] = {
    f"reasons.fallback ({cls})": f"Not converted: the Screen IR has no widget for {cls}" for cls in _DATA_CLASSES
}
_REMOVED_LABELS |= _REMOVED_DATA_LABELS
#: The removed hover labels of the numerics, without their "Read-only: " prefix: the unstated
#: user limits caQtDM fills with its constructor defaults, and the hidden apply button's claim that
#: caQtDM never writes (it writes through applyValue, ND-26).
_REMOVED_LOOKS_LABELS: dict[str, str] = {
    "inputs.USER_LIMITS_UNSTATED_LABEL": "user limits are selected, but the .ui file does not state both",
    "inputs.APPLY_HIDDEN_LABEL": "its apply button is hidden, so caQtDM never writes",
}
_REMOVED_LABELS |= _REMOVED_LOOKS_LABELS

#: indicators.UNCARRIED_WARNING props the converter carries.
_UNCARRIED_PROPS = frozenset({"type", "fillMode", "colorMode", "valueFormat", "precision"})
#: What caQtDM (and text.py) count as a monospace face.
_MONO_FACE = re.compile(r"mono|typewriter|courier|fixed|console", re.IGNORECASE)

#: (class, Qt property) pairs of the status displays the converter carries, witnessed by status-fidelity.ui: never
#: in a node's dropped properties.
_STATUS_FIDELITY_PROPS: dict[str, frozenset[str]] = {
    "caImage": frozenset({"imageCalc", "delayMilliseconds", "tiltAngle"}),
    "caGraphics": frozenset({"tiltAngle"}),
    "caThermo": frozenset({"direction", "type", "look", "formatType", "precision"}),
    "caLinearGauge": frozenset({"fillMode", "colorMode", "alarmLimits", "scaleEnabled", "valueFormat"}),
    "caMeter": frozenset(
        {"colorTheme", "baseColor", "scaleColor", "scaleEnabled", "precision", "precisionMode", "valueFormat"}
    ),
    "caCircularGauge": frozenset(
        {"colorTheme", "baseColor", "scaleColor", "scaleEnabled", "precision", "precisionMode", "valueFormat"}
    ),
    "caStripPlot": frozenset({"foreground"}),
    "caLineEdit": frozenset({"formatType", "formatString", "framePresent", "frameColor", "frameLineWidth"}),
    "caLabel": frozenset({"borderWidth", "borderColor"}),
    "caLabelVertical": frozenset({"borderWidth", "borderColor", "direction"}),
    "caLineDraw": frozenset({"direction"}),
    "caFrame": frozenset({"lineWidth", "midLineWidth"}),
    "QFrame": frozenset({"lineWidth", "midLineWidth"}),
}
#: The (class, Qt property) pairs of the controls and display classes the converter carries.
_CONTROLS_CARRIED_PROPS: dict[str, frozenset[str]] = {
    "caTextEntry": frozenset({"formatType"}),
    **{
        cls: frozenset({"fixedFormat", "integerDigits", "decimalDigits", "precisionMode", "maxChannelPrecision"})
        for cls in ("caNumeric", "caSpinbox")
    },
    "caApplyNumeric": frozenset(
        {"fixedFormat", "integerDigits", "decimalDigits", "precisionMode", "maxChannelPrecision", "buttonVisible"}
    ),
    "caSlider": frozenset({"incrementValue"}),
    "caToggleButton": frozenset({"trueValue", "falseValue"}),
    "caMessageButton": frozenset({"pressMessage", "releaseMessage"}),
    "caByteController": frozenset({"startBit", "endBit"}),
    "caTable": frozenset(
        {"channels", "columnSizes", "colorMode", "precision", "precisionMode", "limitsMode", "minValue", "maxValue"}
    ),
    "caClock": frozenset({"channel", "timeType", "updateRate", "baseColor", "scaleColor", "colorMode"}),
    "caBitnames": frozenset({"channelEnum", "channelValue", "startBit", "endBit", "foreground", "background"}),
    "caMimeDisplay": frozenset({"label", "labels", "files", "stackingMode"}),
}
#: The image props a caCamera and a caScan2D share (README "Images"), the ROI
#: write list and type included.
_DATA_IMAGE_PROPS = frozenset(
    {
        "channelData",
        "channelWidth",
        "channelHeight",
        "simpleZoomedView",
        "Zoom",
        "automaticLevels",
        "minLevel",
        "maxLevel",
        "ColorMap",
        "customColorMap",
        "discreteCustomColorMap",
        "ROI_readChannels",
        "ROI_readType",
        "ROI_readmarkerType",
        "ROI_writeChannels",
        "ROI_writeType",
        "ROI_writemarkerType",
    }
)
#: The (class, Qt property) pairs of the data widgets the converter carries. caWaveTable's
#: ``formatType`` sets the entry base and the string-format guard; ``editTriggers`` decides its own guard.
_DATA_CARRIED_PROPS: dict[str, frozenset[str]] = {
    "caWaveTable": frozenset(
        {
            "channel",
            "numberOfRows",
            "numberOfColumns",
            "columnSize",
            "alignment",
            "formatType",
            "precision",
            "precisionMode",
            "colorMode",
            "horizontalString",
            "verticalString",
            "editTriggers",
        }
    ),
    "caCamera": _DATA_IMAGE_PROPS | {"colorMode", "packMode"},
    "caScan2D": _DATA_IMAGE_PROPS | {"channelYCPT", "channelYNEWDATA"},
    "caWaterfallPlot": frozenset(
        {
            "channel",
            "countNumOrChannel",
            "NumberOfTraces",
            "units",
            "period",
            "IntensityMin",
            "IntensityMax",
            "IntensityScalingMin",
            "IntensityScalingMax",
            "ColorMap",
            "customColorMap",
            "discreteCustomColorMap",
            "Title",
            "TitleX",
            "TitleY",
            "grid",
            "XaxisEnabled",
            "YaxisEnabled",
        }
    ),
}
#: The (class, Qt property) pairs of the plots and gauges the converter carries: the plot styles,
#: symbols, legend, x title and limits, colours and axes, the acquisition props, and the gauge props. caCartesianPlot joins the status widgets with them, and
#: caStripPlot, caThermo and caCircularGauge extend their entries, so a carried prop a later change drops fails here.
#: caStripPlot ``XaxisSyncGroup`` is warned, not carried (``plots.STRIP_SYNC_GROUP_WARNING``, ND-81).
_LOOKS_CARRIED_PROPS: dict[str, frozenset[str]] = {
    "caCartesianPlot": frozenset(
        {
            *(f"Style_{n}" for n in range(1, plots.MAX_CARTESIAN_CURVES + 1)),
            *(f"symbol_{n}" for n in range(1, plots.MAX_CARTESIAN_CURVES + 1)),
            "symbolResizeFactor",
            "gridColor",
            "background",
            "scaleColor",
            "foreground",
            "LegendEnabled",
            "TitleX",
            "XaxisLimits",
            "YaxisLimits",
            "XaxisScaling",
            "YaxisScaling",
            "XaxisType",
            "YAxisType",
            "numberOfXticks",
            "triggerChannel",
            "eraseChannel",
            "eraseMode",
            "countNumOrChannel",
            "plotMode",
            "XaxisSyncGroup",
        }
    ),
    "caStripPlot": frozenset(
        {
            *(f"Style_{n}" for n in range(1, plots.MAX_STRIP_CHANNELS + 1)),
            *(f"YaxisScalingMin_{n}" for n in range(1, plots.MAX_STRIP_CHANNELS + 1)),
            *(f"YaxisScalingMax_{n}" for n in range(1, plots.MAX_STRIP_CHANNELS + 1)),
            "TitleX",
            "gridColor",
            "LegendEnabled",
            "XaxisType",
            "numberOfXticks",
            "units",
            "XaxisEnabled",
        }
    ),
    "caThermo": frozenset({"scaleValueEnabled", "decayOption", "decayTime"}),
    "caCircularGauge": frozenset({"externalScale"}),
}
#: The status displays with the plots and gauges, which LOOKS_FIXTURES witness.
_STATUS_CARRIED_PROPS: dict[str, frozenset[str]] = {
    cls: _STATUS_FIDELITY_PROPS.get(cls, frozenset()) | _LOOKS_CARRIED_PROPS.get(cls, frozenset())
    for cls in _STATUS_FIDELITY_PROPS | _LOOKS_CARRIED_PROPS
}
_CARRIED_PROPS: dict[str, frozenset[str]] = {
    cls: _STATUS_CARRIED_PROPS.get(cls, frozenset())
    | _CONTROLS_CARRIED_PROPS.get(cls, frozenset())
    | _DATA_CARRIED_PROPS.get(cls, frozenset())
    for cls in _STATUS_CARRIED_PROPS | _CONTROLS_CARRIED_PROPS | _DATA_CARRIED_PROPS
}

#: The named fallback, exempt from both checks: the untranslatable calc, for a calc form that is not
#: carried (a fallback for a carried form is itself an offence, so it exempts nothing).
_FALLBACKS = (IMAGE_CALC_UNCARRIED_WARNING,)


def _pattern(template: str) -> re.Pattern[str]:
    """A message template as a whole-message regex: each ``{field}`` (``!r`` included) matches any text, a field
    named again matches the same text, and a doubled brace matches one brace, as ``str.format`` writes it."""
    parts = re.split(r"\{(\w+)(?:![rsa])?\}", template)
    regex, seen = "", set()
    for i, part in enumerate(parts):
        if i % 2 == 0:
            regex += re.escape(part.replace("{{", "{").replace("}}", "}"))
        else:
            regex += f"(?P={part})" if part in seen else f"(?P<{part}>.*?)"
            seen.add(part)
    return re.compile(regex, re.DOTALL)


_REMOVED_PATTERNS = {name: _pattern(template) for name, template in _REMOVED_WARNINGS.items()}
_LABEL_PATTERNS = {name: _pattern(template) for name, template in _REMOVED_LABELS.items()}
_FALLBACK_PATTERNS = tuple(_pattern(template) for template in _FALLBACKS)


def _carried_image_calc(match: re.Match[str], form: str) -> bool:
    """An imageCalc fallback names a form the converter carries: the calc translates today and the reason is the
    form's, not an operand's (``it reads <address>, a soft channel that is not carried``)."""
    try:
        calc = ast.literal_eval(match["calc"])
    except (ValueError, SyntaxError):
        return False
    if not isinstance(calc, str) or match["reason"].startswith("it reads "):
        return False
    python_form = calc.strip().upper().startswith("%P")
    return python_form == (form == "%P") and translate_calc(calc, formula=True) is not None


#: A ``(constant, variant)`` key counts only when its filter accepts the match (and the warning's class).
_VARIANTS = {
    # A gauge valueFormat with no defined output in caQtDM (or empty) still warns, by design.
    "indicators.UNCARRIED_WARNING": lambda m, cls: (
        not (m["prop"] == "valueFormat" and (m["effect"] == indicators.UNDEFINED_FORMAT_EFFECT or m["value"] == "''"))
    ),
    "indicators.BIT_ORDER_WARNING (caByte)": lambda m, cls: cls in (None, "caByte"),
    # A wire node names no class: the QLabel and QTextEdit texts it keeps would fit too, so only a lowered caLabel
    # counts.
    "text.RICH_TEXT_WARNING (caLabel)": lambda m, cls: cls in ("caLabel", "caLabelVertical"),
    "macros.INTERNAL_WARNING (hosted)": lambda m, cls: m["name"] in macros.HOSTED_MACROS,
    "graphics.IMAGE_CALC_UNCARRIED_WARNING (%P)": lambda m, cls: _carried_image_calc(m, "%P"),
    "graphics.IMAGE_CALC_UNCARRIED_WARNING (function)": lambda m, cls: _carried_image_calc(m, "function"),
    "builder.PLACEHOLDER_WARNING (replaceMacro)": lambda m, cls: m["cls"] == "replaceMacro",
    "builder.PLACEHOLDER_WARNING (wmSignalPropagator)": lambda m, cls: m["cls"] == "wmSignalPropagator",
    # A composed read-only text names its reason, so a variant is its own reason's; on a lowered node it
    # counts on the classes that reason was given for (the wire check passes no class and counts everywhere).
    "inputs.READ_ONLY_WARNING (TEXT_ENTRY_BASE_REASON)": lambda m, cls: cls in (None, "caTextEntry"),
    "inputs.READ_ONLY_WARNING (NUMERIC_DIGIT_CAP_REASON)": (
        lambda m, cls: cls in (None, "caNumeric", "caApplyNumeric", "caSpinbox")
    ),
    "inputs.READ_ONLY_WARNING (SLIDER_INCREMENT_REASON)": lambda m, cls: cls in (None, "caSlider"),
    "inputs.READ_ONLY_WARNING (USER_LIMITS_UNSTATED)": (
        lambda m, cls: cls in (None, "caNumeric", "caApplyNumeric", "caSpinbox", "caSlider")
    ),
    "inputs.READ_ONLY_WARNING (APPLY_HIDDEN_REASON)": lambda m, cls: cls in (None, "caApplyNumeric"),
    "buttons.READ_ONLY_WARNING (RELEASE_ONLY_REASON)": lambda m, cls: cls in (None, "caMessageButton"),
    "buttons.READ_ONLY_WARNING (NO_MESSAGE_REASON)": lambda m, cls: cls in (None, "caMessageButton"),
    "buttons.READ_ONLY_WARNING (TOGGLE_VALUES_REASON)": lambda m, cls: cls in (None, "caToggleButton"),
    **{
        f"builder.PLACEHOLDER_WARNING ({name})": lambda m, cls, name=name: m["cls"] == name
        for name in ("caTable", "caClock", "caBitnames", "caMimeDisplay", *_DATA_CLASSES)
    },
}


def _removed_warning(warning: str, cls: str | None = None) -> str | None:
    """The removed constant ``warning`` comes from, or ``None``; shared constants match by variant.

    ``indicators.UNCARRIED_WARNING`` is a bare "{prop} {value} is not carried" shape that other modules'
    constants also fit (colors.NO_CHANNEL_WARNING), so it counts only on a class the indicators module
    lowers, named by ``cls``."""
    for name, pattern in _REMOVED_PATTERNS.items():
        match = pattern.fullmatch(warning)
        if match is None:
            continue
        if name == "indicators.UNCARRIED_WARNING" and (
            match["prop"] not in _UNCARRIED_PROPS or cls not in indicators.LOWERERS
        ):
            continue
        if name.startswith("text.FONT_FAMILY_WARNING") and not _MONO_FACE.search(match["face"]):
            continue
        accepts = _VARIANTS.get(name)
        if accepts is not None and not accepts(match, cls):
            continue
        return name
    return None


def _removed_label(label: str) -> str | None:
    """The removed hover label ``label`` (a node's whole ``hoverLabel``) holds, or ``None``."""
    return next((name for name, pattern in _LABEL_PATTERNS.items() if pattern.search(label)), None)


def _is_fallback(warnings: list[str]) -> bool:
    return any(
        pattern.fullmatch(warning) and _removed_warning(warning) is None
        for pattern in _FALLBACK_PATTERNS
        for warning in warnings
    )


def _ui_font_family(widget: CaWidget) -> str | None:
    family = widget.element.find("property[@name='font']/font/family") if widget.element is not None else None
    return (family.text or "").strip() or None if family is not None else None


#: A plot's per-curve props: caQtDM reads ``Style_N``, ``symbol_N`` and a strip chart's
#: ``YaxisScalingMin_N``/``YaxisScalingMax_N`` only for a curve that exists, so on an index with no curve they are
#: dropped by design and are no carried prop lost.
_CURVE_PROP = re.compile(r"^(?:Style|symbol|YaxisScalingMin|YaxisScalingMax)_(\d+)$")


def _curveless(widget: CaWidget, prop: str) -> bool:
    """``prop`` is a per-curve prop of a plot index that has no curve (a strip chart's ``channels`` entry, a
    caCartesianPlot's non-empty ``channels_N``)."""
    match = _CURVE_PROP.match(prop)
    if match is None or widget.cls not in ("caStripPlot", "caCartesianPlot"):
        return False
    index = int(match.group(1))
    if widget.cls == "caStripPlot":
        entries = [entry.strip() for entry in str(widget.props.get("channels", "") or "").split(";")]
        return index > len([entry for entry in entries if entry])
    return not str(widget.props.get(f"channels_{index}") or "").strip(" ;")


#: caCartesianPlot's carried props in a form a named difference keeps out, by the census entry of the warning that
#: names it: a ``countNumOrChannel`` that is one macro reference (ND-79) and a negative ``XaxisSyncGroup`` (ND-80) are
#: warned and not emitted, so they are no carried prop lost.
_NAMED_FORMS: dict[tuple[str, str], str] = {
    ("caCartesianPlot", "countNumOrChannel"): "plots.COUNT_MACRO_WARNING",
    ("caCartesianPlot", "XaxisSyncGroup"): "plots.ALIGN_GROUP_WARNING",
}


def _named_form(widget: CaWidget, prop: str, warnings: list[str]) -> bool:
    """``prop`` is in a named-difference form (:data:`_NAMED_FORMS`): its node holds that difference's warning."""
    key = _NAMED_FORMS.get((widget.cls, prop))
    return key is not None and any(census.classify(warning, widget.cls) == key for warning in warnings)


def _offences(result: FileResult) -> list[str]:
    """For one converted file: each warning from :data:`_REMOVED_WARNINGS` and each hover label from
    :data:`_REMOVED_LABELS`, on a lowered node or on the wire, and each in-scope instance listing a
    :data:`_CARRIED_PROPS` property (or a caLineEdit's monospace ``font``) as dropped. A node holding a named
    fallback's warning is exempt from the warning and property checks."""
    assert result.ctx is not None and result.wire is not None, result.rel
    bad: list[str] = []
    for node in result.ctx.nodes.values():
        label = node.node_props.get("hoverLabel")
        if isinstance(label, str) and (name := _removed_label(label)):
            bad.append(f"{result.rel}: {name}: {label}")
        if _is_fallback(node.warnings):
            continue
        bad += [f"{result.rel}: {name}: {w}" for w in node.warnings if (name := _removed_warning(w, node.raw_class))]
    for node in _wire_nodes(result.wire["root"]):
        label = node.get("props", {}).get("hoverLabel")
        if isinstance(label, str) and (name := _removed_label(label)):
            bad.append(f"{result.rel} {node['id']}: {name}: {label}")
        warnings = node.get("warnings", [])
        if _is_fallback(warnings):
            continue
        bad += [f"{result.rel} {node['id']}: {name}: {w}" for w in warnings if (name := _removed_warning(w))]
    for widget in _lowered(result.ctx.screen.root):
        node = result.ctx.nodes.get(id(widget))
        if node is None or _is_fallback(node.warnings):
            continue
        lost = sorted(
            prop
            for prop in set(node.dropped_props) & _CARRIED_PROPS.get(widget.cls, frozenset())
            if not _curveless(widget, prop) and not _named_form(widget, prop, node.warnings)
        )
        if widget.cls == "caLineEdit" and "font" in node.dropped_props:
            family = _ui_font_family(widget)
            if family is None or _MONO_FACE.search(family):
                lost.append(f"font ({family or 'caQtDM monospace'})")
        if lost:
            bad.append(f"{result.rel}: {widget.cls} {widget.name!r} drops {lost}")
    return list(dict.fromkeys(bad))


def test_no_removed_warning_and_no_dropped_carried_property(sweep):
    """The corpus at the pinned commit raises none of the removed warnings and drops none of the carried
    properties."""
    bad = [offence for result in _caqtdm_results(sweep) for offence in _offences(result)]
    assert bad == [], f"{len(bad)} removed warnings or dropped carried properties:\n" + "\n".join(bad[:80])


# --------------------------------------------------------------------------
# Every widget accounted for, from the warning census (tests/caqtdm/census.py)
# --------------------------------------------------------------------------
#: A status widget: a class keyed in :data:`_STATUS_CARRIED_PROPS` (caCartesianPlot and caStripPlot included).
_STATUS_WIDGETS = frozenset(_STATUS_CARRIED_PROPS)
#: A hit on a status widget fails in these classes; it passes only as a named difference or by design.
_FAILING_KINDS = frozenset({census.WANT, census.REMOVED})


def _census_offences(result: FileResult) -> tuple[list[str], Counter[tuple[str, str]]]:
    """For one converted file: each front-end warning the census cannot classify, and each warning on a status
    widget the census classifies as a want of an IR field (or as removed); and the tally of every classified hit
    by (class, classification)."""
    assert result.ctx is not None, result.rel
    bad: list[str] = []
    tally: Counter[tuple[str, str]] = Counter()
    for widget in _lowered(result.ctx.screen.root):
        node = result.ctx.nodes.get(id(widget))
        if node is None:
            continue
        for warning in node.warnings:
            key = census.classify(warning, widget.cls)
            where = f"{result.rel}: {widget.cls} {widget.name!r}"
            if key is None:
                bad.append(f"{where}: no census entry: {warning}")
                continue
            kind = census.kind(key)
            tally[(widget.cls, kind)] += 1
            if widget.cls in _STATUS_WIDGETS and kind in _FAILING_KINDS and key not in census.OTHER_WIDGETS:
                bad.append(f"{where}: {key} is {kind} on a status widget: {warning}")
    return bad, tally


def test_every_widget_is_accounted_for(sweep):
    """Over all 66 files, every front-end warning is a census entry, and a hit on a status widget passes only
    as a named difference or by design. A want of an IR field there is carried by the
    owning module or given a named difference, never waved through here."""
    bad: list[str] = []
    tally: Counter[tuple[str, str]] = Counter()
    for result in _caqtdm_results(sweep):
        offences, counts = _census_offences(result)
        bad += offences
        tally += counts
    status: Counter[str] = Counter()
    for (cls, kind), n in tally.items():
        if cls in _STATUS_WIDGETS:
            status[kind] += n
    print(f"\ncensus hits on status widgets by classification: {dict(sorted(status.items()))}")
    assert bad == [], f"{len(bad)} offences:\n" + "\n".join(bad[:80])


def test_census_knows_every_frozen_removal():
    """Each key of the frozen removed dicts is a census entry, or names a constant the front end still references
    with another text; and each census entry marked removed is one of those keys."""
    frozen = set(_REMOVED_WARNINGS) | set(_REMOVED_LABELS)
    referenced = set(census.referenced_constants())
    missing = sorted(key for key in frozen if key not in census.CENSUS and census.base(key) not in referenced)
    extra = sorted(key for key, (kind, _) in census.CENSUS.items() if kind == census.REMOVED and key not in frozen)
    assert (missing, extra) == ([], []), f"removed keys outside the census: {missing}; census-only removals: {extra}"


def test_status_fidelity_fixture_carries_every_capability():
    """The in-repo fixture holding every status-display capability (images, shapes and vertical text, gauge bands and
    fills, thermo directions, scale formats, meter colours, the strip surround, readout formats, outlines and
    frame looks) converts cleanly and passes the same check, so the gate has a witness for each capability
    whether or not the corpus uses it."""
    result = _convert(STATUS_FIDELITY_FIXTURE, STATUS_FIDELITY_FIXTURE.name)
    assert result.error is None and result.schema_errors == [], (result.error, result.schema_errors[:3])
    assert result.source_type == SOURCE_TYPE
    assert _offences(result) == []
    classes = {widget.cls for widget in _lowered(result.ctx.screen.root)}
    assert set(_STATUS_FIDELITY_PROPS) <= classes, set(_STATUS_FIDELITY_PROPS) - classes


def test_plot_and_gauge_fixtures_carry_every_capability():
    """The plot and gauge construct files convert cleanly, drop none of the props :data:`_LOOKS_CARRIED_PROPS` freezes and give
    no status widget a want of an IR field; together they hold every class of it."""
    classes: set[str] = set()
    for path in LOOKS_FIXTURES:
        result = _convert(path, path.name)
        assert result.error is None and result.schema_errors == [], (result.error, result.schema_errors[:3])
        assert result.source_type == SOURCE_TYPE
        assert _offences(result) == []
        assert _census_offences(result)[0] == []
        classes |= {widget.cls for widget in _lowered(result.ctx.screen.root)}
    assert set(_LOOKS_CARRIED_PROPS) <= classes, set(_LOOKS_CARRIED_PROPS) - classes


_NAMED_FORMS_UI = """<?xml version="1.0" encoding="UTF-8"?>
<ui version="4.0">
 <class>Form</class>
 <widget class="QWidget" name="Form">
  <property name="geometry"><rect><x>0</x><y>0</y><width>420</width><height>440</height></rect></property>
  <widget class="caCartesianPlot" name="cart_named">
   <property name="geometry"><rect><x>10</x><y>10</y><width>400</width><height>200</height></rect></property>
   <property name="channels_1"><string>;$(P):WAVE</string></property>
   <property name="countNumOrChannel"><string>$(N)</string></property>
   <property name="XaxisSyncGroup" stdset="0"><number>-2</number></property>
  </widget>
  <widget class="caCartesianPlot" name="cart_carried">
   <property name="geometry"><rect><x>10</x><y>220</y><width>400</width><height>200</height></rect></property>
   <property name="channels_1"><string>;$(P):WAVE</string></property>
   <property name="countNumOrChannel"><string>20</string></property>
   <property name="XaxisSyncGroup" stdset="0"><number>2</number></property>
  </widget>
 </widget>
</ui>
"""


def test_a_named_difference_form_is_no_dropped_carried_prop(tmp_path):
    """A macro-only count (ND-79) and a negative XaxisSyncGroup (ND-80) are warned, not emitted: even listed as
    dropped they are no carried prop lost. The carried forms of the same props still are, when dropped."""
    path = tmp_path / "named-forms.ui"
    path.write_text(_NAMED_FORMS_UI, encoding="utf-8")
    result = _convert(path, path.name)
    assert result.error is None and result.schema_errors == [], (result.error, result.schema_errors[:3])
    assert _offences(result) == []
    nodes = {widget.name: result.ctx.nodes[id(widget)] for widget in _lowered(result.ctx.screen.root)}
    named, carried = nodes["cart_named"], nodes["cart_carried"]
    kinds = sorted(census.kind(census.classify(w, "caCartesianPlot")) for w in named.warnings)
    assert {"ND-79", "ND-80"} <= set(kinds), named.warnings
    # Mark both props dropped on both plots, as a lowering that forgot them would: only the carried forms offend.
    for node in (named, carried):
        node.dropped_props = [*node.dropped_props, "countNumOrChannel", "XaxisSyncGroup"]
    assert _offences(result) == [
        f"{path.name}: caCartesianPlot 'cart_carried' drops ['XaxisSyncGroup', 'countNumOrChannel']"
    ]


def test_control_fixtures_carry_every_capability():
    """The controls' witnesses, ``writers-write-modes.ui`` and ``tables-clock-bitnames.ui``, convert cleanly and pass the same checks:
    no removed warning or label, no carried property dropped, no writer read-only outside a write guard; together
    they hold every class of :data:`_CONTROLS_CARRIED_PROPS`, so the gate has a witness without a checkout."""
    classes: set[str] = set()
    for path in CONTROLS_FIXTURES:
        result = _convert(path, path.name)
        assert result.error is None and result.schema_errors == [], (result.error, result.schema_errors[:3])
        assert result.source_type == SOURCE_TYPE
        assert _offences(result) == []
        assert _unguarded_read_only(result) == []
        classes |= {widget.cls for widget in _lowered(result.ctx.screen.root)}
    assert set(_CONTROLS_CARRIED_PROPS) <= classes, set(_CONTROLS_CARRIED_PROPS) - classes
    # writers-write-modes' one guarded writer: the caApplyNumeric whose apply button is hidden.
    controls = _convert(CONTROLS_FIXTURES[0], CONTROLS_FIXTURES[0].name)
    read_only = sorted(w.name for w, _ in _read_only_writers(controls))
    assert read_only == ["apply_hidden"], read_only


def test_removed_warning_patterns_match_their_messages():
    """The gate's patterns catch each removed message and its variants, and leave the deferred ones alone."""
    assert _removed_warning("img: tiltAngle 30 is not carried; drawn unrotated") == "graphics.TILT_WARNING"
    strip = _REMOVED_WARNINGS["plots.STRIP_BAND_WARNING"]
    for unreadable in ("", ", so the scale text and titles cannot be read"):
        message = strip.format(widget="s", value="#000050", canvas="#ffffff", scale="#ffffff", unreadable=unreadable)
        assert _removed_warning(message) == "plots.STRIP_BAND_WARNING"
    for problem in (
        "has no IR format; the value shows in the default format",
        "prints the text 'mm' around the value; it is not shown",
    ):
        assert _removed_warning(f"e: formatString '%.3f mm' {problem}") == "text.FORMAT_STRING_WARNING"
    uncarried = _REMOVED_WARNINGS["indicators.UNCARRIED_WARNING"]
    assert _removed_warning(uncarried.format(widget="g", prop="fillMode", value="X", effect="y"), "caLinearGauge")
    # reference and gradientEnabled are carried: their frozen texts are removed, another effect is not theirs.
    for deferred in ("reference", "gradientEnabled"):
        assert _removed_warning(uncarried.format(widget="g", prop=deferred, value="3", effect="y"), "caLed") is None
    # colors.NO_CHANNEL_WARNING has the same shape on a shape; it is not the indicators constant.
    assert _removed_warning("s: colorMode Alarm is not carried; the widget has no channel", "caGraphics") is None
    family = _REMOVED_WARNINGS["text.FONT_FAMILY_WARNING (names no)"]
    assert _removed_warning(family.format(widget="e", noun="readout", face="Monospace", target="pv-label")) is not None
    assert _removed_warning(family.format(widget="e", noun="readout", face="Utopia", target="pv-label")) is None
    assert _is_fallback([IMAGE_CALC_UNCARRIED_WARNING.format(widget="i", calc="A>>2", reason="r")])
    # Host behaviour: each frozen key catches its message, and a variant leaves what is not carried alone.
    for name in ("ir_adapter.TOOLTIP_WARNING", "ir_adapter.POPUP_WARNING", "ir_adapter.INTERNAL_CHANNEL_WARNING"):
        message = _REMOVED_WARNINGS[name].format(name="w", text="Setpoint", value="popup.ui")
        assert _removed_warning(message) == name, name
    regex_default = _REMOVED_WARNINGS["macros.REGEX_DEFAULT_WARNING"].format(name="DEV", default="X")
    assert regex_default == (
        "caQtDM regex macro $(DEV{...}=X) is carried as DEV with the default; the regex is not applied to a DEV "
        "the caller passes"
    )
    assert _removed_warning(regex_default) == "macros.REGEX_DEFAULT_WARNING"
    old_internal = _REMOVED_WARNINGS["macros.INTERNAL_WARNING (does not know)"]
    assert _removed_warning(old_internal.format(name="CAQTDM_INTERNAL_HOSTNAME", what="the host name")) is not None
    for hosted in macros.HOSTED_MACROS:
        message = macros.INTERNAL_WARNING.format(name=hosted, what="a value")
        assert _removed_warning(message) == "macros.INTERNAL_WARNING (hosted)", hosted
    # A built-in with no browser meaning keeps today's warning.
    assert _removed_warning(macros.INTERNAL_WARNING.format(name="CAQTDM_INTERNAL_HOSTNAME", what="x")) is None
    for name in ("softpv.INITIAL_VALUE_WARNING", "softpv.PAGE_INIT_WARNING", "softpv.PAGE_INIT_WRITER_WARNING"):
        message = _REMOVED_WARNINGS[name].format(widget="w", value="5", address="loc://x", calc="cacalc", page="Page 2")
        assert _removed_warning(message) == name, name
    old_connection = "cacalc: caCalc receives a signal connection, which is not carried; 'x' is a local channel"
    assert _removed_warning(old_connection) == "softpv.CONNECTION_WARNING (no connection named)"
    today = softpv.CONNECTION_WARNING.format(widget="c", sender="s", signal="clicked()", slot="setValue()", key="x")
    assert _removed_warning(today) is None
    fallback = _REMOVED_WARNINGS["graphics.IMAGE_CALC_UNCARRIED_WARNING (%P)"]
    python_body = "%P/def PythonCalc(a, b, c, d):\n    return (a*b)\n/"
    carried = {
        "graphics.IMAGE_CALC_UNCARRIED_WARNING (%P)": python_body,
        "graphics.IMAGE_CALC_UNCARRIED_WARNING (function)": "SIN(A)",
    }
    for name, calc in carried.items():
        message = fallback.format(
            widget="i", calc=calc, reason="the special form %/regex/, %QRect or %P has no counterpart"
        )
        assert _removed_warning(message) == name, name
        assert not _is_fallback([message])
    # The forms that are not carried: an unlowered %P body, %/regex/, a macro, an operand that is not carried.
    for calc, reason in (
        ("%P/def PythonCalc(a, b, c, d):\n    return a + b + c\n/", "r"),
        ("%/RESET/", "r"),
        ("A<0.9*$(SPAVAL)", "r"),
        ("A>>2", "r"),
        ("SIN(A)", "it reads loc://x, a soft channel that is not carried"),
    ):
        message = fallback.format(widget="i", calc=calc, reason=reason)
        assert _removed_warning(message) is None, calc
        assert _is_fallback([message]), calc
    for cls in ("replaceMacro", "wmSignalPropagator"):
        message = f"No registry entry for {cls}; rendering placeholder"
        assert _removed_warning(message) == f"builder.PLACEHOLDER_WARNING ({cls})"
    for cls in ("caAlarmTree", "QPlainTextEdit"):
        assert _removed_warning(f"No registry entry for {cls}; rendering placeholder") is None, cls
    page = _REMOVED_LABELS["softpv.PAGE_INIT_LABEL"].format(page="Page 2", calc="cacalc", name="x", value="5")
    writer = _REMOVED_LABELS["softpv.PAGE_INIT_WRITER_LABEL"].format(page="Page 2", calc="cacalc", name="x", value="5")
    assert _removed_label(f"Read-only: something | {page}") == "softpv.PAGE_INIT_LABEL"
    assert _removed_label(writer) is not None
    assert _removed_label("No value: caQtDM computes x in caCalc c, which is not converted") is None


def test_removed_control_patterns_match_their_messages():
    """Each frozen text catches the message it froze, on its class and on the wire, and leaves alone the
    messages the converter emits today for what is not carried."""
    fields = {
        "widget": "w",
        "fmt": "octal",
        "base": "8",
        "cap": "999.99",
        "step": "0.5",
        "release": "0",
        "true": "5",
        "false": "2.5",
    }
    fields["cell"] = "w_31"
    for name, template in _REMOVED_CONTROLS.items():
        cls = name.split("(", 1)[1].rstrip(")") if name.startswith("builder.") else None
        message = template.format(**fields, cls=cls)
        assert _removed_warning(message) == name, name
    for name, cls in (
        ("buttons.READ_ONLY_WARNING (TOGGLE_VALUES_REASON)", "caToggleButton"),
        ("inputs.READ_ONLY_WARNING (SLIDER_INCREMENT_REASON)", "caSlider"),
    ):
        assert _removed_warning(_REMOVED_CONTROLS[name].format(**fields), cls) == name, name
    # Today's reasons and warnings for what is not carried are not removed ones.
    kept = [
        buttons.READ_ONLY_WARNING.format(
            widget="t", reason=buttons.TOGGLE_NUMBER_LIKE_REASON.format(true="2.5", false="0", value="2.5")
        ),
        inputs.READ_ONLY_WARNING.format(widget="a", reason=inputs.APPLY_HIDDEN_REASON),
        inputs.READ_ONLY_WARNING.format(widget="a", reason=inputs.AUTO_DIGIT_SHIFT_REASON),
        inputs.READ_ONLY_WARNING.format(widget="s", reason=inputs.SLIDER_STEP_REASON.format(step=0)),
        indicators.BIT_RANGE_WARNING.format(widget="b", cells="32", bits="32"),
        *(f"No registry entry for {cls}; rendering placeholder" for cls in sorted(PLACEHOLDER_CLASSES)),
    ]
    for message in kept:
        assert _removed_warning(message) is None, message
    for name, template in _REMOVED_CONTROLS_LABELS.items():
        label = template.format(**fields)
        assert _removed_label(f"{reasons.READ_ONLY}{label}") == name, name
        assert _removed_label(f"{reasons.UI_DISABLED}; {label}") == name, name
    today = [
        buttons.TOGGLE_NUMBER_LIKE_LABEL.format(true="2.5", false="0", value="2.5"),
        inputs.SLIDER_STEP_LABEL.format(step=0),
        inputs.APPLY_HIDDEN_LABEL,
        *(f"{reasons.NOT_CONVERTED}the Screen IR has no widget for {cls}" for cls in sorted(PLACEHOLDER_CLASSES)),
    ]
    for label in today:
        assert _removed_label(label) is None, label


# --------------------------------------------------------------------------
# A writer is read-only only for a write guard of the converter README
# --------------------------------------------------------------------------
def _bare(label: str) -> str:
    return label.removeprefix(reasons.READ_ONLY)


#: How the README cites a write caQtDM does not make either.
_AS_CAQTDM = "as in caQtDM"

#: The data widgets' write-guard reasons, each with the constant the README's "Write guards" names and what it
#: cites there: a named difference (ND), or "as in caQtDM" for a write caQtDM never makes.
_DATA_GUARD_CITATIONS: dict[str, tuple[str, str]] = {
    tables.SOFT_TABLE_REASON: ("tables.SOFT_TABLE_REASON", _AS_CAQTDM),
    tables.PLUGIN_TABLE_REASON: ("tables.PLUGIN_TABLE_REASON", _AS_CAQTDM),
    tables.PVA_TABLE_REASON: ("tables.PVA_TABLE_REASON", "ND-21"),
    tables.FILTERED_CHANNEL_REASON: ("tables.FILTERED_CHANNEL_REASON", "ND-11"),
    tables.STRING_FORMAT_REASON: ("tables.STRING_FORMAT_REASON", "ND-11"),
    tables.EDIT_TRIGGERS_REASON: ("tables.EDIT_TRIGGERS_REASON", "ND-20"),
    images.ROI_NOT_WRITTEN_REASON: ("images.ROI_NOT_WRITTEN_REASON", "ND-12"),
}
#: The same for the point camera (ND-12) and the hidden apply button, which caQtDM still writes through applyValue (ND-26).
_LOOKS_GUARD_CITATIONS: dict[str, tuple[str, str]] = {
    images.ROI_POINT_REASON: ("images.ROI_POINT_REASON", "ND-12"),
    _bare(inputs.APPLY_HIDDEN_LABEL): ("inputs.APPLY_HIDDEN_REASON", "ND-26"),
}

#: The reasons the converter README's "Write guards" list, as each node states it on hover (its label, without
#: the "Read-only: " prefix). The guards module words its reasons inline; the lowerers' come from their labels.
_WRITE_GUARD_REASONS: tuple[str, ...] = (
    # A parent's hide condition not carried; a hiding or disabling connection to it or a parent.
    "it sits in {container}, whose hide condition is not carried",
    "its hide condition is not carried",
    "it sits in {container}, whose hide condition is carried for display only",
    "its hide condition is carried for display only",
    "it receives a connection",
    "it sits in {container}, which receives a connection",
    # A QStackedWidget page other than the current one.
    "it sits on page {index} of {container}, which is not its current page {current}",
    "page {index} is not its current page {current}",
    # A computed soft channel, a non-EPICS plugin, an unresolved caFrame macro.
    "its channel {address} has an unresolved macro",
    "it writes {name}, a computed soft channel",
    "it writes {address}, a channel with the prefix '{plugin}', which CANOPY does not serve",
    # Its own Qt enabled, or a parent's, is false.
    _bare(reasons.UI_DISABLED),
    "its Qt enabled property is false",
    "it sits in {container}, whose Qt enabled property is false",
    # A caMessageButton whose disableChannel is a soft channel not carried.
    "its disableChannel {address} is a soft channel that is not carried",
    "its disableChannel {address} is carried for display only",
    # An overlay caQtDM keeps on top.
    "it lies under {overlay}, which caQtDM keeps on top {why}",
    # The writers' own guards.
    _bare(inputs.NUMERIC_DIGITS_LABEL),
    _bare(inputs.AUTO_DIGIT_SHIFT_LABEL),
    _bare(inputs.APPLY_HIDDEN_LABEL),
    _bare(buttons.TOGGLE_NUMBER_LIKE_LABEL),
    _bare(inputs.SLIDER_STEP_LABEL).replace("{step:g}", "{step}"),
    # The table and image guards (README "Write guards").
    *_DATA_GUARD_CITATIONS,
    images.ROI_POINT_REASON,
)
#: Hover reasons a read-only writer may show beside its guard: they say why a value is shown, not why it is
#: read-only.
_OTHER_REASONS: tuple[str, ...] = (
    guards.VALUE_CONNECTION_LABEL,
    softpv.NOT_COMPUTED_LABEL,
    softpv.NOT_COMPUTED_WRITER_LABEL,
)


def _alternation(templates: tuple[str, ...]) -> str:
    """The templates as one regex alternation, each field matching any text."""
    parts = []
    for template in templates:
        body = re.sub(r"\{\w+(?:![rsa])?\}", "\x00", template)
        parts.append("(?:" + ".*?".join(re.escape(piece) for piece in body.split("\x00")) + ")")
    return "|".join(parts)


_GUARD = _alternation(_WRITE_GUARD_REASONS)
_ITEM = f"(?:{re.escape(reasons.READ_ONLY)})?(?:{_GUARD})|{_alternation(_OTHER_REASONS)}"
#: A whole hover label made of guard reasons (and the value reasons above), joined as :func:`reasons.add` joins.
_GUARDED_LABEL = re.compile(f"(?:{_ITEM})(?:; (?:{_ITEM}))*", re.DOTALL)
_GUARD_ITEM = re.compile(f"(?:^|; ){re.escape(reasons.READ_ONLY)}?(?:{_GUARD})(?=; |$)", re.DOTALL)


def _guarded(label: object) -> bool:
    """True when ``label`` states only write guards (at least one) and value reasons."""
    return isinstance(label, str) and _GUARDED_LABEL.fullmatch(label) is not None and bool(_GUARD_ITEM.search(label))


def _blocked(widget: CaWidget, node) -> bool:
    """A display-first writer made read-only: a caWaveTable with a channel that is not
    ``editable``, or a caCamera or caScan2D carrying ``writesBlockedReason``. A camera or scan with no
    ``roiWriteType`` and no reason is a non-writer, checked by the ROI test instead."""
    if widget.cls == "caWaveTable":
        return bool(node.qt_props.get("channel")) and node.qt_props.get("caEditable") is not True
    return widget.cls in ("caCamera", "caScan2D") and bool(node.node_props.get("writesBlockedReason"))


def _read_only_writers(result: FileResult):
    """Each read-only node of a writer class: ``(widget, node)``, the node being the writer's own or one of a
    caByteController's bit cells; a display-first writer counts when :func:`_blocked`."""
    assert result.ctx is not None, result.rel
    for widget in _lowered(result.ctx.screen.root):
        if widget.cls not in WRITING_CLASSES | {"caScan2D"}:
            continue
        node = result.ctx.nodes.get(id(widget))
        if node is None:
            continue
        if widget.cls in _DATA_CLASSES:
            if not _is_placeholder(node) and (_blocked(widget, node) or node.node_props.get("enabled") is False):
                yield widget, node
            continue
        for item in [node, *(node.children if widget.cls == "caByteController" else [])]:
            if item.node_props.get("enabled") is False:
                yield widget, item


def _unguarded_read_only(result: FileResult) -> list[str]:
    """The read-only writers whose hover reason is not a write guard. A bit cell made read-only states its
    reason on the cell or, for the whole controller, on the controller."""
    bad = []
    for widget, item in _read_only_writers(result):
        node = result.ctx.nodes[id(widget)]
        label = item.node_props.get("hoverLabel")
        if not _guarded(label) and not (item is not node and _guarded(node.node_props.get("hoverLabel"))):
            bad.append(f"{result.rel}: {widget.cls} {widget.name!r} is read-only: {label!r}")
    return bad


def test_every_read_only_writer_is_guarded(sweep):
    """Every corpus instance of a kept writer class is writable unless a README write guard applies, so a
    writer made read-only for a new reason fails here."""
    bad = [offence for result in _caqtdm_results(sweep) for offence in _unguarded_read_only(result)]
    counts = Counter(widget.cls for result in _caqtdm_results(sweep) for widget, _ in _read_only_writers(result))
    print(f"\nread-only writers in the corpus, by class: {dict(sorted(counts.items()))}")
    assert bad == [], f"{len(bad)} writers read-only outside a write guard:\n" + "\n".join(bad[:50])


def test_write_guard_check_catches_a_reason_that_is_no_guard():
    """The check accepts each guard, alone or joined, and fails a label holding any other read-only reason."""
    one = f"{reasons.READ_ONLY}it lies under cover, which caQtDM keeps on top until its hide condition, which is not "
    one += "carried, hides it"
    assert _guarded(one)
    assert _guarded(f"{reasons.UI_DISABLED}; " + _bare(inputs.APPLY_HIDDEN_LABEL))
    assert _guarded(f"{inputs.SLIDER_STEP_LABEL.format(step=0)}")
    assert _guarded(guards.VALUE_CONNECTION_LABEL.format(sender="s") + f"; {inputs.NUMERIC_DIGITS_LABEL}")
    old_limits = f"{reasons.READ_ONLY}{_REMOVED_LOOKS_LABELS['inputs.USER_LIMITS_UNSTATED_LABEL']}"
    assert not _guarded(old_limits)
    assert not _guarded(f"{reasons.READ_ONLY}{_REMOVED_LOOKS_LABELS['inputs.APPLY_HIDDEN_LABEL']}")
    assert not _guarded(guards.VALUE_CONNECTION_LABEL.format(sender="s"))
    assert not _guarded(None)
    old = f"{reasons.READ_ONLY}{_REMOVED_CONTROLS_LABELS['inputs.SLIDER_INCREMENT_LABEL'].format(step='0.5')}"
    assert not _guarded(old)
    assert not _guarded(f"{inputs.APPLY_HIDDEN_LABEL}; caQtDM writes bit 31 as a negative 32-bit value")
    # Each table and image guard, alone and beside a value reason; a reason that is none is no guard.
    for reason in (*_DATA_GUARD_CITATIONS, *_LOOKS_GUARD_CITATIONS):
        assert _guarded(f"{reasons.READ_ONLY}{reason}"), reason
    soft = f"{reasons.READ_ONLY}{tables.SOFT_TABLE_REASON}; " + softpv.NOT_COMPUTED_WRITER_LABEL
    assert _guarded(soft)
    assert not _guarded(f"{reasons.READ_ONLY}its channel holds a string array")


# --------------------------------------------------------------------------
# Data widgets on the pinned corpus
# --------------------------------------------------------------------------
_CAMERA_EXPERT = "caQtDM_Tests/CameraExpert.ui"
#: The corpus outcome: the only two ROI writers, with the write type and channels each
#: writes (tests.ui's soft FIGX..FIGH; CameraExpert.ui's cursors under its NAME macro).
_ROI_WRITERS = {
    (_TESTS_UI, "cacamera"): ("center-size", ["loc://FIGX", "loc://FIGY", "loc://FIGW", "loc://FIGH"]),
    (_CAMERA_EXPERT, "cacamera"): (
        "upper-left-lower-right",
        ["${NAME}:CURSORX1", "${NAME}:CURSORY1", "${NAME}:CURSORX2", "${NAME}:CURSORY2"],
    ),
}
#: The non-writers: every other corpus camera and scan, none of them with a reason.
_ROI_NON_WRITERS = {
    ("caQtDM_Tests/camera.ui", "cacamera"),  # point on a four-entry list
    ("caQtDM_Tests/camera.ui", "cacamera_2"),  # centre/size in simple view
    ("caQtDM_Tests/softImage.ui", "cacamera"),
    ("caQtDM_Tests/softImage.ui", "cacamera_2"),
    (_TESTS_UI, "cacamera_2"),  # type none
    (_TESTS_UI, "cacamera_3"),  # no ROI
    (_TESTS_UI, "cascan2d"),  # a list, type unset
    (_TESTS_UI, "cascan2d_2"),  # simple view, no list
}
#: Every corpus table read-only under a converter guard, with its one reason.
_READ_ONLY_TABLES = {
    ("caQtDM_Plugins/bsread/bsreadtest.ui", "cawavetable"): tables.PLUGIN_TABLE_REASON,
    ("caQtDM_Tests/modbus.ui", "cawavetable"): tables.PLUGIN_TABLE_REASON,
    ("caQtDM_Tests/json.ui", "cawavetable"): tables.FILTERED_CHANNEL_REASON,
    ("caQtDM_Tests/multisoftpv.ui", "cawavetable"): tables.SOFT_TABLE_REASON,
    ("caQtDM_Tests/multisoftpv.ui", "cawavetable_2"): tables.SOFT_TABLE_REASON,
    ("caQtDM_Tests/multisoftpv.ui", "cawavetable_9"): tables.SOFT_TABLE_REASON,
    (_TESTS_UI, "cawavetable_9"): tables.SOFT_TABLE_REASON,
    (_TESTS_UI, "cawavetable_3"): tables.STRING_FORMAT_REASON,
    (_TESTS_UI, "cawavetable_6"): tables.STRING_FORMAT_REASON,
    (_TESTS_UI, "cawavetable_7"): tables.STRING_FORMAT_REASON,
}
_README = Path(__file__).parents[2] / "pydmconverter" / "caqtdm" / "README.md"


def _data_instances(sweep: list[FileResult]):
    """Each corpus instance of a data widget: ``(result, widget, node or None)``."""
    for result in _caqtdm_results(sweep):
        for widget in _lowered(result.ctx.screen.root):
            if widget.cls in _DATA_CLASSES:
                yield result, widget, result.ctx.nodes.get(id(widget))


def test_data_widgets_are_converted_nodes(sweep):
    """No caWaveTable, caCamera, caScan2D or caWaterfallPlot of the pinned corpus is a placeholder; each is a
    node of its IR type, here and on the wire, and the corpus holds every one of the four classes."""
    assert not set(_DATA_CLASSES) & PLACEHOLDER_CLASSES
    assert set(_DATA_CLASSES) <= IN_SCOPE_CLASSES
    bad: list[str] = []
    seen: Counter = Counter()
    for result, widget, node in _data_instances(sweep):
        seen[widget.cls] += 1
        if node is None or _is_placeholder(node):
            bad.append(f"{result.rel}: {widget.cls} {widget.name!r} is not converted")
        elif node.registry_id != _DATA_CLASSES[widget.cls]:
            bad.append(f"{result.rel}: {widget.cls} {widget.name!r} is a {node.registry_id}")
    for result in _caqtdm_results(sweep):
        for wire_node in _wire_nodes(result.wire["root"]):
            if wire_node["type"] == UNKNOWN_WIDGET_TYPE and wire_node["props"].get("originalClass") in _DATA_CLASSES:
                bad.append(f"{result.rel} {wire_node['id']}: {wire_node['props']['originalClass']} placeholder")
    print(f"\ndata widgets in the corpus: {dict(sorted(seen.items()))}")
    assert set(seen) == set(_DATA_CLASSES), set(_DATA_CLASSES) - set(seen)
    assert bad == [], "\n".join(bad)


def test_exactly_the_two_corpus_roi_writers_write(sweep):
    """tests.ui ``cacamera`` and CameraExpert.ui ``cacamera`` write ROI, each its four channels under its write
    type; every other corpus camera and scan states no ``roiWriteType`` and no reason, here and on the wire."""
    writers: dict[tuple[str, str], tuple[str, list[str]]] = {}
    images_seen: set[tuple[str, str]] = set()
    for result, widget, node in _data_instances(sweep):
        if widget.cls not in ("caCamera", "caScan2D") or node is None:
            continue
        key = (result.rel, widget.name)
        images_seen.add(key)
        if "caRoiWriteType" in node.qt_props:
            writers[key] = (node.qt_props["caRoiWriteType"], node.qt_props.get("caRoiWriteChannels"))
        elif key in _ROI_NON_WRITERS:
            assert "writesBlockedReason" not in node.node_props, (key, node.node_props["writesBlockedReason"])
    assert writers == _ROI_WRITERS
    assert images_seen == set(_ROI_WRITERS) | _ROI_NON_WRITERS
    wire_writers = [
        (result.rel, wire_node["id"])
        for result in _caqtdm_results(sweep)
        for wire_node in _wire_nodes(result.wire["root"])
        if wire_node["type"] == images.IMAGE_TYPE and wire_node["props"].get("roiWriteType") not in (None, "none")
    ]
    assert sorted(rel for rel, _ in wire_writers) == sorted(rel for rel, _ in _ROI_WRITERS), wire_writers


def test_read_only_tables_are_the_listed_ones(sweep):
    """The corpus tables read-only under a converter guard are exactly the string-format numeric tables,
    json.ui's filtered table, the soft tables and modbus.ui's and bsreadtest.ui's plugin tables, each
    under its one reason (there is no string-array guard: that rule is applied at run time); every other table
    with a channel is ``editable``."""
    found: dict[tuple[str, str], str | None] = {}
    for result, widget, node in _data_instances(sweep):
        if widget.cls != "caWaveTable" or node is None or not _blocked(widget, node):
            continue
        found[(result.rel, widget.name)] = node.node_props.get("writesBlockedReason")
    expected = {key: WRITES_BLOCKED_REASON.format(reasons=reason) for key, reason in _READ_ONLY_TABLES.items()}
    assert found == expected


def _cited_write_guards(citations: dict[str, tuple[str, str]]) -> str:
    """The README's "Write guards" section, once every constant of ``citations`` is named there with its citation."""
    text = _README.read_text(encoding="utf-8")
    section = text.split("\n## Write guards", 1)[1].split("\n## ", 1)[0]
    blocks = re.split(r"\n\s*\n|\n(?=- )", section)
    for name, citation in citations.values():
        cited = [block for block in blocks if f"`{name}`" in block]
        assert cited, f"README Write guards does not name {name}"
        assert all(re.search(rf"\b{re.escape(citation)}\b", block) for block in cited), (name, citation, cited)
    return section


def test_data_guards_are_cited_in_the_readme():
    """Each data widget's guard reason is named in the README's "Write guards" with its citation ("as in caQtDM" or its ND id), and
    the corpus list uses no reason outside them."""
    _cited_write_guards(_DATA_GUARD_CITATIONS)
    assert set(_READ_ONLY_TABLES.values()) <= set(_DATA_GUARD_CITATIONS)


def test_point_camera_and_apply_guards_are_cited_in_the_readme():
    """The point camera's reason and the hidden apply button (ApplyBySignal) are named in the
    README's "Write guards" with their named differences, ND-12 and ND-26."""
    section = _cited_write_guards(_LOOKS_GUARD_CITATIONS)
    assert "does not\n  state both `minValue` and `maxValue`" not in section


def test_removed_look_guard_labels_and_warnings_match_their_messages():
    """The frozen unstated-limits and never-writes texts catch the messages they were, and neither
    catches what the converter emits today; no caller is left that emits the unstated-limits label."""
    for name, label in _REMOVED_LOOKS_LABELS.items():
        assert _removed_label(f"{reasons.READ_ONLY}{label}") == name, name
        assert _removed_label(f"{reasons.UI_DISABLED}; {label}") == name, name
    old = {
        "inputs.READ_ONLY_WARNING (USER_LIMITS_UNSTATED)": (
            "n: user limits are selected but minValue/maxValue are not both stated; made read-only",
            "caApplyNumeric",
        ),
        "inputs.READ_ONLY_WARNING (APPLY_HIDDEN_REASON)": (
            "a: buttonVisible is false: the apply button is hidden, so caQtDM never writes; made read-only",
            "caApplyNumeric",
        ),
    }
    for name, (text, cls) in old.items():
        assert _removed_warning(text, cls) == name, name
    assert _removed_warning(inputs.READ_ONLY_WARNING.format(widget="a", reason=inputs.APPLY_HIDDEN_REASON)) is None
    assert _removed_label(inputs.APPLY_HIDDEN_LABEL) is None
    assert not hasattr(inputs, "USER_LIMITS_UNSTATED_LABEL")
    assert "never writes" not in inputs.APPLY_HIDDEN_LABEL + inputs.APPLY_HIDDEN_REASON


def test_removed_look_patterns_match_their_messages():
    """Each frozen text catches its message, caByteController's reversed range and a gauge format with
    no defined output stay warned, and the eng and no-conversion formats it now carries count as removed."""
    for name, template in _REMOVED_LOOKS.items():
        if not name.startswith("indicators."):
            continue  # the plot texts: test_removed_look_plot_patterns_match_their_messages
        message = template.format(widget="w", start=8, end=2, value=3)
        assert _removed_warning(message, "caByte" if "BIT_ORDER" in name else "caLinearGauge") == name, name
    bit_order = _REMOVED_LOOKS["indicators.BIT_ORDER_WARNING (caByte)"].format(widget="w", start=8, end=2)
    assert bit_order == indicators.BIT_ORDER_WARNING.format(widget="w", start=8, end=2)
    assert _removed_warning(bit_order, "caByteController") is None
    uncarried = _REMOVED_WARNINGS["indicators.UNCARRIED_WARNING"]
    for fmt in ("'%.2eng'", "'abc'"):
        old = uncarried.format(
            widget="g", prop="valueFormat", value=fmt, effect="the value shows in the target's default format"
        )
        assert _removed_warning(old, "caLinearGauge") == "indicators.UNCARRIED_WARNING"
    kept = uncarried.format(widget="g", prop="valueFormat", value="'%f %f'", effect=indicators.UNDEFINED_FORMAT_EFFECT)
    assert _removed_warning(kept, "caLinearGauge") is None
    empty = uncarried.format(
        widget="g", prop="valueFormat", value="''", effect="the value shows in the target's default format"
    )
    assert _removed_warning(empty, "caCircularGauge") is None


def test_removed_look_rich_text_pattern_counts_on_a_calabel_only():
    """The frozen rich-text text is caught on a caLabel, never on the QLabel and QTextEdit that keep it."""
    message = text_widgets.RICH_TEXT_WARNING.format(widget="w")
    assert message == _REMOVED_LOOKS["text.RICH_TEXT_WARNING (caLabel)"].format(widget="w")
    for cls in ("caLabel", "caLabelVertical"):
        assert _removed_warning(message, cls) == "text.RICH_TEXT_WARNING (caLabel)", cls
    for cls in ("QLabel", "QTextEdit", None):
        assert _removed_warning(message, cls) is None, cls


def test_removed_look_plot_patterns_match_their_messages():
    """Each frozen plot text catches its message, the channel-limit and axis-type texts on
    both plot classes."""
    texts = {
        "plots.STRIP_STYLE_WARNING": "s: curve 2 Style FillUnder is not carried; drawn as a line",
        "plots.STYLE_WARNING": "c: curve 1 Style Sticks is not carried; drawn as a line",
        "plots.SYMBOL_WARNING": "c: curve 1 symbol Star1 is not carried; drawn as a circle",
        "plots.LEGEND_WARNING": "c: LegendEnabled is not carried; the waveform plot has no legend",
        "plots.LOOK_WARNING": "s: TitleX '[time]' is not carried; the strip chart has no place for it",
        "plots.CANVAS_WARNING": (
            "c: the canvas colour #000000 (background) and scale colour #000000 (scaleColor) are not carried; "
            "the xy plot draws its own"
        ),
        "plots.FRAME_COLOUR_WARNING": (
            "c: foreground #ffffff (the band around the plot canvas, behind the scales and titles) is not carried; "
            "the waveform plot has no place for it"
        ),
    }
    # Some frozen texts fit another's pattern too (STYLE_WARNING's "drawn as a line" is the strip text, a frame
    # colour text fits LOOK_WARNING's shape): each must be caught as one of the removed plot warnings.
    removed = {name for name in _REMOVED_LOOKS if name.startswith("plots.")}
    for name, text in texts.items():
        assert _removed_warning(text, "caCartesianPlot") in removed, name
        assert _pattern(_REMOVED_LOOKS[name]).fullmatch(text), name
    axis = "w: Y limits from the channel are not carried; the axis autoscales"
    kind = "w: X axis type time is not carried; shown linear"
    for cls in ("caStripPlot", "caCartesianPlot", None):
        assert _removed_warning(axis, cls) == "plots.AXIS_CHANNEL_WARNING", cls
        assert _removed_warning(kind, cls) == "plots.AXIS_TYPE_WARNING", cls
    assert not hasattr(plots, "AXIS_CHANNEL_WARNING") and not hasattr(plots, "AXIS_TYPE_WARNING")


def test_removed_look_acquisition_patterns_match_their_messages():
    """Each frozen UNCARRIED_CHANNEL_WARNING variant catches the message it was, on either plot class,
    and none catches the warnings for the forms the release cannot carry."""
    old = {
        "plots.UNCARRIED_CHANNEL_WARNING (triggerChannel)": "c: triggerChannel '$(P):TRIG' is not carried "
        "(when the plot updates); dropped",
        "plots.UNCARRIED_CHANNEL_WARNING (eraseChannel)": "c: eraseChannel 'E' is not carried (clears the plot); "
        "dropped",
        "plots.UNCARRIED_CHANNEL_WARNING (countNumOrChannel)": "c: countNumOrChannel '$(NAME):WIDTH' is not carried "
        "(how many points each curve plots); dropped",
    }
    for name, text in old.items():
        assert _removed_warning(text, "caCartesianPlot") == name
    kept = (
        plots.COUNT_MACRO_WARNING.format(widget="c", value="$(N)"),
        plots.ALIGN_GROUP_WARNING.format(widget="c", value=-2),
        plots.STRIP_SYNC_GROUP_WARNING.format(widget="s", value=3),
    )
    assert all(_removed_warning(text, cls) is None for text in kept for cls in ("caCartesianPlot", "caStripPlot"))
    assert not hasattr(plots, "UNCARRIED_CHANNEL_WARNING")


def test_removed_look_input_button_patterns_match_their_messages():
    """Each frozen border and check-box text catches the message it was; the check box's font warning,
    removed since its font is carried, is frozen by its own name."""
    old = {
        "inputs.CHOICE_BORDER_WARNING": "c: bordercolor #ff0000 is not carried; the radio group has no border colour",
        "buttons.MESSAGE_BORDER_WARNING": "m: caQtDM draws a 3 px raised (outset) border in a darker shade of the "
        "background; the button draws the 1 px push-button edge every caQtDM button gets, so the raised look is "
        "not carried",
        "buttons.CHECKBOX_COLOUR_WARNING": "t: colorMode Default palette Base box (caQtDM paints the check box on "
        "it, white unless a stylesheet sets the palette) and fontSize 12 not carried; the check box node has no "
        "background or font props",
    }
    for name, text in old.items():
        assert _removed_warning(text) == name, name
    font = "t: fontSize 12 is not carried; the check box draws in the viewer's font"
    assert _removed_warning(font) == "buttons.CHECKBOX_FONT_WARNING"
    assert not hasattr(buttons, "CHECKBOX_FONT_WARNING")
    for module, name in ((inputs, "CHOICE_BORDER_WARNING"), (buttons, "MESSAGE_BORDER_WARNING")):
        assert not hasattr(module, name)
    assert not hasattr(buttons, "CHECKBOX_COLOUR_WARNING")
    assert not hasattr(buttons, "CHECKBOX_DEFAULT_PALETTE")


def test_removed_data_patterns_match_their_messages():
    """Each frozen placeholder text and label catches the message of its class, and none catches the
    placeholder that stays (caAlarmTree)."""
    for name, template in _REMOVED_DATA.items():
        cls = name.split("(", 1)[1].rstrip(")")
        assert _removed_warning(template.format(cls=cls)) == name, name
    for name, label in _REMOVED_DATA_LABELS.items():
        assert _removed_label(label) == name, name
    assert _removed_warning("No registry entry for caAlarmTree; rendering placeholder") is None
    assert _removed_label(f"{reasons.NOT_CONVERTED}the Screen IR has no widget for caAlarmTree") is None


# --------------------------------------------------------------------------
# Host behaviour: a carried Qt connection never warns, and every softpv/macro warning still emitted is gated
# or excused
# --------------------------------------------------------------------------
#: Each softpv and macro warning the converter can still emit, with why it stays (``gated:`` names the check
#: that keeps it to what is not carried). A new constant must be added here, so nothing goes unnoticed.
_STILL_EMITTED: dict[str, str] = {
    "softpv.CHANNEL_FILTER_WARNING": "an EPICS channel filter suffix has no counterpart in a channel name",
    "softpv.CONNECTION_WARNING": "gated: test_no_connection_warning_names_a_carried_connection",
    "softpv.CYCLE_WARNING": "a calc reading its own result needs a last value, which a formula channel has not",
    "softpv.DUPLICATE_WARNING": "a second caCalc of one name: caQtDM keeps the first, and so does the converter",
    "softpv.EMPTY_CALC_WARNING": "operand channels with no calc compute nothing",
    "softpv.EVENT_SIGNAL_WARNING": "an emitSignal connection of a caCalc that is not carried",
    "softpv.MISSING_OPERAND_WARNING": "a calc reading an operand that is not set, which caQtDM reads as 0",
    "softpv.NOT_COMPUTED_LABEL": "the hover of a reader of a caCalc that is not converted",
    "softpv.NOT_COMPUTED_READER_WARNING": "a reader of a caCalc that is not converted",
    "softpv.NOT_COMPUTED_WRITER_LABEL": "the hover of a writer of a caCalc that is not converted",
    "softpv.NOT_COMPUTED_WRITER_WARNING": "a writer of a caCalc that is not converted",
    "softpv.UNCARRIED_CALC_WARNING": "a calc form outside the shared grammar (%/regex/, a macro, forms not in the corpus)",
    "softpv.UPSTREAM_WARNING": "a calc reading the value of a caCalc that is not converted",
    "softpv.VECTOR_READER_LABEL": "the hover of a widget other than a soft caWaveTable or a caCartesianPlot curve reading a vector caCalc",
    "softpv.VECTOR_READER_WARNING": (
        "a widget other than a soft caWaveTable or a caCartesianPlot curve reading a vector caCalc's array ("
        "only elementChannels and a curve's yElementChannels or xElementChannels carry it)"
    ),
    "softpv.VECTOR_WARNING": "a vector caCalc whose channels list names no channel (caQtDM ignores channel..channelD)",
    "softpv.VISIBILITY_WARNING": "visibility on the not-converted placeholder",
    "macros.INTERNAL_WARNING": (
        "gated: a built-in with no browser meaning (process id, versions, DPI, desktop size, address lists, ...);"
        " the hosted ones fail as macros.INTERNAL_WARNING (hosted)"
    ),
    "macros.LITERAL_MACRO_WARNING": "a plain $(NAME) in displayed text shows as written without NAME, as in caQtDM",
    "macros.REGEX_PLAIN_WARNING": "a regex macro with no replacement value is the plain macro; nothing is lost",
    "macros.REGEX_RUNTIME_WARNING": "a regex the browser's regular expressions cannot compile stays as written",
    "ir_adapter.INTERNAL_NOT_CARRIED_WARNING": (
        "an internal:// name no genSoftPV defines, a generated or array genSoftPV value, or a field of one"
    ),
    "ir_adapter.UNRESOLVED_MACRO_WARNING": "a macro the enclosing caFrame does not define stays as text, as in caQtDM",
}
_STILL_EMITTED_MODULES = {"softpv": softpv, "macros": macros}
_NAMED_STILL_EMITTED = ("ir_adapter.INTERNAL_NOT_CARRIED_WARNING", "ir_adapter.UNRESOLVED_MACRO_WARNING")


def _module_warnings() -> dict[str, str]:
    """Every softpv and macro warning constant of today's converter, by ``module.CONSTANT``."""
    found = {
        f"{prefix}.{name}": value
        for prefix, module in _STILL_EMITTED_MODULES.items()
        for name, value in vars(module).items()
        if isinstance(value, str) and name.endswith(("_WARNING", "_LABEL"))
    }
    for key in _NAMED_STILL_EMITTED:
        found[key] = getattr(ir_adapter, key.split(".", 1)[1])
    return found


def test_every_softpv_and_macro_warning_is_gated_or_excused(sweep):
    """Each softpv/macro warning the converter still emits is listed in :data:`_STILL_EMITTED` with its reason,
    and none of them is a removed one; the corpus shows which of them it raises."""
    constants = _module_warnings()
    assert set(constants) == set(_STILL_EMITTED), set(constants) ^ set(_STILL_EMITTED)
    removed = {key for key, text in constants.items() if text in _REMOVED_WARNINGS.values()}
    # macros.INTERNAL_WARNING: its hosted variant is frozen, the rest excused. softpv.VISIBILITY_WARNING is the
    # sentence frozen as graphics.IMAGE_VISIBILITY_WARNING; on a caCalc placeholder it
    # would fail that check, and the corpus raises it nowhere.
    assert removed <= {"macros.INTERNAL_WARNING", "softpv.VISIBILITY_WARNING"}, removed
    patterns = {key: _pattern(text) for key, text in constants.items()}
    raised: Counter = Counter()
    for result in _caqtdm_results(sweep):
        for node in result.ctx.nodes.values():
            for warning in node.warnings:
                raised.update(key for key, pattern in patterns.items() if pattern.fullmatch(warning))
            label = node.node_props.get("hoverLabel")
            if isinstance(label, str):
                raised.update(
                    key for key, pattern in patterns.items() if key.endswith("_LABEL") and pattern.search(label)
                )
    print("\nsoftpv/macro warnings still raised by the corpus:")
    for key, count in sorted(raised.items()):
        print(f"  {key} {count}: {_STILL_EMITTED[key]}")


#: caQtDM classes a button-face widget lowers from (window.py's button registry types).
_BUTTON_CLASSES = frozenset({"QPushButton", "QToolButton", "caMessageButton", "caRelatedDisplay", "caShellCommand"})
_TEXT_SLOTS = frozenset({"setMacroname", "setMacrovalue"})
#: The propagator's relay of a command to its window.
_RELAYS = frozenset({"wmCloseWindow", "wmReloadWindow", "wmPrintWindow", "wmShowMaximized", "wmShowFullScreen"})
#: caQtDM value inputs a caReplaceMacro slot carries without a channel (macro_chooser.py).
_CHOOSER_VALUE_SENDERS = frozenset({"caNumeric", "caApplyNumeric", "caSpinbox", "caSlider", "caTextEntry"})
_CALC_OPERANDS = ("channel", "channelB", "channelC", "channelD")
_CONNECTION_PATTERNS = (_pattern(guards.CONNECTION_WARNING), _pattern(softpv.CONNECTION_WARNING))


def _name_of(text: str) -> str:
    return text.split("(", 1)[0].strip()


def _has_channel(widget: CaWidget) -> bool:
    text = widget.props.get("channel")
    return isinstance(text, str) and bool(text.strip())


def _carried_kinds(result: FileResult) -> set[tuple[str, str, str, str]]:
    """The (sender, signal, receiver, slot) of each connection of a kind the converter carries: a widget's signal
    into a caReplaceMacro slot (its first sender only), a button's signal into a propagator command slot, the
    propagator's relay of a command to its window, and a converted channel widget's ``valueChanged`` into an
    operand-less caCalc's ``setValue`` (when all such senders share one channel)."""
    root = result.ctx.screen.root
    widgets = {w.name: w for w in [root, *walk(root)] if w.name}
    connections = result.ctx.screen.connections
    carried: set[tuple[str, str, str, str]] = set()
    filled: set[tuple[str, str]] = set()
    follow: dict[str, set[str]] = defaultdict(set)
    for c in connections:
        sender, receiver = widgets.get(c.sender), widgets.get(c.receiver)
        signal, slot = _name_of(c.signal), _name_of(c.slot)
        if sender is None or receiver is None:
            continue
        if receiver.cls == "caCalc" and signal == "valueChanged" and slot == "setValue" and _has_channel(sender):
            follow[receiver.name].add(sender.props["channel"].strip())
    for c in connections:
        sender, receiver = widgets.get(c.sender), widgets.get(c.receiver)
        signal, slot = _name_of(c.signal), _name_of(c.slot)
        key = (c.sender, signal, c.receiver, slot)
        if sender is None or receiver is None:
            continue
        if receiver.cls == "replaceMacro" and slot in SLOT_PROPS and (c.receiver, slot) not in filled:
            line_edit = sender.cls == "QLineEdit" and slot in _TEXT_SLOTS and sender.props.get("readOnly") is not True
            if _has_channel(sender) or sender.cls in _CHOOSER_VALUE_SENDERS or line_edit:
                filled.add((c.receiver, slot))
                carried.add(key)
        elif receiver.cls == "wmSignalPropagator" and slot in window.COMMAND_ACTIONS:
            if sender.cls in _BUTTON_CLASSES and signal in {"clicked", "pressed", "released"}:
                carried.add(key)
        elif (sender.cls == "wmSignalPropagator" and signal in _RELAYS) or (
            receiver.cls == "caCalc"
            and signal == "valueChanged"
            and slot == "setValue"
            and sender.cls not in softpv.NOT_CHANNEL_SENDERS
            and _has_channel(sender)
            and not any(isinstance(receiver.props.get(p), str) and receiver.props[p].strip() for p in _CALC_OPERANDS)
            and len(follow[receiver.name]) == 1
        ):
            carried.add(key)
    return carried


def _connection_offences(result: FileResult) -> list[str]:
    """Each guards/softpv ``CONNECTION_WARNING``, on a node or on the wire, that names a carried connection."""
    carried = _carried_kinds(result)
    warnings = [w for node in result.ctx.nodes.values() for w in node.warnings]
    warnings += [w for node in _wire_nodes(result.wire["root"]) for w in node.get("warnings", [])]
    bad: list[str] = []
    for warning in dict.fromkeys(warnings):
        for pattern in _CONNECTION_PATTERNS:
            match = pattern.fullmatch(warning)
            if match is None:
                continue
            key = (match["sender"], _name_of(match["signal"]), match["widget"], _name_of(match["slot"]))
            if key in carried:
                bad.append(f"{result.rel}: {warning}")
    return bad


def test_no_connection_warning_names_a_carried_connection(sweep):
    """No ``CONNECTION_WARNING`` names a connection of a kind the converter carries (sender kind, signal, slot);
    and the corpus holds connections of each kind, so the check has something to check."""
    bad: list[str] = []
    kinds: Counter = Counter()
    for result in _caqtdm_results(sweep):
        bad += _connection_offences(result)
        for _sender, _signal, receiver, slot in _carried_kinds(result):
            kinds[slot] += 1
    assert bad == [], f"{len(bad)} warnings name a carried connection:\n" + "\n".join(bad[:50])
    print(f"\ncarried connections in the corpus, by slot: {dict(sorted(kinds.items()))}")
    assert kinds, "the corpus holds no carried connection"


def test_connection_check_catches_a_carried_connection():
    """The check reads both connection warnings: a warning naming a carried kind is an offence."""
    for pattern, template in zip(_CONNECTION_PATTERNS, (guards.CONNECTION_WARNING, softpv.CONNECTION_WARNING)):
        message = template.format(
            widget="cacalc", sender="canumeric", signal="valueChanged(double)", slot="setValue(double)", key="x"
        )
        match = pattern.fullmatch(message)
        assert match is not None and match["widget"] == "cacalc" and match["sender"] == "canumeric"
        assert _name_of(match["slot"]) == "setValue"


#: The per-form counts of the caThermo, caCircularGauge and caStripPlot properties below over the pinned corpus.
#: These were dropped without a warning, so no removed-warning check can see them; each hit must now be its field or one
#: of the by-design forms caQtDM draws nothing for.
_GAUGE_FORMS = {
    ("caThermo", "showValue true"): 17,
    ("caThermo", "showValue false"): 0,
    ("caThermo", "peakDecayTime 1.0"): 4,
    ("caThermo", "peakDecayTime 0.5"): 1,
    ("caThermo", "decay by design (horizontal)"): 1,
    ("caThermo", "decay by design (not Pipe)"): 1,
    ("caThermo", "decayTime warned"): 0,
    ("caCircularGauge", "scalePlacement outside"): 2,
    ("caCircularGauge", "scalePlacement inside"): 2,
    ("caLinearGauge", "externalScale by design"): 6,
}
#: Each field -> its caQtDM-only Qt key and the one IR type that carries it (pv-meter's showValue is valueDisplayed).
_WIRE = {
    "showValue": ("caShowValue", "pv-tank"),
    "peakDecayTime": ("caPeakDecayTime", "pv-tank"),
    "scalePlacement": ("caScalePlacement", "pv-meter"),
}


def _gauge_forms(widget: CaWidget, node) -> list[str]:
    """The forms one caThermo / caCircularGauge / caLinearGauge instance is, or why it is none of them."""
    props, qt = widget.props, node.qt_props
    forms: list[str] = []
    if widget.cls == "caThermo":
        if "scaleValueEnabled" in props:
            stated = props["scaleValueEnabled"]
            forms.append(f"showValue {str(stated).lower()}" if qt.get("caShowValue") is stated else "BAD showValue")
        if props.get("decayOption") is True:
            vertical = str(props.get("direction", "Up")).split("::")[-1] in ("Up", "Down")
            pipe = str(props.get("type", "Pipe")).split("::")[-1] == "Pipe"
            if not vertical:
                forms.append("decay by design (horizontal)" if "caPeakDecayTime" not in qt else "BAD decay")
            elif not pipe:
                forms.append("decay by design (not Pipe)" if "caPeakDecayTime" not in qt else "BAD decay")
            elif "caPeakDecayTime" in qt:
                forms.append(f"peakDecayTime {qt['caPeakDecayTime']}")
            else:
                warned = any(w.startswith(f"{widget.name}: decayTime ") for w in node.warnings)
                forms.append("decayTime warned" if warned else "BAD decay")
    elif "externalScale" in props:
        if widget.cls == "caCircularGauge":
            want = "outside" if props["externalScale"] is True else "inside"
            forms.append(f"scalePlacement {want}" if qt.get("caScalePlacement") == want else "BAD scalePlacement")
        else:
            forms.append("externalScale by design" if "caScalePlacement" not in qt else "BAD externalScale")
    return forms


def test_corpus_gauge_fields(sweep):
    """Every caThermo ``scaleValueEnabled`` / ``decayOption`` and caCircularGauge
    ``externalScale`` hit of the pinned corpus is emitted as its field (or is a by-design form), none of the three
    is a dropped property any more, and the wire carries exactly the fields the nodes carry."""
    seen: Counter = Counter()
    bad: list[str] = []
    wire_carried: Counter = Counter()
    node_carried: Counter = Counter()
    for result in _caqtdm_results(sweep):
        for widget in _lowered(result.ctx.screen.root):
            if widget.cls not in ("caThermo", "caCircularGauge", "caLinearGauge"):
                continue
            node = result.ctx.nodes.get(id(widget))
            if node is None:
                continue
            for form in _gauge_forms(widget, node):
                if form.startswith("BAD"):
                    bad.append(f"{result.rel}: {widget.cls} {widget.name!r}: {form}")
                seen[(widget.cls, form)] += 1
            dropped = {"scaleValueEnabled", "decayOption", "decayTime", "externalScale"} & set(node.dropped_props)
            if dropped:
                bad.append(f"{result.rel}: {widget.cls} {widget.name!r} drops {sorted(dropped)}")
            node_carried.update(key for key, (qt_key, _) in _WIRE.items() if qt_key in node.qt_props)
        for wire_node in _wire_nodes(result.wire["root"]):
            wire_carried.update(
                key for key, (_, ir_type) in _WIRE.items() if wire_node["type"] == ir_type and key in wire_node["props"]
            )
    print(f"\ngauge forms in the corpus: {dict(sorted(seen.items()))}")
    assert bad == [], "\n".join(bad)
    assert dict(seen) == {form: n for form, n in _GAUGE_FORMS.items() if n}
    assert wire_carried == node_carried
    # Every caCircularGauge states scalePlacement (inside unless externalScale says outside): 11 in the corpus.
    assert wire_carried == Counter({"showValue": 17, "peakDecayTime": 5, "scalePlacement": 11})


#: The per-form counts of caCartesianPlot's acquisition properties and caStripPlot's
#: XaxisEnabled / XaxisSyncGroup over the pinned corpus. Each hit must be its field, a warned form or a form caQtDM
#: draws nothing for (an eraseMode without an erase channel, a count of 0 or less, a group of 0).
#: The silent plotMode beside a count is read as stopAtCount on CameraExpert.ui ``cacartesianplot`` and
#: TST-CAQTDM-MAIN.ui ``caCartesianPlot_1``; no corpus screen holds a count of one macro reference, a negative group
#: or a caStripPlot group.
_PLOT_FORMS = {
    ("caCartesianPlot", "triggerChannel"): 2,
    ("caCartesianPlot", "eraseChannel"): 2,
    ("caCartesianPlot", "eraseMode ifNotZero"): 2,
    ("caCartesianPlot", "eraseMode ifZero"): 0,
    ("caCartesianPlot", "eraseMode by design (no erase channel)"): 1,
    ("caCartesianPlot", "count"): 2,
    ("caCartesianPlot", "count no cap"): 0,
    ("caCartesianPlot", "count macro warned"): 0,
    ("caCartesianPlot", "countChannel"): 2,
    ("caCartesianPlot", "plotMode lastCount"): 2,
    ("caCartesianPlot", "plotMode stopAtCount"): 0,
    ("caCartesianPlot", "plotMode stopAtCount (silent)"): 2,
    ("caCartesianPlot", "alignGroup"): 2,
    ("caCartesianPlot", "group warned"): 0,
    ("caCartesianPlot", "group 0"): 0,
    ("caStripPlot", "showXAxis true"): 2,
    ("caStripPlot", "showXAxis false"): 1,
    ("caStripPlot", "group warned"): 0,
    ("caStripPlot", "group 0"): 0,
}
#: Each field -> its caQtDM-only Qt key and the IR type that carries it.
_PLOT_WIRE = {
    "triggerChannel": ("caTriggerChannel", "xy-plot"),
    "eraseChannel": ("caEraseChannel", "xy-plot"),
    "eraseMode": ("caEraseMode", "xy-plot"),
    "count": ("caCount", "xy-plot"),
    "countChannel": ("caCountChannel", "xy-plot"),
    "plotMode": ("caPlotMode", "xy-plot"),
    "alignGroup": ("caAlignGroup", "xy-plot"),
    "showXAxis": ("caShowXAxis", "strip-chart"),
}
_PLOT_PROPS = {
    "caCartesianPlot": {
        "triggerChannel",
        "eraseChannel",
        "eraseMode",
        "countNumOrChannel",
        "plotMode",
        "XaxisSyncGroup",
    },
    "caStripPlot": {"XaxisEnabled", "XaxisSyncGroup"},
}
_ENUM_VALUE = {
    "ifnotzero": "ifNotZero",
    "ifzero": "ifZero",
    "PlotNPointsAndStop": "stopAtCount",
    "PlotLastNPoints": "lastCount",
}


def _warned(node, widget: CaWidget, prop: str) -> bool:
    return any(w.startswith(f"{widget.name}: {prop} ") for w in node.warnings)


def _plot_forms(widget: CaWidget, node) -> list[str]:
    """The forms one caCartesianPlot / caStripPlot instance is, ``BAD ...`` when its field or warning is missing."""
    props, qt = widget.props, node.qt_props
    forms: list[str] = []

    def check(ok: bool, form: str) -> None:
        forms.append(form if ok else f"BAD {form}")

    def blank(key: str) -> bool:
        return not str(props.get(key) or "").strip()

    def enum(key: str) -> str | None:
        return _ENUM_VALUE.get(str(props[key]).split("::")[-1]) if key in props else None

    if widget.cls == "caStripPlot":
        if "XaxisEnabled" in props:
            check(qt.get("caShowXAxis") is props["XaxisEnabled"], f"showXAxis {str(props['XaxisEnabled']).lower()}")
        if "XaxisSyncGroup" in props:
            group = int(props["XaxisSyncGroup"])
            check(_warned(node, widget, "XaxisSyncGroup") is (group != 0), "group warned" if group else "group 0")
        return forms
    for key, qt_key in (("triggerChannel", "caTriggerChannel"), ("eraseChannel", "caEraseChannel")):
        if not blank(key):
            check(bool(qt.get(qt_key)), key)
    if "eraseMode" in props:
        if blank("eraseChannel"):
            check("caEraseMode" not in qt, "eraseMode by design (no erase channel)")
        else:
            check(qt.get("caEraseMode") == enum("eraseMode"), f"eraseMode {enum('eraseMode')}")
    counted = False
    if not blank("countNumOrChannel"):
        text = str(props["countNumOrChannel"])
        if re.fullmatch(r"\s*[+-]?\d+\s*", text):
            if int(text) >= 1:
                counted = True
                check(qt.get("caCount") == int(text), "count")
            else:
                check(not {"caCount", "caCountChannel"} & set(qt), "count no cap")
        elif re.fullmatch(r"\s*\$(\([^()$]*\)|\{[^{}$]*\})\s*", text):
            check(_warned(node, widget, "countNumOrChannel") and "caCountChannel" not in qt, "count macro warned")
        else:
            counted = True
            check(bool(qt.get("caCountChannel")), "countChannel")
    if enum("plotMode") is not None:
        check(qt.get("caPlotMode") == enum("plotMode"), f"plotMode {enum('plotMode')}")
    elif counted:
        check(qt.get("caPlotMode") == "stopAtCount", "plotMode stopAtCount (silent)")
    if "XaxisSyncGroup" in props:
        group = int(props["XaxisSyncGroup"])
        if group >= 1:
            check(qt.get("caAlignGroup") == group, "alignGroup")
        elif group < 0:
            check(_warned(node, widget, "XaxisSyncGroup") and "caAlignGroup" not in qt, "group warned")
        else:
            check("caAlignGroup" not in qt, "group 0")
    return forms


def test_corpus_plot_fields(sweep):
    """Every caCartesianPlot ``triggerChannel``, ``eraseChannel``, ``eraseMode``,
    ``countNumOrChannel``, ``plotMode`` and ``XaxisSyncGroup`` and every caStripPlot ``XaxisEnabled`` and
    ``XaxisSyncGroup`` hit of the pinned corpus is emitted as its field or warned by name (or is a form caQtDM draws
    nothing for), none is a dropped property any more, and the wire carries exactly the fields the nodes carry."""
    seen: Counter = Counter()
    bad: list[str] = []
    silent_mode: list[str] = []
    wire_carried: Counter = Counter()
    node_carried: Counter = Counter()
    for result in _caqtdm_results(sweep):
        for widget in _lowered(result.ctx.screen.root):
            if widget.cls not in _PLOT_PROPS:
                continue
            node = result.ctx.nodes.get(id(widget))
            if node is None:
                continue
            for form in _plot_forms(widget, node):
                if form.startswith("BAD"):
                    bad.append(f"{result.rel}: {widget.cls} {widget.name!r}: {form}")
                if form == "plotMode stopAtCount (silent)":
                    silent_mode.append(f"{result.rel}: {widget.name}")
                seen[(widget.cls, form)] += 1
            dropped = _PLOT_PROPS[widget.cls] & set(node.dropped_props)
            if dropped:
                bad.append(f"{result.rel}: {widget.cls} {widget.name!r} drops {sorted(dropped)}")
            node_carried.update(key for key, (qt_key, _) in _PLOT_WIRE.items() if qt_key in node.qt_props)
        for wire_node in _wire_nodes(result.wire["root"]):
            wire_carried.update(
                key
                for key, (_, ir_type) in _PLOT_WIRE.items()
                if wire_node["type"] == ir_type and key in wire_node["props"]
            )
    print(f"\nplot forms in the corpus: {dict(sorted(seen.items()))}")
    print(f"silent plotMode read as stopAtCount: {silent_mode}")
    print(f"carried: {dict(sorted(node_carried.items()))}")
    assert bad == [], "\n".join(bad)
    assert dict(seen) == {form: n for form, n in _PLOT_FORMS.items() if n}
    assert wire_carried == node_carried
    assert wire_carried == Counter(
        {
            "triggerChannel": 2,
            "eraseChannel": 2,
            "eraseMode": 2,
            "count": 2,
            "countChannel": 2,
            "plotMode": 4,
            "alignGroup": 2,
            "showXAxis": 3,
        }
    )
