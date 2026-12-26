"""caQtDM channel text to a CANOPY channel address (``pydmconverter.caqtdm.channels``).

Each test names the caQtDM rule it encodes: the channel string syntax handled by
``addMonitor`` and the JSON channel-filter handling in caQtDM_Lib (caQtDM source at bf3df34).
"""

from __future__ import annotations

import pytest

from pydmconverter.caqtdm.channels import channel_address


@pytest.mark.parametrize("text", ["SR:C01:BPM1:X", "  SR:C01:BPM1:X  "])
def test_bare_name_is_channel_access(text):
    """No prefix selects the default plugin, epics3 (caQtDM.cpp:300): a Channel Access name, written bare."""
    assert channel_address(text) == ("SR:C01:BPM1:X", [])


@pytest.mark.parametrize("text", ["ca://SR:C01:BPM1:X", "epics3://SR:C01:BPM1:X", "EPICS3://SR:C01:BPM1:X"])
def test_ca_and_epics3_prefixes_are_channel_access(text):
    """addMonitor (caQtDM_Lib 4533-4791): ``ca://`` and ``epics3://`` read over Channel Access."""
    assert channel_address(text) == ("SR:C01:BPM1:X", [])


@pytest.mark.parametrize("text", ["pva://SR:IMG:Array", "epics4://SR:IMG:Array"])
def test_pva_and_epics4_prefixes_are_pv_access(text):
    """addMonitor: ``pva://`` and a plugin name containing ``epics4`` read over PV Access, written ``pva://``."""
    assert channel_address(text) == ("pva://SR:IMG:Array", [])


def test_internal_channel_is_returned_as_written():
    """addMonitor: ``internal://`` selects the soft-PV plugin; resolution is left to the caller."""
    assert channel_address("internal://sum") == ("internal://sum", [])


@pytest.mark.parametrize("text", ["SR:MAG:Q1.HOPR", "ca://SR:MAG:Q1.DESC"])
def test_record_field_suffix_is_kept(text):
    """Channel string syntax: a plain ``PV.FIELD`` suffix is passed to the plugin unchanged."""
    address, warnings = channel_address(text)
    assert address == text.removeprefix("ca://")
    assert warnings == []


@pytest.mark.parametrize(
    "text",
    [
        'SR:BPM:X.{"caqtdm_monitor":{"maxdisplayrate":2}}',
        'SR:BPM:X.{ "caqtdm_monitor" : { "maxdisplayrate" : 10 } }',
        "SR:BPM:X.{}",
    ],
)
def test_caqtdm_monitor_suffix_is_removed_silently(text):
    """caQtDM_Lib 10202-10239: a ``caqtdm_monitor`` JSON suffix only sets the display rate and is removed;
    an empty ``.{}`` is stripped too."""
    assert channel_address(text) == ("SR:BPM:X", [])


@pytest.mark.parametrize(
    "text",
    [
        'SR:BPM:X.{"dbnd":{"abs":1.4}}',
        'SR:BPM:X.{"ts":{}}',
        'SR:BPM:X.{"caqtdm_monitor":{"maxdisplayrate":2},"dbnd":{"rel":5}}',
    ],
)
def test_other_json_suffix_is_removed_with_warning(text):
    """caQtDM_Lib 10241: other JSON is an EPICS channel filter, which a CANOPY address cannot carry."""
    address, warnings = channel_address(text)
    assert address == "SR:BPM:X"
    assert len(warnings) == 1
    assert text in warnings[0]


@pytest.mark.parametrize(
    "text",
    [
        "modbus://dev/reg1",
        "bsread://SINEG01-DBPM:X1",
        "opcua://server/node",
        "archiveSF://SR:BPM:X",
        "archiveHIPA://SR:BPM:X",
        "http://host/data.json",
        "https://host/data.json",
        "file:///tmp/data.txt",
        "environment://HOME",
    ],
)
def test_other_plugin_prefix_is_returned_unchanged_with_warning(text):
    """addMonitor: any other prefix selects a plugin (modbus, bsread, opcua, archive*, ...) with no gateway."""
    address, warnings = channel_address(text)
    assert address == text
    assert len(warnings) == 1
    assert text in warnings[0]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("${P}:BPM:X", "${P}:BPM:X"),
        ("$(P):BPM:X", "$(P):BPM:X"),
        ("SR:${DEV}", "SR:${DEV}"),
        ("SR:BPM:X.${FIELD}", "SR:BPM:X.${FIELD}"),
        ("pva://${P}:IMG", "pva://${P}:IMG"),
        ("epics3://$(P=SR):X", "$(P=SR):X"),
        ('${P}:X.{"caqtdm_monitor":{"maxdisplayrate":1}}', "${P}:X"),
    ],
)
def test_macros_survive_untouched(text, expected):
    """treatMacro runs on every channel before addMonitor: macro text is not part of the channel syntax."""
    assert channel_address(text) == (expected, [])


