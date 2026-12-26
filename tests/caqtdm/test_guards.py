"""caQtDM write guards.

A writer is made read-only (keeps its type, ``enabled`` false, no ``enabled`` rule, a warning) when
an ancestor's hide condition is not carried, when it or an ancestor receives a ``<connection>``, when
it sits on a non-current ``QStackedWidget`` page, when it writes a computed soft channel or a
non-EPICS plugin channel, or when its ``disableChannel`` is a soft channel that is not carried. A
``caInclude`` in the hidden situation is hidden with a warning. Every connection warns on its receiver,
except a page switch the orchestrator carries or warns on its sender (``test_page_switch.py``, which also
covers the lifted guard of a switched stack and the split outcome of a page-switching sender).

The display-first writers (``waveform-table``, ``live-image``) take the guard as
``writesBlockedReason`` with their write prop (``editable``, ``roiWriteType``) dropped, never ``enabled``
false; :func:`_read_only` and the assertions below accept that form for those types. A real caWaveTable
is tested below, including the one-reason-per-node precedence of a table reason its lowerer set
over the generic channel reason, and so is a real caCamera writing its four ROI channels,
guarded through the multi-address writer record alone. :func:`_as_data_writer` turns a lowered
caTextEntry into a display-first node just before the guards run, so the form is also tested on nodes no
lowerer builds today.
"""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from pydmconverter.caqtdm import guards
from pydmconverter.caqtdm.classes import WRITING_CLASSES
from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.caqtdm.passes import walk as _walk
from pydmconverter.caqtdm.widgets import images, tables
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import (
    boolean as _bool,
    connection as _connection,
    enum as _enum,
    geom as _geom,
    number as _num,
)


def _str(name: str, value: str) -> str:
    return f'<property name="{name}"><string>{escape(value)}</string></property>'


def _convert(tmp_path: Path, body: str, connections: str = "") -> dict:
    path = tmp_path / "screen.ui"
    block = f"<connections>{connections}</connections>" if connections else ""
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 400, 300)}\n{body}\n</widget>\n{block}\n</ui>\n',
        encoding="utf-8",
    )
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    assert validate_screen_json(wire) == []
    return wire


# --- widgets ----------------------------------------------------------------------------------------


def _button(name: str = "btn", channel: str = "SR:set", extra: str = "") -> str:
    return (
        f'<widget class="caMessageButton" name="{name}">{_geom(5, 5, 80, 30)}'
        f"{_enum('colorMode', 'caMessageButton::Static')}{_str('channel', channel)}"
        f"{_str('label', 'Go')}{_str('pressMessage', '1')}{extra}</widget>"
    )


def _entry(name: str = "entry", channel: str = "SR:val", extra: str = "") -> str:
    return (
        f'<widget class="caTextEntry" name="{name}">{_geom(5, 40, 80, 30)}'
        f"{_enum('colorMode', 'caLineEdit::Static')}{_str('channel', channel)}{extra}</widget>"
    )


def _pydm_line_edit(name: str = "pydm") -> str:
    return (
        f'<widget class="PyDMLineEdit" name="{name}">{_geom(5, 75, 80, 30)}{_str("channel", "ca://SR:pydm")}</widget>'
    )


def _frame(inner: str, props: str = "", name: str = "frame") -> str:
    return f'<widget class="caFrame" name="{name}">{_geom(10, 10, 200, 150)}{props}{inner}</widget>'


def _calc_frame(calc: str, mode: str = "All") -> str:
    return (
        _enum("visibility", "caFrame::Calc")
        + _str("channel", "SR:a")
        + _str("visibilityCalc", calc)
        + _enum("visibilityMode", f"caFrame::{mode}")
    )


def _soft(variable: str, calc: str, channel: str = "SR:a", name: str = "soft") -> str:
    return (
        f'<widget class="caCalc" name="{name}">{_geom(0, 0, 0, 0)}{_str("variable", variable)}'
        f"{_str('calc', calc)}{_str('channel', channel)}{_enum('visibility', 'caCalc::StaticV')}</widget>"
    )


def _include(name: str = "inc", extra: str = "") -> str:
    return (
        f'<widget class="caInclude" name="{name}">{_geom(10, 50, 100, 60)}{_str("filename", "sub.ui")}{extra}</widget>'
    )


# --- helpers over the wire --------------------------------------------------------------------------


def _top(wire: dict, index: int = -1) -> dict:
    return wire["root"]["children"][index]


def _warnings(node: dict) -> list[str]:
    return [w if isinstance(w, str) else w.get("message", str(w)) for w in node.get("warnings", [])]


# Display-first writer type -> the IR prop whose presence makes it write.
_WRITE_PROP = {ir_type: ir_prop for ir_type, (_, ir_prop) in guards.DISPLAY_FIRST_WRITE_PROPS.items()}


def _read_only(node: dict) -> bool:
    """``enabled`` false; for a display-first writer, writes blocked with its write prop dropped, never
    ``enabled`` false."""
    props = node.get("props", {})
    write_prop = _WRITE_PROP.get(node.get("type"))
    if write_prop is not None:
        return bool(props.get("writesBlockedReason")) and write_prop not in props and props.get("enabled") is not False
    return props.get("enabled") is False


# The guard assertions below judge only the guard. A writer's own reason that is not a guard (the cell of a
# caByteController that writes bit 31) is kept out of the writers built here instead of being filtered, so a guard
# warning is any "made read-only" warning.
def _guard_warnings(node: dict) -> list[str]:
    """The node's own read-only warnings."""
    return [w for w in _warnings(node) if "made read-only" in w]


def _assert_read_only(node: dict, container: dict | None = None, name: str | None = None) -> None:
    """``node`` is read-only. With a ``container``, the container warns once for it (by ``name``) and the
    node itself carries no guard read-only warning (one warning per guarded container)."""
    assert _read_only(node)
    if node.get("type") not in _WRITE_PROP:  # a display-first writer keeps its rules
        assert not any(rule["targetProperty"] == "enabled" for rule in node.get("rules", []))
    if container is None:
        assert _guard_warnings(node)
    else:
        assert not _guard_warnings(node)
        assert any("the writers inside are made read-only" in w and name in w for w in _warnings(container))


def _assert_writable(node: dict) -> None:
    assert not _read_only(node)
    assert not any("made read-only" in w for w in _warnings(node))
    write_prop = _WRITE_PROP.get(node.get("type"))
    if write_prop is not None:
        assert write_prop in node["props"]
        assert "writesBlockedReason" not in node["props"]


def _assert_unguarded(node: dict) -> None:
    """No guard made ``node`` read-only: it stays writable. A caTextEntry on a channel writes on Return
    only (catextentry.cpp:83-94, :128-131) and states it with ``writeOnEnter: true``."""
    _assert_writable(node)
    if node["type"] == "pv-text-input" and node.get("props", {}).get("pv"):
        assert node["props"].get("writeOnEnter") is True
        assert not any("focus" in w for w in _warnings(node))


# --- hidden content -------------------------------------------------------------------

