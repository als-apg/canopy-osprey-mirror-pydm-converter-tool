"""Tests for the ``caInclude`` lowerer.

Rules encoded here:

- The ``macro`` property is split on ``;`` skipping empty parts (caqtdm_lib.cpp:2838), one instance
  per item; the instance count is the larger of the item count and ``numberOfItems``.
- A missing item takes the enclosing ``caFrame``'s macro map, and at the top level repeats the
  previous instance's macros.
- ``Row`` stacks instances downwards (QGridLayout row j, caqtdm_lib.cpp:2947), ``Column`` across.
  When the included file cannot be read, stacking ``Row``/``Column``/``RowColumn``/``ColumnRow``
  divide the saved geometry, less the frame margin and spacing, over the cells; ``Positions`` places each instance at
  ``[x,y] x correction factor + margin/2`` (cainclude.cpp:877: Box = 4 x lw, NoFrame = 0,
  otherwise 2 x lw).
- A position part that is not an integer names a channel: the instance goes to the origin
  with a warning. A ``%(read file)`` list is not read: one instance with a warning.
- The file loses its extension and becomes a converted screen name; a refused name shows no
  instances. The frame properties are dropped and listed.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.caqtdm.widgets import include
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import geom as _geom, string as _str


def _num(name: str, value: int | float) -> str:
    tag = "double" if isinstance(value, float) else "number"
    return f'<property name="{name}"><{tag}>{value}</{tag}></property>'


def _enum(name: str, value: str) -> str:
    return f'<property name="{name}"><enum>caInclude::{value}</enum></property>'


def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "screen.ui"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 600, 500)}\n{body}\n</widget>\n</ui>\n',
        encoding="utf-8",
    )
    return path


def _include(
    macro: str | None,
    *,
    geom: tuple[int, int, int, int] = (10, 20, 300, 100),
    filename: str = "panel.ui",
    extra: str = "",
    name: str = "inc",
) -> str:
    macro_prop = _str("macro", macro) if macro is not None else ""
    props = f"{_geom(*geom)}{_str('filename', filename)}{macro_prop}{extra}"
    return f'<widget class="caInclude" name="{name}">{props}</widget>'


def _convert(tmp_path: Path, body: str) -> dict:
    wire = to_wire_dict(caqtdm_file_to_ir(_write(tmp_path, body)))
    assert validate_screen_json(wire) == []
    return wire


def _find(node: dict, type_: str) -> dict:
    if node["type"] == type_:
        return node
    for child in node.get("children", []):
        try:
            return _find(child, type_)
        except LookupError:
            pass
    raise LookupError(type_)


def _group(tmp_path: Path, body: str) -> dict:
    return _find(_convert(tmp_path, body)["root"], "group")


def _places(group: dict) -> list[tuple[int, int, int, int]]:
    """Instance rects relative to the include group (the screen geometry is absolute)."""
    gx, gy = group["geometry"]["x"], group["geometry"]["y"]
    return [
        (c["geometry"]["x"] - gx, c["geometry"]["y"] - gy, c["geometry"]["width"], c["geometry"]["height"])
        for c in _instances(group)
    ]


def _instances(group: dict) -> list[dict]:
    """The embedded displays (a framed include also holds its ``frame`` node)."""
    return [c for c in group.get("children", []) if c["type"] == "embedded-display"]


def _macros(group: dict) -> list[dict]:
    return [c["props"].get("macros", {}) for c in _instances(group)]


# --------------------------------------------------------------------------
# Node shape
# --------------------------------------------------------------------------
@pytest.mark.requirement(6)
def test_include_is_a_group_of_embedded_displays(tmp_path):
    group = _group(tmp_path, _include("A=1"))
    assert group["props"]["layoutMode"] == "absolute"
    assert group["geometry"] == {"x": 10, "y": 20, "width": 300, "height": 100}
    (child,) = group["children"]
    assert child["type"] == "embedded-display"
    assert child["props"]["file"] == "panel.screen.json"
    assert child["props"]["macros"] == {"A": "1"}
    assert any("derived" in w for w in group["warnings"])


def test_no_macro_is_one_instance_without_macros(tmp_path):
    group = _group(tmp_path, _include(None))
    assert _places(group) == [(0, 0, 300, 100)]
    assert _macros(group) == [{}]


# --------------------------------------------------------------------------
# Stacking modes, three instances each
# --------------------------------------------------------------------------
def test_row_stacking_stacks_three_downwards(tmp_path):
    """caqtdm_lib.cpp:2947-2951: Row puts instance j at gridLayout->addWidget(w, j, 0), row j of one column."""
    group = _group(tmp_path, _include("A=1;A=2;A=3", geom=(0, 0, 120, 300), extra=_enum("stacking", "Row")))
    assert _places(group) == [(0, 0, 120, 100), (0, 100, 120, 100), (0, 200, 120, 100)]
    assert _macros(group) == [{"A": "1"}, {"A": "2"}, {"A": "3"}]


def test_default_stacking_is_row(tmp_path):
    group = _group(tmp_path, _include("A=1;A=2;A=3", geom=(0, 0, 120, 300)))
    assert _places(group) == [(0, 0, 120, 100), (0, 100, 120, 100), (0, 200, 120, 100)]


def test_column_stacking_places_three_side_by_side(tmp_path):
    """caqtdm_lib.cpp:2952-2956: Column puts instance j at addWidget(w, 0, j), column j of one row."""
    group = _group(tmp_path, _include("A=1;A=2;A=3", extra=_enum("stacking", "Column")))
    assert _places(group) == [(0, 0, 100, 100), (100, 0, 100, 100), (200, 0, 100, 100)]
    assert _macros(group) == [{"A": "1"}, {"A": "2"}, {"A": "3"}]


def test_row_column_wraps_after_maximum_lines(tmp_path):
    extra = _enum("stacking", "RowColumn") + _num("maximumLines", 2)
    group = _group(tmp_path, _include("A=1;A=2;A=3", geom=(0, 0, 200, 200), extra=extra))
    assert _places(group) == [(0, 0, 100, 100), (0, 100, 100, 100), (100, 0, 100, 100)]
    assert _macros(group) == [{"A": "1"}, {"A": "2"}, {"A": "3"}]


def test_column_row_wraps_after_maximum_columns(tmp_path):
    extra = _enum("stacking", "ColumnRow") + _num("maximumColumns", 2)
    group = _group(tmp_path, _include("A=1;A=2;A=3", geom=(0, 0, 200, 200), extra=extra))
    assert _places(group) == [(0, 0, 100, 100), (100, 0, 100, 100), (0, 100, 100, 100)]


def test_maximum_lines_with_spacing_and_frame_margin(tmp_path):
    # Panel frame, line width 2: margin 4, so 2 px on each side; spacing 10 x 6.
    extra = (
        _enum("stacking", "RowColumn")
        + _num("maximumLines", 2)
        + _num("horizontalSpacing", 10)
        + _num("verticalSpacing", 6)
        + _enum("frameShape", "Panel")
        + _num("frameLineWidth", 2)
    )
    group = _group(tmp_path, _include("A=1;A=2;A=3;A=4;A=5", geom=(0, 0, 334, 210), extra=extra))
    # 3 columns x 2 rows: w = (334 - 4 - 20) / 3 = 103.3 -> 103, h = (210 - 4 - 6) / 2 = 100.
    assert _places(group) == [
        (2, 2, 103, 100),
        (2, 108, 103, 100),
        (115, 2, 103, 100),
        (115, 108, 103, 100),
        (228, 2, 103, 100),
    ]


def test_maximum_lines_larger_than_count_is_one_column(tmp_path):
    extra = _enum("stacking", "RowColumn") + _num("maximumLines", 5)
    group = _group(tmp_path, _include("A=1;A=2;A=3", geom=(0, 0, 100, 300), extra=extra))
    assert _places(group) == [(0, 0, 100, 100), (0, 100, 100, 100), (0, 200, 100, 100)]


def test_positions_with_correction_factor_and_box_margin(tmp_path):
    # Box frame, line width 2: margin 8, so instances start 4 px in.
    extra = (
        _enum("stacking", "Positions")
        + _num("xCorrectionFactor", 2.0)
        + _num("yCorrectionFactor", 1.5)
        + _enum("frameShape", "Box")
        + _num("frameLineWidth", 2)
    )
    group = _group(tmp_path, _include("[10,20],A=1;[30,0],A=2;A=3,[0,40]", geom=(0, 0, 300, 200), extra=extra))
    xy = [(x, y) for x, y, _, _ in _places(group)]
    assert xy == [(24, 34), (64, 4), (4, 64)]
    assert _macros(group) == [{"A": "1"}, {"A": "2"}, {"A": "3"}]
    for x, y, w, h in _places(group):
        assert x + w <= 300 and y + h <= 200 and w >= 1 and h >= 1


@pytest.mark.requirement(6)
def test_channel_position_goes_to_origin_with_a_warning(tmp_path):
    extra = _enum("stacking", "Positions")
    group = _group(tmp_path, _include("[MOVE_X,MOVE_Y],A=1;[5,6],A=2", geom=(0, 0, 300, 200), extra=extra))
    assert [(x, y) for x, y, _, _ in _places(group)] == [(0, 0), (5, 6)]
    assert any("[MOVE_X,MOVE_Y]" in w and "channel" in w for w in group["warnings"])


def test_undef_position_is_zero_without_a_warning(tmp_path):
    extra = _enum("stacking", "Positions")
    group = _group(tmp_path, _include("[undef,7],A=1", geom=(0, 0, 300, 200), extra=extra))
    assert [(x, y) for x, y, _, _ in _places(group)] == [(0, 7)]
    assert not any("channel" in w for w in group["warnings"])


# --------------------------------------------------------------------------
# Instance count and inherited macros
# --------------------------------------------------------------------------
def test_number_of_items_larger_than_macro_list_repeats_the_last(tmp_path):
    extra = _num("numberOfItems", 4)
    group = _group(tmp_path, _include("A=1;A=2", geom=(0, 0, 100, 400), extra=extra))
    assert _places(group) == [(0, 0, 100, 100), (0, 100, 100, 100), (0, 200, 100, 100), (0, 300, 100, 100)]
    assert _macros(group) == [{"A": "1"}, {"A": "2"}, {"A": "2"}, {"A": "2"}]


def test_position_only_item_reuses_the_previous_items_macros(tmp_path):
    """An item that holds only a position has no macro text, so caQtDM loads it with the previous
    item's macros (caqtdm_lib.cpp:2849-2855: an empty ``macroS`` takes ``savedMacro[level]``, which
    2859 set from the item before). tests.ui's caIncludePositioning has such an item, ``[300,30]``."""
    extra = _enum("stacking", "Positions")
    items = "PV=A1, [10,10];PV=A2, [100,10];[300,30];PV=A5, [400,40]"
    group = _group(tmp_path, _include(items, geom=(0, 0, 600, 200), extra=extra))
    assert [(x, y) for x, y, _, _ in _places(group)][2] == (300, 30)
    assert _macros(group) == [{"PV": "A1"}, {"PV": "A2"}, {"PV": "A2"}, {"PV": "A5"}]