# --- PV Access on scalar widgets ----------------------------------------------------


def _built(qt_class: str, registry_id: str, channel: str):
    from pydmconverter.ir.builder import IRBuilder
    from pydmconverter.ir.registry import VendoredRegistry
    from pydmconverter.ir.source import SourceNode

    registry = VendoredRegistry()
    source = SourceNode(
        qt_class=qt_class, registry_id=registry_id, qt_props={"channel": channel}, geometry=(0, 0, 10, 10)
    )
    group = SourceNode(qt_class=None, registry_id="group", qt_props={}, geometry=(0, 0, 20, 20), children=[source])
    ir = IRBuilder(registry).build_screen(
        screen_id="s", title="s", source_type="caqtdm-converter", size=(20, 20), top_level=[group]
    )
    return ir, [group], registry


@pytest.mark.parametrize(
    ("qt_class", "registry_id"),
    [("PyDMLabel", "pv-label"), ("PyDMLineEdit", "pv-text-input"), ("PyDMSlider", "pv-slider")],
)
def test_keep_pv_access_restores_the_pva_scheme(qt_class, registry_id):
    """addMonitor reads ``epics4://`` and ``pva://`` over PV Access; the registry's stripProtocol
    would leave a bare (Channel Access) name on a scalar widget, unlike a plot curve."""
    from pydmconverter.caqtdm.channels import keep_pv_access

    address, _ = channel_address("epics4://ACM:TEST:AO")
    ir, sources, registry = _built(qt_class, registry_id, address)
    (node,) = ir.root.children[0].children
    assert node.props["pv"] == "ACM:TEST:AO"  # what the registry alone writes
    keep_pv_access(ir.root.children, sources, registry)
    assert node.props["pv"] == "pva://ACM:TEST:AO"


def test_keep_pv_access_leaves_channel_access_bare():
    from pydmconverter.caqtdm.channels import keep_pv_access

    address, _ = channel_address("epics3://ACM:TEST:AO")
    ir, sources, registry = _built("PyDMLabel", "pv-label", address)
    keep_pv_access(ir.root.children, sources, registry)
    assert ir.root.children[0].children[0].props["pv"] == "ACM:TEST:AO"


def test_epics4_scalar_widget_converts_to_pva(tmp_path):
    """tests.ui Plugin Tests page: catextentry_16 reads ``epics4://ACM:TEST:AO``; its ``pv`` must be
    ``pva://ACM:TEST:AO`` like the plot curves on the same page, not the bare (CA) name."""
    from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir

    path = tmp_path / "s.ui"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?><ui version="4.0"><class>Form</class>'
        '<widget class="QWidget" name="Form"><property name="geometry"><rect><x>0</x><y>0</y>'
        "<width>200</width><height>100</height></rect></property>"
        '<widget class="caTextEntry" name="catextentry_16"><property name="geometry"><rect><x>5</x><y>5</y>'
        "<width>100</width><height>22</height></rect></property>"
        '<property name="channel"><string>epics4://ACM:TEST:AO</string></property></widget></widget></ui>',
        encoding="utf-8",
    )
    (node,) = caqtdm_file_to_ir(path).root.children
    assert node.props["pv"] == "pva://ACM:TEST:AO"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('mycalc.{"caqtdm_monitor":{"maxdisplayrate":1}}', ("mycalc", '{"caqtdm_monitor":{"maxdisplayrate":1}}')),
        ("two.{}", ("two", "{}")),
        ("PV.${FIELD}", ("PV.${FIELD}", None)),
        ("plain", ("plain", None)),
    ],
)
def test_split_json_suffix(text, expected):
    """The soft-channel matcher strips the JSON group as caQtDM does (caQtDM_Lib.cpp:4554-4596)."""
    from pydmconverter.caqtdm.channels import split_json_suffix

    assert split_json_suffix(text) == expected
