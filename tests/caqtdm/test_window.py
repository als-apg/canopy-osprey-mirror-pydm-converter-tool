"""wmSignalPropagator draws its label; a button's window command into it becomes an action.

caQtDM's propagator is a black-on-lightGray ``wmSignals`` label whose slots re-emit window signals
caQtDM connects to its window. A button's signal into ``closewindow`` / ``reloadwindow`` /
``printwindow`` / ``showmaximized`` / ``showfullscreen`` becomes ``close_display`` / ``reload_display`` /
``print_display`` / ``maximize_display`` on the button; the relay to the window is carried with it.
Minimize and show-normal (no browser meaning), the geometry slots and signals, and menu actions
(window chrome) are warned with their reason. A reload button is guarded as a writer.
"""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.caqtdm.widgets import window
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import boolean as _bool, connection as _connection, geom as _geom

FIXTURES = Path(__file__).parent / "fixtures"


def _str(name: str, value: str) -> str:
    return f'<property name="{name}"><string>{escape(value)}</string></property>'


def _enum(name: str, value: str) -> str:
    return f'<property name="{name}" stdset="0"><enum>{value}</enum></property>'


def _convert(tmp_path: Path, body: str, connections: str = "", root: str = "QWidget") -> dict:
    path = tmp_path / "screen.ui"
    block = f"<connections>{connections}</connections>" if connections else ""
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="{root}" name="Form">\n{_geom(0, 0, 500, 400)}\n{body}\n</widget>\n{block}\n</ui>\n',
        encoding="utf-8",
    )
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    assert validate_screen_json(wire) == []
    return wire


def _propagator(name: str = "wmsignalpropagator") -> str:
    return f'<widget class="wmSignalPropagator" name="{name}">{_geom(220, 30, 70, 20)}</widget>'


def _button(name: str = "pushButton", text: str = "Go", extra: str = "") -> str:
    return f'<widget class="QPushButton" name="{name}">{_geom(120, 30, 84, 26)}{_str("text", text)}{extra}</widget>'


def _frame(inner: str, props: str = "", name: str = "frame") -> str:
    return f'<widget class="caFrame" name="{name}">{_geom(0, 0, 500, 400)}{props}{inner}</widget>'


def _calc_frame(calc: str) -> str:
    return (
        _enum("visibility", "caFrame::Calc")
        + _str("channel", "SR:a")
        + _str("visibilityCalc", calc)
        + _enum("visibilityMode", "caFrame::All")
    )


NOT_CARRIED = "A%2"  # translate_calc refuses '%'
CARRIED = "A>1"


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


def _labels(wire: dict) -> list[dict]:
    return [node for node in _by_type(wire, "text-label") if node["props"].get("text") == window.LABEL_TEXT]


def _all_warnings(wire: dict) -> list[str]:
    return [w for node in [wire["root"], *_nodes(wire)] for w in node.get("warnings", [])]


def _not_carried(wire: dict) -> list[str]:
    return [w for w in _all_warnings(wire) if "which is not carried" in w]


# --- the label ---------------------------------------------------------------------------------------
def test_propagator_draws_its_grey_wmsignals_label(tmp_path):
    wire = _convert(tmp_path, _propagator())
    (label,) = _labels(wire)
    props = label["props"]
    assert props["foregroundColor"] == "#000000"
    assert props["backgroundColor"] == "#c0c0c0"  # Qt::lightGray
    assert props["fontSize"] > 0
    assert label["geometry"] == {"x": 220, "y": 30, "width": 70, "height": 20}
    assert not _by_type(wire, "unknown-widget")
    assert not any("wmSignalPropagator" in w for w in _all_warnings(wire))


# --- carried commands --------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("slot", "action"),
    [
        ("closewindow()", {"type": "close_display"}),
        ("reloadwindow()", {"type": "reload_display"}),
        ("printwindow()", {"type": "print_display"}),
        ("showmaximized()", {"type": "maximize_display"}),
        ("showfullscreen()", {"type": "maximize_display", "fullScreen": True}),
    ],
)
def test_window_command_from_a_button_becomes_its_action(tmp_path, slot, action):
    connection = _connection("pushButton", "clicked()", "wmsignalpropagator", slot)
    wire = _convert(tmp_path, _propagator() + _button(), connection)
    (button,) = _by_type(wire, "regular-button")
    assert button["props"]["actions"] == [action]
    assert button["props"].get("enabled") is not False
    assert _not_carried(wire) == []


