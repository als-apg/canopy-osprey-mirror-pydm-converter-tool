"""Tests for the caQtDM table lowerer (:mod:`pydmconverter.caqtdm.widgets.tables`).

Rules (caQtDM source at commit bf3df34):

- caTable -> ``pv-table``: one row per non-empty ``;``-separated entry of ``channels``
  (caqtdm_lib.cpp:3555, ``SKIP_EMPTY_PARTS``), each turned into an address as every other channel is
  (macros, soft variables, schemes); ``names`` holds the name-column text, the channel as caQtDM shows
  it after macro expansion, so a soft variable keeps its own name while its channel is ``loc://``;
- ``precisionMode`` User -> ``precisionFromPV`` false and ``precision`` (caTable's default 0);
- ``colorMode`` Alarm -> ``alarmSensitive``;
- ``limitsMode`` User -> ``minValue`` / ``maxValue``, caTable's 0 and 1 where the ``.ui`` omits them
  (catable.cpp:46-47);
- ``columnSizes`` -> ``columnWidths``, each entry read as Qt's ``toInt`` reads it, the first three only
  (catable.cpp:122-137);
- a ``scriptCommand`` is warned once: a double-click runs nothing here.

caWaveTable -> ``waveform-table``:

- ``channel`` -> ``pv``, recorded as the table's writer; rows and columns always stated (caQtDM's 1,
  cawavetable.cpp:166-167; 0 or less adapts), ``columnSize`` -> ``columnWidth`` (caQtDM's 80, :130);
- ``formatType`` (``hexadecimal`` -> ``hex``), ``alignment``, ``precisionMode`` User, ``colorMode`` Alarm and
  the header strings as caQtDM's model reads them (cawavetablemodel.cpp:73-115);
- ``editable`` true, unless a reason makes it read-only as ``writesBlockedReason``: a soft channel,
  the modbus or bsread plugin, pva, a JSON filter, a string format, or ``editTriggers``
  without ``DoubleClicked``. A table with no channel writes nothing and states no
  ``editable``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.caqtdm import guards
from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.caqtdm.widgets import tables
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import double as _dbl, enum as _enum, geom as _geom, number as _num, string as _str


def _table(*props: str, name: str = "tab", geom: str = _geom(10, 20, 391, 351)) -> str:
    return f'<widget class="caTable" name="{name}">{geom}{"".join(props)}</widget>'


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


def _table_node(wire: dict) -> dict:
    (node,) = [n for n in _nodes(wire["root"]) if n.get("type") == "pv-table"]
    return node


# --------------------------------------------------------------------------
# Tests.ui catable (caQtDM_Tests/tests.ui:10773-10794)
# --------------------------------------------------------------------------
def test_tests_ui_catable_resolves_its_channels(tmp_path):
    body = _table(
        _str("channels", "ACM:TEST:AO;QUAD:SOL:1;QUAD:IST:2;ACM:COUNT:1"),
        _str("columnSizes", "200;100;50"),
        _enum("colorMode", "caTable::colMode::Alarm"),
        _enum("limitsMode", "caTable::SourceMode::User"),
        name="catable",
        geom=_geom(225, 175, 391, 351),
    )
    node = _table_node(_convert(tmp_path, body))
    props = node["props"]
    assert props["channels"] == ["ACM:TEST:AO", "QUAD:SOL:1", "QUAD:IST:2", "ACM:COUNT:1"]
    assert props["names"] == ["ACM:TEST:AO", "QUAD:SOL:1", "QUAD:IST:2", "ACM:COUNT:1"]
    assert props["columnWidths"] == [200, 100, 50]
    assert props["alarmSensitive"] is True
    # User limits unstated in the .ui: caTable's defaults (catable.cpp:46-47).
    assert (props["minValue"], props["maxValue"]) == (0, 1)
    # Channel precision (the default mode).
    assert "precisionFromPV" not in props
    assert node["geometry"] == {"x": 225, "y": 175, "width": 391, "height": 351}
    assert not any("dropped" in w or "not carried" in w for w in node.get("warnings", []))


# --------------------------------------------------------------------------
# Channels and names
# --------------------------------------------------------------------------
def test_empty_entries_make_no_row(tmp_path):
    node = _table_node(_convert(tmp_path, _table(_str("channels", ";A:B;;C:D;"))))
    assert node["props"]["channels"] == ["A:B", "C:D"]
    assert node["props"]["names"] == ["A:B", "C:D"]


def test_macros_are_normalised_in_channels_and_names(tmp_path):
    node = _table_node(_convert(tmp_path, _table(_str("channels", "$(P):VAL;SR:X"))))
    assert node["props"]["channels"] == ["${P}:VAL", "SR:X"]
    assert node["props"]["names"] == ["${P}:VAL", "SR:X"]


def test_soft_variable_becomes_local_with_its_own_name(tmp_path):
    calc = (
        f'<widget class="caCalc" name="set">{_geom(0, 0, 0, 0)}{_str("variable", "setpoint")}'
        f"{_dbl('initialValue', 2.5)}</widget>"
    )
    node = _table_node(_convert(tmp_path, calc + _table(_str("channels", "setpoint;SR:X"))))
    assert node["props"]["channels"] == ["loc://setpoint", "SR:X"]
    assert node["props"]["names"] == ["setpoint", "SR:X"]


def test_pva_scheme_is_kept(tmp_path):
    node = _table_node(_convert(tmp_path, _table(_str("channels", "pva://SR:X;ca://SR:Y"))))
    assert node["props"]["channels"] == ["pva://SR:X", "SR:Y"]


def test_table_without_channels_has_no_rows(tmp_path):
    node = _table_node(_convert(tmp_path, _table()))
    assert "channels" not in node["props"]
    assert "names" not in node["props"]


# --------------------------------------------------------------------------
# Precision, colours, limits
# --------------------------------------------------------------------------
def test_user_precision_is_stated(tmp_path):
    body = _table(_str("channels", "A"), _enum("precisionMode", "caTable::SourceMode::User"), _num("precision", 3))
    props = _table_node(_convert(tmp_path, body))["props"]
    assert props["precisionFromPV"] is False
    assert props["precision"] == 3


def test_user_precision_without_precision_is_caqtdm_default_zero(tmp_path):
    body = _table(_str("channels", "A"), _enum("precisionMode", "caTable::SourceMode::User"))
    props = _table_node(_convert(tmp_path, body))["props"]
    assert props["precisionFromPV"] is False
    assert props["precision"] == 0


def test_channel_precision_states_nothing(tmp_path):
    body = _table(_str("channels", "A"), _num("precision", 3))
    props = _table_node(_convert(tmp_path, body))["props"]
    assert "precisionFromPV" not in props
    assert "precision" not in props


def test_static_colour_mode_is_not_alarm_sensitive(tmp_path):
    body = _table(_str("channels", "A"), _enum("colorMode", "caTable::colMode::Static"))
    props = _table_node(_convert(tmp_path, body))["props"]
    assert props.get("alarmSensitive", False) is False


def test_user_limits_are_stated(tmp_path):
    body = _table(
        _str("channels", "A"),
        _enum("limitsMode", "caTable::SourceMode::User"),
        _dbl("minValue", -2.5),
        _dbl("maxValue", 7),
    )
    props = _table_node(_convert(tmp_path, body))["props"]
    assert (props["minValue"], props["maxValue"]) == (-2.5, 7)


def test_user_limits_with_one_stated_default_the_other(tmp_path):
    body = _table(_str("channels", "A"), _enum("limitsMode", "caTable::SourceMode::User"), _dbl("maxValue", 9))
    props = _table_node(_convert(tmp_path, body))["props"]
    assert (props["minValue"], props["maxValue"]) == (0, 9)


def test_channel_limits_state_no_limits(tmp_path):
    body = _table(_str("channels", "A"), _dbl("minValue", -2.5), _dbl("maxValue", 7))
    props = _table_node(_convert(tmp_path, body))["props"]
    assert "minValue" not in props and "maxValue" not in props


# --------------------------------------------------------------------------
# Column widths
# --------------------------------------------------------------------------
def test_column_widths_read_as_qt_to_int(tmp_path):
    body = _table(_str("channels", "A"), _str("columnSizes", " 120 ;x;-5;40"))
    props = _table_node(_convert(tmp_path, body))["props"]
    # toInt: whitespace ignored, unreadable -> 0; a negative width is no width; the fourth has no column.
    assert props["columnWidths"] == [120, 0, 0]


def test_no_column_sizes_states_no_widths(tmp_path):
    props = _table_node(_convert(tmp_path, _table(_str("channels", "A"))))["props"]
    assert "columnWidths" not in props


# --------------------------------------------------------------------------
# ScriptCommand
# --------------------------------------------------------------------------
def test_script_command_is_warned_once(tmp_path):
    body = _table(_str("channels", "A"), _str("scriptCommand", "run.sh"), _str("scriptParameter", "-x"))
    node = _table_node(_convert(tmp_path, body))
    expected = tables.SCRIPT_COMMAND_WARNING.format(widget="tab", command="run.sh")
    assert node["warnings"].count(expected) == 1
    assert sum("scriptCommand" in w or "scriptParameter" in w for w in node["warnings"]) == 1


def test_blank_script_command_is_not_warned(tmp_path):
    node = _table_node(_convert(tmp_path, _table(_str("channels", "A"), _str("scriptCommand", "  "))))
    assert not any("scriptCommand" in w for w in node.get("warnings", []))


# --------------------------------------------------------------------------
# caWaveTable -> waveform-table
# --------------------------------------------------------------------------
def _wave(*props: str, name: str = "wt", channel: str | None = "SR:wave") -> str:
    chan = _str("channel", channel) if channel is not None else ""
    return f'<widget class="caWaveTable" name="{name}">{_geom(10, 20, 300, 200)}{chan}{"".join(props)}</widget>'


def _set(name: str, value: str) -> str:
    return f'<property name="{name}"><set>{value}</set></property>'


def _wave_node(wire: dict) -> dict:
    (node,) = [n for n in _nodes(wire["root"]) if n.get("type") == "waveform-table"]
    return node


def _warnings(node: dict) -> list[str]:
    return [w if isinstance(w, str) else w.get("message", str(w)) for w in node.get("warnings", [])]


def _assert_editable(node: dict) -> None:
    assert node["props"]["editable"] is True
    assert "writesBlockedReason" not in node["props"]
    assert not any("made read-only" in w for w in _warnings(node))


def _assert_blocked(node: dict, *reasons: str) -> None:
    """Read-only in the display-first form: writes blocked with the table's own reasons, in order,
    no ``editable``, never faded; one ``made read-only`` warning per reason."""
    props = node["props"]
    assert props["writesBlockedReason"] == guards.WRITES_BLOCKED_REASON.format(reasons="; ".join(reasons))
    assert "editable" not in props
    assert props.get("enabled") is not False
    assert [w for w in _warnings(node) if "made read-only" in w] == [
        guards.READ_ONLY_WARNING.format(widget="wt", reason=reason) for reason in reasons
    ]
    for reason in reasons:
        assert reason in props["hoverLabel"]


def _soft(variable: str) -> str:
    """A caCalc vector variable, as multisoftpv.ui defines mywave, mywave1 and vec_Calc1."""
    return (
        f'<widget class="caCalc" name="calc_{variable}">{_geom(0, 0, 0, 0)}{_str("variable", variable)}'
        f"{_enum('variableType', 'caCalc::vector')}{_str('channels', 'roi:x;roi:y')}"
        f"{_dbl('initialValue', 10.0)}</widget>"
    )


@pytest.mark.writes("caWaveTable")
def test_tests_ui_cawavetable_is_editable_with_its_props(tmp_path):
    """tests.ui cawavetable (DOUBLE_WAVE, decimal, Alarm, User precision 2, Right) on a CA channel."""
    body = _wave(
        _num("numberOfRows", 2),
        _num("numberOfColumns", 5),
        _enum("alignment", "caWaveTable::Alignment::Right"),
        _enum("colorMode", "caWaveTable::colMode::Alarm"),
        _num("precision", 2),
        _enum("precisionMode", "caWaveTable::SourceMode::User"),
        _enum("formatType", "caWaveTable::FormatType::decimal"),
        channel="ACM:TEST:DOUBLE_WAVE",
    )
    node = _wave_node(_convert(tmp_path, body))
    assert node["props"] == {
        "pv": "ACM:TEST:DOUBLE_WAVE",
        "rows": 2,
        "columns": 5,
        "columnWidth": 80,
        "alignment": "right",
        "alarmSensitive": True,
        "precisionFromPV": False,
        "precision": 2,
        "editable": True,
        "hoverShowsChannels": True,
    }
    _assert_editable(node)


def test_wave_table_states_caqtdm_defaults(tmp_path):
    node = _wave_node(_convert(tmp_path, _wave()))
    assert (node["props"]["rows"], node["props"]["columns"], node["props"]["columnWidth"]) == (1, 1, 80)
    for absent in ("format", "alignment", "precision", "precisionFromPV", "alarmSensitive", "rowLabels"):
        assert absent not in node["props"]


def test_wave_table_count_of_zero_or_less_adapts(tmp_path):
    """cawavetable.cpp:454-464: a count of 0 or less is 0, the table adapts to the array."""
    node = _wave_node(_convert(tmp_path, _wave(_num("numberOfRows", -3), _num("numberOfColumns", 0))))
    assert (node["props"]["rows"], node["props"]["columns"]) == (0, 0)


def test_wave_table_column_size_is_never_negative(tmp_path):
    node = _wave_node(_convert(tmp_path, _wave(_num("columnSize", -5))))
    assert node["props"]["columnWidth"] == 0


@pytest.mark.parametrize(
    ("fmt", "ir"),
    [("hexadecimal", "hex"), ("octal", "octal"), ("exponential", "exponential"), ("compact", "compact")],
)
def test_wave_table_formats(tmp_path, fmt, ir):
    node = _wave_node(_convert(tmp_path, _wave(_enum("formatType", f"caWaveTable::FormatType::{fmt}"))))
    assert node["props"]["format"] == ir
    _assert_editable(node)


def test_wave_table_user_defined_format_is_warned_and_shown_in_decimal(tmp_path):
    body = _wave(_enum("formatType", "caWaveTable::FormatType::user_defined_format"), _str("formatString", "%5.1f"))
    node = _wave_node(_convert(tmp_path, body))
    assert "format" not in node["props"]
    assert tables.USER_FORMAT_WARNING.format(widget="wt", fmt="%5.1f") in _warnings(node)
    _assert_editable(node)


def test_wave_table_center_alignment(tmp_path):
    node = _wave_node(_convert(tmp_path, _wave(_enum("alignment", "caWaveTable::Alignment::Center"))))
    assert node["props"]["alignment"] == "center"


def test_wave_table_split_labels_pad_with_not_defined(tmp_path):
    """cawavetablemodel.cpp:78-86: a ``;`` list labels each section; a section past it is 'not defined'."""
    body = _wave(
        _num("numberOfColumns", 3),
        _num("numberOfRows", 2),
        _str("horizontalString", "x;y"),
        _str("verticalString", "r%1;"),
    )
    node = _wave_node(_convert(tmp_path, body))
    assert node["props"]["columnLabels"] == ["x", "y", "not defined"]
    assert node["props"]["rowLabels"] == ["r%1", ""]


def test_wave_table_single_label_labels_every_section(tmp_path):
    node = _wave_node(_convert(tmp_path, _wave(_num("numberOfColumns", 3), _str("horizontalString", "c%1"))))
    assert node["props"]["columnLabels"] == ["c%1", "c%1", "c%1"]


def test_wave_table_single_label_on_adapting_count_is_warned(tmp_path):
    node = _wave_node(_convert(tmp_path, _wave(_num("numberOfColumns", 0), _str("horizontalString", "c"))))
    assert "columnLabels" not in node["props"]
    assert tables.LABELS_ADAPT_WARNING.format(widget="wt", prop="horizontalString", text="c", what="column") in (
        _warnings(node)
    )


def test_wave_table_offset_other_than_one_is_warned(tmp_path):
    node = _wave_node(_convert(tmp_path, _wave(_num("horizontalOffset", 0), _num("verticalOffset", 1))))
    assert _warnings(node) == [
        tables.OFFSET_WARNING.format(widget="wt", prop="horizontalOffset", offset=0, what="column")
    ]


def test_wave_table_records_its_own_writer(tmp_path, monkeypatch):
    """caQtDM classes are never delegated, so the lowerer records ``pv`` itself."""
    seen: list = []
    real = guards.run

    def run(ctx):
        seen.extend(ctx.writers.values())
        real(ctx)

    monkeypatch.setattr(guards, "run", run)
    _convert(tmp_path, _wave())
    assert seen == ["SR:wave"]


@pytest.mark.writes("caWaveTable")
def test_wave_table_without_channel_writes_nothing(tmp_path):
    """No channel, no writer: no ``editable`` and no guard (TST-CAQTDM-MAIN 'cawavetable')."""
    node = _wave_node(_convert(tmp_path, _wave(channel=None)))
    assert "editable" not in node["props"] and "writesBlockedReason" not in node["props"]
    assert "pv" not in node["props"]


@pytest.mark.writes("caWaveTable")
def test_w62a_edit_triggers_with_double_clicked_stay_editable(tmp_path):
    """TST-CAQTDM-MAIN cawavetable_5/_6/_7 state editTriggers DoubleClicked; caQtDM arms the cell."""
    node = _wave_node(_convert(tmp_path, _wave(_set("editTriggers", "QAbstractItemView::DoubleClicked"))))
    _assert_editable(node)


@pytest.mark.writes("caWaveTable")
@pytest.mark.parametrize(
    "triggers",
    [
        "QAbstractItemView::NoEditTriggers",
        "QAbstractItemView::EditKeyPressed",
        "QAbstractItemView::EditKeyPressed|QAbstractItemView::AnyKeyPressed",
    ],
)
def test_w62a_edit_triggers_without_double_clicked_are_read_only(tmp_path, triggers):
    """ND-20: without DoubleClicked caQtDM never arms a cell (cawavetable.cpp:569-583)."""
    node = _wave_node(_convert(tmp_path, _wave(_set("editTriggers", triggers))))
    _assert_blocked(node, tables.EDIT_TRIGGERS_REASON)


@pytest.mark.writes("caWaveTable")
def test_string_format_is_read_only(tmp_path):
    """ND-11: tests.ui cawavetable_3/_6/_7, format string on CHAR and STRING arrays."""
    body = _wave(
        _enum("formatType", "caWaveTable::FormatType::string"),
        _num("columnSize", 10),
        _num("numberOfColumns", 3),
        channel="ACM:TEST:STRING_WAVE",
    )
    node = _wave_node(_convert(tmp_path, body))
    assert node["props"]["format"] == "string"
    assert node["props"]["columnWidth"] == 10
    _assert_blocked(node, tables.STRING_FORMAT_REASON)


@pytest.mark.writes("caWaveTable")
def test_json_ui_filtered_table_is_read_only(tmp_path):
    """ND-11: json.ui's table reads ACM:TEST:DOUBLE_WAVE through an array filter."""
    channel = "ACM:TEST:DOUBLE_WAVE.{&quot;arr&quot;:{&quot;e&quot;:10,&quot;i&quot;:2,&quot;s&quot;:1}}"
    node = _wave_node(_convert(tmp_path, _wave(_num("numberOfColumns", 10), channel=channel)))
    assert node["props"]["pv"] == "ACM:TEST:DOUBLE_WAVE"
    _assert_blocked(node, tables.FILTERED_CHANNEL_REASON)


