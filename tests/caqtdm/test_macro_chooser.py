"""caReplaceMacro (class ``replaceMacro``) becomes a ``macro-chooser``.

The display form gives ``entry``, ``macroValues`` the ``choices`` (caQtDM's combobox entries, the
leading blank one included), and the connections into ``setMacroname`` / ``setMacrovalue`` /
``setIndex`` the bound ``nameChannel`` / ``valueChannel`` / ``indexChannel``: the sender's channel,
or a ``loc://`` channel declared in ``localChannels`` that the sender writes. A plain QLineEdit wired
to ``setMacroname`` / ``setMacrovalue`` becomes a ``pv-text-input`` on its ``loc://`` channel; every
other QLineEdit stays static text. The chooser is guarded as a writer whose action is a reload.
"""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

from pydmconverter.caqtdm.guards import CONNECTION_WARNING
from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.caqtdm.widgets.text import LINE_EDIT_WARNING
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import boolean as _bool, connection as _connection, geom as _geom


def _str(name: str, value: str) -> str:
    return f'<property name="{name}"><string>{escape(value)}</string></property>'


def _enum(name: str, value: str) -> str:
    return f'<property name="{name}" stdset="0"><enum>{value}</enum></property>'


def _convert(tmp_path: Path, body: str, connections: str = "") -> dict:
    path = tmp_path / "screen.ui"
    block = f"<connections>{connections}</connections>" if connections else ""
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 500, 400)}\n{body}\n</widget>\n{block}\n</ui>\n',
        encoding="utf-8",
    )
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    assert validate_screen_json(wire) == []
    return wire


def _chooser(
    name: str = "replacemacro",
    form: str = "List",
    key: str = "NAME",
    values: str | None = ";hello;hello again;hello once more;ok",
    extra: str = "",
) -> str:
    body = _geom(290, 39, 181, 25) + _bool("reloadOnChange", True) + _bool("defineInexistentMacro", False)
    body += _enum("displayMode", f"replaceMacro::Form::{form}") + _str("macroKey", key)
    if values is not None:
        body += _str("macroValues", values)
    return f'<widget class="replaceMacro" name="{name}">{body}{extra}</widget>'


def _line_edit(name: str = "lineEdit", text: str = "", extra: str = "") -> str:
    props = _str("text", text) if text else ""
    return f'<widget class="QLineEdit" name="{name}">{_geom(10, 340, 180, 25)}{props}{extra}</widget>'


def _numeric(name: str = "canumeric_14", channel: str | None = None) -> str:
    props = _str("channel", channel) if channel is not None else ""
    return f'<widget class="caNumeric" name="{name}">{_geom(10, 300, 120, 40)}{props}</widget>'


def _entry(name: str = "entry", channel: str = "SR:val") -> str:
    return (
        f'<widget class="caTextEntry" name="{name}">{_geom(10, 200, 100, 25)}'
        f"{_enum('colorMode', 'caLineEdit::Static')}{_str('channel', channel)}</widget>"
    )


def _frame(inner: str, props: str = "", name: str = "frame") -> str:
    return f'<widget class="caFrame" name="{name}">{_geom(0, 0, 500, 400)}{props}{inner}</widget>'


def _nodes(wire: dict) -> list[dict]:
    found: list[dict] = []

    def walk(node: dict) -> None:
        for child in node.get("children", []):
            found.append(child)
            walk(child)

    walk(wire["root"])
    return found


def _by_type(wire: dict, kind: str) -> list[dict]:
    return [node for node in _nodes(wire) if node["type"] == kind]


def _warnings(node: dict) -> list[str]:
    return [w if isinstance(w, str) else w.get("message", str(w)) for w in node.get("warnings", [])]


def _all_warnings(wire: dict) -> list[str]:
    return [w for node in [wire["root"], *_nodes(wire)] for w in _warnings(node)]


# --- the forms ---------------------------------------------------------------------------------------