NOT_CARRIED = "A%2"  # translate_calc refuses '%'
CARRIED = "A>1"


@pytest.mark.requirement(8)
@pytest.mark.guards("caMessageButton", "caTextEntry")
def test_writers_in_not_carried_frame_are_read_only(tmp_path):
    wire = _convert(tmp_path, _frame(_button() + _entry(), _calc_frame(NOT_CARRIED)))
    frame = _top(wire)
    button, entry = frame["children"]
    _assert_read_only(button, frame, "btn")
    _assert_read_only(entry, frame, "entry")
    assert button["type"] == "pv-button"
    # One warning on the frame for both writers, naming each.
    (warning,) = [w for w in _warnings(frame) if "made read-only" in w]
    assert warning == "frame: its hide condition is not carried; the writers inside are made read-only: btn, entry"


def _camera_roi(channels: str = "SR:x0;SR:y0;SR:x1;SR:y1", write_type: str = "xyUpleft_xyLowright") -> str:
    return (
        _str("channelData", "SR:image")
        + _str("ROI_writeChannels", channels)
        + _enum("ROI_writeType", f"caCamera::ROI_type::{write_type}")
    )


def _writer(cls: str) -> str:
    """The smallest writable instance of ``cls``: its geometry and an EPICS channel. A caMessageButton also
    needs a press message: with none, caQtDM writes nothing on press (caqtdm_lib.cpp:7991) and the button
    is read-only for that reason alone. A caSlider states the viewer's own 0..100 fallback range:
    caQtDM's default -50..50 differs, and that alone makes it read-only (lib:5791-5798). A
    caByteController states bits 0..7: the default 0..31 has a bit-31 cell, which is read-only on its own
    (caqtdm_lib.cpp:8037; tested in test_reasons.py). A caCamera has no ``channel``: it
    writes four ROI channels under a four-channel write type, so it states them."""
    extra = ""
    if cls == "caMessageButton":
        extra = _str("pressMessage", "1")
    elif cls == "caSlider":
        extra = _num("minValue", 0) + _num("maxValue", 100)
    elif cls == "caByteController":
        extra = _num("startBit", 0) + _num("endBit", 7)
    elif cls == "caCamera":
        extra = _camera_roi()
    return f'<widget class="{cls}" name="w">{_geom(5, 5, 80, 30)}{_str("channel", "SR:val")}{extra}</widget>'


@pytest.mark.requirement(8)
@pytest.mark.guards(*sorted(WRITING_CLASSES))
@pytest.mark.parametrize("cls", sorted(WRITING_CLASSES))
def test_every_writing_class_behind_not_carried_hide_is_read_only(tmp_path, cls):
    # Hiding counts as a restriction, so a writer whose caFrame calc is not
    # carried (caQtDM hides the frame, caFrame.cpp visibility Calc) must not become writable.
    frame = _top(_convert(tmp_path, _frame(_writer(cls), _calc_frame(NOT_CARRIED))))
    (node,) = frame["children"]
    _assert_read_only(node, frame, "w")
    assert node["type"] != "unknown-widget"
    assert any("its hide condition is not carried" in w for w in _warnings(frame))


@pytest.mark.parametrize("cls", sorted(WRITING_CLASSES))
def test_every_writing_class_behind_carried_hide_stays_writable(tmp_path, cls):
    (node,) = _top(_convert(tmp_path, _frame(_writer(cls), _calc_frame(CARRIED))))["children"]
    # The guard above is triggered by the uncarried calc alone, not by the class.
    _assert_unguarded(node)


def test_writers_in_carried_frame_stay_writable(tmp_path):
    wire = _convert(tmp_path, _frame(_button() + _entry(), _calc_frame(CARRIED)))
    for node in _top(wire)["children"]:
        _assert_unguarded(node)


def test_writers_in_background_frame_stay_writable(tmp_path):
    wire = _convert(tmp_path, _frame(_button() + _entry(), _calc_frame(NOT_CARRIED, "Background")))
    for node in _top(wire)["children"]:
        _assert_unguarded(node)


def test_delegated_pydm_writer_in_not_carried_frame_is_read_only(tmp_path):
    wire = _convert(tmp_path, _frame(_pydm_line_edit(), _calc_frame(NOT_CARRIED)))
    (node,) = _top(wire)["children"]
    _assert_read_only(node, _top(wire), "pydm")


def test_frame_reading_uncarried_soft_channel_hides_writers(tmp_path):
    props = _enum("visibility", "caFrame::IfNotZero") + _str("channel", "flag")
    wire = _convert(tmp_path, _soft("flag", NOT_CARRIED) + _frame(_button(), props))
    (button,) = _top(wire)["children"]
    _assert_read_only(button, _top(wire), "btn")


def test_frame_if_zero_with_channel_b_hides_writers(tmp_path):
    props = _enum("visibility", "caFrame::IfZero") + _str("channel", "SR:a") + _str("channelB", "SR:b")
    wire = _convert(tmp_path, _frame(_entry(), props))
    (entry,) = _top(wire)["children"]
    _assert_read_only(entry, _top(wire), "entry")


def test_button_receiving_hide_object_is_read_only(tmp_path):
    wire = _convert(tmp_path, _button("btn"), _connection("other", "clicked()", "btn", "hideObject(bool)"))
    button = _top(wire)
    _assert_read_only(button)
    assert any("receives the connection other.clicked() -> hideObject(bool)" in w for w in _warnings(button))


def test_button_in_frame_receiving_hide_object_is_read_only(tmp_path):
    wire = _convert(tmp_path, _frame(_button()), _connection("x", "toggled(bool)", "frame", "hideObject(bool)"))
    frame = _top(wire)
    assert any("receives the connection" in w for w in _warnings(frame))
    (button,) = frame["children"]
    _assert_read_only(button, frame, "btn")
    assert any("it receives a connection; the writers inside" in w for w in _warnings(frame))


def test_writer_on_non_current_stacked_page_is_read_only(tmp_path):
    pages = (
        f'<widget class="QWidget" name="page0">{_button("first")}</widget>'
        f'<widget class="QWidget" name="page1">{_button("second")}</widget>'
    )
    body = f'<widget class="QStackedWidget" name="stack">{_geom(10, 10, 200, 150)}{_num("currentIndex", 1)}{pages}</widget>'
    wire = _convert(tmp_path, body)
    stack = _top(wire)
    page0, page1 = stack["children"]
    _assert_read_only(page0["children"][0], stack, "first")
    assert any("page 0 is not its current page 1" in w for w in _warnings(stack))
    _assert_writable(page1["children"][0])


# --- channels -------------------------------------------------------------------------


def test_writer_on_computed_soft_channel_is_read_only(tmp_path):
    wire = _convert(tmp_path, _soft("sum", "A+1") + _button(channel="sum"))
    button = _top(wire)
    _assert_read_only(button)
    assert any("computed soft channel" in w for w in _warnings(button))


def test_writer_on_modbus_channel_is_read_only(tmp_path):
    button = _top(_convert(tmp_path, _button(channel="modbus://plc/reg1")))
    _assert_read_only(button)
    assert any("prefix 'modbus', which CANOPY does not serve; made read-only" in w for w in _warnings(button))