def test_missing_item_inside_a_caframe_takes_the_frame_macros(tmp_path):
    inner = _include("A=1;A=3,B=$(P)", geom=(5, 5, 100, 300), extra=_num("numberOfItems", 3))
    body = f'<widget class="caFrame" name="frame">{_geom(10, 10, 400, 400)}{_str("macro", "P=XY")}{inner}</widget>'
    group = _group(tmp_path, body)
    assert _places(group) == [(0, 0, 100, 100), (0, 100, 100, 100), (0, 200, 100, 100)]
    assert _macros(group) == [{"A": "1"}, {"A": "3", "B": "XY"}, {"P": "XY"}]


def test_empty_items_add_no_instance(tmp_path):
    """caqtdm_lib.cpp:2838 splits the macro list with SKIP_EMPTY_PARTS, so ``;;`` and the
    trailing ``;`` of macrotest2's list add no instance (it showed a spurious 6th)."""
    group = _group(tmp_path, _include("A=1;;A=3;"))
    assert _macros(group) == [{"A": "1"}, {"A": "3"}]


def test_macro_whitespace_is_removed(tmp_path):
    group = _group(tmp_path, _include(" A = 1 , B = 2 ; A = 3 "))
    assert _macros(group) == [{"A": "1", "B": "2"}, {"A": "3"}]