def test_window_commands_from_one_button_keep_connection_order(tmp_path):
    connections = _connection("pushButton", "clicked()", "wmsignalpropagator", "printwindow()") + _connection(
        "pushButton", "pressed()", "wmsignalpropagator", "closewindow()"
    )
    wire = _convert(tmp_path, _propagator() + _button(), connections)
    (button,) = _by_type(wire, "regular-button")
    assert button["props"]["actions"] == [{"type": "print_display"}, {"type": "close_display"}]


def test_window_command_from_a_message_button(tmp_path):
    button = f'<widget class="caMessageButton" name="msg">{_geom(120, 30, 84, 26)}{_str("label", "Close")}</widget>'
    connection = _connection("msg", "clicked()", "wmsignalpropagator", "closewindow()")
    wire = _convert(tmp_path, _propagator() + button, connection)
    (node,) = _by_type(wire, "pv-button")
    assert {"type": "close_display"} in node["props"]["actions"]
    assert _not_carried(wire) == []


def test_propagator_relay_to_its_window_is_carried(tmp_path):
    """tests.ui: pushButton_3 -> showmaximized, and the propagator's wmShowMaximized -> MainWindow."""
    connections = _connection("pushButton", "clicked()", "wmsignalpropagator", "showmaximized()") + _connection(
        "wmsignalpropagator", "wmShowMaximized()", "Form", "showMaximized()"
    )
    wire = _convert(tmp_path, _propagator() + _button(), connections)
    (button,) = _by_type(wire, "regular-button")
    assert button["props"]["actions"] == [{"type": "maximize_display"}]
    assert _all_warnings(wire) == []


# --- named out ---------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("sender", "signal", "receiver", "slot", "what"),
    [
        ("pushButton", "clicked()", "wmsignalpropagator", "showminimized()", "minimize"),
        ("pushButton", "clicked()", "wmsignalpropagator", "shownormal()", "show-normal"),
        ("wmsignalpropagator", "wmShowMinimized()", "Form", "showMinimized()", "minimize"),
        ("wmsignalpropagator", "wmShowNormal()", "Form", "showNormal()", "show-normal"),
    ],
)
def test_propagator_minimize_and_show_normal_have_no_browser_meaning(tmp_path, sender, signal, receiver, slot, what):
    connection = _connection(sender, signal, receiver, slot)
    wire = _convert(tmp_path, _propagator() + _button(), connection)
    (label,) = _labels(wire)
    text = f"{sender}.{signal} -> {receiver}.{slot}"
    assert (
        window.NO_BROWSER_MEANING_WARNING.format(widget="wmsignalpropagator", connection=text, what=what)
        in (label["warnings"])
    )
    (button,) = _by_type(wire, "regular-button")
    assert "actions" not in button["props"]
    assert _not_carried(wire) == []


@pytest.mark.parametrize(
    ("sender", "signal", "receiver", "slot", "what"),
    [
        ("cacalc", "emitSignal(QRect)", "wmsignalpropagator", "propagateToParent(QRect)", "propagateToParent"),
        ("cacalc", "emitSignal(QRect)", "wmsignalpropagator", "resizeMainWindow(QRect)", "resizeMainWindow"),
        ("wmsignalpropagator", "wmFactorX(double)", "spin", "setValue(double)", "wmFactorX"),
        ("wmsignalpropagator", "wmFactorY(double)", "spin", "setValue(double)", "wmFactorY"),
    ],
)
def test_propagator_window_geometry_is_named_out(tmp_path, sender, signal, receiver, slot, what):
    calc = f'<widget class="caCalc" name="cacalc">{_geom(10, 10, 60, 20)}{_str("variable", "rect")}</widget>'
    spin = f'<widget class="QDoubleSpinBox" name="spin">{_geom(10, 60, 60, 20)}</widget>'
    wire = _convert(tmp_path, _propagator() + calc + spin, _connection(sender, signal, receiver, slot))
    (label,) = _labels(wire)
    text = f"{sender}.{signal} -> {receiver}.{slot}"
    assert window.GEOMETRY_WARNING.format(widget="wmsignalpropagator", connection=text, what=what) in label["warnings"]
    assert _not_carried(wire) == []