def test_replace_macro_list_form_is_a_macro_chooser_with_the_blank_entry(tmp_path):
    """tests.ui replacemacro: the combobox entries are macroValues split on ';', the leading blank one kept."""
    wire = _convert(tmp_path, _chooser())
    (node,) = _by_type(wire, "macro-chooser")
    assert node["props"] == {
        "macroName": "NAME",
        "entry": "list",
        "choices": ["", "hello", "hello again", "hello once more", "ok"],
        "reloadOnChange": True,
        "addsMissingMacro": False,
    }
    assert not _by_type(wire, "unknown-widget")


def test_replace_macro_defines_inexistent_macro_adds_the_missing_macro(tmp_path):
    body = _chooser(values=";test1;test2").replace(
        _bool("defineInexistentMacro", False), _bool("defineInexistentMacro", True)
    )
    (node,) = _by_type(_convert(tmp_path, body), "macro-chooser")
    assert node["props"]["addsMissingMacro"] is True
    assert node["props"]["choices"] == ["", "test1", "test2"]


def test_replace_macro_without_reload_on_change_does_not_reload(tmp_path):
    body = _chooser().replace(_bool("reloadOnChange", True), "")
    (node,) = _by_type(_convert(tmp_path, body), "macro-chooser")
    assert node["props"]["reloadOnChange"] is False


def test_replace_macro_channel_form_offers_its_enum_channel(tmp_path):
    body = _chooser(form="Channel", values=None, extra=_str("enumChannel", "SR:mode"))
    (node,) = _by_type(_convert(tmp_path, body), "macro-chooser")
    assert node["props"]["entry"] == "channel"
    assert node["props"]["pv"] == "SR:mode"
    assert "choices" not in node["props"]


def test_replace_macro_value_form_is_typed(tmp_path):
    (node,) = _by_type(_convert(tmp_path, _chooser(form="Value", key="DEV", values=None)), "macro-chooser")
    assert node["props"]["entry"] == "typed"
    assert node["props"]["macroName"] == "DEV"
    assert "choices" not in node["props"]


# --- the connections -------------------------------------------------------------------------------


def test_replace_macro_set_index_from_a_channel_less_numeric_binds_a_local_channel(tmp_path):
    """tests.ui canumeric_14.valueChanged(double) -> replacemacro.setIndex(double): the numeric has no channel,
    so it writes a loc:// channel declared in localChannels, which the chooser's indexChannel reads; the
    declaration carries caQtDM's soft-channel precision, as every soft channel does."""
    connection = _connection("canumeric_14", "valueChanged(double)", "replacemacro", "setIndex(double)")
    wire = _convert(tmp_path, _numeric() + _chooser(), connection)
    (chooser,) = _by_type(wire, "macro-chooser")
    numeric = next(node for node in _nodes(wire) if node["type"] != "macro-chooser")
    assert chooser["props"]["indexChannel"] == "loc://canumeric_14"
    assert numeric["props"]["pv"] == "loc://canumeric_14"
    assert wire["localChannels"] == ["loc://canumeric_14?type=float&init=0.0&precision=3"]
    assert not any("which is not carried" in w for w in _all_warnings(wire))


def test_replace_macro_set_macro_name_from_a_line_edit_makes_a_text_input(tmp_path):
    """A QLineEdit wired to setMacroname is a pv-text-input on a screen-local channel."""
    connection = _connection("lineEdit", "textChanged(QString)", "replacemacro", "setMacroname(QString)")
    wire = _convert(tmp_path, _line_edit(text="NAME") + _chooser(), connection)
    (chooser,) = _by_type(wire, "macro-chooser")
    (entry,) = _by_type(wire, "pv-text-input")
    assert chooser["props"]["nameChannel"] == "loc://lineEdit"
    assert entry["props"]["pv"] == "loc://lineEdit"
    assert entry["props"]["writeOnEnter"] is True
    assert wire["localChannels"] == ["loc://lineEdit?type=str&init=NAME&precision=3"]
    assert LINE_EDIT_WARNING.format(widget="lineEdit") not in _all_warnings(wire)
    assert not any("which is not carried" in w for w in _all_warnings(wire))


