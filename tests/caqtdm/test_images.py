"""Tests for the caQtDM image lowerer (:mod:`pydmconverter.caqtdm.widgets.images`).

Rules (ND-12, ND-16; caQtDM source at bf3df34):

- caCamera -> ``live-image``: ``channelData`` / ``channelWidth`` / ``channelHeight`` -> ``pv`` / ``widthChannel`` /
  ``heightChannel``; every ``colorMode`` -> ``encoding`` (``YUV421`` -> ``yuv421``; ``Mono`` omitted), ``packMode``
  -> ``packing``, ``ColorMap`` -> ``colorMap``, ``customColorMap`` split on ``;`` (``cacamera.h:221``),
  ``discreteCustomColorMap``, ``automaticLevels`` false -> ``levels: fixed``, integer ``minLevel`` / ``maxLevel``
  -> the level, other text -> a level channel (``cacamera.cpp:930-942``), ``Zoom`` Yes -> ``fit``,
  ``simpleZoomedView`` -> ``simpleView``, the ROI read (four or more entries, the first four non-empty,
  lib:1957-1967).
- ROI writes: only a full-view caCamera whose ``ROI_writeChannels`` is cut to four non-empty entries and
  whose write type needs four writes; otherwise no ``roiWriteType``, and ``images.ROI_NOT_WRITTEN_REASON`` only
  for a type other than ``none`` / ``point`` on a list that does not qualify;
  ``images.ROI_POINT_REASON`` for a ``point`` camera on a two-entry list.
- caScan2D -> ``live-image`` in scan mode: ``channelYCPT`` -> ``rowChannel``, ``channelYNEWDATA`` ->
  ``newScanChannel``, ``colorMap: wavelength`` when unset (``cascan2d.cpp:68``); the ROI read needs exactly four
  entries (lib:3692); never writes.
- ND-16 warnings: combo boxes (and the compressed encodings only they select), override channels, X/Y averages,
  save-data channels and the MDA reload.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.caqtdm import guards
from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.caqtdm.passes import walk as _walk
from pydmconverter.caqtdm.widgets import images
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import boolean as _bool, enum as _enum, geom as _geom, string as _str


def _camera(*props: str, name: str = "cam") -> str:
    return f'<widget class="caCamera" name="{name}">{_geom(10, 20, 400, 300)}{"".join(props)}</widget>'


def _scan(*props: str, name: str = "scan") -> str:
    return f'<widget class="caScan2D" name="{name}">{_geom(10, 20, 400, 300)}{"".join(props)}</widget>'


def _convert(tmp_path: Path, body: str) -> dict:
    path = tmp_path / "screen.ui"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 800, 600)}\n{body}\n</widget>\n</ui>\n',
        encoding="utf-8",
    )
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    assert validate_screen_json(wire) == []
    return wire


def _nodes(node: dict) -> list[dict]:
    found = [node]
    for child in node.get("children", []):
        found.extend(_nodes(child))
    return found


def _image(wire: dict) -> dict:
    (node,) = [n for n in _nodes(wire["root"]) if n.get("type") == "live-image"]
    return node


def _warnings(node: dict) -> list[str]:
    return [w if isinstance(w, str) else w.get("message", str(w)) for w in node.get("warnings", [])]


def _roi(prefix: str, channels: str, write_type: str, marker: str = "box", cls: str = "caCamera") -> str:
    return (
        _str(f"ROI_{prefix}Channels", channels)
        + _enum(f"ROI_{prefix}Type", f"{cls}::ROI_type::{write_type}")
        + _enum(f"ROI_{prefix}markerType", f"{cls}::ROI_markertype::{marker}")
    )


def _assert_writes_nothing(node: dict) -> None:
    """No ROI write and no ND-12 reason: the camera simply does not write."""
    props = node["props"]
    for absent in ("roiWriteType", "roiWriteChannels", "roiWriteMarker", "writesBlockedReason"):
        assert absent not in props
    assert not any("made read-only" in w for w in _warnings(node))


def _assert_not_written(node: dict, reason: str = images.ROI_NOT_WRITTEN_REASON) -> None:
    """ND-12: no ROI write, ``reason`` stated, never faded."""
    props = node["props"]
    assert props["writesBlockedReason"] == guards.WRITES_BLOCKED_REASON.format(reasons=reason)
    for absent in ("roiWriteType", "roiWriteChannels", "roiWriteMarker"):
        assert absent not in props
    assert props.get("enabled") is not False
    assert reason in props["hoverLabel"]
    assert [w for w in _warnings(node) if "made read-only" in w] == [
        guards.READ_ONLY_WARNING.format(widget="cam", reason=reason)
    ]


# --- writing cameras ---------------------------------------------------------------------


@pytest.mark.writes("caCamera")
def test_tests_ui_cacamera_writes_center_size(tmp_path):
    """tests.ui ``cacamera``: simple view off, ``FIGX;FIGY;FIGW;FIGH;`` (five entries, the first
    four non-empty) cut to four, centre/size; every other prop lowered as caQtDM builds it."""
    body = _camera(
        _str("channelData", 'MTEST-CAQTDM-CAMERA:FPICTURE.{"caqtdm_monitor":{"maxdisplayrate":20}}'),
        _str("channelWidth", "MTEST-CAQTDM-CAMERA:WIDTH"),
        _str("channelHeight", "MTEST-CAQTDM-CAMERA:HEIGHT"),
        _bool("simpleZoomedView", False),
        _enum("Zoom", "caCamera::zoom::Yes"),
        _bool("automaticLevels", True),
        _str("minLevel", "800"),
        _str("maxLevel", "4500"),
        _enum("ColorMap", "caCamera::colormap::mono_to_wavelength"),
        _roi("read", "FIGX;FIGY;FIGW;FIGH", "xycenter_width_height", "box_crosshairs"),
        _roi("write", "FIGX;FIGY;FIGW;FIGH;", "xycenter_width_height"),
    )
    node = _image(_convert(tmp_path, body))
    assert node["props"] == {
        "pv": "MTEST-CAQTDM-CAMERA:FPICTURE",
        "widthChannel": "MTEST-CAQTDM-CAMERA:WIDTH",
        "heightChannel": "MTEST-CAQTDM-CAMERA:HEIGHT",
        "colorMap": "wavelength",
        "minLevel": 800,
        "maxLevel": 4500,
        "fit": True,
        "roiReadChannels": ["FIGX", "FIGY", "FIGW", "FIGH"],
        "roiReadType": "center-size",
        "roiReadMarker": "box-crosshairs",
        "roiWriteChannels": ["FIGX", "FIGY", "FIGW", "FIGH"],
        "roiWriteType": "center-size",
        "hoverShowsChannels": True,
    }


@pytest.mark.writes("caCamera")
def test_camera_expert_ui_writes_upper_left_lower_right_through_its_macros(tmp_path):
    """CameraExpert.ui ``cacamera`` (no simple-view property, absent = false): each of the four
    entries goes through the channel path, so its ``$(NAME)`` macro is in IR form."""
    body = _camera(
        _str("channelData", "$(NAME):FPICTURE"),
        _roi("write", "$(NAME):CURSORX1;$(NAME):CURSORY1;$(NAME):CURSORX2;$(NAME):CURSORY2", "xyUpleft_xyLowright"),
    )
    node = _image(_convert(tmp_path, body))
    assert node["props"]["roiWriteChannels"] == [
        "${NAME}:CURSORX1",
        "${NAME}:CURSORY1",
        "${NAME}:CURSORX2",
        "${NAME}:CURSORY2",
    ]
    assert node["props"]["roiWriteType"] == "upper-left-lower-right"
    assert "roiWriteMarker" not in node["props"]  # box, caQtDM's default (cacamera.cpp:122-123)
    assert "writesBlockedReason" not in node["props"]


@pytest.mark.writes("caCamera")
@pytest.mark.parametrize(("qt", "ir"), [("xy1_xy2", "corners"), ("xyUpleft_xyLowright", "upper-left-lower-right")])
def test_four_channel_types_write(tmp_path, qt, ir):
    node = _image(_convert(tmp_path, _camera(_roi("write", "SR:a;SR:b;SR:c;SR:d", qt, "arrow"))))
    assert node["props"]["roiWriteType"] == ir
    assert node["props"]["roiWriteChannels"] == ["SR:a", "SR:b", "SR:c", "SR:d"]
    assert node["props"]["roiWriteMarker"] == "arrow"


@pytest.mark.writes("caCamera")
def test_roi_write_addresses_go_into_the_multi_address_record_only(tmp_path, monkeypatch):
    """The four ROI addresses are the camera's multi-address writer record; its frame pv is a read
    channel and never a ``ctx.writers`` entry."""
    seen: dict = {}
    real = guards.run

    def run(ctx):
        widget = next(w for w in _walk(ctx.screen.root) if w.name == "cam")
        seen["multi"] = ctx.multi_writers.get(id(widget))
        seen["single"] = ctx.writers.get(id(widget))
        real(ctx)

    monkeypatch.setattr(guards, "run", run)
    _convert(tmp_path, _camera(_str("channelData", "SR:image"), _roi("write", "SR:a;SR:b;SR:c;SR:d", "xy1_xy2")))
    assert seen == {"multi": ["SR:a", "SR:b", "SR:c", "SR:d"], "single": None}


# --- cameras that write nothing --------------------------------------------------


@pytest.mark.writes("caCamera")
def test_point_camera_on_a_qualifying_list_writes_nothing_without_a_reason(tmp_path):
    """camera.ui / softImage.ui ``cacamera``, ``xy_only`` on a four-entry list. A point
    needs two channels and never matches the cut list: no ``roiWriteType`` and no ND-12 reason."""
    body = _camera(
        _bool("simpleZoomedView", False),
        _enum("colorMode", "caCamera::RGB1_CA"),
        _enum("packMode", "caCamera::MSB12Bit"),
        _roi("read", "FIGX;FIGY;FIGW;FIGH", "xy_only", "box_crosshairs"),
        _roi("write", "FIGX;FIGY;FIGW;FIGH;", "xy_only", "box_crosshairs"),
    )
    node = _image(_convert(tmp_path, body))
    _assert_writes_nothing(node)
    assert node["props"]["roiReadType"] == "point"
    assert (node["props"]["encoding"], node["props"]["packing"]) == ("rgb1", "msb12")


@pytest.mark.writes("caCamera")
@pytest.mark.parametrize("channels", ["SR:a;SR:b", "SR:a;", " ;SR:b"])
def test_point_camera_on_a_two_entry_list_states_its_reason(tmp_path, channels):
    """ND-12: an ``xy_only`` camera whose list has exactly two entries, not both blank. caQtDM never sets
    the list up (caqtdm_lib.cpp:1962) and writes the point to those raw names (:11133-11136, 11186-11198); the
    camera writes nothing and says why with :data:`images.ROI_POINT_REASON`."""
    body = _camera(_bool("simpleZoomedView", False), _roi("write", channels, "xy_only"))
    _assert_not_written(_image(_convert(tmp_path, body)), images.ROI_POINT_REASON)


@pytest.mark.writes("caCamera")
def test_point_camera_in_simple_view_states_no_reason(tmp_path):
    """A simple-view camera never writes, so a two-entry point list states nothing."""
    body = _camera(_bool("simpleZoomedView", True), _roi("write", "SR:a;SR:b", "xy_only"))
    _assert_writes_nothing(_image(_convert(tmp_path, body)))


@pytest.mark.writes("caCamera")
@pytest.mark.parametrize("channels", ["FIGX;FIGY;FIGW;FIGH;", "SR:a;;SR:c;SR:d", "SR:a"])
def test_simple_view_camera_writes_nothing_without_a_reason(tmp_path, channels):
    """camera.ui / softImage.ui ``cacamera_2``, centre/size in simple view; a simple-view camera never
    writes, whatever its list, and states no reason."""
    body = _camera(_bool("simpleZoomedView", True), _roi("write", channels, "xycenter_width_height"))
    node = _image(_convert(tmp_path, body))
    _assert_writes_nothing(node)
    assert node["props"]["simpleView"] is True


@pytest.mark.writes("caCamera")
@pytest.mark.parametrize(
    "props",
    [
        # tests.ui cacamera_2: type none
        (_enum("ROI_writeType", "caCamera::ROI_type::none"),),
        # tests.ui cacamera_3: no ROI at all
        (),
        # a list, type unset (caQtDM's default none, cacamera.cpp:121)
        (_str("ROI_writeChannels", "SR:a;SR:b;SR:c;SR:d"),),
        # type none on a list that does not qualify
        (_str("ROI_writeChannels", "SR:a"), _enum("ROI_writeType", "caCamera::ROI_type::none")),
        # point on a list caQtDM writes nothing to either: one or three entries (caqtdm_lib.cpp:11186-11190)
        (_str("ROI_writeChannels", "SR:a"), _enum("ROI_writeType", "caCamera::ROI_type::xy_only")),
        (_str("ROI_writeChannels", "SR:a;SR:b;SR:c"), _enum("ROI_writeType", "caCamera::ROI_type::xy_only")),
        # ... or two blank entries
        (_str("ROI_writeChannels", " ; "), _enum("ROI_writeType", "caCamera::ROI_type::xy_only")),
        # A four-channel type with no list at all
        (_enum("ROI_writeType", "caCamera::ROI_type::xyUpleft_xyLowright"),),
        # ... or an empty one
        (_str("ROI_writeChannels", ""), _enum("ROI_writeType", "caCamera::ROI_type::xy1_xy2")),
    ],
)
def test_type_none_unset_or_point_writes_nothing_without_a_reason(tmp_path, props):
    _assert_writes_nothing(_image(_convert(tmp_path, _camera(*props))))


@pytest.mark.writes("caCamera")
@pytest.mark.parametrize(
    "channels",
    [
        "SR:a;SR:b;SR:c",  # three entries
        "SR:a;;SR:c;SR:d",  # a blank entry among the first four
        "SR:a;SR:b;SR:c; ",  # the fourth entry blank after trimming
    ],
)
def test_four_channel_type_on_a_list_that_does_not_qualify_states_nd12(tmp_path, channels):
    """ND-12: caQtDM writes the raw names then; here nothing is written and the reason is stated."""
    props = [_enum("ROI_writeType", "caCamera::ROI_type::xyUpleft_xyLowright"), _str("ROI_writeChannels", channels)]
    _assert_not_written(_image(_convert(tmp_path, _camera(*props))))


@pytest.mark.writes("caCamera")
def test_first_four_of_a_longer_list_are_written(tmp_path):
    """lib:1960-1966: four or more entries; only the first four are set up (a fifth, even blank, is ignored)."""
    node = _image(_convert(tmp_path, _camera(_roi("write", "SR:a;SR:b;SR:c;SR:d;SR:e", "xy1_xy2"))))
    assert node["props"]["roiWriteChannels"] == ["SR:a", "SR:b", "SR:c", "SR:d"]


# --- caScan2D ---------------------------------------------------------------------------------


def test_tests_ui_cascan2d_list_with_type_unset_writes_nothing_without_a_reason(tmp_path):
    """tests.ui ``cascan2d`` has a write list and no type: no ROI write and no
    reason; the scan's row and new-scan channels and caScan2D's wavelength map are stated."""
    body = _scan(
        _str("channelData", "TEST:scan1.D03DA"),
        _str("channelWidth", "TEST:scan1.NPTS"),
        _str("channelHeight", "TEST:scan2.NPTS"),
        _enum("Zoom", "caScan2D::zoom::Yes"),
        _str("channelYCPT", 'TEST:scan2.CPT.{"caqtdm_monitor":{"maxdisplayrate":10}}'),
        _str("channelYNEWDATA", "TEST:scan2.DATA"),
        _bool("automaticLevels", False),
        _str("minLevel", "0"),
        _str("maxLevel", "65535"),
        _str("ROI_writeChannels", "roi:x;roi:y;roi:w;roi:h"),
        _str("customColorMap", "2;3;4;5;7;8"),
    )
    node = _image(_convert(tmp_path, body))
    assert node["props"] == {
        "pv": "TEST:scan1.D03DA",
        "widthChannel": "TEST:scan1.NPTS",
        "heightChannel": "TEST:scan2.NPTS",
        "colorMap": "wavelength",
        "customColors": ["2", "3", "4", "5", "7", "8"],
        "levels": "fixed",
        "minLevel": 0,
        "maxLevel": 65535,
        "fit": True,
        "rowChannel": "TEST:scan2.CPT",
        "newScanChannel": "TEST:scan2.DATA",
        "hoverShowsChannels": True,
    }
    _assert_writes_nothing(node)


@pytest.mark.parametrize("write_type", ["xycenter_width_height", "xy_only"])
def test_scan_with_a_write_list_and_a_type_states_nd12(tmp_path, write_type):
    """ND-12: a caScan2D drag writes nothing; a write list with a type other than none says why."""
    body = _scan(_roi("write", "roi:x;roi:y;roi:w;roi:h", write_type, cls="caScan2D"), name="cam")
    _assert_not_written(_image(_convert(tmp_path, body)))


def test_scan_with_a_type_and_no_list_writes_nothing_without_a_reason(tmp_path):
    body = _scan(_enum("ROI_writeType", "caScan2D::ROI_type::xy1_xy2"))
    _assert_writes_nothing(_image(_convert(tmp_path, body)))


def test_scan_states_its_colour_map(tmp_path):
    node = _image(_convert(tmp_path, _scan(_enum("ColorMap", "caScan2D::colormap::grey"))))
    assert node["props"]["colorMap"] == "grey"
    node = _image(_convert(tmp_path, _scan(_enum("ColorMap", "caScan2D::spectrum_jet"))))
    assert node["props"]["colorMap"] == "jet"


@pytest.mark.parametrize(
    ("channels", "expected"),
    [("roi:x;roi:y;roi:w;roi:h", ["roi:x", "roi:y", "roi:w", "roi:h"]), ("roi:x;roi:y;roi:w;roi:h;", None)],
)
def test_scan_roi_read_needs_exactly_four_entries(tmp_path, channels, expected):
    """lib:3692-3698: a scan sets up its ROI read only from exactly four non-empty entries."""
    node = _image(_convert(tmp_path, _scan(_roi("read", channels, "xy1_xy2", cls="caScan2D"))))
    assert node["props"].get("roiReadChannels") == expected
    assert ("roiReadType" in node["props"]) is (expected is not None)


def test_camera_roi_read_takes_the_first_four_of_a_longer_list(tmp_path):
    """lib:1957-1967: a camera reads with four or more entries, the first four non-empty."""
    node = _image(_convert(tmp_path, _camera(_roi("read", "SR:a;SR:b;SR:c;SR:d;", "xy1_xy2", "line"))))
    assert node["props"]["roiReadChannels"] == ["SR:a", "SR:b", "SR:c", "SR:d"]
    assert (node["props"]["roiReadType"], node["props"]["roiReadMarker"]) == ("corners", "line")
    node = _image(_convert(tmp_path, _camera(_roi("read", "SR:a;SR:b;;SR:d", "xy1_xy2"))))
    assert "roiReadChannels" not in node["props"] and "roiReadType" not in node["props"]


# --- props ---------------------------------------------------------------------------------------------


_ENCODINGS = [
    ("Mono12p", "mono12p"),
    ("Mono10p", "mono10p"),
    ("Mono10Packed", "mono10packed"),
    ("Mono8", "mono8"),
    ("RGB1_CA", "rgb1"),
    ("RGB2_CA", "rgb2"),
    ("RGB3_CA", "rgb3"),
    ("BayerRG_8", "bayer-rg8"),
    ("BayerGB_8", "bayer-gb8"),
    ("BayerGR_8", "bayer-gr8"),
    ("BayerBG_8", "bayer-bg8"),
    ("BayerRG_12", "bayer-rg12"),
    ("BayerGB_12", "bayer-gb12"),
    ("BayerGR_12", "bayer-gr12"),
    ("BayerBG_12", "bayer-bg12"),
    ("RGB_8", "rgb8"),
    ("BGR_8", "bgr8"),
    ("RGBA_8", "rgba8"),
    ("BGRA_8", "bgra8"),
    ("YUV444", "yuv444"),
    ("YUV422", "yuv422"),
    ("YUV411", "yuv411"),
    ("YUV421", "yuv421"),
]


@pytest.mark.parametrize(("mode", "encoding"), _ENCODINGS)
def test_every_colour_mode_is_an_encoding(tmp_path, mode, encoding):
    node = _image(_convert(tmp_path, _camera(_enum("colorMode", f"caCamera::colormode::{mode}"))))
    assert node["props"]["encoding"] == encoding


def test_default_colour_mode_and_packing_are_omitted(tmp_path):
    node = _image(
        _convert(tmp_path, _camera(_enum("colorMode", "caCamera::Mono"), _enum("packMode", "caCamera::packNo")))
    )
    assert "encoding" not in node["props"] and "packing" not in node["props"]


@pytest.mark.parametrize(("mode", "packing"), [("MSB12Bit", "msb12"), ("LSB12Bit", "lsb12"), ("Reversed", "reversed")])
def test_pack_mode_is_packing(tmp_path, mode, packing):
    node = _image(_convert(tmp_path, _camera(_enum("packMode", f"caCamera::{mode}"))))
    assert node["props"]["packing"] == packing


@pytest.mark.parametrize(
    ("qt", "ir"),
    [
        ("as_is", None),
        ("color_to_mono", "grey"),
        ("mono_to_wavelength", "wavelength"),
        ("mono_to_hot", "hot"),
        ("mono_to_heat", "heat"),
        ("mono_to_jet", "jet"),
        ("mono_to_custom", "custom"),
    ],
)
def test_camera_colour_maps(tmp_path, qt, ir):
    node = _image(_convert(tmp_path, _camera(_enum("ColorMap", f"caCamera::{qt}"))))
    assert node["props"].get("colorMap") == ir


def test_custom_colours_keep_caqtdms_split(tmp_path):
    """cacamera.h:221: ``split(";")`` keeps empty entries."""
    body = _camera(_enum("ColorMap", "caCamera::mono_to_custom"), _str("customColorMap", "2;;9"))
    body = body.replace("</widget>", _bool("discreteCustomColorMap", True) + "</widget>")
    node = _image(_convert(tmp_path, body))
    assert node["props"]["customColors"] == ["2", "", "9"]
    assert node["props"]["discreteCustomColors"] is True


def test_level_text_that_is_no_integer_is_a_level_channel(tmp_path):
    """``isAlphaMinLevel`` (cacamera.cpp:930-942; lib:1947-1955): non-integer level text names a channel."""
    body = _camera(_bool("automaticLevels", False), _str("minLevel", "SR:min"), _str("maxLevel", " 12 "))
    node = _image(_convert(tmp_path, body))
    assert node["props"]["levels"] == "fixed"
    assert node["props"]["minLevelChannel"] == "SR:min"
    assert "minLevel" not in node["props"]
    assert node["props"]["maxLevel"] == 12
    assert "maxLevelChannel" not in node["props"]


def test_level_text_outside_qt_int_range_is_a_level_channel(tmp_path):
    """Qt's ``toInt`` fails on text past int32, so caQtDM treats it as a level channel name."""
    body = _camera(_str("minLevel", "-2147483648"), _str("maxLevel", "2147483648"))
    node = _image(_convert(tmp_path, body))
    assert node["props"]["minLevel"] == -2147483648
    assert node["props"]["maxLevelChannel"] == "2147483648"
    assert "maxLevel" not in node["props"]