def test_reason_on_an_unknown_prefix_names_no_plugin(tmp_path):
    """caQtDM has no ``http`` plugin; the button is read-only as on any prefix CANOPY does not serve."""
    button = _top(_convert(tmp_path, _button(channel="http://host/value")))
    _assert_read_only(button)
    assert (
        "it writes http://host/value, a channel with the prefix 'http', which CANOPY does not serve"
        in (button["props"]["hoverLabel"])
    )
    assert "plugin" not in button["props"]["hoverLabel"]


def test_writer_on_local_soft_channel_is_writable(tmp_path):
    local = (
        f'<widget class="caCalc" name="soft">{_geom(0, 0, 0, 0)}{_str("variable", "mem")}'
        f"{_str('initialValue', '3')}{_enum('visibility', 'caCalc::StaticV')}</widget>"
    )
    button = _top(_convert(tmp_path, local + _button(channel="mem")))
    assert button["props"]["pv"].startswith("loc://")
    _assert_writable(button)


def test_writer_on_epics_channels_is_writable(tmp_path):
    wire = _convert(tmp_path, _button("a", "SR:x") + _button("b", "pva://SR:y"))
    _assert_writable(_top(wire, 0))
    _assert_writable(_top(wire, 1))


# --- enabled --------------------------------------------------------------------------


def test_read_only_message_button_loses_disable_channel_rule(tmp_path):
    wire = _convert(tmp_path, _frame(_button(extra=_str("disableChannel", "SR:busy")), _calc_frame(NOT_CARRIED)))
    (button,) = _top(wire)["children"]
    _assert_read_only(button, _top(wire), "btn")
    assert not button.get("rules")


def test_disable_channel_on_uncarried_soft_channel_is_read_only(tmp_path):
    wire = _convert(tmp_path, _soft("busy", NOT_CARRIED) + _button(extra=_str("disableChannel", "busy")))
    button = _top(wire)
    _assert_read_only(button)
    assert any("disableChannel" in w for w in _warnings(button))


# --- a calc with an eventSignal, or one that mixes && with || ------------------------------------------


def _signal(calc: str) -> str:
    return calc.replace("</widget>", _enum("eventSignal", "caCalc::onAnyChange") + "</widget>")


def _soft_hide(variable: str, cls: str = "caFrame") -> str:
    return _enum("visibility", f"{cls}::IfNotZero") + _str("channel", variable)


MIXED = "A=1||A=2&&A#3"
#: A caCalc on the soft variable ``flag`` whose value is carried, and the same one with a calc that is not.
_CARRIED_CALCS = {
    "eventSignal": _signal(_soft("flag", CARRIED)),
    "mixed && and ||": _soft("flag", MIXED),
    "reads a mixed one": _soft("first", MIXED, name="one") + _soft("flag", "A", channel="first", name="two"),
}
_UNCARRIED_CALCS = {
    "eventSignal": _signal(_soft("flag", NOT_CARRIED)),
    "mixed && and ||": _soft("flag", "A%2=1||A=2&&A#3"),
    "reads a mixed one": _soft("first", "A%2=1||A=2&&A#3", name="one")
    + _soft("flag", "A", channel="first", name="two"),
}


def _targets(node: dict) -> list[str]:
    return [rule["targetProperty"] for rule in node.get("rules", [])]


@pytest.mark.parametrize("calc", _CARRIED_CALCS.values(), ids=_CARRIED_CALCS)
@pytest.mark.parametrize("cls", sorted(WRITING_CLASSES))
def test_every_writing_class_behind_a_calc_that_is_carried_stays_writable(tmp_path, cls, calc):
    frame = _top(_convert(tmp_path, calc + _frame(_writer(cls), _soft_hide("flag"))))
    assert _targets(frame) == ["visible"]
    (node,) = frame["children"]
    _assert_unguarded(node)


@pytest.mark.parametrize("calc", _UNCARRIED_CALCS.values(), ids=_UNCARRIED_CALCS)
@pytest.mark.parametrize("cls", sorted(WRITING_CLASSES))
def test_every_writing_class_behind_a_calc_that_is_not_carried_is_read_only(tmp_path, cls, calc):
    frame = _top(_convert(tmp_path, calc + _frame(_writer(cls), _soft_hide("flag"))))
    assert _targets(frame) == []
    (node,) = frame["children"]
    _assert_read_only(node, frame, "w")


def test_writer_behind_a_mixed_visibility_calc_stays_writable(tmp_path):
    frame = _top(_convert(tmp_path, _frame(_entry(), _calc_frame(MIXED))))
    assert _targets(frame) == ["visible"]
    _assert_unguarded(frame["children"][0])


@pytest.mark.parametrize("kind", _CARRIED_CALCS)
def test_disable_channel_on_such_a_calc_is_a_rule_only_when_it_is_carried(tmp_path, kind):
    button = _button(extra=_str("disableChannel", "flag"))
    carried = _top(_convert(tmp_path, _CARRIED_CALCS[kind] + button))
    _assert_writable(carried)
    assert _targets(carried) == ["enabled"]
    _assert_read_only(_top(_convert(tmp_path, _UNCARRIED_CALCS[kind] + button)))


@pytest.mark.parametrize("kind", _CARRIED_CALCS)
def test_writer_under_an_overlay_such_a_calc_hides_is_read_only_unless_it_is_carried(tmp_path, kind):
    page = _page(_covered_entry() + _overlay(props=_soft_hide("flag", "caGraphics")), [])
    _assert_unguarded(_entry_node(_convert(tmp_path, _CARRIED_CALCS[kind] + page)))
    entry = _entry_node(_convert(tmp_path, _UNCARRIED_CALCS[kind] + page))
    _assert_read_only(entry)
    assert "until its hide condition, which is not carried, hides it" in entry["props"]["hoverLabel"]


@pytest.mark.parametrize("kind", _CARRIED_CALCS)
def test_include_such_a_calc_hides_is_shown_and_enabled_only_when_it_is_carried(tmp_path, kind):
    own = _include(extra=_soft_hide("flag", "caInclude"))
    inside = _frame(_include(), _soft_hide("flag"))
    include = _top(_convert(tmp_path, _CARRIED_CALCS[kind] + own))
    assert _targets(include) == ["visible"]
    for node in (include, _top(_convert(tmp_path, _CARRIED_CALCS[kind] + inside))["children"][0]):
        assert "enabled" not in node["props"] and node["props"].get("visible") is not False
        assert not any("hidden" in w for w in _warnings(node))
    hidden = _top(_convert(tmp_path, _UNCARRIED_CALCS[kind] + own))
    assert any("its hide condition is not carried; hidden" in w for w in _warnings(hidden))
    frame = _top(_convert(tmp_path, _UNCARRIED_CALCS[kind] + inside))
    assert any("the includes inside are hidden" in w for w in _warnings(frame))