def test_macro_value_in_caqtdm_form_becomes_a_screen_macro(tmp_path):
    group = _group(tmp_path, _include("DEV=$(SYS):dev"))
    assert _macros(group) == [{"DEV": "${SYS}:dev"}]


def test_read_file_macro_list_is_one_instance_with_a_warning(tmp_path):
    extra = _num("numberOfItems", 3)
    group = _group(tmp_path, _include("%(read list.txt)", extra=extra))
    assert len(group["children"]) == 1
    assert _macros(group) == [{}]
    assert any("%(read list.txt)" in w for w in group["warnings"])


# --------------------------------------------------------------------------
# File name
# --------------------------------------------------------------------------
def test_file_extension_is_replaced(tmp_path):
    group = _group(tmp_path, _include("A=1", filename="sub/panel.ui"))
    assert group["children"][0]["props"]["file"] == "sub/panel.screen.json"


def test_extensionless_file_gets_a_screen_name(tmp_path):
    group = _group(tmp_path, _include("A=1", filename="panel"))
    assert group["children"][0]["props"]["file"] == "panel.screen.json"


def test_adl_file_warns_that_the_sub_screen_is_not_converted(tmp_path):
    (tmp_path / "old").mkdir()
    (tmp_path / "old" / "panel.adl").write_text("file {}\n")
    group = _group(tmp_path, _include("A=1", filename="old/panel.adl"))
    assert group["children"][0]["props"]["file"] == "old/panel.screen.json"
    assert any("not converted" in w for w in group["warnings"])


def test_missing_adl_file_opens_the_ui_of_its_stem_without_a_warning(tmp_path):
    """tests.ui object_quad.adl: with no .adl beside the screen caQtDM opens object_quad.ui
    (caqtdm_lib.cpp:2752-2761), whose conversion the include shows."""
    group = _group(tmp_path, _include("A=1", filename="object_quad.adl"))
    assert group["children"][0]["props"]["file"] == "object_quad.screen.json"
    assert not any("not converted" in w for w in group["warnings"])


@pytest.mark.parametrize("filename", ["test.prc", "sub/test.prc"])
def test_prc_file_shows_its_own_prc_screen(tmp_path, filename):
    """caQtDM keeps a ``.prc`` include's name and parses it as a .prc
    (caQtDM_QtControls/src/cainclude.cpp:361-366, caqtdm_lib.cpp:2771-2775), so the instances
    show the screen converted from it, ``<stem>.prc.screen.json`` - never ``test.screen.json``,
    the conversion of the unrelated ``test.ui``. A prc include is not adjusted (caqtdm_lib.cpp:3068)."""
    from pydmconverter.caqtdm.widgets.include import PRC_NOTE

    group = _group(tmp_path, _include("A=1;A=2", filename=filename, geom=(0, 0, 100, 200)))
    screen = filename.replace(".prc", ".prc.screen.json")
    assert [c["props"]["file"] for c in _instances(group)] == [screen, screen]
    assert _macros(group) == [{"A": "1"}, {"A": "2"}]
    assert _places(group) == [(0, 0, 100, 100), (0, 100, 100, 100)]
    assert group["geometry"]["height"] == 200
    assert PRC_NOTE.format(widget="inc", file=filename, screen=screen) in group["warnings"]