@pytest.mark.writes("caWaveTable")
def test_monitor_only_filter_stays_editable(tmp_path):
    channel = "SR:wave.{&quot;caqtdm_monitor&quot;:{&quot;maxdisplayrate&quot;:5}}"
    node = _wave_node(_convert(tmp_path, _wave(channel=channel)))
    _assert_editable(node)


@pytest.mark.writes("caWaveTable")
@pytest.mark.parametrize("variable", ["mywave", "mywave1", "vec_Calc1"])
def test_multisoftpv_soft_tables_are_read_only(tmp_path, variable):
    """multisoftpv.ui's three tables (and tests.ui cawavetable_9) read a soft caCalc vector;
    caQtDM writes nothing when a soft caWaveTable is edited."""
    node = _wave_node(_convert(tmp_path, _soft(variable) + _wave(channel=variable)))
    assert node["props"]["pv"].startswith(f"loc://{variable}")
    _assert_blocked(node, tables.SOFT_TABLE_REASON)
    assert "computed soft channel" not in node["props"]["writesBlockedReason"]


@pytest.mark.parametrize("variable", ["mywave", "mywave1", "vec_Calc1"])
def test_vector_calc_soft_table_carries_its_element_channels(tmp_path, variable):
    """multisoftpv.ui's three tables, tests.ui cawavetable_9: a caWaveTable reading a vector
    caCalc's soft variable carries the caCalc's member channels as elementChannels, one per entry; pv stays
    the undeclared soft variable; in Channel precision mode it shows the soft precision 3
    (mutexKnobData.cpp:333). No "not converted" warning or hover remains."""
    wire = _convert(tmp_path, _soft(variable) + _wave(channel=variable))
    assert validate_screen_json(wire) == []
    node = _wave_node(wire)
    props = node["props"]
    assert props["elementChannels"] == ["roi:x", "roi:y"]
    assert props["pv"] == f"loc://{variable}"
    assert props["precision"] == 3 and props["precisionFromPV"] is False
    assert not any("not converted" in w or "no value" in w for w in _warnings(node))
    assert "No value" not in props.get("hoverLabel", "")
    assert not any(f"loc://{variable}" in c for c in wire.get("localChannels", []))