def test_disabled_ancestor_makes_writer_read_only(tmp_path):
    wire = _convert(tmp_path, _frame(_entry(), _bool("enabled", False)))
    (entry,) = _top(wire)["children"]
    _assert_read_only(entry, _top(wire), "entry")


def test_text_entry_ignores_its_own_enabled(tmp_path):
    # Its own enabled is ignored: it stays writable and writes on Return.
    _assert_unguarded(_top(_convert(tmp_path, _entry(extra=_bool("enabled", False)))))


# --- caInclude ------------------------------------------------------------------------


def _assert_hidden(node: dict) -> None:
    assert node["props"]["visible"] is False
    assert any("hidden, since its writers live in another file" in w for w in _warnings(node))


def test_include_with_not_carried_calc_is_hidden(tmp_path):
    extra = _enum("visibility", "caInclude::Calc") + _str("channel", "SR:a") + _str("visibilityCalc", NOT_CARRIED)
    _assert_hidden(_top(_convert(tmp_path, _include(extra=extra))))


def test_include_in_not_carried_frame_is_hidden(tmp_path):
    wire = _convert(tmp_path, _frame(_include(), _calc_frame(NOT_CARRIED)))
    (include,) = _top(wire)["children"]
    assert include["props"]["visible"] is False
    assert any("the includes inside are hidden" in w and "inc" in w for w in _warnings(_top(wire)))
    assert not any("hidden, since" in w for w in _warnings(include))


def test_include_receiving_hide_object_is_hidden(tmp_path):
    wire = _convert(tmp_path, _include("inc"), _connection("x", "toggled(bool)", "inc", "hideObject(bool)"))
    _assert_hidden(_top(wire))


def test_plain_include_stays_visible(tmp_path):
    include = _top(_convert(tmp_path, _include()))
    assert include.get("props", {}).get("visible") is not False


@pytest.mark.parametrize("slot", ["setEnabled(bool)", "setVisible(bool)"])
def test_every_connection_warns_on_its_receiver(tmp_path, slot):
    label = (
        f'<widget class="caLabel" name="lbl">{_geom(5, 5, 50, 20)}{_enum("colorMode", "caLabel::Static")}'
        f"{_str('text', 'x')}</widget>"
    )
    wire = _convert(tmp_path, label, _connection("s", "sig()", "lbl", slot))
    assert any(f"s.sig() -> {slot}" in w for w in _warnings(_top(wire)))


# --- page switching ------------------------------------------------------------


def _tabs(inner: str, cls: str = "QTabWidget") -> str:
    pages = f'<widget class="QWidget" name="tab0">{inner}</widget><widget class="QWidget" name="tab1"/>'
    return f'<widget class="{cls}" name="tabs">{_geom(10, 10, 300, 200)}{pages}</widget>'


@pytest.mark.parametrize("cls", ["QTabWidget", "QStackedWidget", "QToolBox"])
@pytest.mark.parametrize("slot", ["setCurrentIndex(int)", "setCurrentWidget(QWidget*)"])
def test_page_switch_connection_guards_nothing(tmp_path, cls, slot):
    """tests.ui tabWidget_2: its only incoming connections are setCurrentIndex(int) from buttons, a
    caChoice, a caMenu and a caCalc. Switching the shown page restricts no write, so the writers and
    includes on its pages stay usable. Here the sender does not exist, so the connection is not carried
    and still warns on its receiver."""
    current = _num("currentIndex", 0) if cls == "QStackedWidget" else ""
    body = _tabs(_button() + _include(), cls).replace(_geom(10, 10, 300, 200), _geom(10, 10, 300, 200) + current, 1)
    wire = _convert(tmp_path, body, _connection("menu", "activated(int)", "tabs", slot))
    tabs = _top(wire)
    assert any(f"menu.activated(int) -> {slot}" in w for w in _warnings(tabs))
    assert not any("made read-only" in w or "hidden" in w for w in _warnings(tabs))
    button, include = tabs["children"][0]["children"]
    _assert_writable(button)
    assert include.get("props", {}).get("visible") is not False


def test_other_connection_into_tab_widget_still_guards(tmp_path):
    wire = _convert(tmp_path, _tabs(_button()), _connection("x", "toggled(bool)", "tabs", "setVisible(bool)"))
    tabs = _top(wire)
    (button,) = tabs["children"][0]["children"]
    _assert_read_only(button, tabs, "btn")


def test_page_switch_slot_on_a_non_page_container_guards_nothing(tmp_path):
    """Only a slot that can hide or disable its receiver guards. A caFrame has no
    setCurrentIndex slot (the connection never connects in Qt), so it neither hides nor disables the
    writers inside; the connection still warns that it is not carried."""
    wire = _convert(tmp_path, _frame(_button()), _connection("x", "sig(int)", "frame", "setCurrentIndex(int)"))
    frame = _top(wire)
    _assert_writable(frame["children"][0])
    assert any("x.sig(int) -> setCurrentIndex(int)" in w for w in _warnings(frame))


def _numeric(cls: str, name: str) -> str:
    return f'<widget class="{cls}" name="{name}">{_geom(5, 5, 120, 40)}{_str("channel", "ACM:TEST:AO")}</widget>'


@pytest.mark.parametrize(
    ("body", "receiver", "signal", "slot"),
    [
        # tests.ui: pushButton_6.clicked(bool) -> endValueSet_3 (caApplyNumeric).applyValue()
        (_numeric("caApplyNumeric", "endValueSet_3"), "endValueSet_3", "clicked(bool)", "applyValue()"),
        # tests.ui: catextentry_22.textChanged(QString) -> catextentry_23.setValue(QString), and
        # calineedit_36 -> catextentry_21 likewise
        (_entry("catextentry_23", "ACM:TEST:WAVE"), "catextentry_23", "textChanged(QString)", "setValue(QString)"),
        # tests.ui: cacalc_18.emitSignal(double) -> canumeric_8 (loc://myDouble1).setValue(double)
        (_numeric("caNumeric", "canumeric_8"), "canumeric_8", "emitSignal(double)", "setValue(double)"),
        # tests.ui: caclock_3.valueChanged(double) -> catogglebutton_4.toggle()
        (_button("catogglebutton_4"), "catogglebutton_4", "valueChanged(double)", "toggle()"),
    ],
)
def test_value_connection_keeps_the_receiver_writable(tmp_path, body, receiver, signal, slot):
    """tests endValueSet_3 w-549, catextentry_21/23 w-794/796, canumeric_8 w-813: a
    connection that pushes a value in leaves the writer writable in caQtDM. caTextEntry::setValue only
    sets the text (caQtDM_QtControls/src/catextentry.cpp:50-59); caApplyNumeric's applyValue() writes
    what the operator typed (eapplynumeric.h:225); caNumeric's setValue sets the shown value
    (enumeric.h:94). Only hideObject (hideobjectcode.h) and QWidget's hide/setVisible/setEnabled family
    hide or disable a widget. The connection still warns that it is not carried."""
    wire = _convert(tmp_path, body, _connection("src", signal, receiver, slot))
    node = _top(wire)
    _assert_unguarded(node)
    assert any(f"src.{signal} -> {slot}" in w for w in _warnings(node))