def test_macro_file_name(tmp_path):
    group = _group(tmp_path, _include("A=1", filename="$(DIR)/panel.ui"))
    assert group["children"][0]["props"]["file"] == "${DIR}/panel.screen.json"


def test_refused_file_shows_no_instances(tmp_path):
    group = _group(tmp_path, _include("A=1;A=2", filename="https://host/panel.ui"))
    assert group.get("children", []) == []
    assert any("not a file path" in w for w in group["warnings"])


def test_missing_file_shows_no_instances(tmp_path):
    body = f'<widget class="caInclude" name="inc">{_geom(0, 0, 100, 100)}{_str("macro", "A=1")}</widget>'
    group = _group(tmp_path, body)
    assert group.get("children", []) == []
    assert any("no filename" in w for w in group["warnings"])


# --------------------------------------------------------------------------
# Frame
# --------------------------------------------------------------------------
def test_box_frame_is_a_frame_node_behind_the_instances(tmp_path):
    """cainclude.cpp:222-248: the include's QFrame takes frameShape (Box, else Panel), frameShadow,
    frameLineWidth and frameColor (WindowText); tests.ui caInclude_9 is a 10 px teal Box."""
    extra = (
        _enum("frameShape", "Box")
        + _num("frameLineWidth", 10)
        + '<property name="frameColor"><color><red>120</red><green>160</green><blue>164</blue></color></property>'
    )
    group = _group(tmp_path, _include("A=1", extra=extra))
    frame = group["children"][0]
    assert frame["type"] == "frame"
    assert frame["props"] == {"shape": "box", "shadow": "plain", "lineWidth": 10, "lineColor": "#78a0a4"}
    assert frame.get("warnings", []) == []
    assert (frame["geometry"]["width"], frame["geometry"]["height"]) == (300, 100)
    assert [c["type"] for c in group["children"]] == ["frame", "embedded-display"]


def test_frame_defaults_are_gray_line_width_one(tmp_path):
    """cainclude.cpp:60, 74: frameColor Qt::gray, frameLineWidth 1; a Box margin is 4 x 1 (:877)."""
    group = _group(tmp_path, _include("A=1", extra=_enum("frameShape", "Box")))
    frame = group["children"][0]
    assert frame["props"] == {"shape": "box", "shadow": "plain", "lineWidth": 1, "lineColor": "#a0a0a4"}
    assert frame.get("warnings", []) == []
    assert _places(group) == [(2, 2, 296, 96)]


def test_no_frame_emits_no_frame_node(tmp_path):
    group = _group(tmp_path, _include("A=1", extra=_enum("frameShape", "NoFrame")))
    assert [c["type"] for c in group["children"]] == ["embedded-display"]


def test_raised_frame_carries_its_colour(tmp_path):
    """cainclude.cpp:242-247: the edges are frameColor.lighter()/darker(); the colour is the frame's
    lineColor, from which the viewer shades the edges."""
    extra = (
        _enum("frameShape", "Panel")
        + '<property name="frameShadow"><enum>QFrame::Raised</enum></property>'
        + '<property name="frameColor"><color><red>255</red><green>0</green><blue>0</blue></color></property>'
    )
    group = _group(tmp_path, _include("A=1", extra=extra))
    frame = group["children"][0]
    assert frame["props"] == {"shape": "panel", "shadow": "raised", "lineWidth": 1, "lineColor": "#ff0000"}
    assert frame.get("warnings", []) == []


def test_raised_frame_carries_a_translucent_colour(tmp_path):
    """A colour that is not #rrggbb (alpha) is carried as #rrggbbaa, with no warning."""
    extra = (
        _enum("frameShape", "Panel")
        + '<property name="frameShadow"><enum>QFrame::Raised</enum></property>'
        + '<property name="frameColor"><color alpha="128"><red>255</red><green>0</green><blue>0</blue></color></property>'
    )
    group = _group(tmp_path, _include("A=1", extra=extra))
    assert not any("not #rrggbb" in w for w in group.get("warnings", []))
    assert group["children"][0]["props"]["lineColor"] == "#ff000080"
    assert group["children"][0].get("warnings", []) == []


# --------------------------------------------------------------------------
# Image assets beside the output (the CLI write path in react.py)
# --------------------------------------------------------------------------
def _image(name: str, filename: str, y: int) -> str:
    return f'<widget class="caImage" name="{name}">{_geom(10, y, 50, 50)}{_str("filename", filename)}</widget>'


