"""Golden harness for the caQtDM ``.ui`` -> Screen IR orchestrator.

Every ``tests/caqtdm/fixtures/<family>-<construct>.ui`` is a hand-written, one-construct
display; ``<family>`` is the widget family or test module it belongs to (``text``, ``inputs``,
...). Its golden ``<family>-<construct>.screen.json`` is the committed output of
:func:`caqtdm_file_to_ir`. Each golden test asserts byte-identical output across two runs
and equality with the golden; each schema test asserts a clean ``validate_screen_json``.

Regenerate a family's fixtures after an
intended output change with::

    .venv/bin/python -c "from tests.caqtdm.test_ir_adapter import regenerate; regenerate('harness')"

``-k <family>`` selects one family's fixtures. ``-k`` matches substrings, so
:func:`test_family_prefix_selects_by_name_start` keeps every fixture name free of the other
families' prefixes; that makes ``-k <family>`` select exactly the names starting with it.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.edm.ir_adapter import edm_file_to_ir
from pydmconverter.ir.emit import to_json, to_wire_dict
from pydmconverter.ir.registry import VendoredRegistry
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.ui.ir_adapter import ui_file_to_ir

FIXTURES = Path(__file__).parent / "fixtures"
FIXTURE_NAMES = sorted(p.stem for p in FIXTURES.glob("*.ui"))
_NAME = re.compile(r"^[a-z0-9]+-[a-z0-9-]+$")


def _family(name: str) -> str:
    return name.split("-", 1)[0]


def _convert(name: str):
    return caqtdm_file_to_ir(FIXTURES / f"{name}.ui")


def regenerate(prefix: str) -> list[str]:
    """Rewrite the goldens of the fixtures named ``<prefix>-*`` (LF line endings).

    Only names starting with ``prefix`` followed by ``-`` are touched, so ``regenerate("text")``
    never rewrites a ``textual-*`` golden. Returns the regenerated names; raises ``ValueError``
    when no fixture has that prefix, so a mistyped prefix does not pass silently.
    """
    names = [name for name in FIXTURE_NAMES if name.startswith(f"{prefix}-")]
    if not prefix or not names:
        raise ValueError(f"no fixture named {prefix!r}-* in {FIXTURES}")
    for name in names:
        golden = FIXTURES / f"{name}.screen.json"
        golden.write_text(to_json(_convert(name)), encoding="utf-8", newline="")
    return names


# --------------------------------------------------------------------------
# Fixture set
# --------------------------------------------------------------------------
def test_fixture_set_is_present():
    assert "harness-placeholder" in FIXTURE_NAMES


def test_fixture_names_follow_the_contract():
    """Every fixture is ``<family>-<construct>.ui`` and no golden is orphaned."""
    bad = [name for name in FIXTURE_NAMES if not _NAME.match(name)]
    assert bad == [], f"fixture names must be <family>-<construct> in lowercase: {bad}"
    orphans = sorted(
        p.name for p in FIXTURES.glob("*.screen.json") if p.name.removesuffix(".screen.json") not in FIXTURE_NAMES
    )
    assert orphans == [], f"goldens without a fixture: {orphans}"


def test_family_prefix_selects_by_name_start():
    """No fixture name contains another family's prefix, so ``-k <family>`` is a start match."""
    families = {_family(name) for name in FIXTURE_NAMES}
    clashes = [(name, other) for name in FIXTURE_NAMES for other in sorted(families - {_family(name)}) if other in name]
    assert clashes == [], f"fixture names containing another family's prefix (rename them): {clashes}"


# --------------------------------------------------------------------------
# Goldens
# --------------------------------------------------------------------------
@pytest.mark.parametrize("name", FIXTURE_NAMES)
def test_golden(name):
    first = to_json(_convert(name))
    second = to_json(_convert(name))
    assert first == second, "conversion is not byte-stable across runs"
    golden = FIXTURES / f"{name}.screen.json"
    assert golden.is_file(), f"missing golden {golden.name}; run regenerate({_family(name)!r})"
    assert first == golden.read_text(encoding="utf-8")


@pytest.mark.parametrize("name", FIXTURE_NAMES)
def test_schema_valid(name):
    assert validate_screen_json(to_wire_dict(_convert(name))) == []


