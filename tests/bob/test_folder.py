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


def _linked_tree(tmp_path: Path) -> Path:
    src = tmp_path / "src"
    (src / "real").mkdir(parents=True)
    (src / "real" / "panel.bob").write_bytes(_BOB)
    os.symlink("real", src / "alias")  # a link to a folder inside the tree
    os.symlink("..", src / "real" / "up")  # a link back up: would loop
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "far.bob").write_bytes(_BOB)
    os.symlink(outside, src / "away")  # leads out of the tree
    return src


def test_a_folder_link_inside_the_tree_is_converted_under_its_own_path(tmp_path):
    src = _linked_tree(tmp_path)
    out = tmp_path / "out"
    found, failed = react.convert_folder(src, out, override=True)
    assert failed == []
    assert (out / "real" / "panel.screen.json").is_file()
    assert (out / "alias" / "panel.screen.json").is_file()
    # The link back up is entered once per path, never in a loop; the link out is not entered.
    assert not (out / "away").exists()
    assert found == len(list(out.rglob("*.screen.json")))
    assert all(len(path.relative_to(out).parts) <= 4 for path in out.rglob("*.screen.json"))


def test_a_file_link_out_of_the_tree_is_not_converted(tmp_path, caplog):
    src = tmp_path / "src"
    src.mkdir()
    (src / "here.bob").write_bytes(_BOB)
    os.symlink("here.bob", src / "alias.bob")  # a link to a file inside the tree
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "far.bob").write_bytes(_BOB)
    os.symlink(outside / "far.bob", src / "far.bob")  # leads out of the tree
    out = tmp_path / "out"
    found, failed = react.convert_folder(src, out, override=True)
    assert (found, failed) == (2, [])
    assert (out / "here.screen.json").is_file() and (out / "alias.screen.json").is_file()
    assert not (out / "far.screen.json").exists()
    assert "Not converted" in caplog.text and "far.bob" in caplog.text


def test_mutually_linked_sibling_folders_are_walked_through_one_link_at_most(tmp_path, monkeypatch, caplog):
    n = 6
    for i in range(n):
        (tmp_path / f"s{i}").mkdir()
        (tmp_path / f"s{i}" / "a.bob").write_bytes(_BOB)
    for i in range(n):
        for j in range(n):
            if i != j:
                os.symlink(f"../s{j}", tmp_path / f"s{i}" / f"l{j}")
    # Each directory is listed once through its real path and once per link from a real path:
    # 1 root + n real + n*(n-1) linked. An unbounded walk lists n! paths; stop it well before.
    listed = 0
    scandir = os.scandir

    def counted_scandir(path):
        nonlocal listed
        listed += 1
        assert listed <= 2 * (1 + n * n), "the folder walk does not end"
        return scandir(path)

    monkeypatch.setattr(react.os, "scandir", counted_scandir)
    bobs = [p.relative_to(tmp_path) for p in react._folder_sources(tmp_path) if p.suffix == ".bob"]
    assert listed == 1 + n + n * (n - 1)
    real = {Path(f"s{i}", "a.bob") for i in range(n)}
    linked = {Path(f"s{i}", f"l{j}", "a.bob") for i in range(n) for j in range(n) if i != j}
    assert len(bobs) == len(real) + len(linked)
    assert set(bobs) == real | linked
    assert "Not entered" in caplog.text and "inside the linked folder" in caplog.text