def test_replace_macro_set_macro_value_from_a_line_edit_binds_the_value_channel(tmp_path):
    connection = _connection("lineEdit_2", "textChanged(QString)", "replacemacro", "setMacrovalue(QString)")
    wire = _convert(tmp_path, _line_edit("lineEdit_2", text="a b&c") + _chooser(), connection)
    (chooser,) = _by_type(wire, "macro-chooser")
    assert chooser["props"]["valueChannel"] == "loc://lineEdit_2"
    assert wire["localChannels"] == ["loc://lineEdit_2?type=str&init=a%20b%26c&precision=3"]


def test_replace_macro_slot_from_a_sender_with_a_channel_binds_that_channel(tmp_path):
    connection = _connection("entry", "textChanged(QString)", "replacemacro", "setMacrovalue(QString)")
    wire = _convert(tmp_path, _entry() + _chooser(), connection)
    (chooser,) = _by_type(wire, "macro-chooser")
    assert chooser["props"]["valueChannel"] == "SR:val"
    assert wire.get("localChannels", []) == []
    assert not any("which is not carried" in w for w in _all_warnings(wire))


def test_replace_macro_slots_from_the_corpus_connections_all_carry(tmp_path):
    """The three tests.ui connections together: one chooser, three bound channels, two declared."""
    connections = (
        _connection("canumeric_14", "valueChanged(double)", "replacemacro", "setIndex(double)")
        + _connection("lineEdit", "textChanged(QString)", "replacemacro", "setMacroname(QString)")
        + _connection("lineEdit_2", "textChanged(QString)", "replacemacro", "setMacrovalue(QString)")
    )
    body = _numeric() + _line_edit() + _line_edit("lineEdit_2") + _chooser()
    wire = _convert(tmp_path, body, connections)
    (chooser,) = _by_type(wire, "macro-chooser")
    assert chooser["props"]["indexChannel"] == "loc://canumeric_14"
    assert chooser["props"]["nameChannel"] == "loc://lineEdit"
    assert chooser["props"]["valueChannel"] == "loc://lineEdit_2"
    assert sorted(wire["localChannels"]) == [
        "loc://canumeric_14?type=float&init=0.0&precision=3",
        "loc://lineEdit?type=str&init=&precision=3",
        "loc://lineEdit_2?type=str&init=&precision=3",
    ]
    assert len(_by_type(wire, "pv-text-input")) == 2


def test_replace_macro_local_channel_avoids_a_soft_channel_name(tmp_path):
    """A caCalc variable named like the sender keeps its name; the sender's channel takes another."""
    calc = (
        f'<widget class="caCalc" name="calc">{_geom(0, 0, 0, 0)}{_str("variable", "lineEdit")}'
        f"{_str('calc', 'A+1')}{_str('channel', 'SR:a')}</widget>"
    )
    connection = _connection("lineEdit", "textChanged(QString)", "replacemacro", "setMacroname(QString)")
    wire = _convert(tmp_path, calc + _line_edit() + _chooser(), connection)
    (chooser,) = _by_type(wire, "macro-chooser")
    assert chooser["props"]["nameChannel"] not in ("loc://lineEdit", "lineEdit")
    assert chooser["props"]["nameChannel"].startswith("loc://lineEdit")
    (entry,) = _by_type(wire, "pv-text-input")
    assert entry["props"]["pv"] == chooser["props"]["nameChannel"]


def test_replace_macro_second_sender_into_one_slot_still_warns(tmp_path):
    connections = _connection(
        "lineEdit", "textChanged(QString)", "replacemacro", "setMacroname(QString)"
    ) + _connection("other", "textChanged(QString)", "replacemacro", "setMacroname(QString)")
    wire = _convert(tmp_path, _line_edit() + _line_edit("other") + _chooser(), connections)
    (chooser,) = _by_type(wire, "macro-chooser")
    assert chooser["props"]["nameChannel"] == "loc://lineEdit"
    text = CONNECTION_WARNING.format(
        widget="replacemacro", sender="other", signal="textChanged(QString)", slot="setMacroname(QString)"
    )
    assert text in _warnings(chooser)
    assert LINE_EDIT_WARNING.format(widget="other") in _all_warnings(wire)