# --------------------------------------------------------------------------
# Regenerate()
# --------------------------------------------------------------------------
def test_regenerate_touches_only_its_prefix(tmp_path, monkeypatch):
    """``regenerate(prefix)`` rewrites ``<prefix>-*`` goldens only — a start match, not a substring."""
    import tests.caqtdm.test_ir_adapter as harness

    source = (FIXTURES / "harness-placeholder.ui").read_bytes()
    for stem in ("alpha-one", "alpha-two", "alphabet-one", "beta-alpha"):
        (tmp_path / f"{stem}.ui").write_bytes(source)
    monkeypatch.setattr(harness, "FIXTURES", tmp_path)
    monkeypatch.setattr(harness, "FIXTURE_NAMES", sorted(p.stem for p in tmp_path.glob("*.ui")))

    assert harness.regenerate("alpha") == ["alpha-one", "alpha-two"]
    written = sorted(p.name for p in tmp_path.glob("*.screen.json"))
    assert written == ["alpha-one.screen.json", "alpha-two.screen.json"]
    golden = (tmp_path / "alpha-one.screen.json").read_bytes()
    assert b"\r\n" not in golden
    assert golden.decode("utf-8") == to_json(caqtdm_file_to_ir(tmp_path / "alpha-one.ui"))


@pytest.mark.parametrize("prefix", ["", "nosuch"])
def test_regenerate_rejects_an_unknown_prefix(prefix):
    with pytest.raises(ValueError):
        regenerate(prefix)


# --------------------------------------------------------------------------
# Frames carry only what the pinned spec's frame.json declares
# --------------------------------------------------------------------------
_SPEC_FRAME_SHAPES = {"box", "panel", "styled-panel", "win-panel", "horizontal-line", "vertical-line", "no-frame"}
_SPEC_FRAME_PROPS = {"shape", "shadow", "lineWidth", "midLineWidth", "lineColor", "backgroundColor"}
# The spec's common props a caQtDM node may carry on any type: a frame (a caFrame) reading a visibility
# channel shows it on hover, as caQtDM does.
_SPEC_FRAME_PROPS |= {"hoverShowsChannels", "hoverText", "hoverDisplay"}


def _wire_nodes(node: dict):
    yield node
    for child in node.get("children", []):
        yield from _wire_nodes(child)


@pytest.mark.parametrize("name", FIXTURE_NAMES)
def test_no_frame_carries_an_undeclared_shape_or_prop(name):
    """The vendored spec's ``frame.json`` (1.1.0) declares ``shape``, ``shadow``,
    ``lineWidth``, ``midLineWidth``, ``lineColor`` and ``backgroundColor``, and the shapes box | panel |
    styled-panel | win-panel | horizontal-line | vertical-line | no-frame; Qt's ``h-line``/``v-line`` names
    or any other prop are not emitted."""
    for node in _wire_nodes(to_wire_dict(_convert(name))["root"]):
        if node["type"] == "frame":
            assert node["props"].get("shape") in _SPEC_FRAME_SHAPES, node["id"]
            assert set(node["props"]) <= _SPEC_FRAME_PROPS, node["id"]


def _corpus_tests_ui() -> Path | None:
    import os

    path = Path(os.environ.get("CAQTDM_REPO", "")) / "caQtDM_Tests" / "tests.ui"
    return path if path.is_file() else None


@pytest.mark.skipif(_corpus_tests_ui() is None, reason="caQtDM checkout (CAQTDM_REPO) not available")
def test_tests_ui_include_10_is_opaque_wheat():
    """On the real ``tests`` conversion: caInclude_10 (tests.ui L2531-2533, autoFillBackground,
    on the wheat tab page) has a ``#f5deb3`` frame background beneath its area as its first child, and
    no frame anywhere carries an undeclared prop."""
    wire = to_wire_dict(caqtdm_file_to_ir(_corpus_tests_ui()))
    nodes = list(_wire_nodes(wire["root"]))
    include = next(n for n in nodes if any(re.match(r"caInclude_10\b", w) for w in n.get("warnings", [])))
    fill = include["children"][0]
    assert fill["type"] == "frame"
    assert fill["props"]["backgroundColor"].lower().startswith("#f5deb3")
    f, r = include["geometry"], fill["geometry"]
    assert f["x"] <= r["x"] and f["y"] <= r["y"]
    assert r["x"] + r["width"] <= f["x"] + f["width"] and r["width"] >= f["width"] - 4
    for node in nodes:
        if node["type"] == "frame":
            assert set(node["props"]) <= _SPEC_FRAME_PROPS and node["props"]["shape"] in _SPEC_FRAME_SHAPES