def _image_screen(tmp_path: Path) -> Path:
    source = tmp_path / "src"
    (source / "img").mkdir(parents=True)
    (source / "img" / "earth.gif").write_bytes(b"GIF89a-earth")
    (source / "logo.png").write_bytes(b"PNG-logo")
    body = (
        _image("earth", "img/earth.gif", 10)
        + _image("logo", "logo.png", 70)
        + _image("gone", "fourcolors.gif", 130)
        + _image("macro", "$(IMG).gif", 190)
    )
    path = _write(tmp_path, body)
    return path.rename(source / "screen.ui")


def test_convert_file_copies_image_assets_beside_the_output(tmp_path):
    """caQtDM loads a caImage file from the screen's folder; the runtime fetches it relative to the
    .screen.json. 16 of 17 tests.ui images 404ed because nothing copied them."""
    import json

    from pydmconverter.react import IMAGE_MISSING_WARNING, convert_file

    source = _image_screen(tmp_path)
    out = convert_file(source, tmp_path / "out" / "screen.screen.json")
    assert (tmp_path / "out" / "img" / "earth.gif").read_bytes() == b"GIF89a-earth"
    assert (tmp_path / "out" / "logo.png").read_bytes() == b"PNG-logo"
    wire = json.loads(out.read_text())
    nodes = {n["props"].get("src"): n for n in wire["root"]["children"]}
    assert nodes["img/earth.gif"].get("warnings", []) == [] or not any(
        "not found" in w for w in nodes["img/earth.gif"]["warnings"]
    )
    missing = IMAGE_MISSING_WARNING.format(file="fourcolors.gif", source=source.parent.name)
    assert missing in nodes["fourcolors.gif"]["warnings"]
    assert str(tmp_path) not in out.read_text()  # a screen must not say where it was converted
    assert not (tmp_path / "out" / "fourcolors.gif").exists()


def test_convert_folder_copies_image_assets_per_screen(tmp_path):
    from pydmconverter.react import convert_folder

    _image_screen(tmp_path)
    found, failed = convert_folder(tmp_path / "src", tmp_path / "out")
    assert (found, failed) == (1, [])
    assert (tmp_path / "out" / "img" / "earth.gif").is_file()


def test_image_outside_the_screen_folder_warns_and_is_not_copied(tmp_path):
    from pydmconverter.react import IMAGE_OUTSIDE_WARNING, copy_image_assets, convert_to_ir

    (tmp_path / "up.gif").write_bytes(b"x")
    (tmp_path / "src").mkdir()
    path = _write(tmp_path / "src", _image("up", "../up.gif", 10))
    ir = convert_to_ir(path)
    assert copy_image_assets(ir, path.parent, tmp_path / "out") == []
    (node,) = ir.root.children
    assert IMAGE_OUTSIDE_WARNING.format(file="../up.gif") in node.warnings


# --------------------------------------------------------------------------
# AdjustSizeToContents
# --------------------------------------------------------------------------
def _sub(tmp_path: Path, name: str, w: int, h: int) -> None:
    (tmp_path / name).write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">{_geom(0, 0, w, h)}'
        f'<widget class="caLabel" name="l">{_geom(0, 0, 10, 10)}{_str("text", "x")}</widget></widget>\n</ui>\n',
        encoding="utf-8",
    )


def test_adjust_sizes_grid_cells_to_the_included_file(tmp_path):
    """caqtdm_lib.cpp:3068-3073: with adjustSizeToContents (default true, cainclude.cpp:58) the include
    becomes cols x file width + spacing + margin; tests.ui caInclude_9 ($(FILE)=object_quad, 256x100,
    Box 10) was clipped to 215x60."""
    _sub(tmp_path, "panel.ui", 256, 100)
    extra = _enum("frameShape", "Box") + _num("frameLineWidth", 10)
    group = _group(tmp_path, _include("A=QUAD2", geom=(40, 10, 255, 100), extra=extra))
    assert _places(group) == [(20, 20, 256, 100)]
    assert (group["geometry"]["width"], group["geometry"]["height"]) == (296, 140)
    assert not any("not read" in w for w in group.get("warnings", []))


def test_adjust_row_column_with_spacing(tmp_path):
    """tests.ui caInclude_10: RowColumn, maximumLines 2, 3 items, spacing 10, Box 4 (margin 16)."""
    _sub(tmp_path, "panel.ui", 100, 50)
    extra = (
        _enum("stacking", "RowColumn")
        + _num("maximumLines", 2)
        + _num("numberOfItems", 3)
        + _num("horizontalSpacing", 10)
        + _num("verticalSpacing", 10)
        + _enum("frameShape", "Box")
        + _num("frameLineWidth", 4)
    )
    group = _group(tmp_path, _include("", geom=(0, 0, 20, 20), extra=extra))
    assert _places(group) == [(8, 8, 100, 50), (8, 68, 100, 50), (118, 8, 100, 50)]
    assert (group["geometry"]["width"], group["geometry"]["height"]) == (226, 126)