def test_replace_macro_slot_from_a_sender_without_a_value_still_warns(tmp_path):
    button = f'<widget class="QPushButton" name="push">{_geom(10, 10, 60, 25)}</widget>'
    connection = _connection("push", "clicked()", "replacemacro", "setIndex(double)")
    wire = _convert(tmp_path, button + _chooser(), connection)
    (chooser,) = _by_type(wire, "macro-chooser")
    assert "indexChannel" not in chooser["props"]
    assert any("which is not carried" in w for w in _warnings(chooser))


# --- plain line edits ------------------------------------------------------------------------------


def test_line_edit_not_wired_to_a_chooser_stays_static_text(tmp_path):
    wire = _convert(tmp_path, _line_edit(text="x") + _chooser())
    (label,) = _by_type(wire, "text-label")
    assert label["props"]["text"] == "x"
    assert LINE_EDIT_WARNING.format(widget="lineEdit") in _warnings(label)
    assert not _by_type(wire, "pv-text-input")


def test_line_edit_wired_to_another_slot_stays_static_text(tmp_path):
    connection = _connection("lineEdit", "textChanged(QString)", "replacemacro", "setVisible(bool)")
    wire = _convert(tmp_path, _line_edit() + _chooser(), connection)
    assert not _by_type(wire, "pv-text-input")
    assert wire.get("localChannels", []) == []


def test_read_only_line_edit_wired_to_a_chooser_stays_static_text(tmp_path):
    connection = _connection("lineEdit", "textChanged(QString)", "replacemacro", "setMacroname(QString)")
    wire = _convert(tmp_path, _line_edit(extra=_bool("readOnly", True)) + _chooser(), connection)
    assert not _by_type(wire, "pv-text-input")
    (chooser,) = _by_type(wire, "macro-chooser")
    assert "nameChannel" not in chooser["props"]


# --- guards ----------------------------------------------------------------------------------------

NOT_CARRIED = "A%2"  # translate_calc refuses '%'
CARRIED = "A>1"


def _calc_frame(calc: str) -> str:
    return (
        _enum("visibility", "caFrame::Calc")
        + _str("channel", "SR:a")
        + _str("visibilityCalc", calc)
        + _enum("visibilityMode", "caFrame::All")
    )


def test_replace_macro_guard_under_a_disabled_frame_is_read_only(tmp_path):
    wire = _convert(tmp_path, _frame(_chooser(), _bool("enabled", False)))
    (chooser,) = _by_type(wire, "macro-chooser")
    assert chooser["props"]["enabled"] is False


def test_replace_macro_guard_under_an_uncarried_visibility_calc_is_read_only(tmp_path):
    wire = _convert(tmp_path, _frame(_chooser(), _calc_frame(NOT_CARRIED)))
    (chooser,) = _by_type(wire, "macro-chooser")
    assert chooser["props"]["enabled"] is False
    frame = wire["root"]["children"][0]
    assert any("replacemacro" in w and "read-only" in w for w in _warnings(frame))


def test_replace_macro_guard_under_a_carried_visibility_calc_stays_usable(tmp_path):
    wire = _convert(tmp_path, _frame(_chooser(), _calc_frame(CARRIED)))
    (chooser,) = _by_type(wire, "macro-chooser")
    assert chooser["props"].get("enabled") is not False


def test_replace_macro_guard_own_qt_enabled_false_is_read_only(tmp_path):
    wire = _convert(tmp_path, _chooser(extra=_bool("enabled", False)))
    (chooser,) = _by_type(wire, "macro-chooser")
    assert chooser["props"]["enabled"] is False


def test_line_edit_guard_wired_to_a_chooser_under_an_uncarried_calc_is_read_only(tmp_path):
    """The wired line edit writes its local channel, so it is guarded as a writer."""
    connection = _connection("lineEdit", "textChanged(QString)", "replacemacro", "setMacroname(QString)")
    wire = _convert(tmp_path, _frame(_line_edit(), _calc_frame(NOT_CARRIED)) + _chooser(), connection)
    (entry,) = _by_type(wire, "pv-text-input")
    assert entry["props"]["enabled"] is False
