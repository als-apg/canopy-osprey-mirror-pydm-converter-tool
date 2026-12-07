"""Folder conversion of a ``.bob`` tree: input-type filter, output collisions, directory links."""

from __future__ import annotations

import json
import os
from pathlib import Path

from pydmconverter import react
from pydmconverter.__main__ import run

_EDL = "4 0 1\nbeginScreenProperties\nmajor 4\nminor 0\nrelease 1\nx 0\ny 0\nw 100\nh 100\nendScreenProperties\n"
_BOB = b'<display version="2.0.0"><name>x</name><widget type="label"><name>l</name><text>hi</text></widget></display>'


def _source_type(path: Path) -> str:
    return json.loads(path.read_text(encoding="utf-8"))["metadata"]["source"]["type"]


def _tree(tmp_path: Path) -> Path:
    src = tmp_path / "src"
    (src / "sub").mkdir(parents=True)
    (src / "sub" / "panel.bob").write_bytes(_BOB)
    # An EDM file of the same stem would write the same panel.screen.json.
    (src / "sub" / "panel.edl").write_text(_EDL)
    return src


def test_a_bob_run_converts_only_bob_files(tmp_path):
    found, failed = react.convert_folder(_tree(tmp_path), tmp_path / "out", override=True, suffixes=[".bob"])
    assert (found, failed) == (1, [])
    assert _source_type(tmp_path / "out" / "sub" / "panel.screen.json") == "bob-converter"


def test_the_cli_file_type_limits_a_react_folder_run(tmp_path):
    run(str(_tree(tmp_path)), str(tmp_path / "out"), input_file_type="bob", override=True, target="react")
    assert _source_type(tmp_path / "out" / "sub" / "panel.screen.json") == "bob-converter"


def test_two_sources_of_one_output_fail_instead_of_overwriting(tmp_path, caplog):
    src = _tree(tmp_path)
    found, failed = react.convert_folder(src, tmp_path / "out", override=True)
    assert found == 2
    assert failed == [str(src / "sub" / "panel.edl")]
    assert _source_type(tmp_path / "out" / "sub" / "panel.screen.json") == "bob-converter"
    assert "both convert to" in caplog.text
