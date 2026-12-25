"""``metadata.source.sourceFile``: the ``.bob`` or caQtDM file a screen came from, relative to its root."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from pydmconverter import react
from pydmconverter.__main__ import run
from pydmconverter.ir.emit import to_wire_dict

_BOB = b'<display version="2.0.0"><name>x</name><widget type="label"><name>l</name><text>hi</text></widget></display>'
_EDL = "4 0 1\nbeginScreenProperties\nmajor 4\nminor 0\nrelease 1\nx 0\ny 0\nw 100\nh 100\nendScreenProperties\n"


def _source(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))["metadata"]["source"]


def _tree(tmp_path: Path) -> Path:
    src = tmp_path / "src"
    (src / "sub" / "deeper").mkdir(parents=True)
    (src / "top.bob").write_bytes(_BOB)
    (src / "sub" / "deeper" / "panel.bob").write_bytes(_BOB)
    return src


def test_a_folder_conversion_writes_the_path_relative_to_the_folder(tmp_path):
    found, failed = react.convert_folder(_tree(tmp_path), tmp_path / "out", override=True)
    assert (found, failed) == (2, [])
    assert _source(tmp_path / "out" / "top.screen.json")["sourceFile"] == "top.bob"
    assert _source(tmp_path / "out" / "sub" / "deeper" / "panel.screen.json")["sourceFile"] == "sub/deeper/panel.bob"


def test_the_cli_folder_run_writes_the_relative_path(tmp_path):
    run(str(_tree(tmp_path)), str(tmp_path / "out"), override=True, target="react")
    assert _source(tmp_path / "out" / "sub" / "deeper" / "panel.screen.json")["sourceFile"] == "sub/deeper/panel.bob"


def test_the_value_does_not_depend_on_the_working_directory(tmp_path, monkeypatch):
    src = _tree(tmp_path)
    react.convert_folder(src, tmp_path / "abs-out", override=True)
    monkeypatch.chdir(tmp_path)
    react.convert_folder(Path("src"), Path("rel-out"), override=True)
    monkeypatch.chdir(src / "sub")
    react.convert_folder(Path(".."), tmp_path / "up-out", override=True)
    values = {
        _source(tmp_path / out / "sub" / "deeper" / "panel.screen.json")["sourceFile"]
        for out in ("abs-out", "rel-out", "up-out")
    }
    assert values == {"sub/deeper/panel.bob"}


def test_a_single_file_conversion_writes_the_file_name(tmp_path, monkeypatch):
    src = _tree(tmp_path)
    react.convert_file(src / "sub" / "deeper" / "panel.bob", tmp_path / "a.screen.json")
    monkeypatch.chdir(src / "sub")
    run("deeper/panel.bob", str(tmp_path / "b.screen.json"), override=True, target="react")
    assert _source(tmp_path / "a.screen.json")["sourceFile"] == "panel.bob"
    assert _source(tmp_path / "b.screen.json")["sourceFile"] == "panel.bob"


def test_the_value_is_never_absolute(tmp_path):
    react.convert_folder(_tree(tmp_path).resolve(), tmp_path / "out", override=True)
    value = _source(tmp_path / "out" / "sub" / "deeper" / "panel.screen.json")["sourceFile"]
    assert not value.startswith("/") and ":" not in value and "\\" not in value


def test_a_rootless_conversion_writes_no_source_file(tmp_path):
    (tmp_path / "panel.bob").write_bytes(_BOB)
    ir = react.convert_to_ir(tmp_path / "panel.bob")
    assert "sourceFile" not in to_wire_dict(ir)["metadata"]["source"]


def test_convert_bytes_writes_no_source_file():
    # The agent's convert tool goes through convert_bytes: there is no conversion root.
    ir = react.convert_bytes(_BOB, kind="bob", filename="panel.bob")
    assert "sourceFile" not in to_wire_dict(ir)["metadata"]["source"]


def test_other_input_types_write_no_source_file(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "panel.edl").write_text(_EDL)
    react.convert_folder(src, tmp_path / "out", override=True)
    assert "sourceFile" not in _source(tmp_path / "out" / "panel.screen.json")


# --- caQtDM files: the same field, with a display root ahead of the conversion root ---------------

_CAQTDM = """<ui version="4.0"><class>MainWindow</class><widget class="QMainWindow" name="MainWindow">
<property name="geometry"><rect><x>0</x><y>0</y><width>100</width><height>50</height></rect></property>
<widget class="QWidget" name="centralwidget"><widget class="caLabel" name="calabel">
<property name="geometry"><rect><x>0</x><y>0</y><width>80</width><height>20</height></rect></property>
<property name="text"><string>hi</string></property></widget></widget></widget></ui>
"""


def _caqtdm_tree(tmp_path: Path) -> Path:
    src = tmp_path / "src"
    (src / "sub").mkdir(parents=True)
    (src / "sub" / "panel.ui").write_text(_CAQTDM)
    return src


def test_a_caqtdm_folder_conversion_writes_the_path_relative_to_the_folder(tmp_path, monkeypatch):
    monkeypatch.delenv("PYDMCONVERTER_DISPLAY_ROOTS", raising=False)
    found, failed = react.convert_folder(_caqtdm_tree(tmp_path), tmp_path / "out", override=True)
    assert (found, failed) == (1, [])
    assert _source(tmp_path / "out" / "sub" / "panel.screen.json")["sourceFile"] == "sub/panel.ui"


def test_a_caqtdm_file_under_a_display_root_is_relative_to_that_root(tmp_path):
    src = _caqtdm_tree(tmp_path)
    react.convert_folder(src, tmp_path / "out", override=True, display_roots=[str(tmp_path)])
    react.convert_file(src / "sub" / "panel.ui", tmp_path / "one.screen.json", display_roots=[str(src)])
    assert _source(tmp_path / "out" / "sub" / "panel.screen.json")["sourceFile"] == "src/sub/panel.ui"
    assert _source(tmp_path / "one.screen.json")["sourceFile"] == "sub/panel.ui"


def test_a_single_caqtdm_file_without_a_display_root_writes_the_file_name(tmp_path, monkeypatch):
    monkeypatch.delenv("PYDMCONVERTER_DISPLAY_ROOTS", raising=False)
    react.convert_file(_caqtdm_tree(tmp_path) / "sub" / "panel.ui", tmp_path / "one.screen.json")
    assert _source(tmp_path / "one.screen.json")["sourceFile"] == "panel.ui"


def test_convert_to_ir_applies_a_display_root_to_a_caqtdm_file(tmp_path, monkeypatch):
    monkeypatch.delenv("PYDMCONVERTER_DISPLAY_ROOTS", raising=False)
    src = _caqtdm_tree(tmp_path)
    ir = react.convert_to_ir(src / "sub" / "panel.ui", display_roots=[str(src)])
    assert to_wire_dict(ir)["metadata"]["source"]["sourceFile"] == "sub/panel.ui"


def test_uploaded_caqtdm_bytes_record_the_file_name_whatever_the_display_roots(tmp_path, monkeypatch):
    """An upload has no place under a root, and the folder it is staged in is never recorded."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    for roots in ([str(tmp_path)], None):
        monkeypatch.setenv("PYDMCONVERTER_DISPLAY_ROOTS", str(tmp_path))
        ir = react.convert_bytes(_CAQTDM.encode(), kind="ui", filename="sub/panel.ui", display_roots=roots)
        assert to_wire_dict(ir)["metadata"]["source"]["sourceFile"] == "panel.ui"


def test_a_relative_display_root_raises_for_a_caqtdm_file(tmp_path):
    panel = _caqtdm_tree(tmp_path) / "sub" / "panel.ui"
    with pytest.raises(ValueError, match="display root"):
        react.convert_to_ir(panel, display_roots=["relative"])
    with pytest.raises(ValueError, match="display root"):
        react.convert_bytes(_CAQTDM.encode(), kind="ui", display_roots=["relative"])