def test_adjust_positions_keeps_the_file_size_and_grows_to_the_far_edge(tmp_path):
    """caqtdm_lib.cpp:3010-3022, 3088: Positions instances keep their own size; the include becomes the
    far edge + margin. macrotest2's 125x43 include gave instances 1 px tall; it has 5, not 6."""
    _sub(tmp_path, "panel.ui", 64, 20)
    macro = "T=1,[20,20];T=2,[30,50];[60,80],T=3;[MOVE_X,MOVE_Y],T=4;T=5,[MOVE_Y,MOVE_X];"
    group = _group(tmp_path, _include(macro, geom=(16, 120, 125, 43), extra=_enum("stacking", "Positions")))
    assert _places(group) == [(20, 20, 64, 20), (30, 50, 64, 20), (60, 80, 64, 20), (0, 0, 64, 20), (0, 0, 64, 20)]
    assert (group["geometry"]["width"], group["geometry"]["height"]) == (124, 100)


def test_adjust_false_keeps_the_saved_box(tmp_path):
    """includetest cainclude_2 (adjustSizeToContents false): the saved box stays and clips."""
    _sub(tmp_path, "panel.ui", 64, 200)
    extra = '<property name="adjustSizeToContents"><bool>false</bool></property>'
    group = _group(tmp_path, _include("A=1", geom=(23, 31, 20, 80), extra=extra))
    assert (group["geometry"]["width"], group["geometry"]["height"]) == (20, 80)
    assert _places(group) == [(0, 0, 20, 80)]


def test_unreadable_file_keeps_the_derived_size_with_a_warning(tmp_path):
    group = _group(tmp_path, _include("A=1", filename="$(F).ui"))
    assert _places(group) == [(0, 0, 300, 100)]
    assert any("not read" in w and "adjustSizeToContents" in w for w in group["warnings"])


# --------------------------------------------------------------------------
# .prc screens
# --------------------------------------------------------------------------
PRC = (
    "#!grid 2\n#channel name   type   args\n"
    'comment comment -span 2 -fg "#ff00ff" some test devices\n'
    "$(A):SOL:1\t\tformRead\n$(A):IST:2\t\tformRead 7.3f -cegu mA\n"
    "$(A):X  wheelswitch\n"
)


def test_prc_generation_lays_out_comment_and_form_read(tmp_path):
    """caQtDM_Parsers/prcParserSrc/parseprcfile.cpp: a comment spanning both super columns (emitComment
    :864-887), formRead = transparent channel-name caLabel + caLineEdit (:841-862, :731-761, :909-939)."""
    from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir as convert

    document, warnings = include.prc_to_ui(PRC, "test.prc")
    path = tmp_path / "test.prc.ui"
    path.write_text(document, encoding="utf-8")
    wire = to_wire_dict(convert(path))
    assert validate_screen_json(wire) == []
    nodes = []

    def walk(n):
        nodes.append(n)
        for c in n.get("children", []):
            walk(c)

    walk(wire["root"])
    texts = [n["props"].get("text") for n in nodes if n["type"] == "text-label"]
    assert "some test devices" in texts and "$(A):SOL:1" in texts or "${A}:SOL:1" in texts
    pvs = [n["props"].get("pv") for n in nodes if n["type"] == "pv-label"]
    assert pvs == ["${A}:SOL:1", "${A}:IST:2"]
    assert any("wheelswitch" in w and "line 6" in w for w in warnings)


def test_convert_file_writes_the_prc_screen_beside_the_output(tmp_path):
    from pydmconverter.react import convert_file

    (tmp_path / "test.prc").write_text(PRC, encoding="utf-8")
    source = _write(tmp_path, _include("A=QUAD;A=QUAD1", filename="test.prc", geom=(0, 0, 300, 300)))
    out = tmp_path / "out"
    convert_file(source, out / "screen.screen.json")
    written = out / "test.prc.screen.json"
    assert written.is_file()
    import json

    wire = json.loads(written.read_text())
    assert validate_screen_json(wire) == []
    assert any("wheelswitch" in w for w in wire["root"].get("warnings", []))
    assert wire["metadata"]["colorMode"] == "light"
    assert not (out / "test.screen.json").exists()


def _prc_wire(tmp_path: Path) -> dict:
    from pydmconverter.react import prc_file_to_ir

    path = tmp_path / "test.prc"
    path.write_text(PRC, encoding="utf-8")
    wire = to_wire_dict(prc_file_to_ir(path))
    assert validate_screen_json(wire) == []
    return wire


def test_included_screen_metadata_states_color_mode_light(tmp_path):
    """A caInclude embeds a separately converted screen; that screen, a ``.ui`` or a ``.prc``, is
    a caQtDM screen and states ``metadata.colorMode: light`` like its host."""
    panel = tmp_path / "panel.ui"
    panel.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="caFrame" name="Form">\n{_geom(0, 0, 300, 100)}\n</widget>\n</ui>\n',
        encoding="utf-8",
    )
    host = _convert(tmp_path, _include(None))
    embedded = to_wire_dict(caqtdm_file_to_ir(panel))
    assert validate_screen_json(embedded) == []
    assert host["metadata"]["colorMode"] == "light"
    assert embedded["metadata"]["colorMode"] == "light"
    assert _prc_wire(tmp_path)["metadata"]["colorMode"] == "light"


