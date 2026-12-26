"""What the caQtDM front end leaves out, one asserting test per limit.

Each section names the limit it encodes and shows its outcome.
Where another module's fixture already shows the construct the test asserts on it; the
``oos-*`` fixtures cover the constructs no other fixture shows. Limits with no converter
outcome to show (the oracle, colour roles and stylesheets, resize scaling and changes to
CANOPY) are not tested here.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pydmconverter.caqtdm.channels import CHANNEL_FILTER_WARNING, UNSUPPORTED_PLUGIN_WARNING
from pydmconverter.caqtdm.classes import PLACEHOLDER_CLASSES
from pydmconverter.caqtdm.guards import CONNECTION_WARNING
from pydmconverter.caqtdm.ir_adapter import (
    INTERNAL_NOT_CARRIED_WARNING,
    INTERNAL_UNDEFINED_REASON,
    LAYOUT_APPROX_WARNING,
    caqtdm_file_to_ir,
)
from pydmconverter.caqtdm.visibility import CALC_NOT_CARRIED_WARNING
from pydmconverter.caqtdm.widgets import include, navigation
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json

FIXTURES = Path(__file__).parent / "fixtures"


def _ir(name: str):
    return caqtdm_file_to_ir(FIXTURES / f"{name}.ui")


def _wire(name: str) -> dict:
    wire = to_wire_dict(_ir(name))
    assert validate_screen_json(wire) == []
    return wire


def _nodes(node: dict):
    yield node
    for child in node.get("children", []):
        yield from _nodes(child)


def _warned(wire: dict, message: str) -> dict:
    """The one node carrying ``message`` among its warnings."""
    found = [node for node in _nodes(wire["root"]) if message in node.get("warnings", [])]
    assert len(found) == 1, f"expected one node warning {message!r}, found {len(found)}"
    return found[0]


def _all_warnings(wire: dict) -> list[str]:
    return [w for node in _nodes(wire["root"]) for w in node.get("warnings", [])]


# --------------------------------------------------------------------------
# "MEDM .adl, EDM and .prc files ... converting a sub-screen named with those suffixes.
#  The name is still rewritten to a screen name."
# --------------------------------------------------------------------------
def test_related_display_adl_subscreen_is_renamed_and_warned():
    wire = _wire("navigation-related")
    message = navigation.UNCONVERTED_SUBSCREEN_WARNING.format(widget="menu", file="old.adl", kind="MEDM")
    node = _warned(wire, message)
    text = json.dumps(node["props"])
    assert "old.screen.json" in text
    assert "old.adl" not in text


def test_include_adl_subscreen_is_renamed_and_warned():
    wire = _wire("include-positions")
    message = include.UNCONVERTED_SUBSCREEN_WARNING.format(widget="placed", file="$(DIR)/cell.adl", kind="MEDM")
    node = _warned(wire, message)
    text = json.dumps(node)
    assert "${DIR}/cell.screen.json" in text
    assert "cell.adl" not in json.dumps([n.get("props") for n in _nodes(node)])


# --------------------------------------------------------------------------
# "Placing widgets that sit inside Qt layouts. They keep the geometry warning."
# --------------------------------------------------------------------------
@pytest.mark.parametrize(("name", "rect"), [("inlayout", (19, 19, 182, 38)), ("cam", (19, 63, 182, 38))])
def test_widget_in_qt_layout_is_placed_approximately_with_warning(name, rect):
    """The box (10,10,200,100) less the 9 px margin, split in two along the
    QVBoxLayout with 6 px spacing; absolute on the canvas; the warning says it is approximated."""
    wire = _wire("oos-layout")
    node = _warned(wire, LAYOUT_APPROX_WARNING.format(name=name))
    assert tuple(node["geometry"].values()) == rect


# --------------------------------------------------------------------------
# "Widgets with no CANOPY equivalent become a placeholder that names the class and keeps
#  its properties."
# --------------------------------------------------------------------------
# The classes of the oos-placeholders fixture, in its order: widget w<n> has ``note`` n. A class with
# a lowerer keeps its widget there and is converted (caTable: a pv-table, caWaveTable: a
# waveform-table, caCamera and caScan2D: a live-image, and so on).
_CONVERTED_CLASSES = frozenset(
    {"caTable", "caClock", "caBitnames", "caMimeDisplay", "caWaveTable", "caCamera", "caScan2D", "caWaterfallPlot"}
)
_FIXTURE_CLASSES = sorted(PLACEHOLDER_CLASSES | _CONVERTED_CLASSES)


def test_placeholder_fixture_holds_every_placeholder_class():
    wire = _wire("oos-placeholders")
    placeholders = [node for node in wire["root"]["children"] if node["type"] == "unknown-widget"]
    classes = {node["props"]["originalClass"] for node in placeholders}
    assert classes == set(PLACEHOLDER_CLASSES)
    assert len(PLACEHOLDER_CLASSES) == 5


def test_placeholder_fixture_table_is_converted():
    """The fixture's caTable is a pv-table. Its ``channel``
    is not caTable's channel list, so the table has no rows and the property is dropped."""
    wire = _wire("oos-placeholders")
    (node,) = [n for n in wire["root"]["children"] if n["type"] == "pv-table"]
    assert "channels" not in node["props"]
    assert node["geometry"]["width"] == 60 and node["geometry"]["height"] == 30