@pytest.mark.parametrize(
    "slot",
    [
        "hideObject(bool)",
        "hide()",
        "close()",
        "setHidden(bool)",
        "setVisible(bool)",
        "setEnabled(bool)",
        "setDisabled(bool)",
    ],
)
def test_hiding_or_disabling_connection_guards(tmp_path, slot):
    """The slots that can hide (hideobjectcode.h; QWidget::hide/close/setHidden/setVisible)
    or disable (QWidget::setEnabled/setDisabled; caQtDM enumeric.h:92-93) the receiver keep the guard,
    since the converted screen would leave the writer usable where caQtDM hides or disables it."""
    wire = _convert(tmp_path, _button("btn"), _connection("src", "sig(bool)", "btn", slot))
    _assert_read_only(_top(wire))


def test_one_warning_per_guarded_container(tmp_path):
    """125 writers under one guarded tab widget gave 125 warnings; now the container warns once."""
    writers = "".join(_button(f"b{i}") for i in range(5))
    wire = _convert(tmp_path, _frame(writers), _connection("x", "toggled(bool)", "frame", "hideObject(bool)"))
    frame = _top(wire)
    guard = [w for w in _warnings(frame) if "made read-only" in w]
    assert guard == ["frame: it receives a connection; the writers inside are made read-only: b0, b1, b2, b3, b4"]
    for child in frame["children"]:
        _assert_read_only(child, frame, child.get("meta", {}).get("name", "b"))


@pytest.mark.parametrize("receiver", ["inc", "btn", "frame"])
def test_geometry_animation_connection_guards_nothing(tmp_path, receiver):
    """includetest.ui cainclude_2 receives cacalc_36.emitSignal(QRect) -> animation(QRect)
    and was hidden. caQtDM's animation slot (caQtDM_QtControls/src/animationcode.h:1-17, included by
    cainclude.h:195) only calls setGeometry: it moves the widget, never hides or disables it. So the
    include stays visible and a writer (or a writer inside an animated container) stays writable; the
    connection still warns that it is not carried."""
    body = _frame(_button() + _include())
    wire = _convert(tmp_path, body, _connection("calc", "emitSignal(QRect)", receiver, "animation(QRect)"))
    frame = _top(wire)
    button, include = frame["children"]
    assert include.get("props", {}).get("visible") is not False
    _assert_writable(button)
    every = _warnings(frame) + _warnings(button) + _warnings(include)
    assert not any("hidden" in w or "made read-only" in w for w in every)
    assert any("calc.emitSignal(QRect) -> animation(QRect)" in w for w in every)


@pytest.mark.requirement(8)
@pytest.mark.guards("caByteController")
def test_byte_controller_behind_not_carried_hide_is_read_only_on_its_group(tmp_path):
    """caByteController writes through one pv-button per bit, gathered in a group. The guard
    lands on that group (``enabled`` false; the viewer disables the descendants of a disabled node), and
    the guarded frame names it once."""
    frame = _top(_convert(tmp_path, _frame(_writer("caByteController"), _calc_frame(NOT_CARRIED))))
    (group,) = frame["children"]
    assert group["type"] == "group"
    _assert_read_only(group, frame, "w")
    assert group["children"] and all(cell["type"] == "pv-button" for cell in group["children"])


def test_writer_without_a_channel_is_never_made_read_only(tmp_path):
    """tests.ui catogglebutton_4/5 (no channel) were dimmed by the guard. A writer with no
    channel writes nothing, so even behind a hiding connection guarding it would only dim it. caQtDM never
    disables a caToggleButton (only accessW, caqtdm_lib.cpp:6320)."""
    toggle = f'<widget class="caToggleButton" name="catogglebutton_4">{_geom(5, 5, 80, 30)}{_str("text", "t")}</widget>'
    wire = _convert(tmp_path, _frame(toggle), _connection("c", "sig(bool)", "frame", "hideObject(bool)"))
    frame = _top(wire)
    _assert_writable(frame["children"][0])
    assert not any("made read-only" in w for w in _warnings(frame))


# --- overlays -------------------------------------------------------------------
# tests.ui "hidden info": catextentry_19 (362,182 100x22) lies under the translucent cagraphics_25
# (339,133 181x99), last in the page's <zorder>, which caQtDM keeps on top until cacalc_54 emits its
# hideObject signal. Qt hands a click to the topmost widget, so caQtDM never writes through the overlay.

_HIDE = _connection("cacalc_54", "emitSignal(bool)", "cagraphics_25", "hideObject(bool)")


def _overlay(geometry: str = _geom(339, 133, 181, 99), props: str = "", name: str = "cagraphics_25") -> str:
    return (
        f'<widget class="caGraphics" name="{name}">{geometry}{_enum("form", "caGraphics::Rectangle")}{props}</widget>'
    )


def _covered_entry(geometry: str = _geom(362, 182, 100, 22)) -> str:
    return (
        f'<widget class="caTextEntry" name="catextentry_19">{geometry}'
        f"{_enum('colorMode', 'caLineEdit::Static')}{_str('channel', 'ACM:TEST:AO')}</widget>"
    )


def _entry_node(wire: dict) -> dict:
    return next(n for n in _nodes(wire["root"]) if n["type"] == "pv-text-input")


def _nodes(node: dict) -> list[dict]:
    found = [node]
    for child in node.get("children", []):
        found.extend(_nodes(child))
    return found


def _page(body: str, zorder: list[str]) -> str:
    order = "".join(f"<zorder>{name}</zorder>" for name in zorder)
    return f'<widget class="QWidget" name="tab_48">{_geom(0, 0, 600, 300)}{body}{order}</widget>'


def test_writer_under_an_overlay_held_by_an_uncarried_signal_is_read_only(tmp_path):
    body = _page(_overlay() + _covered_entry(), ["catextentry_19", "cagraphics_25"])
    entry = _entry_node(_convert(tmp_path, body, _HIDE))
    _assert_read_only(entry)
    reason = "it lies under cagraphics_25, which caQtDM keeps on top until its hideObject signal, which is not carried, hides it"
    assert entry["props"]["hoverLabel"] == "Read-only: " + reason
    assert entry["props"]["hoverLabelAlways"] is True
    assert f"catextentry_19: {reason}; made read-only" in _warnings(entry)


def test_writer_under_an_overlay_with_an_uncarried_hide_condition_is_read_only(tmp_path):
    hide = _enum("visibility", "caGraphics::Calc") + _str("channel", "SR:a") + _str("visibilityCalc", NOT_CARRIED)
    entry = _entry_node(_convert(tmp_path, _page(_covered_entry() + _overlay(props=hide), [])))
    _assert_read_only(entry)
    assert "until its hide condition, which is not carried, hides it" in entry["props"]["hoverLabel"]