def test_propagator_menu_action_is_window_chrome(tmp_path):
    """tests.ui's Exit menu action into closewindow stays out with the menu bar."""
    body = _propagator() + '<action name="actionExit"><property name="text"><string>Exit</string></property></action>'
    connection = _connection("actionExit", "triggered()", "wmsignalpropagator", "closewindow()")
    wire = _convert(tmp_path, body, connection)
    (label,) = _labels(wire)
    text = "actionExit.triggered() -> wmsignalpropagator.closewindow()"
    assert (
        window.CHROME_WARNING.format(widget="wmsignalpropagator", connection=text, sender="actionExit")
        in label["warnings"]
    )
    assert _not_carried(wire) == []


def test_propagator_command_from_a_non_button_keeps_the_connection_warning(tmp_path):
    calc = f'<widget class="caCalc" name="cacalc">{_geom(10, 10, 60, 20)}{_str("variable", "trig")}</widget>'
    connection = _connection("cacalc", "emitSignal(int)", "wmsignalpropagator", "closewindow()")
    wire = _convert(tmp_path, _propagator() + calc, connection)
    (label,) = _labels(wire)
    assert any("cacalc.emitSignal(int) -> closewindow()" in w and "not carried" in w for w in label["warnings"])


# --- the reload guard --------------------------------------------------------------------------------
def _reload(tmp_path: Path, frame_props: str, slot: str = "reloadwindow()") -> dict:
    connection = _connection("pushButton", "clicked()", "wmsignalpropagator", slot)
    return _convert(tmp_path, _frame(_button(), frame_props) + _propagator(), connection)


def test_propagator_reload_button_under_an_uncarried_visibility_calc_is_read_only(tmp_path):
    wire = _reload(tmp_path, _calc_frame(NOT_CARRIED))
    (button,) = _by_type(wire, "regular-button")
    assert button["props"]["enabled"] is False
    assert "actions" not in button["props"]
    frame = wire["root"]["children"][0]
    assert any("pushButton" in w and "read-only" in w for w in frame.get("warnings", []))


def test_propagator_reload_button_under_a_carried_visibility_calc_stays_usable(tmp_path):
    wire = _reload(tmp_path, _calc_frame(CARRIED))
    (button,) = _by_type(wire, "regular-button")
    assert button["props"].get("enabled") is not False
    assert button["props"]["actions"] == [{"type": "reload_display"}]


def test_propagator_reload_button_under_a_disabled_frame_is_read_only(tmp_path):
    wire = _reload(tmp_path, _bool("enabled", False))
    (button,) = _by_type(wire, "regular-button")
    assert button["props"]["enabled"] is False
    assert "actions" not in button["props"]


_TABS = (
    f'<widget class="QTabWidget" name="tabs">{_geom(300, 10, 200, 100)}'
    '<widget class="QWidget" name="p0"/><widget class="QWidget" name="p1"/></widget>'
)


@pytest.mark.parametrize("channel", ["", "SR:set"])
@pytest.mark.parametrize("held", ["frame", "overlay"])
def test_reload_button_that_also_switches_pages_gets_every_reload_guard(tmp_path, channel, held):
    """The reload is what the guard is for, with or without a channel; caQtDM's button takes no click there."""
    button = (
        f'<widget class="caMessageButton" name="msg">{_geom(20, 20, 84, 26)}{_str("label", "Go")}'
        f"{_str('pressMessage', '1')}{_str('channel', channel) if channel else ''}</widget>"
    )
    cover = f'<widget class="caGraphics" name="cover">{_geom(0, 0, 200, 200)}{_calc_frame(NOT_CARRIED)}</widget>'
    body = _frame(button, _calc_frame(NOT_CARRIED)) if held == "frame" else button + cover
    connections = _connection("msg", "clicked()", "wmsignalpropagator", "reloadwindow()")
    connections += _connection("msg", "pressClicked(int)", "tabs", "setCurrentIndex(int)")
    (node,) = _by_type(_convert(tmp_path, body + _TABS + _propagator(), connections), "pv-button")
    assert node["props"]["enabled"] is False
    assert "actions" not in node["props"]