def test_placeholder_fixture_clock_is_converted():
    """caClock is converted: its ``channel`` is the clock's pv."""
    wire = _wire("oos-placeholders")
    (node,) = [n for n in wire["root"]["children"] if n["type"] == "analog-clock"]
    assert node["props"]["pv"] == "OOS:caClock"
    assert node["props"]["timeSource"] == "local"


def test_placeholder_fixture_wave_table_is_converted():
    """caWaveTable is converted: its ``channel`` is the table's pv, it states
    caQtDM's one row and one column (cawavetable.cpp:166-167) and column size 80 (:130), and an EPICS
    channel with no reason against writing leaves it editable."""
    wire = _wire("oos-placeholders")
    (node,) = [n for n in wire["root"]["children"] if n["type"] == "waveform-table"]
    assert node["props"]["pv"] == "OOS:caWaveTable"
    assert (node["props"]["rows"], node["props"]["columns"], node["props"]["columnWidth"]) == (1, 1, 80)
    assert node["props"]["editable"] is True
    assert "writesBlockedReason" not in node["props"]


def test_placeholder_fixture_camera_is_converted():
    """caCamera is a live-image. Its ``channel`` is not caCamera's
    ``channelData``, so the image has no pv and the property is dropped; with no ROI it writes nothing."""
    wire = _wire("oos-placeholders")
    (node,) = [n for n in wire["root"]["children"] if n["type"] == "live-image" and "colorMap" not in n["props"]]
    assert "pv" not in node["props"]
    assert "roiWriteType" not in node["props"] and "writesBlockedReason" not in node["props"]
    assert node["geometry"]["width"] == 60 and node["geometry"]["height"] == 30


def test_placeholder_fixture_scan_is_converted():
    """caScan2D is a live-image with caScan2D's wavelength map
    (cascan2d.cpp:68). Its ``channel`` is dropped, so it has no pv and no row channel."""
    wire = _wire("oos-placeholders")
    images = [n for n in wire["root"]["children"] if n["type"] == "live-image"]
    (node,) = [n for n in images if n["props"].get("colorMap") == "wavelength"]
    assert "pv" not in node["props"] and "rowChannel" not in node["props"]
    assert len(images) == 2


def test_placeholder_fixture_waterfall_is_converted():
    """caWaterfallPlot is converted: its ``channel`` is the plot's pv; with no other
    property it states no other prop (every absent prop is caQtDM's constructor default)."""
    wire = _wire("oos-placeholders")
    (node,) = [n for n in wire["root"]["children"] if n["type"] == "waterfall-plot"]
    assert node["props"]["pv"] == "OOS:caWaterfallPlot"
    assert set(node["props"]) <= {"pv", "hoverShowsChannels"}
    assert node["geometry"]["width"] == 60 and node["geometry"]["height"] == 30


def test_placeholder_fixture_bitnames_is_converted():
    """caBitnames is converted: it reads channelValue/channelEnum, not ``channel``,
    so the fixture's bit display has no channel and the property is dropped."""
    wire = _wire("oos-placeholders")
    (node,) = [n for n in wire["root"]["children"] if n["type"] == "pv-byte-led"]
    assert "pv" not in node["props"] and "labelsChannel" not in node["props"]
    assert (node["props"]["shift"], node["props"]["numBits"]) == (0, 16)


def test_placeholder_fixture_mime_display_is_converted():
    """caMimeDisplay is converted: with no lists it opens caRowColMenu's files 1 and 2."""
    wire = _wire("oos-placeholders")
    (node,) = [n for n in wire["root"]["children"] if n["type"] == "regular-button"]
    assert [action["file"] for action in node["props"]["actions"]] == ["1", "2"]


