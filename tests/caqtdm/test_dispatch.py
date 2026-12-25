"""The ``.ui`` branch of ``react.convert_to_ir`` sends caQtDM files to the caQtDM adapter.

A ``.ui`` file holding any caQtDM widget class converts through ``caqtdm_file_to_ir``;
every other ``.ui`` file (PyDM, plain Qt) keeps the existing ``ui_file_to_ir`` path. The
dispatch is by content, so all three public entry points (``convert_file``,
``convert_folder``, ``convert_bytes(kind="ui")``) inherit it with no new suffix or kind.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pydmconverter import react
from pydmconverter.ir.emit import to_wire_dict

PYDM_FIXTURE = Path(__file__).parent.parent / "ui" / "fixtures" / "basic_widgets.ui"

CAQTDM_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
    '<widget class="QWidget" name="Form">\n'
    '<property name="geometry"><rect><x>0</x><y>0</y><width>400</width><height>300</height></rect></property>\n'
    '<widget class="caAlarmTree" name="cam">'
    '<property name="geometry"><rect><x>10</x><y>10</y><width>100</width><height>80</height></rect></property>'
    "</widget>\n</widget>\n</ui>\n"
)

CAQTDM = "caqtdm-converter"
PYDM = "ui-converter"


def _source_type(screen_json: Path) -> str:
    return json.loads(screen_json.read_text(encoding="utf-8"))["metadata"]["source"]["type"]


def _write_caqtdm(directory: Path, stem: str = "cam") -> Path:
    path = directory / f"{stem}.ui"
    path.write_text(CAQTDM_XML, encoding="utf-8")
    return path


def test_convert_to_ir_routes_caqtdm_ui(tmp_path):
    """The dispatch point itself: a caQtDM .ui gets the caQtDM source type."""
    assert react.convert_to_ir(_write_caqtdm(tmp_path)).metadata.source.type == CAQTDM


@pytest.mark.requirement(1)
def test_convert_file_caqtdm(tmp_path):
    out = react.convert_file(_write_caqtdm(tmp_path), tmp_path / "out", override=True)
    assert _source_type(out) == CAQTDM


@pytest.mark.requirement(1)
def test_convert_file_pydm_unchanged(tmp_path):
    out = react.convert_file(PYDM_FIXTURE, tmp_path / "out", override=True)
    assert _source_type(out) == PYDM


def test_convert_folder_mixes_caqtdm_and_pydm(tmp_path):
    """One folder walk converts each .ui with the adapter its content calls for."""
    src = tmp_path / "in"
    (src / "nested").mkdir(parents=True)
    _write_caqtdm(src, "cam")
    (src / "nested" / "pydm.ui").write_bytes(PYDM_FIXTURE.read_bytes())

    found, failed = react.convert_folder(src, tmp_path / "out", override=True)
    assert (found, failed) == (2, [])
    assert _source_type(tmp_path / "out" / "cam.screen.json") == CAQTDM
    assert _source_type(tmp_path / "out" / "nested" / "pydm.screen.json") == PYDM


def test_convert_bytes_ui_caqtdm():
    assert react.convert_bytes(CAQTDM_XML.encode("utf-8"), kind="ui").metadata.source.type == CAQTDM


def test_convert_bytes_ui_pydm_unchanged():
    assert react.convert_bytes(PYDM_FIXTURE.read_bytes(), kind="ui").metadata.source.type == PYDM


def test_caqtdm_screen_carries_widgets(tmp_path):
    """Routing reaches the real adapter, not an empty stand-in: the caAlarmTree child is converted."""
    ir = react.convert_to_ir(_write_caqtdm(tmp_path))
    assert ir.root.children


# --------------------------------------------------------------------------
# A QMainWindow form with only plain Qt widgets is a caQtDM screen
# --------------------------------------------------------------------------
LEVEL3A_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>MainWindow</class>\n'
    '<widget class="QMainWindow" name="MainWindow">'
    '<property name="geometry"><rect><x>0</x><y>0</y><width>73</width><height>23</height></rect></property>'
    '<property name="windowTitle"><string>MainWindow</string></property>'
    '<widget class="QWidget" name="centralwidget">'
    '<widget class="QLabel" name="label">'
    '<property name="geometry"><rect><x>0</x><y>0</y><width>59</width><height>16</height></rect></property>'
    '<property name="text"><string>Level3</string></property></widget>'
    "</widget></widget>\n</ui>\n"
)


def _walk(node: dict):
    yield node
    for child in node.get("children", []):
        yield from _walk(child)


def test_plain_qt_main_window_converts_as_caqtdm_with_its_central_widget_as_body(tmp_path):
    """caQtDM_Tests/Level0/Level1/Level2/Level3A.ui. Qt lays a QMainWindow's central
    widget over the window's client rect (QMainWindow::setCentralWidget, QMainWindowLayout); the
    .ui front-end gave it (0,0,0,0) and the viewer clipped "Level3" away. PyDM cannot open a
    QMainWindow form (Display.load_ui_from_file loads it into a QWidget with uic.loadUi), so the
    file is a caQtDM screen: the central widget is the window body, and the title follows
    caQtDM's rule, the file name (caQtDM_Lib.cpp:725-739), not windowTitle."""
    path = tmp_path / "Level3A.ui"
    path.write_text(LEVEL3A_XML, encoding="utf-8")
    ir = react.convert_to_ir(path)
    assert ir.metadata.source.type == CAQTDM
    assert ir.metadata.title == "Level3A"
    root = to_wire_dict(ir)["root"]
    label = next(n for n in _walk(root) if n.get("props", {}).get("text") == "Level3")
    assert root["children"] == [label]  # no 0x0 container in between
    assert label["geometry"] == {"x": 0, "y": 0, "width": 59, "height": 16}


def test_main_window_form_with_a_pydm_widget_keeps_the_ui_front_end(tmp_path):
    """Only a QMainWindow with no PyDM widget class is routed to caQtDM: a file naming a PyDM
    class keeps the .ui front-end, so no PyDM output changes."""
    xml = LEVEL3A_XML.replace('class="QLabel"', 'class="PyDMLabel"')
    path = tmp_path / "pydm_main.ui"
    path.write_text(xml, encoding="utf-8")
    assert react.convert_to_ir(path).metadata.source.type == PYDM


def test_plain_qt_widget_form_keeps_the_ui_front_end(tmp_path):
    """A plain QWidget form with no caQtDM class stays on the .ui front-end, as before."""
    xml = LEVEL3A_XML.replace('class="QMainWindow"', 'class="QWidget"')
    path = tmp_path / "plain.ui"
    path.write_text(xml, encoding="utf-8")
    assert react.convert_to_ir(path).metadata.source.type == PYDM
