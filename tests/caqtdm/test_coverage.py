"""Completeness of the caQtDM test set: as the front-end grows, nothing goes untested.

This is structural coverage, not line coverage. It asserts that

- every class of ``IN_SCOPE_CLASSES`` occurs in some fixture whose golden converts it to a
  non-placeholder node (``caCalc``: a fixture where a caCalc with its own area shows a readout);
- the union of every family's ``LOWERERS`` keys is exactly ``IN_SCOPE_CLASSES``;
- ``PLACEHOLDER_CLASSES`` and ``IN_SCOPE_CLASSES`` are disjoint subsets of ``CAQTDM_CLASSES``;
- every class of ``WRITING_CLASSES`` has a test of what it writes in ``test_inputs.py``,
  ``test_buttons.py``, ``test_tables.py`` or ``test_images.py``, and appears in a test of
  ``test_guards.py``;
- each requirement 1 to 11 of ``tests/caqtdm/conftest.py`` is claimed by at least one test.

Convention: claims are pytest markers registered in ``tests/caqtdm/conftest.py`` and placed on
the test function itself (not on a ``pytest.param``):

- ``@pytest.mark.requirement(n, ...)`` -- the test asserts the outcome of requirement ``n``;
- ``@pytest.mark.writes(cls, ...)`` -- the test asserts what ``cls`` writes (value or range);
- ``@pytest.mark.guards(cls, ...)`` -- the test shows ``cls`` made read-only per requirement 8.

A gap found here is closed in the owning module's test file (and its source, when the behaviour
is missing), never by weakening this module.
"""

from __future__ import annotations

import importlib
import json
from collections import Counter
from pathlib import Path

import pytest

from pydmconverter.caqtdm import ir_adapter
from pydmconverter.caqtdm.classes import (
    CAQTDM_CLASSES,
    IN_SCOPE_CLASSES,
    PLACEHOLDER_CLASSES,
    QT_INPUT_CLASSES,
    WRITING_CLASSES,
)
from pydmconverter.caqtdm.parser import CaWidget, parse_caqtdm_ui
from pydmconverter.caqtdm.widgets.text import QT_TEXT_CLASSES
from tests.caqtdm.test_ir_adapter import FIXTURE_NAMES, FIXTURES

HERE = Path(__file__).parent
_TEST_MODULES = sorted(p.stem for p in HERE.glob("test_*.py") if p.stem != "test_coverage")
_REQUIREMENTS = range(1, 12)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def _walk_widgets(widget: CaWidget):
    yield widget
    for child in widget.children:
        yield from _walk_widgets(child)


def _walk_nodes(node: dict):
    yield node
    for child in node.get("children", []):
        yield from _walk_nodes(child)


def _marks(func) -> list:
    return list(getattr(func, "pytestmark", []))


def _claims() -> dict[str, list[tuple[str, str, tuple]]]:
    """``marker name -> [(module, test, args)]`` over every caQtDM test module."""
    claims: dict[str, list[tuple[str, str, tuple]]] = {"requirement": [], "writes": [], "guards": []}
    for stem in _TEST_MODULES:
        module = importlib.import_module(f"tests.caqtdm.{stem}")
        module_marks = getattr(module, "pytestmark", [])
        module_marks = module_marks if isinstance(module_marks, list) else [module_marks]
        for name, func in vars(module).items():
            if not (name.startswith("test_") and callable(func)):
                continue
            for mark in module_marks + _marks(func):
                if mark.name in claims:
                    claims[mark.name].append((stem, name, tuple(mark.args)))
    return claims


@pytest.fixture(scope="module")
def claims():
    return _claims()