def test_vector_calc_soft_table_keeps_empty_entries_and_user_precision(tmp_path):
    """tests.ui cacalc_66 ``calcarray1;calcarray2;calcarray0;;``: Qt's split keeps empty entries, so the
    array has five elements, the last two null (always nan). A User precision stays the table's own."""
    calc = (
        f'<widget class="caCalc" name="cacalc_66">{_geom(0, 0, 60, 20)}{_str("variable", "vec_Calc1")}'
        f"{_enum('variableType', 'caCalc::varType::vector')}{_str('channels', 'calcarray1;calcarray2;calcarray0;;')}"
        "</widget>"
    )
    user = _wave(_enum("precisionMode", "caWaveTable::User"), _num("precision", 1), channel="vec_Calc1")
    wire = _convert(tmp_path, calc + user)
    props = _wave_node(wire)["props"]
    assert props["elementChannels"] == ["calcarray1", "calcarray2", "calcarray0", None, None]
    assert props["precision"] == 1


def test_vector_calc_computed_member_is_a_formula_reference(tmp_path):
    """A member that is a computed caCalc's variable resolves to that caCalc's formula channel, as an
    operand does; the builder interns the calc:// list item as a formula:// reference."""
    body = (
        f'<widget class="caCalc" name="c1">{_geom(0, 0, 0, 0)}{_str("variable", "twice")}{_str("calc", "A*2")}'
        f"{_str('channel', 'SR:a')}</widget>"
        f'<widget class="caCalc" name="v">{_geom(0, 0, 0, 0)}{_str("variable", "vec")}'
        f"{_enum('variableType', 'caCalc::vector')}{_str('channels', 'twice;SR:b')}</widget>"
    ) + _wave(channel="vec")
    wire = _convert(tmp_path, body)
    assert validate_screen_json(wire) == []
    first, second = _wave_node(wire)["props"]["elementChannels"]
    assert first.startswith("formula://") and second == "SR:b"
    assert [f for f in wire["formulas"] if first.endswith(f["name"])]