@pytest.mark.parametrize("cls", sorted(PLACEHOLDER_CLASSES))
def test_placeholder_class_keeps_class_and_properties(cls):
    wire = _wire("oos-placeholders")
    (node,) = [n for n in wire["root"]["children"] if n["props"].get("originalClass") == cls]
    assert node["type"] == "unknown-widget"
    props = node["props"]["originalProps"]
    assert props["channel"] == f"OOS:{cls}"
    assert props["note"] == _FIXTURE_CLASSES.index(cls)
    assert node["geometry"]["width"] == 60 and node["geometry"]["height"] == 30


def test_placeholder_without_properties_still_names_class():
    wire = _wire("harness-placeholder")
    (node,) = wire["root"]["children"]
    assert node["type"] == "unknown-widget"
    assert node["props"]["originalClass"] == "caAlarmTree"


# --------------------------------------------------------------------------
# "A source property the target widget has no place for. It is dropped and listed on its node."
# --------------------------------------------------------------------------
def test_property_with_no_target_is_dropped_and_listed(tmp_path):
    # The oos-dropped readout's frame is carried as its outline; its maxLength (an entry's limit a readout
    # never applies) has no place on a pv-label.
    source = (FIXTURES / "oos-dropped.ui").read_text(encoding="utf-8")
    path = tmp_path / "oos-dropped.ui"
    path.write_text(
        source.replace(
            "</widget>\n</widget>", '<property name="maxLength"><number>4</number></property></widget>\n</widget>'
        ),
        encoding="utf-8",
    )
    ir = caqtdm_file_to_ir(path)
    (node,) = ir.root.children
    assert node.type == "pv-label"
    assert node.dropped_props == ["maxLength"]
    wire = to_wire_dict(ir)
    assert validate_screen_json(wire) == []
    (wire_node,) = wire["root"]["children"]
    assert "maxLength" not in wire_node["props"]
    assert wire_node["props"]["outlineWidth"] == 2


# --------------------------------------------------------------------------
# "caImage frame selection by calc (the first frame shows, with a warning)"
# --------------------------------------------------------------------------
def test_image_calc_shows_no_frame_as_state():
    """A caImage whose frame a calc selects (caimage.cpp,
    imageCalc) is an image-view whose ``frameChannel`` is the calc as a formula channel, so the
    frame shown is the channel's state; no placeholder and no loss warning."""
    wire = _wire("graphics-image")
    # The wire carries no widget names: "anim" is the image showing icons/state.gif.
    (node,) = [node for node in _nodes(wire["root"]) if node.get("props", {}).get("src") == "icons/state.gif"]
    assert node["type"] == "image-view"
    pv = node["props"]["frameChannel"]
    assert pv.startswith("formula://")
    (formula,) = [f for f in wire["formulas"] if f["name"] == pv[len("formula://") :]]
    assert formula["expression"] == "{0}" and formula["bindings"] == {"0": "DEV:STATE"}
    assert not any("IR field missing" in w for w in node.get("warnings", []))


# --------------------------------------------------------------------------
# "Qt signal/slot connections (dropped, warned on the receiver)"
# --------------------------------------------------------------------------
@pytest.mark.parametrize("receiver", ["hidden_btn", "inc"])
def test_connection_warned_on_receiver(receiver):
    wire = _wire("guards-hidden")
    message = CONNECTION_WARNING.format(widget=receiver, sender="x", signal="toggled(bool)", slot="hideObject(bool)")
    _warned(wire, message)
    assert "connections" not in wire


# --------------------------------------------------------------------------
# "regex, Python and %QRect calcs"
# --------------------------------------------------------------------------
_CALCS = {"regex": "%/^ON$/", "qrect": "%QRect(A,B,C,D)", "python": "%P/A+1/"}


@pytest.mark.parametrize("kind", sorted(_CALCS))
def test_special_visibility_calc_is_not_carried_widget_stays_visible(kind):
    wire = _wire("oos-calcs")
    node = _warned(wire, CALC_NOT_CARRIED_WARNING.format(widget=f"vis_{kind}", calc=_CALCS[kind]))
    assert "rules" not in node and "rules" not in node["props"]
    assert node["props"]["text"] == kind


