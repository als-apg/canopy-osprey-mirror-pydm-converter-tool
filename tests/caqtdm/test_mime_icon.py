"""caMimeDisplay's icon.

caQtDM draws its ``mime.png`` before a caMimeDisplay's label (camimedisplay.cpp). The converter carries the
icon as the ``regular-button`` ``icon`` prop, naming an original drawing that ships in the converter's package
data (``pydmconverter/caqtdm/data/mime-icon.png``, a byte copy of the runtime's
``packages/widgets/assets/mime-icon.png``); nothing of caQtDM's ``mime.png`` is copied. The file is written
beside each output screen that has such a button, once per output directory.
"""

from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

from pydmconverter import react
from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.caqtdm.widgets import misc_displays
from pydmconverter.caqtdm.widgets.misc_displays import MIME_ICON
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import geom as _geom, string as _str

#: sha-256 of the runtime's ``packages/widgets/assets/mime-icon.png`` (an original drawing); the
#: packaged copy is byte for byte that file.
RUNTIME_ICON_SHA256 = "a5ecd2c5904ddfa24b3cf6b80f9b9da86153c7adfa71504332ae20d5115fbf9b"
PACKAGED = Path(misc_displays.__file__).parents[1] / "data" / MIME_ICON


def _mime(name: str = "camimedisplay", label: str = "Help", *extra: str) -> str:
    return (
        f'<widget class="caMimeDisplay" name="{name}">{_geom(910, 0, 171, 25)}{_str("label", label)}'
        f"{_str('labels', 'Help1;Help2')}{_str('files', 'a.html;http://example.org/b.html')}{''.join(extra)}</widget>"
    )


def _ui(body: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 1200, 600)}\n{body}\n</widget>\n</ui>\n'
    )