@pytest.mark.writes("caWaveTable")
def test_modbus_ui_table_is_read_only(tmp_path):
    """As caQtDM: modbus.ui's table; the modbus plugin's pvSetWave writes nothing. The table reason
    replaces the guards' generic non-EPICS channel reason."""
    body = _wave(
        _num("numberOfRows", 13), _num("numberOfColumns", 10), _num("precision", 2), channel="modbus://testchannel6"
    )
    node = _wave_node(_convert(tmp_path, body))
    assert node["props"]["writesBlockedReason"] == guards.WRITES_BLOCKED_REASON.format(
        reasons=tables.PLUGIN_TABLE_REASON
    )
    assert not any("non-EPICS" in w for w in _warnings(node))
    _assert_blocked(node, tables.PLUGIN_TABLE_REASON)


@pytest.mark.writes("caWaveTable")
def test_bsread_table_is_read_only(tmp_path):
    """caQtDM_Plugins/bsread/bsreadtest.ui's table on bsread://CHANNEL-ARRAY_1."""
    node = _wave_node(_convert(tmp_path, _wave(channel="bsread://CHANNEL-ARRAY_1")))
    _assert_blocked(node, tables.PLUGIN_TABLE_REASON)


@pytest.mark.writes("caWaveTable")
@pytest.mark.parametrize("channel", ["pva://SR:wave", "epics4://SR:wave"])
def test_w60a_pva_table_is_read_only(tmp_path, channel):
    """ND-21: a synthetic pva table, read-only; no corpus table uses pva."""
    node = _wave_node(_convert(tmp_path, _wave(channel=channel)))
    assert node["props"]["pv"] == "pva://SR:wave"
    _assert_blocked(node, tables.PVA_TABLE_REASON)


@pytest.mark.writes("caWaveTable")
def test_several_table_reasons_join_in_order(tmp_path):
    body = _wave(
        _enum("formatType", "caWaveTable::FormatType::string"),
        _set("editTriggers", "QAbstractItemView::NoEditTriggers"),
        channel="pva://SR:wave",
    )
    node = _wave_node(_convert(tmp_path, body))
    _assert_blocked(node, tables.PVA_TABLE_REASON, tables.STRING_FORMAT_REASON, tables.EDIT_TRIGGERS_REASON)


@pytest.mark.parametrize(
    ("constant", "nd"),
    [("USER_FORMAT_WARNING", "ND-23"), ("LABELS_ADAPT_WARNING", "ND-24"), ("OFFSET_WARNING", "ND-25")],
)
def test_u10_table_display_warnings_cite_their_named_difference(constant, nd):
    """The three caWaveTable display warnings are named differences, each citing its id."""
    assert getattr(tables, constant).endswith(f"({nd})")