# --------------------------------------------------------------------------
# Pages and write safety: what the rendered check drives in the pages-* / writers-* fixtures
# --------------------------------------------------------------------------
def _by_type(name: str) -> tuple[dict, dict[str, list[dict]]]:
    wire = to_wire_dict(_convert(name))
    found: dict[str, list[dict]] = {}
    for node in _wire_nodes(wire["root"]):
        found.setdefault(node["type"], []).append(node)
    return wire, found


def test_double_tab_by_row_and_column_is_row_major():
    _, nodes = _by_type("pages-double-row-column")
    (grid,) = nodes["tabs"]
    # Both item lists: the two bars, column c titled by page (0, c) and row r by rowTitles[r].
    assert grid["props"]["pageGrid"] == {"columns": 2, "rowBar": True, "rowTitles": ["Top", "Bottom"]}
    assert grid["props"]["tabs"] == ["Left", "Right", "Bottom", "Bottom / Right"]
    assert not any("first row" in w for w in grid.get("warnings", []))
    assert all(page["geometry"]["x"] > 0 for page in grid["children"])
    labels = [page["children"][0]["props"]["text"] for page in grid["children"]]
    assert labels == ["Top left", "Top right", "Bottom left", "Bottom right"]
    row, column = nodes["pv-radio-group"]
    assert row["props"]["selectsPage"] == {"target": grid["id"], "axis": "row"}
    assert column["props"]["selectsPage"] == {"target": grid["id"], "axis": "column"}


def test_guarded_senders_keep_their_page_switch():
    _, nodes = _by_type("pages-guarded-sender")
    (tabs,) = nodes["tabs"]
    guarded, computed = nodes["pv-button"]
    assert guarded["props"]["selectsPage"] == {"target": tabs["id"], "page": 1}
    assert [rule["name"] for rule in guarded["rules"]] == ["disableChannel"]
    assert "enabled" not in guarded["props"] and "writesBlockedReason" not in guarded["props"]
    assert computed["props"]["selectsPage"] == {"target": tabs["id"], "page": 0}
    assert computed["props"]["writesBlockedReason"].startswith("Writes blocked: ")
    assert "enabled" not in computed["props"]


def test_computed_calc_switches_the_stack_through_a_formula():
    wire, nodes = _by_type("pages-calc-stack")
    (stack,) = nodes["tabs"]
    page_channel = stack["props"]["pageChannel"]
    assert page_channel["channel"].removeprefix("formula://") in {f["name"] for f in wire["formulas"]}
    assert page_channel["trigger"] == "change"
    assert {f["name"]: f["bindings"] for f in wire["formulas"]}[page_channel["channel"][10:]] == {"0": "TEST:CALC:A"}


def test_write_denied_senders_all_target_one_tab_widget():
    _, nodes = _by_type("pages-write-denied")
    (tabs,) = nodes["tabs"]
    senders = nodes["pv-enum-combobox"] + nodes["pv-button"] + nodes["pv-radio-group"]
    assert sorted(node["props"]["pv"] for node in senders) == [
        "TEST:DENIED:BTN",
        "TEST:DENIED:MENU",
        "TEST:DENIED:MENU",
        "TEST:UNKNOWN:BTN",
        "TEST:UNKNOWN:MENU",
    ]
    for node in senders:
        assert node["props"]["selectsPage"]["target"] == tabs["id"]
        assert "enabled" not in node["props"] and "writesBlockedReason" not in node["props"]