def test_writer_partly_covered_by_the_overlay_stays_writable(tmp_path):
    """The overlay covers the entry's left part only: caQtDM lets a click on the rest through."""
    body = _page(_overlay(_geom(339, 133, 80, 99)) + _covered_entry(), ["catextentry_19", "cagraphics_25"])
    entry = _entry_node(_convert(tmp_path, body, _HIDE))
    _assert_unguarded(entry)
    assert "hoverLabel" not in entry["props"]


def test_writer_above_the_overlay_stays_writable(tmp_path):
    """Declared after the overlay with no <zorder>, the entry is painted on top of it."""
    entry = _entry_node(_convert(tmp_path, _page(_overlay() + _covered_entry(), []), _HIDE))
    _assert_unguarded(entry)


def test_writer_under_an_overlay_whose_hiding_is_carried_stays_writable(tmp_path):
    hide = _enum("visibility", "caGraphics::Calc") + _str("channel", "SR:a") + _str("visibilityCalc", CARRIED)
    entry = _entry_node(_convert(tmp_path, _page(_covered_entry() + _overlay(props=hide), [])))
    _assert_unguarded(entry)


def test_overlay_on_another_tab_page_does_not_cover(tmp_path):
    pages = (
        f'<widget class="QWidget" name="p0"><attribute name="title"><string>A</string></attribute>{_covered_entry()}</widget>'
        f'<widget class="QWidget" name="p1"><attribute name="title"><string>B</string></attribute>{_overlay()}</widget>'
    )
    body = f'<widget class="QTabWidget" name="tabs">{_geom(0, 0, 600, 300)}{_num("currentIndex", 0)}{pages}</widget>'
    entry = _entry_node(_convert(tmp_path, body, _HIDE))
    _assert_unguarded(entry)


def test_overlay_covers_a_writer_inside_a_sibling_frame(tmp_path):
    """Rectangles compare in the coordinates of the common ancestor: the frame at 10,10 moves the entry."""
    frame = f'<widget class="caFrame" name="frame">{_geom(10, 10, 300, 200)}{_covered_entry(_geom(20, 20, 50, 20))}</widget>'
    body = frame + _overlay(_geom(25, 25, 60, 30))
    entry = _entry_node(_convert(tmp_path, body, _HIDE))
    _assert_read_only(entry)


def _covering_include(geometry: str, extra: str = "", filename: str = "sub.ui") -> str:
    return f'<widget class="caInclude" name="inc">{geometry}{_str("filename", filename)}{extra}</widget>'


_HIDE_INCLUDE = _connection("x", "toggled(bool)", "inc", "hideObject(bool)")


@pytest.mark.parametrize("held", ["signal", "calc"])
def test_writer_under_a_hidden_include_is_read_only(tmp_path, held):
    """A caInclude is a plain QWidget over its whole rectangle, so in caQtDM it takes the clicks on what it covers
    while it shows. The converted include is hidden, which would leave the writer free."""
    extra = (
        ""
        if held == "signal"
        else (_enum("visibility", "caInclude::Calc") + _str("channel", "SR:a") + _str("visibilityCalc", NOT_CARRIED))
    )
    body = _covered_entry() + _covering_include(_geom(339, 133, 181, 99), extra)
    wire = _convert(tmp_path, body, _HIDE_INCLUDE if held == "signal" else "")
    entry = _entry_node(wire)
    _assert_read_only(entry)
    until = "its hideObject signal" if held == "signal" else "its hide condition"
    reason = f"it lies under inc, which caQtDM keeps on top until {until}, which is not carried, hides it"
    assert f"catextentry_19: {reason}; made read-only" in _warnings(entry)
    _assert_hidden(_top(wire))


def test_writer_beside_a_hidden_include_stays_writable(tmp_path):
    body = _covered_entry() + _covering_include(_geom(339, 133, 80, 99))
    _assert_unguarded(_entry_node(_convert(tmp_path, body, _HIDE_INCLUDE)))


def test_writer_above_a_hidden_include_stays_writable(tmp_path):
    body = _covering_include(_geom(339, 133, 181, 99)) + _covered_entry()
    _assert_unguarded(_entry_node(_convert(tmp_path, body, _HIDE_INCLUDE)))


def test_hidden_include_covers_the_size_its_file_gives_it(tmp_path):
    """caQtDM resizes an include to the file it shows (adjustSizeToContents, caqtdm_lib.cpp:3068-3073), so a small
    saved rectangle covers what the included screen does."""
    (tmp_path / "sub.ui").write_text(
        f'<ui version="4.0"><widget class="QWidget" name="Form">{_geom(0, 0, 200, 100)}</widget></ui>', encoding="utf-8"
    )
    small = _geom(339, 133, 10, 10)
    _assert_read_only(_entry_node(_convert(tmp_path, _covered_entry() + _covering_include(small), _HIDE_INCLUDE)))
    fixed = _covering_include(small, _bool("adjustSizeToContents", False))
    _assert_unguarded(_entry_node(_convert(tmp_path, _covered_entry() + fixed, _HIDE_INCLUDE)))


def test_include_under_an_overlay_is_hidden(tmp_path):
    """No click reaches the included writers in caQtDM either, and they cannot be guarded from here."""
    under = _covering_include(_geom(350, 140, 50, 50)).replace('name="inc"', 'name="under"')
    wire = _convert(tmp_path, under + _overlay(), _HIDE)
    include = next(n for n in _nodes(wire["root"]) if n["type"] == "group")
    assert include["props"]["visible"] is False
    assert any("under: it lies under cagraphics_25" in w and "hidden" in w for w in _warnings(include))


@pytest.mark.parametrize("where", ["own", "frame", "window"])
def test_include_qt_disables_is_disabled(tmp_path, where):
    """Qt disables the widgets of a disabled include, and those of any disabled parent, with it. The viewer hands
    ``enabled`` false down to the included screen, which stays shown."""
    off = _bool("enabled", False)
    if where == "own":
        wire = _convert(tmp_path, _include(extra=off))
    elif where == "frame":
        wire = _convert(tmp_path, _frame(_include(), off))
    else:
        wire = _convert(tmp_path, off + _include())
    include = next(n for n in _nodes(wire["root"]) if n["type"] == "group")
    assert include["props"]["enabled"] is False
    assert include["props"].get("visible") is not False


def test_writer_in_a_disabled_window_is_read_only(tmp_path):
    entry = _entry_node(_convert(tmp_path, _bool("enabled", False) + _entry()))
    _assert_read_only(entry)
    assert any("whose Qt enabled property is false; made read-only" in w for w in _warnings(entry))


@pytest.mark.parametrize("sender", ["btn", "gone"])
def test_connection_into_the_window_warns(tmp_path, sender):
    """The window has no node: the warning is on the sender, or on the screen when the sender has none either."""
    wire = _convert(tmp_path, _button(), _connection(sender, "clicked()", "Form", "close()"))
    message = f"Form: receives the connection {sender}.clicked() -> close(), which is not carried"
    assert (message in _warnings(_top(wire))) is (sender == "btn")
    assert (message in _warnings(wire["root"])) is (sender == "gone")
    _assert_unguarded(_top(wire))