def test_reload_button_that_also_switches_pages_keeps_both_when_nothing_guards_it(tmp_path):
    button = f'<widget class="caMessageButton" name="msg">{_geom(20, 20, 84, 26)}{_str("label", "Go")}</widget>'
    connections = _connection("msg", "clicked()", "wmsignalpropagator", "reloadwindow()")
    connections += _connection("msg", "pressClicked(int)", "tabs", "setCurrentIndex(int)")
    (node,) = _by_type(_convert(tmp_path, button + _TABS + _propagator(), connections), "pv-button")
    assert node["props"].get("enabled") is not False
    assert {"type": "reload_display"} in node["props"]["actions"]
    assert "selectsPage" in node["props"]


def test_propagator_relay_to_another_widget_warns(tmp_path):
    """Only the relay to the window is what caQtDM does by itself (caqtdm_lib.cpp:764-773)."""
    connection = _connection("wmsignalpropagator", "wmCloseWindow()", "frame", "hide()")
    wire = _convert(tmp_path, _frame("", "") + _propagator(), connection)
    assert any("wmsignalpropagator.wmCloseWindow() -> hide()" in w for w in _not_carried(wire))


def test_propagator_close_button_under_an_uncarried_visibility_calc_is_not_guarded(tmp_path):
    """Only a reload is a writer's action (the runtime's hasWrite); close writes nothing."""
    wire = _reload(tmp_path, _calc_frame(NOT_CARRIED), slot="closewindow()")
    (button,) = _by_type(wire, "regular-button")
    assert button["props"].get("enabled") is not False
    assert button["props"]["actions"] == [{"type": "close_display"}]


# --- the fixture -------------------------------------------------------------------------------------
def test_window_commands_fixture_carries_every_command():
    wire = to_wire_dict(caqtdm_file_to_ir(FIXTURES / "window-commands.ui"))
    actions = {node["props"]["label"]: node["props"].get("actions") for node in _by_type(wire, "regular-button")}
    assert actions == {
        "Exit": [{"type": "close_display"}],
        "Reload": [{"type": "reload_display"}],
        "Print": [{"type": "print_display"}],
        "Maximize": [{"type": "maximize_display"}],
        "Full screen": [{"type": "maximize_display", "fullScreen": True}],
    }
    assert len(_labels(wire)) == 2
    assert _not_carried(wire) == []


def _calc(x: int, signal: str = "TriggerZeroToOne") -> str:
    return (
        f'<widget class="caCalc" name="restart">{_geom(x, 10, 60, 20)}{_str("variable", "restart")}'
        f"{_str('calc', 'A>3')}{_str('channel', 'SR:a')}{_enum('eventSignal', f'caCalc::{signal}')}</widget>"
    )


def _outside(inner: str = "") -> str:
    place = _geom(900, 30, 70, 20)
    if inner:
        return f'<widget class="caFrame" name="parked">{_geom(900, 0, 200, 100)}{inner}</widget>'
    return f'<widget class="wmSignalPropagator" name="wmsignalpropagator">{place}</widget>'


@pytest.mark.parametrize("slot", ["reloadwindow", "showfullscreen"])
@pytest.mark.parametrize("place", ["inside", "outside", "in a frame outside"])
def test_a_window_command_a_calc_starts_warns_wherever_the_propagator_lies(tmp_path, slot, place):
    """The viewer takes a window command from a button only, so this one is lost. Screens often park the calc and
    the propagator outside the window, where they are not drawn and caQtDM still runs them."""
    propagator = {"inside": _propagator(), "outside": _outside(), "in a frame outside": _outside(_propagator())}[place]
    connection = _connection("restart", "emitSignal(int)", "wmsignalpropagator", f"{slot}()")
    wire = _convert(tmp_path, _calc(10 if place == "inside" else 900) + propagator, connection)
    expected = f"wmsignalpropagator: receives the connection restart.emitSignal(int) -> {slot}(), which is not carried"
    found = [w for node in [wire["root"], *_nodes(wire)] for w in node.get("warnings", [])]
    assert len([w for w in found if expected in str(w)]) == 1
    assert "reload_display" not in str(wire) and "maximize_display" not in str(wire)