@pytest.mark.parametrize(
    ("name", "kind", "expected"),
    [
        (
            "writers-slider-mixed",
            "pv-slider",
            {"min": -10.0, "max": 10.0, "minSource": "stated", "maxSource": "channel"},
        ),
        ("writers-entry-channel", "pv-text-input", {"limitsFromPV": True}),
        ("writers-menu-mask", "pv-enum-combobox", {"offeredStatesChannel": "TEST:WRITERS:MASK"}),
    ],
)
def test_writer_fields_leave_the_writer_writable(name, kind, expected):
    _, nodes = _by_type(name)
    (node,) = nodes[kind]
    assert {key: node["props"].get(key) for key in expected} == expected
    assert "enabled" not in node["props"] and "writesBlockedReason" not in node["props"]


# --------------------------------------------------------------------------
# The data-widget registry entries
# --------------------------------------------------------------------------
_DATA_WIDGETS = frozenset({"waveform-table", "live-image", "waterfall-plot"})


class _WithoutDataWidgets:
    """The bundled registry with the three data-widget entries hidden: the conversion without them."""

    def __init__(self) -> None:
        self._real = VendoredRegistry()

    def by_id(self, widget_id: str):
        return None if widget_id in _DATA_WIDGETS else self._real.by_id(widget_id)

    def by_qt_class(self, qt_class: str):
        definition = self._real.by_qt_class(qt_class)
        return None if definition is not None and definition.id in _DATA_WIDGETS else definition


def _geometry() -> str:
    return '<property name="geometry"><rect><x>10</x><y>10</y><width>200</width><height>100</height></rect></property>'


def _waveform_table_ui(tmp_path: Path, form_class: str) -> Path:
    path = tmp_path / f"{form_class}.ui"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="{form_class}" name="Form">'
        '<property name="geometry"><rect><x>0</x><y>0</y><width>400</width><height>300</height></rect></property>'
        f'<widget class="PyDMWaveformTable" name="table">{_geometry()}'
        '<property name="channel" stdset="0"><string>ca://SR:wave</string></property></widget>'
        "</widget>\n</ui>\n",
        encoding="utf-8",
    )
    return path


def _types(node: dict) -> set[str]:
    return {node["type"]} | {t for child in node.get("children", []) for t in _types(child)}


def test_registry_entries_map_no_qt_class():
    """The three entries carry ``id`` and ``qtPropMap`` only, so no EDM/PyDM Qt class resolves to them."""
    registry = VendoredRegistry()
    for widget_id in sorted(_DATA_WIDGETS):
        definition = registry.by_id(widget_id)
        assert definition is not None and definition.qt_class is None
    assert registry.by_qt_class("PyDMWaveformTable") is None


def test_pydm_waveform_table_conversion_is_unchanged(tmp_path):
    path = _waveform_table_ui(tmp_path, "QWidget")
    after = to_json(ui_file_to_ir(path))
    assert after == to_json(ui_file_to_ir(path, registry=_WithoutDataWidgets()))
    assert "waveform-table" not in _types(to_wire_dict(ui_file_to_ir(path))["root"])


def test_delegated_pydm_waveform_table_in_a_caqtdm_screen_is_unchanged(tmp_path):
    """A PyDMWaveformTable in a caQtDM ``.ui`` is delegated; ``_WRITER_TYPES``'s waveform-table never guards it."""
    path = _waveform_table_ui(tmp_path, "QWidget")
    after = to_json(caqtdm_file_to_ir(path))
    assert after == to_json(caqtdm_file_to_ir(path, registry=_WithoutDataWidgets()))
    assert "waveform-table" not in after


def test_edm_coefficient_table_conversion_is_unchanged(tmp_path):
    """EDM's activeCoefTableClass becomes a PyDMWaveformTable (edm/converter_helpers.py); its IR is unchanged."""
    edl = tmp_path / "coef.edl"
    edl.write_text(
        "4 0 0\nbeginScreenProperties\nmajor 4\nminor 0\nrelease 0\nx 0\ny 0\nw 300\nh 200\nendScreenProperties\n\n"
        "# (Coefficient Table)\nobject activeCoefTableClass\nbeginObjectProperties\nmajor 4\nminor 0\nrelease 0\n"
        'x 10\ny 10\nw 200\nh 100\npv "SR:wave"\nendObjectProperties\n',
        encoding="utf-8",
    )
    after = to_json(edm_file_to_ir(edl))
    assert after == to_json(edm_file_to_ir(edl, registry=_WithoutDataWidgets()))
    assert "waveform-table" not in after