def test_value_connection_says_the_shown_value_is_not_updated(tmp_path):
    """tests.ui canumeric_8 (w-822): caQtDM shows what cacalc_18 sends through setValue; the
    converted spinbox shows only its own channel, and stays writable."""
    numeric = f'<widget class="caNumeric" name="canumeric_8">{_geom(5, 5, 80, 30)}{_str("channel", "SR:val")}</widget>'
    node = _top(
        _convert(tmp_path, numeric, _connection("cacalc_18", "emitSignal(double)", "canumeric_8", "setValue(double)"))
    )
    _assert_writable(node)
    assert node["props"]["hoverLabel"] == (
        "Not updated by cacalc_18: caQtDM shows the value cacalc_18 sends through a connection, which is not carried"
    )
    assert node["props"]["hoverLabelAlways"] is True


# --- display-first writers ------------------------------


def _as_data_writer(monkeypatch, name: str, registry_id: str, qt_props: dict, roi: list[str] | None = None) -> None:
    """Make the lowered widget ``name`` a ``registry_id`` node with ``qt_props`` just before the guards run.

    With ``roi``, its addresses go into the multi-address writer record instead of ``ctx.writers``, as the
    live-image lowerer records ROI write channels."""
    real = guards.run

    def run(ctx):
        widget = next(w for w in _walk(ctx.screen.root) if w.name == name)
        node = ctx.nodes[id(widget)]
        node.registry_id = registry_id
        node.qt_props = dict(qt_props)
        if roi is not None:
            ctx.writers.pop(id(widget), None)
            ctx.multi_writers[id(widget)] = list(roi)
        real(ctx)

    monkeypatch.setattr(guards, "run", run)


def _table(monkeypatch, channel: str = "SR:wave", extra: dict | None = None) -> None:
    _as_data_writer(
        monkeypatch, "tbl", "waveform-table", {"channel": channel, "caColumns": 2, "caEditable": True, **(extra or {})}
    )


ROI = ["SR:x0", "SR:y0", "SR:x1", "SR:y1"]


def _camera(monkeypatch, roi: list[str] = ROI) -> None:
    _as_data_writer(
        monkeypatch,
        "cam",
        "live-image",
        {"channel": "SR:image", "caRoiWriteChannels": roi, "caRoiWriteType": "corners"},
        roi=roi,
    )


def _blocked(node: dict) -> str:
    return node["props"]["writesBlockedReason"]


def test_writable_waveform_table_keeps_editable(tmp_path, monkeypatch):
    _table(monkeypatch)
    (node,) = _top(_convert(tmp_path, _frame(_entry("tbl", "SR:wave"), _calc_frame(CARRIED))))["children"]
    assert node["type"] == "waveform-table"
    assert node["props"]["editable"] is True
    _assert_writable(node)


def test_waveform_table_in_not_carried_frame_blocks_writes_unfaded(tmp_path, monkeypatch):
    _table(monkeypatch)
    frame = _top(_convert(tmp_path, _frame(_entry("tbl", "SR:wave"), _calc_frame(NOT_CARRIED))))
    (node,) = frame["children"]
    _assert_read_only(node, frame, "tbl")
    assert "enabled" not in node["props"]
    assert "editable" not in node["props"]
    assert node["props"]["pv"] == "SR:wave"
    assert _blocked(node) == "Writes blocked: it sits in frame, whose hide condition is not carried"


def test_waveform_table_on_plugin_channel_blocks_writes_with_its_own_warning(tmp_path, monkeypatch):
    _table(monkeypatch, "modbus://reg1")
    node = _top(_convert(tmp_path, _entry("tbl", "modbus://reg1")))
    _assert_read_only(node)
    assert (
        _blocked(node)
        == "Writes blocked: it writes modbus://reg1, a channel with the prefix 'modbus', which CANOPY does not serve"
    )
    assert _guard_warnings(node) == [
        "tbl: it writes modbus://reg1, a channel with the prefix 'modbus', which CANOPY does not serve; made read-only"
    ]


def test_waveform_table_in_disabled_parent_blocks_writes(tmp_path, monkeypatch):
    """An ancestor's Qt enabled false disables the table in caQtDM; here it stays drawn, writes blocked."""
    _table(monkeypatch)
    frame = _top(_convert(tmp_path, _frame(_entry("tbl", "SR:wave"), _bool("enabled", False))))
    (node,) = frame["children"]
    _assert_read_only(node, frame, "tbl")
    assert node["props"].get("enabled") is not False
    assert _blocked(node) == "Writes blocked: it sits in frame, whose Qt enabled property is false"


def test_guard_reason_joins_a_lowerer_writes_blocked_reason(tmp_path, monkeypatch):
    """A reason the lowerer set (a table reason) is kept; a guard reason is appended to it."""
    _as_data_writer(monkeypatch, "tbl", "waveform-table", {"channel": "SR:wave", "caColumns": 2})
    real = guards.run

    def run(ctx):
        widget = next(w for w in _walk(ctx.screen.root) if w.name == "tbl")
        ctx.nodes[id(widget)].node_props["writesBlockedReason"] = "Writes blocked: its format is string"
        real(ctx)

    monkeypatch.setattr(guards, "run", run)
    frame = _top(_convert(tmp_path, _frame(_entry("tbl", "SR:wave"), _calc_frame(NOT_CARRIED))))
    (node,) = frame["children"]
    assert _blocked(node) == (
        "Writes blocked: its format is string; it sits in frame, whose hide condition is not carried"
    )


def _wave(channel: str, *props: str) -> str:
    return f'<widget class="caWaveTable" name="tbl">{_geom(5, 5, 200, 100)}{_str("channel", channel)}{"".join(props)}</widget>'


@pytest.mark.guards("caWaveTable")
def test_modbus_wave_table_carries_only_its_plugin_table_reason(tmp_path):
    """modbus.ui's table; the lowerer's PLUGIN_TABLE_REASON replaces the generic non-EPICS reason,
    so the node names its channel once, with one warning."""
    node = _top(_convert(tmp_path, _wave("modbus://testchannel6")))
    _assert_read_only(node)
    assert _blocked(node) == guards.WRITES_BLOCKED_REASON.format(reasons=tables.PLUGIN_TABLE_REASON)
    assert _guard_warnings(node) == [guards.READ_ONLY_WARNING.format(widget="tbl", reason=tables.PLUGIN_TABLE_REASON)]


@pytest.mark.guards("caWaveTable")
def test_wave_table_on_other_non_epics_plugin_keeps_the_generic_reason(tmp_path):
    """A scheme with no table reason of its own (not modbus, bsread, pva) is guarded generically."""
    node = _top(_convert(tmp_path, _wave("archive://SR:wave")))
    _assert_read_only(node)
    assert (
        _blocked(node)
        == "Writes blocked: it writes archive://SR:wave, a channel with the prefix 'archive', which CANOPY does not serve"
    )