@pytest.mark.parametrize("kind", sorted(_CALCS))
def test_special_cacalc_calc_is_warned_as_not_carried(kind):
    """A special calc form (%/regex/, %QRect, %P) cannot be carried; its caCalc warns, naming the
    calc (test_softpv.py covers the exact wording and the readout form)."""
    wire = _wire("oos-calcs")
    found = [
        w
        for w in _all_warnings(wire)
        if w.startswith(f"calc_{kind}: caCalc") and repr(_CALCS[kind]) in w and "cannot be carried" in w
    ]
    assert len(found) == 1, found


# --------------------------------------------------------------------------
# "a caInclude macro list read from a file"
# --------------------------------------------------------------------------
def test_include_macro_list_read_from_file_gives_one_instance():
    wire = _wire("oos-readfile")
    node = _warned(wire, include.READ_FILE_WARNING.format(widget="fromfile", text="%(read cells.txt)"))
    instances = [n for n in _nodes(node) if n["type"] == "embedded-display"]
    assert len(instances) == 1


# --------------------------------------------------------------------------
# "A soft channel defined in another file ... Its reader comes out as an ordinary channel;
#  ... documented, not warned."  (and internal:// is a local channel, warned)
# --------------------------------------------------------------------------
def _channel_node(wire: dict, name: str) -> dict:
    """The ``oos-channels`` reader at the position of ``ch_<name>`` (fixture order)."""
    order = [
        "modbus", "bsread", "opcua", "archive", "http", "https", "file",
        "filter", "monitor", "othersoft", "intern",
    ]  # fmt: skip
    return wire["root"]["children"][order.index(name)]


def _channel_warnings(node: dict) -> list[str]:
    """The node's warnings less the readout font-family one, which every
    caLineEdit carries whatever its channel."""
    return [w for w in node.get("warnings", []) if "has no font family" not in w]


def test_bare_soft_variable_from_another_file_is_ordinary_channel_without_warning():
    node = _channel_node(_wire("oos-channels"), "othersoft")
    assert node["props"]["pv"] == "elsewhere"
    assert _channel_warnings(node) == []


def test_internal_channel_is_local_with_warning():
    """No genSoftPV defines ``local1``, so the local channel warns with that reason."""
    node = _channel_node(_wire("oos-channels"), "intern")
    assert node["props"]["pv"] == "loc://local1"
    assert _channel_warnings(node) == [
        INTERNAL_NOT_CARRIED_WARNING.format(text="internal://local1", why=INTERNAL_UNDEFINED_REASON)
    ]


# --------------------------------------------------------------------------
# "Channels of other plugins (modbus, bsread, opcua, archive, http(s), file) and EPICS
#  channel filters in a {...} suffix: warned; the filter is removed. The caqtdm_monitor
#  suffix is removed without a warning."
# --------------------------------------------------------------------------
_PLUGINS = {
    "modbus": "modbus://plc/reg1",
    "bsread": "bsread://SR:beam",
    "opcua": "opcua://srv/node",
    "archive": "archiveHTTP://SR:a",
    "http": "http://host/value",
    "https": "https://host/value",
    "file": "file:///data/v.txt",
}


@pytest.mark.parametrize("name", sorted(_PLUGINS))
def test_non_epics_plugin_channel_is_kept_and_warned(name):
    text = _PLUGINS[name]
    node = _channel_node(_wire("oos-channels"), name)
    assert node["props"]["pv"] == text
    plugin = text.split("://", 1)[0]
    assert _channel_warnings(node) == [UNSUPPORTED_PLUGIN_WARNING.format(text=text, plugin=plugin)]
    assert "plugin" not in _channel_warnings(node)[0]  # ``http``, ``https`` and ``file`` name no caQtDM plugin


def test_modbus_writer_in_guards_fixture_is_kept_and_warned():
    wire = _wire("guards-channels")
    text = "modbus://plc/reg1"
    message = UNSUPPORTED_PLUGIN_WARNING.format(text=text, plugin="modbus")
    assert message in _all_warnings(wire)


def test_channel_filter_suffix_is_removed_with_warning():
    node = _channel_node(_wire("oos-channels"), "filter")
    assert node["props"]["pv"] == "SR:a"
    text = 'SR:a.{"dbnd":{"abs":1}}'
    assert _channel_warnings(node) == [CHANNEL_FILTER_WARNING.format(text=text, suffix='{"dbnd":{"abs":1}}')]


def test_caqtdm_monitor_suffix_is_removed_without_warning():
    node = _channel_node(_wire("oos-channels"), "monitor")
    assert node["props"]["pv"] == "SR:b"
    assert _channel_warnings(node) == []