def _non_placeholder_classes() -> set[str]:
    """Classes some fixture's golden converts to at least one non-placeholder node."""
    found: set[str] = set()
    for name in FIXTURE_NAMES:
        golden = FIXTURES / f"{name}.screen.json"
        if not golden.exists():
            continue
        widgets = list(_walk_widgets(parse_caqtdm_ui(FIXTURES / f"{name}.ui").root))
        nodes = list(_walk_nodes(json.loads(golden.read_text(encoding="utf-8"))["root"]))
        in_source = Counter(w.cls for w in widgets)
        placeholders = Counter(n.get("props", {}).get("originalClass") for n in nodes if n["type"] == "unknown-widget")
        for cls, count in in_source.items():
            if cls != "caCalc" and count > placeholders[cls]:
                found.add(cls)
        # caCalc counts only as its readout: a caCalc with an area matched by a node at its geometry.
        geometries = {
            (g["x"], g["y"], g["width"], g["height"])
            for n in nodes
            if n["type"] != "unknown-widget" and (g := n.get("geometry"))
        }
        for w in widgets:
            if w.cls == "caCalc" and w.geometry and w.geometry[2] > 0 and w.geometry[3] > 0:
                if tuple(w.geometry) in geometries:
                    found.add("caCalc")
    return found


# --------------------------------------------------------------------------
# Class sets
# --------------------------------------------------------------------------
def test_placeholder_and_in_scope_are_disjoint_subsets_of_all_classes():
    assert PLACEHOLDER_CLASSES <= CAQTDM_CLASSES
    assert IN_SCOPE_CLASSES <= CAQTDM_CLASSES
    assert not PLACEHOLDER_CLASSES & IN_SCOPE_CLASSES
    assert WRITING_CLASSES <= IN_SCOPE_CLASSES


def test_lowerers_union_is_exactly_the_in_scope_classes():
    keys = [cls for family in ir_adapter._FAMILIES for cls in family.LOWERERS]
    assert len(keys) == len(set(keys)), "a class is lowered by two families"
    # Plain Qt classes the caQtDM path lowers itself (text and inputs).
    assert set(keys) == IN_SCOPE_CLASSES | QT_INPUT_CLASSES | QT_TEXT_CLASSES


def test_every_in_scope_class_has_a_non_placeholder_golden_node():
    missing = IN_SCOPE_CLASSES - _non_placeholder_classes()
    assert not missing, f"no golden shows these classes converted: {sorted(missing)}"


def test_placeholder_classes_never_count_as_converted():
    # The golden check itself: an out-of-scope class only ever becomes a placeholder.
    assert not _non_placeholder_classes() & PLACEHOLDER_CLASSES


# --------------------------------------------------------------------------
# Writing classes
# --------------------------------------------------------------------------
def test_marker_convention_is_in_use(claims):
    # Guards the collector: an empty claim list would make every check below pass vacuously.
    assert claims["requirement"] and claims["writes"] and claims["guards"]


# The test modules whose @pytest.mark.writes claims count: the input and button writers, the caWaveTable
# (test_tables) and the caCamera ROI writer (test_images).
WRITES_STEMS = frozenset({"test_inputs", "test_buttons", "test_tables", "test_images"})


@pytest.mark.parametrize("cls", sorted(WRITING_CLASSES))
def test_every_writing_class_has_a_writes_test(claims, cls):
    owners = [(stem, test) for stem, test, args in claims["writes"] if cls in args and stem in WRITES_STEMS]
    assert owners, f"{cls}: no @pytest.mark.writes test in any of {sorted(WRITES_STEMS)}"


@pytest.mark.parametrize("cls", sorted(WRITING_CLASSES))
def test_every_writing_class_has_a_guards_test(claims, cls):
    owners = [(stem, test) for stem, test, args in claims["guards"] if cls in args and stem == "test_guards"]
    assert owners, f"{cls}: no @pytest.mark.guards test in test_guards.py"


def test_writes_and_guards_markers_name_only_writing_classes(claims):
    named = {cls for kind in ("writes", "guards") for _, _, args in claims[kind] for cls in args}
    assert named <= WRITING_CLASSES, sorted(named - WRITING_CLASSES)


# --------------------------------------------------------------------------
# Requirements
# --------------------------------------------------------------------------
@pytest.mark.parametrize("number", _REQUIREMENTS)
def test_every_requirement_is_claimed(claims, number):
    owners = [(stem, test) for stem, test, args in claims["requirement"] if number in args]
    assert owners, f"requirement {number}: no @pytest.mark.requirement({number}) test"


def test_requirement_markers_name_only_requirements_1_to_11(claims):
    named = {n for _, _, args in claims["requirement"] for n in args}
    assert named <= set(_REQUIREMENTS), sorted(named - set(_REQUIREMENTS))