def _walk(node: dict) -> list[dict]:
    found = [node]
    for child in node.get("children", []):
        found += _walk(child)
    return found


def test_prc_readouts_carry_the_alarm_colour_on_their_background(tmp_path):
    """ParsePrcFile::writeLineEditWidget gives every formRead readout
    colorMode Alarm_Default and alarmHandling onBackground (caQtDM_Parsers/prcParserSrc/parseprcfile.cpp:
    743-745), so its background follows the channel's severity. Each readout carries the caLineEdit
    path's alarm-colour rule on backgroundColor, triggered by its own channel."""
    readouts = [n for n in _walk(_prc_wire(tmp_path)["root"]) if n["type"] == "pv-label"]
    assert [n["props"]["pv"] for n in readouts] == ["${A}:SOL:1", "${A}:IST:2"]
    for node in readouts:
        rules = [r for r in node.get("rules", []) if r["targetProperty"] == "backgroundColor"]
        assert len(rules) == 1, node
        assert [pv["name"] for pv in rules[0]["pvs"]] == [node["props"]["pv"]]
        expressions = [c["expression"] for c in rules[0]["conditions"]]
        assert any("severity" in e and "==2" in e for e in expressions)


def test_prc_readouts_show_white_text_at_major(tmp_path):
    """At MAJOR a caLineEdit in Alarm_Default with onBackground takes its text colour from its
    own background (caQtDM_QtControls/src/calineedit.cpp:193-201), white for a prc readout (the parser's
    ``caLineEdit {background: white}`` sheet), so the text is white on red. A rule on foregroundColor
    carries it: MAJOR gives the background colour, anything else the readout's own text colour."""
    readouts = [n for n in _walk(_prc_wire(tmp_path)["root"]) if n["type"] == "pv-label"]
    assert readouts
    for node in readouts:
        (rule,) = [r for r in node.get("rules", []) if r["targetProperty"] == "foregroundColor"]
        assert [pv["name"] for pv in rule["pvs"]] == [node["props"]["pv"]]
        assert rule["conditions"] == [{"expression": "severity({0})==2", "value": node["props"]["backgroundColor"]}]
        assert node["props"]["backgroundColor"].lower().startswith("#ffffff")
        assert rule["default"] == node["props"]["foregroundColor"]
    ids = [r["id"] for n in _walk(_prc_wire(tmp_path)["root"]) for r in n.get("rules", [])]
    assert len(ids) == len(set(ids))


def test_prc_panel_colour_is_the_screen_background(tmp_path):
    """ParsePrcFile::generate styles the panel with
    ``QWidget#centralWidget {background: <#!qtbg, default (218,218,218)>}`` (parseprcfile.cpp:514-517).
    A plain QWidget paints a stylesheet background, and the central widget fills the window, so the
    screen background is #dadada; no warning says it is dropped."""
    wire = _prc_wire(tmp_path)
    assert wire["root"]["props"].get("backgroundColor", "").lower() == "#dadada"
    every = [w for n in _walk(wire["root"]) for w in n.get("warnings", [])]
    assert not any("centralWidget" in w and "background" in w for w in every)


def test_prc_monospaced_font_loss_warns_truthfully(tmp_path):
    """The prc parser sets the font family Lucida Sans Typewriter 10 pt on every label and
    readout (parseprcfile.cpp:39, :714, :759). The registry has no font family, so the size is carried
    (13 px on the labels, whose fontScaleMode is None; the readouts keep caLineEdit's fit-to-box) and
    the loss of the monospaced family warns on the root."""
    wire = _prc_wire(tmp_path)
    labels = [n for n in _walk(wire["root"]) if n["type"] == "text-label"]
    assert labels and all(n["props"].get("fontSize") == 13 for n in labels)
    assert any("Lucida Sans Typewriter 10 pt is monospaced" in w for w in wire["root"].get("warnings", []))


# --------------------------------------------------------------------------
# AutoFillBackground
# --------------------------------------------------------------------------
_AUTO_FILL = '<property name="autoFillBackground"><bool>true</bool></property>'


def _tab_page(inner: str) -> str:
    """tests.ui tabWidget: ``QTabWidget::tab > QWidget >QWidget {background: wheat;}`` on its pages."""
    sheet = _str("styleSheet", "QTabWidget::tab > QWidget >QWidget {background: wheat;}")
    return (
        f'<widget class="QTabWidget" name="tabs">{_geom(0, 0, 590, 490)}{sheet}'
        f'<widget class="QWidget" name="page"><attribute name="title"><string>p</string></attribute>{inner}</widget>'
        "</widget>"
    )