@pytest.mark.guards("caWaveTable")
def test_wave_table_reason_is_joined_by_a_hidden_content_reason(tmp_path):
    """A lowerer reason stays first; the frame's uncarried hide condition still appends."""
    body = _wave("SR:wave", '<property name="formatType"><enum>caWaveTable::FormatType::string</enum></property>')
    frame = _top(_convert(tmp_path, _frame(body, _calc_frame(NOT_CARRIED))))
    (node,) = frame["children"]
    assert _read_only(node)
    assert _blocked(node) == guards.WRITES_BLOCKED_REASON.format(
        reasons=f"{tables.STRING_FORMAT_REASON}; it sits in frame, whose hide condition is not carried"
    )
    assert any("the writers inside are made read-only" in w and "tbl" in w for w in _warnings(frame))


@pytest.mark.guards("caWaveTable")
def test_wave_table_on_a_calc_result_carries_only_its_soft_table_reason(tmp_path):
    """A table on a caCalc's result variable is a soft table; one reason, one warning."""
    calc = (
        f'<widget class="caCalc" name="c">{_geom(0, 0, 0, 0)}{_str("variable", "w")}{_str("calc", "A+1")}'
        f"{_str('channelA', 'SR:a')}</widget>"
    )
    node = _top(_convert(tmp_path, calc + _wave("w")))
    assert _blocked(node) == guards.WRITES_BLOCKED_REASON.format(reasons=tables.SOFT_TABLE_REASON)
    assert len(_guard_warnings(node)) == 1


def test_writable_roi_live_image_keeps_its_write_type(tmp_path, monkeypatch):
    _camera(monkeypatch)
    (node,) = _top(_convert(tmp_path, _frame(_entry("cam", "SR:image"), _calc_frame(CARRIED))))["children"]
    assert node["type"] == "live-image"
    assert node["props"]["roiWriteType"] == "corners"
    assert node["props"]["roiWriteChannels"] == ROI
    _assert_writable(node)


def test_roi_live_image_checks_every_write_address(tmp_path, monkeypatch):
    """One ROI write channel on a non-EPICS plugin blocks the whole ROI write; the others are fine."""
    roi = ["SR:x0", "SR:y0", "modbus://x1", "SR:y1"]
    _camera(monkeypatch, roi)
    node = _top(_convert(tmp_path, _entry("cam", "SR:image")))
    _assert_read_only(node)
    assert "roiWriteType" not in node["props"]
    assert node["props"]["roiWriteChannels"] == roi
    assert (
        _blocked(node)
        == "Writes blocked: it writes modbus://x1, a channel with the prefix 'modbus', which CANOPY does not serve"
    )


def test_roi_live_image_reasons_name_each_bad_address_once(tmp_path, monkeypatch):
    roi = ["modbus://a", "modbus://a", "SR:$(P)y", "SR:y1"]
    _camera(monkeypatch, roi)
    node = _top(_convert(tmp_path, _entry("cam", "SR:image")))
    assert _blocked(node) == (
        "Writes blocked: it writes modbus://a, a channel with the prefix 'modbus', which CANOPY does not serve; "
        "its channel SR:$(P)y has an unresolved macro"
    )


def test_roi_live_image_in_disabled_parent_blocks_writes(tmp_path, monkeypatch):
    """For the ROI writer: guarded through the multi-address record alone (no ``ctx.writers`` entry)."""
    _camera(monkeypatch)
    frame = _top(_convert(tmp_path, _frame(_entry("cam", "SR:image"), _bool("enabled", False))))
    (node,) = frame["children"]
    _assert_read_only(node, frame, "cam")
    assert "roiWriteType" not in node["props"]
    assert _blocked(node) == "Writes blocked: it sits in frame, whose Qt enabled property is false"


def test_live_image_without_roi_write_channels_is_not_guarded(tmp_path, monkeypatch):
    """No address in either record: it writes nothing, so it is never guarded."""
    _as_data_writer(monkeypatch, "cam", "live-image", {"channel": "SR:image"}, roi=[])
    (node,) = _top(_convert(tmp_path, _frame(_entry("cam", "SR:image"), _calc_frame(NOT_CARRIED))))["children"]
    assert "writesBlockedReason" not in node["props"]
    assert "enabled" not in node["props"]


# --- a real caCamera: its ROI addresses go through the multi-address writer record ---------


def _real_camera(*props: str, name: str = "cam") -> str:
    return f'<widget class="caCamera" name="{name}">{_geom(5, 5, 200, 100)}{"".join(props)}</widget>'


@pytest.mark.guards("caCamera")
def test_camera_writing_four_roi_channels_keeps_its_write_type(tmp_path):
    """Four EPICS ROI write channels under a four-channel type; nothing guards it."""
    (node,) = _top(_convert(tmp_path, _frame(_real_camera(_camera_roi()), _calc_frame(CARRIED))))["children"]
    assert node["type"] == "live-image"
    assert node["props"]["roiWriteChannels"] == ROI
    assert node["props"]["roiWriteType"] == "upper-left-lower-right"
    _assert_writable(node)


@pytest.mark.guards("caCamera")
def test_camera_in_not_carried_frame_blocks_its_roi_writes_unfaded(tmp_path):
    """A real camera is guarded through ``ctx.multi_writers`` alone (its frame pv is not a writer)."""
    frame = _top(_convert(tmp_path, _frame(_real_camera(_camera_roi()), _calc_frame(NOT_CARRIED))))
    (node,) = frame["children"]
    _assert_read_only(node, frame, "cam")
    assert "roiWriteType" not in node["props"]
    assert node["props"]["pv"] == "SR:image"
    assert node["props"].get("enabled") is not False
    assert _blocked(node) == "Writes blocked: it sits in frame, whose hide condition is not carried"


@pytest.mark.guards("caCamera")
def test_camera_with_one_non_epics_roi_channel_blocks_the_whole_roi(tmp_path):
    """Every ROI write address is checked; one non-EPICS channel blocks all four."""
    node = _top(_convert(tmp_path, _real_camera(_camera_roi("SR:x0;SR:y0;modbus://x1;SR:y1", "xy1_xy2"))))
    _assert_read_only(node)
    assert "roiWriteType" not in node["props"]
    assert (
        _blocked(node)
        == "Writes blocked: it writes modbus://x1, a channel with the prefix 'modbus', which CANOPY does not serve"
    )
    assert _guard_warnings(node) == [
        "cam: it writes modbus://x1, a channel with the prefix 'modbus', which CANOPY does not serve; made read-only"
    ]


@pytest.mark.guards("caCamera")
def test_camera_its_lowerer_blocked_is_not_guarded_again(tmp_path):
    """ND-12: a camera whose list does not qualify carries the lowerer's reason only; it records no
    write address, so a not-carried frame adds nothing to it."""
    frame = _top(_convert(tmp_path, _frame(_real_camera(_camera_roi("SR:x0;;SR:x1;SR:y1")), _calc_frame(NOT_CARRIED))))
    (node,) = frame["children"]
    assert _blocked(node) == guards.WRITES_BLOCKED_REASON.format(reasons=images.ROI_NOT_WRITTEN_REASON)
    assert not any("the writers inside are made read-only" in w for w in _warnings(frame))