def test_automatic_levels_and_no_zoom_are_the_defaults(tmp_path):
    node = _image(_convert(tmp_path, _camera(_bool("automaticLevels", True), _enum("Zoom", "caCamera::No"))))
    assert "levels" not in node["props"] and "fit" not in node["props"]


# --- ND-16 warnings -------------------------------------------------------------------------------------


def test_nd16_camera_combo_boxes_override_channels_and_averages_are_warned(tmp_path):
    body = _camera(
        _bool("showComboBoxes", True),
        _str("colorModeOverwriteChannel", "SR:mode"),
        _str("packingModeOverwriteChannel", "SR:pack"),
        _str("channelXaverage", "SR:xavg"),
        _str("channelYaverage", "SR:yavg"),
    )
    node = _image(_convert(tmp_path, body))
    warnings = _warnings(node)
    for expected in (
        images.COMBO_BOXES_WARNING.format(widget="cam"),
        images.OVERRIDE_CHANNEL_WARNING.format(
            widget="cam", prop="colorModeOverwriteChannel", channel="SR:mode", what="encoding"
        ),
        images.OVERRIDE_CHANNEL_WARNING.format(
            widget="cam", prop="packingModeOverwriteChannel", channel="SR:pack", what="packing"
        ),
        images.AVERAGE_CHANNEL_WARNING.format(widget="cam", prop="channelXaverage", channel="SR:xavg"),
        images.AVERAGE_CHANNEL_WARNING.format(widget="cam", prop="channelYaverage", channel="SR:yavg"),
    ):
        assert expected in warnings
    assert "Zlib" in images.COMBO_BOXES_WARNING and "JPG" in images.COMBO_BOXES_WARNING
    for prop in ("colorModeOverwriteChannel", "channelXaverage"):
        assert prop not in str(node["props"])


def test_nd16_scan_save_data_channels_and_mda_reload_are_warned(tmp_path):
    body = _scan(
        _str("channelYCPT", "TEST:scan2.CPT"),
        _str("channelSAVEDATA_PATH", "$(SAVEDATAPATH)"),
        _str("channelSAVEDATA_SUBDIR", "TEST:saveData_subDir"),
        _str("channelSAVEDATA_FILENAME", "TEST:saveData_fileName"),
    )
    warnings = _warnings(_image(_convert(tmp_path, body)))
    assert (
        images.SAVE_DATA_WARNING.format(widget="scan", prop="channelSAVEDATA_SUBDIR", channel="TEST:saveData_subDir")
        in warnings
    )
    assert images.MDA_RELOAD_WARNING.format(widget="scan") in warnings


def test_scan_without_all_save_data_channels_warns_no_mda_reload(tmp_path):
    body = _scan(_str("channelYCPT", "TEST:scan2.CPT"), _str("channelSAVEDATA_PATH", "/data"))
    warnings = _warnings(_image(_convert(tmp_path, body)))
    assert images.MDA_RELOAD_WARNING.format(widget="scan") not in warnings