def test_auto_fill_include_is_filled_with_the_page_background(tmp_path):
    """tests.ui caInclude_10 (recursive_bad, autoFillBackground true, L2531-2533): Qt fills
    an autoFillBackground widget with its palette Window (QWidget::autoFillBackground), and the tab
    page's stylesheet background reaches it, so caQtDM draws it opaque wheat over the prc include
    beneath. The fill is the frame node behind the instances; the include keeps its z-order above the
    earlier sibling."""
    below = _include("A=1", name="under", filename="test.prc", geom=(10, 10, 200, 100))
    above = _include("A=1", name="over", geom=(50, 50, 200, 100), extra=_AUTO_FILL + _enum("frameShape", "Box"))
    page = _find(_convert(tmp_path, _tab_page(below + above))["root"], "tabs")["children"][0]
    groups = [c for c in page["children"] if c["type"] == "group"]
    assert len(groups) == 2
    frame = groups[1]["children"][0]
    assert frame["type"] == "frame"
    assert frame["props"]["shape"] == "box" and frame["props"]["shadow"] == "plain"
    # the fill is the frame's backgroundColor, under the edge and the instances
    assert frame["props"]["backgroundColor"].lower().startswith("#f5deb3")
    assert frame.get("children", []) == []
    assert "backgroundColor" not in groups[0]["children"][0]["props"]
    assert not any(c["type"] == "rectangle" for c in groups[0]["children"][0].get("children", []))


def test_auto_fill_without_a_frame_is_a_filled_no_frame_node(tmp_path):
    """With frameShape NoFrame the include still paints its Window colour; with nothing
    above it setting one, that is Qt's default palette Window (#efefef)."""
    group = _group(tmp_path, _include("A=1", extra=_AUTO_FILL))
    frame = group["children"][0]
    assert frame["type"] == "frame"
    assert frame["props"]["shape"] == "no-frame"
    assert frame["props"]["backgroundColor"].lower().startswith("#efefef")
    assert frame.get("children", []) == []
    assert [c["type"] for c in group["children"]] == ["frame", "embedded-display"]


def test_auto_fill_takes_the_nearest_palette_window(tmp_path):
    """A palette Window role set on an ancestor propagates down (QWidget::setPalette), so
    the include fills with it."""
    palette = (
        '<property name="palette"><palette><active><colorrole role="Window"><brush brushstyle="SolidPattern">'
        '<color alpha="255"><red>10</red><green>20</green><blue>30</blue></color></brush></colorrole></active>'
        "<inactive/><disabled/></palette></property>"
    )
    body = f'<widget class="QWidget" name="box">{_geom(0, 0, 400, 300)}{palette}{_include("A=1", extra=_AUTO_FILL)}</widget>'
    group = _group(tmp_path, body)
    assert group["children"][0]["props"]["backgroundColor"].lower().startswith("#0a141e")


def test_include_without_auto_fill_has_no_fill(tmp_path):
    group = _group(tmp_path, _include("A=1", extra=_enum("frameShape", "Box")))
    assert "backgroundColor" not in group["children"][0]["props"]
    assert group["children"][0].get("children", []) == []


def test_prc_labels_fit_the_macro_values_of_the_includes(tmp_path):
    """tests caInclude_8, "QUAD1:SOL::" clipped: caQtDM substitutes the include's
    macros into the prc channel-name label, and the prc grid layout (parseprcfile.cpp:534-571, label
    minimumSize from the measured text, :698-701) widens the column to the shown text. The written prc
    screen sizes each label for the widest text among the includes that show it."""
    import json

    from pydmconverter.react import convert_file

    (tmp_path / "test.prc").write_text(PRC, encoding="utf-8")
    source = _write(tmp_path, _include("A=QUAD;A=QUAD1", filename="test.prc", geom=(0, 0, 300, 300)))
    out = tmp_path / "out"
    convert_file(source, out / "screen.screen.json")
    wire = json.loads((out / "test.prc.screen.json").read_text())
    label = next(n for n in _walk(wire["root"]) if n["type"] == "text-label" and n["props"].get("text") == "$(A):SOL:1")
    assert label["geometry"]["width"] >= 8 * len("QUAD1:SOL:1")


def test_include_without_filename_draws_no_box(tmp_path):
    """tests graphics/Popup cainclude_5: caQtDM returns before it sets the frame when the
    include has no filename (cainclude.cpp:204-207), so there is no box and no frame warning, only the
    no-file warning."""
    extra = _enum("frameShape", "Box") + _enum("frameShadow", "Plain") + _num("frameLineWidth", 5)
    extra += _str("frameColor", "#a41a1c")
    group = _group(tmp_path, _include(None, filename="", extra=extra))
    assert group.get("children", []) == []
    assert any("no filename" in w for w in group["warnings"])
    assert not any("a41a1c" in w.lower() or "px" in w for w in group["warnings"])


def test_include_with_filename_keeps_its_box(tmp_path):
    extra = _enum("frameShape", "Box") + _num("frameLineWidth", 5) + _str("frameColor", "#a41a1c")
    group = _group(tmp_path, _include(None, extra=extra))
    assert any(c["type"] == "frame" for c in group["children"])


def test_include_without_filename_keeps_its_fill(tmp_path):
    extra = _enum("frameShape", "Box") + _AUTO_FILL
    group = _group(tmp_path, _include(None, filename="", extra=extra))
    (child,) = group["children"]
    assert child["type"] == "frame" and child["props"].get("shape", "NoFrame") != "Box"