def _source(directory: Path, name: str, body: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(_ui(body), encoding="utf-8")
    return path


def _nodes(node: dict) -> list[dict]:
    out = [node]
    for child in node.get("children", []):
        out.extend(_nodes(child))
    return out


def _buttons(wire: dict) -> list[dict]:
    return [n for n in _nodes(wire["root"]) if n.get("type") == "regular-button"]


# --------------------------------------------------------------------------
# The packaged icon
# --------------------------------------------------------------------------
def test_mime_icon_packaged_copy_is_the_runtime_drawing():
    data = react.packaged_icon(MIME_ICON)
    assert data == PACKAGED.read_bytes()
    assert hashlib.sha256(data).hexdigest() == RUNTIME_ICON_SHA256
    # A PNG of mime.png's pixel size (512 x 380), the only thing read from caQtDM's file.
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", data[16:24]) == (512, 380)


def test_mime_icon_ships_its_licence_notice():
    notice = (PACKAGED.parent / "mime-icon.NOTICE").read_text(encoding="utf-8")
    assert "SLAC National Accelerator Laboratory" in notice
    assert "Redistribution and use in source and binary forms" in notice


def test_mime_icon_is_package_data():
    pyproject = (Path(__file__).parents[2] / "pyproject.toml").read_text(encoding="utf-8")
    assert '"caqtdm/data/mime-icon.png"' in pyproject
    assert '"caqtdm/data/mime-icon.NOTICE"' in pyproject


# --------------------------------------------------------------------------
# The emitted prop
# --------------------------------------------------------------------------
def test_mime_emits_the_icon_and_no_icon_warning(tmp_path):
    wire = to_wire_dict(caqtdm_file_to_ir(_source(tmp_path, "s.ui", _mime())))
    assert validate_screen_json(wire) == []
    (node,) = _buttons(wire)
    assert node["props"]["icon"] == MIME_ICON == "mime-icon.png"
    assert node["props"]["label"] == "Help"
    assert not any("mime.png" in w for w in node.get("warnings", []))
    assert not hasattr(misc_displays, "MIME_ICON_WARNING")


def test_mime_dash_label_has_no_icon(tmp_path):
    wire = to_wire_dict(caqtdm_file_to_ir(_source(tmp_path, "s.ui", _mime(label="-Docs"))))
    (node,) = _buttons(wire)
    assert node["props"]["label"] == "Docs"
    assert "icon" not in node["props"]


def test_mime_icon_on_an_unlabelled_button(tmp_path):
    wire = to_wire_dict(caqtdm_file_to_ir(_source(tmp_path, "s.ui", _mime(label=""))))
    (node,) = _buttons(wire)
    assert node["props"]["icon"] == MIME_ICON
    assert "label" not in node["props"]


def test_mime_icon_key_is_caqtdm_only():
    """A PyDM QPushButton's ``icon`` never reaches the IR ``icon``; only the caQtDM-only keys map to it (the
    caMimeDisplay icon, and a Menu caRelatedDisplay's related-display icon, carowcolmenu.cpp:255-310)."""
    prop_map = json.loads(
        (Path(react.__file__).parent / "ir" / "data" / "widget-registry" / "regular-button.json").read_text()
    )["qtPropMap"]
    assert [key for key, spec in prop_map.items() if spec.get("to") == "icon"] == ["caMimeIcon", "caMenuIcon"]


# --------------------------------------------------------------------------
# The file beside the output
# --------------------------------------------------------------------------
def test_mime_icon_written_beside_the_output_with_the_packaged_bytes(tmp_path):
    source = _source(tmp_path / "src", "help.ui", _mime())
    out = react.convert_file(source, tmp_path / "out" / "help.screen.json")
    icon = out.parent / MIME_ICON
    assert icon.read_bytes() == react.packaged_icon(MIME_ICON)
    wire = json.loads(out.read_text(encoding="utf-8"))
    (node,) = _buttons(wire)
    assert node["props"]["icon"] == MIME_ICON
    assert not any("not found beside the source" in w for w in node.get("warnings", []))
    assert not (tmp_path / "src" / MIME_ICON).exists()


def test_mime_icon_not_written_without_a_mime_icon(tmp_path):
    plain = _source(
        tmp_path / "src", "plain.ui", '<widget class="caLabel" name="l">' + _geom(0, 0, 50, 20) + "</widget>"
    )
    dash = _source(tmp_path / "src", "dash.ui", _mime(label="-Docs"))
    for source in (plain, dash):
        react.convert_file(source, tmp_path / "out" / f"{source.stem}.screen.json")
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["dash.screen.json", "plain.screen.json"]


def test_mime_icon_written_once_per_output_directory(tmp_path):
    src = tmp_path / "src"
    _source(src, "a.ui", _mime("m1") + _mime("m2"))
    _source(src, "b.ui", _mime("m3"))
    _source(src / "sub", "c.ui", _mime("m4"))
    copied: list[Path] = []
    original = react.copy_image_assets

    def spy(ir, source_dir, output_dir):
        written = original(ir, source_dir, output_dir)
        copied.extend(written)
        return written

    react.copy_image_assets = spy
    try:
        found, failed = react.convert_folder(src, tmp_path / "out")
    finally:
        react.copy_image_assets = original
    assert (found, failed) == (3, [])
    out = tmp_path / "out"
    icons = sorted(p.relative_to(out).as_posix() for p in out.rglob(MIME_ICON))
    assert icons == ["mime-icon.png", "sub/mime-icon.png"]
    assert sorted(p.relative_to(out).as_posix() for p in copied) == icons
    for icon in out.rglob(MIME_ICON):
        assert icon.read_bytes() == react.packaged_icon(MIME_ICON)


def test_mime_screen_converted_twice(tmp_path):
    source = _source(tmp_path / "src", "help.ui", _mime())
    target = tmp_path / "out" / "help.screen.json"
    first = react.convert_file(source, target)
    first_json = first.read_text(encoding="utf-8")
    first_icon = (first.parent / MIME_ICON).read_bytes()
    second = react.convert_file(source, target, override=True)
    assert second == first
    assert second.read_text(encoding="utf-8") == first_json
    assert (second.parent / MIME_ICON).read_bytes() == first_icon == react.packaged_icon(MIME_ICON)
    assert sorted(p.name for p in second.parent.iterdir()) == ["help.screen.json", MIME_ICON]


def test_mime_icon_overwrites_a_stale_copy(tmp_path):
    source = _source(tmp_path / "src", "help.ui", _mime())
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    (out_dir / MIME_ICON).write_bytes(b"stale")
    react.convert_file(source, out_dir / "help.screen.json")
    assert (out_dir / MIME_ICON).read_bytes() == react.packaged_icon(MIME_ICON)


def test_mime_icon_beside_the_source_is_the_one_copied(tmp_path):
    """A screen folder that has its own mime-icon.png keeps it, as any image a caQtDM screen names."""
    src = tmp_path / "src"
    source = _source(src, "help.ui", _mime())
    (src / MIME_ICON).write_bytes(b"own")
    out = react.convert_file(source, tmp_path / "out" / "help.screen.json")
    assert (out.parent / MIME_ICON).read_bytes() == b"own"
