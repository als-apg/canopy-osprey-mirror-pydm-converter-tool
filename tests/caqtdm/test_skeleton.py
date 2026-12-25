"""Tests for the caQtDM orchestrator skeleton (:func:`caqtdm_file_to_ir`).

Each behaviour test names the caQtDM rule it encodes (from the caQtDM source at commit
bf3df34). Where a test needs a caQtDM class with no lowerer it uses a
class of ``PLACEHOLDER_CLASSES`` (``caAlarmTree``, ``caAlarmLog``); lowerers are injected
with ``monkeypatch`` where a test needs one.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.caqtdm import ir_adapter, softpv
from pydmconverter.caqtdm.ir_adapter import SOURCE_TYPE, Context, caqtdm_file_to_ir
from pydmconverter.caqtdm.parser import CaqtdmParseError, CaScreen, CaWidget
from pydmconverter.caqtdm.widgets import indicators
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.ir.source import SourceNode
from tests.caqtdm.ui_xml import geom as _geom, string as _str


def _write(tmp_path: Path, body: str, *, root: str = "QWidget", extra: str = "", stem: str = "screen") -> Path:
    path = tmp_path / f"{stem}.ui"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="{root}" name="Form">\n{_geom(0, 0, 400, 300)}\n{extra}\n{body}\n</widget>\n</ui>\n',
        encoding="utf-8",
    )
    return path


def _frame(name: str, macro: str | None, body: str, geom: str = _geom(10, 10, 300, 200)) -> str:
    macro_prop = _str("macro", macro) if macro is not None else ""
    return f'<widget class="caFrame" name="{name}">{geom}{macro_prop}{body}</widget>'


def _group(title: str) -> str:
    return f'<widget class="QGroupBox" name="box">{_geom(5, 5, 100, 50)}{_str("title", title)}</widget>'


def _convert(path: Path) -> dict:
    wire = to_wire_dict(caqtdm_file_to_ir(path))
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


def _macros(wire: dict) -> list[str]:
    return [m["name"] for m in wire.get("macros", [])]


# --------------------------------------------------------------------------
# Placeholders and containers
# --------------------------------------------------------------------------
@pytest.mark.parametrize("cls", ["caAlarmTree", "caAlarmLog"])
def test_caqtdm_class_without_lowerer_is_schema_valid_placeholder(tmp_path, cls):
    """A caQtDM class without a lowerer becomes a placeholder naming the class and keeping its props."""
    body = f'<widget class="{cls}" name="w">{_geom(20, 30, 80, 20)}{_str("channel", "PV:A")}</widget>'
    wire = _convert(_write(tmp_path, body))
    (node,) = wire["root"]["children"]
    assert node["type"] == "unknown-widget"
    assert node["props"]["originalClass"] == cls
    assert node["props"]["originalProps"]["channel"] == "PV:A"
    assert node["geometry"]["x"] == 20 and node["geometry"]["y"] == 30
    assert wire["metadata"]["source"]["type"] == SOURCE_TYPE == "caqtdm-converter"


def test_caqtdm_widget_inside_qframe_is_reached_containers_are_not_placeholders(tmp_path):
    """Plain Qt containers are delegated to the .ui front-end; the orchestrator lowers their children."""
    led = f'<widget class="caAlarmTree" name="led">{_geom(3, 4, 20, 20)}</widget>'
    body = (
        f'<widget class="QWidget" name="outer">{_geom(10, 10, 300, 200)}'
        f'<widget class="QFrame" name="frame">{_geom(5, 5, 200, 100)}{led}</widget></widget>'
    )
    wire = _convert(_write(tmp_path, body))
    (outer,) = wire["root"]["children"]
    assert outer["type"] == "qwidget-container"
    (frame,) = outer["children"]
    assert frame["type"] == "frame"
    (led_node,) = frame["children"]
    assert led_node["type"] == "unknown-widget"
    assert led_node["props"]["originalClass"] == "caAlarmTree"
    # Absolute canvas geometry: outer (10,10) + frame (5,5) + led (3,4).
    assert (led_node["geometry"]["x"], led_node["geometry"]["y"]) == (18, 19)


def test_lowerer_is_called_and_orchestrator_attaches_children(tmp_path, monkeypatch):
    seen: list[str] = []

    def lower(widget: CaWidget, ctx: Context) -> SourceNode:
        seen.append(widget.name)
        assert isinstance(ctx.screen, CaScreen)
        return SourceNode(qt_class="QFrame", geometry=widget.geometry, raw_class=widget.cls)

    monkeypatch.setitem(indicators.LOWERERS, "caLed", lower)
    inner = f'<widget class="QLabel" name="lbl">{_geom(1, 1, 10, 10)}{_str("text", "hi")}</widget>'
    body = f'<widget class="caLed" name="led">{_geom(3, 4, 50, 50)}{inner}</widget>'
    wire = _convert(_write(tmp_path, body))
    assert seen == ["led"]
    (node,) = wire["root"]["children"]
    assert node["type"] == "frame"
    assert [c["type"] for c in node["children"]] == ["text-label"]


def test_lowerer_returning_none_lifts_children(tmp_path, monkeypatch):
    monkeypatch.setitem(indicators.LOWERERS, "caLed", lambda widget, ctx: None)
    inner = f'<widget class="QLabel" name="lbl">{_geom(1, 1, 10, 10)}{_str("text", "hi")}</widget>'
    body = f'<widget class="caLed" name="led">{_geom(3, 4, 50, 50)}{inner}</widget>'
    wire = _convert(_write(tmp_path, body))
    assert [c["type"] for c in wire["root"]["children"]] == ["text-label"]


@pytest.mark.requirement(11)
def test_raising_lowerer_becomes_placeholder_with_reason_children_kept(tmp_path, monkeypatch):
    """One bad widget costs that widget, not the screen (as the Phoebus orchestrator)."""

    def boom(widget: CaWidget, ctx: Context) -> SourceNode:
        raise ValueError("bad input")

    monkeypatch.setitem(indicators.LOWERERS, "caLed", boom)
    inner = f'<widget class="QLabel" name="lbl">{_geom(1, 1, 10, 10)}{_str("text", "hi")}</widget>'
    body = f'<widget class="caLed" name="led">{_geom(3, 4, 50, 50)}{inner}</widget>'
    wire = _convert(_write(tmp_path, body))
    (node,) = wire["root"]["children"]
    assert node["type"] == "unknown-widget"
    assert any("caLed 'led'" in w and "bad input" in w for w in node["warnings"])
    assert [c["type"] for c in node["children"]] == ["text-label"]


def test_layout_placed_caqtdm_widget_gets_approximated_geometry_with_warning(tmp_path):
    """A widget inside a Qt layout gets a rect from the layout's and a warning that it
    is approximated: a top-level QVBoxLayout fills its widget less Qt's default 9 px margin."""
    body = (
        f'<widget class="QWidget" name="holder">{_geom(0, 0, 200, 100)}'
        '<layout class="QVBoxLayout" name="lay"><item><widget class="caAlarmTree" name="led"/></item></layout></widget>'
    )
    wire = _convert(_write(tmp_path, body))
    led = wire["root"]["children"][0]["children"][0]
    assert led["props"]["originalClass"] == "caAlarmTree"
    assert led["geometry"] == {"x": 9, "y": 9, "width": 182, "height": 82}
    assert ir_adapter.LAYOUT_APPROX_WARNING.format(name="led") in led["warnings"]
    assert not any("has no geometry rect" in w for w in led["warnings"])


def test_window_chrome_dropped_and_central_widget_is_the_body(tmp_path):
    """QMenuBar, QMenu and QStatusBar produce no node."""
    body = (
        f'<widget class="QWidget" name="centralwidget"><widget class="caAlarmTree" name="led">{_geom(7, 8, 20, 20)}'
        "</widget></widget>"
        f'<widget class="QMenuBar" name="menubar">{_geom(0, 0, 400, 20)}'
        '<widget class="QMenu" name="menuFile"><widget class="caAlarmTree" name="hidden"/></widget></widget>'
        '<widget class="QStatusBar" name="statusbar"/>'
    )
    wire = _convert(_write(tmp_path, body, root="QMainWindow"))
    (led,) = wire["root"]["children"]
    assert led["props"]["originalClass"] == "caAlarmTree"
    assert (led["geometry"]["x"], led["geometry"]["y"]) == (7, 8)
    assert "unknown-widget" not in {c["type"] for c in led.get("children", [])}


def test_title_size_and_id(tmp_path):
    """caQtDM titles the window with the root's ``Title`` property (caQtDM_Lib.cpp:729-736), its
    macros substituted, so a caQtDM macro in it takes IR form; ``windowTitle`` is not used."""
    title = '<property name="Title" stdset="0"><string>Sector $(S)</string></property>'
    extra = _str("windowTitle", "MainWindow") + title
    wire = _convert(_write(tmp_path, "", extra=extra, stem="mine"))
    assert wire["metadata"]["title"] == "Sector ${S}"
    assert wire["metadata"]["size"] == {"width": 400, "height": 300}
    assert wire["id"] == "mine"


def test_screen_metadata_states_light_color_mode(tmp_path):
    """caQtDM draws its window in Qt's light palette whatever the desktop theme: every
    caQtDM screen states ``metadata.colorMode: light``; the root states no colour the source does
    not, so the canvas colour stays the runtime's default."""
    wire = _convert(_write(tmp_path, ""))
    assert wire["metadata"]["colorMode"] == "light"
    assert "backgroundColor" not in wire["root"].get("props", {})


def test_color_mode_keeps_a_stylesheet_background(tmp_path):
    """A root stylesheet background is still stated and wins over the light canvas default."""
    sheet = _str("styleSheet", "background: wheat;")
    wire = _convert(_write(tmp_path, "", extra=sheet))
    assert wire["metadata"]["colorMode"] == "light"
    assert wire["root"]["props"]["backgroundColor"] == "#f5deb3"


def test_pydm_screen_metadata_states_no_color_mode(tmp_path):
    """Other front ends emit nothing new: a PyDM ``.ui`` screen states no ``colorMode``."""
    from pydmconverter.react import convert_to_ir

    path = tmp_path / "pydm.ui"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 400, 300)}\n'
        f'<widget class="PyDMLabel" name="lbl">{_geom(1, 1, 50, 20)}</widget>\n</widget>\n</ui>\n',
        encoding="utf-8",
    )
    wire = to_wire_dict(convert_to_ir(path))
    assert "colorMode" not in wire["metadata"]


def test_malformed_xml_raises(tmp_path):
    path = tmp_path / "bad.ui"
    path.write_text("<ui><widget", encoding="utf-8")
    with pytest.raises(CaqtdmParseError):
        caqtdm_file_to_ir(path)


# --------------------------------------------------------------------------
# Frame macros
# --------------------------------------------------------------------------
def test_groupbox_title_substituted_inside_cafame_with_macro(tmp_path):
    """caQtDM substitutes a caFrame's macro into a QGroupBox title."""
    wire = _convert(_write(tmp_path, _frame("f", "NAME=abc", _group("Box $(NAME)"))))
    box = _find(wire["root"], "group-box")
    assert "Box abc" in box["props"].values()
    assert "NAME" not in _macros(wire)


def test_groupbox_title_is_screen_macro_outside_frame(tmp_path):
    wire = _convert(_write(tmp_path, _group("Box $(NAME)")))
    box = _find(wire["root"], "group-box")
    assert "Box ${NAME}" in box["props"].values()
    assert "NAME" in _macros(wire)


def test_groupbox_in_frame_without_macro_inherits_screen_level(tmp_path):
    """An empty caFrame macro inherits the map in force (here: none, so a screen macro)."""
    wire = _convert(_write(tmp_path, _frame("f", "", _group("$(NAME)"))))
    assert "NAME" in _macros(wire)


def test_qlabel_text_stays_literal(tmp_path):
    """caQtDM never substitutes macros in a plain QLabel; its text comes out as today."""
    label = f'<widget class="QLabel" name="lbl">{_geom(1, 1, 50, 10)}{_str("text", "$(NAME)")}</widget>'
    for body in (label, _frame("f", "NAME=abc", label)):
        wire = _convert(_write(tmp_path, body))
        node = _find(wire["root"], "text-label")
        assert "$(NAME)" in node["props"].values()
        assert "NAME" not in _macros(wire)


def test_inner_frame_macro_replaces_outer(tmp_path):
    """A caFrame's macro, with the outer map substituted into it, replaces the map for its children."""
    inner = _frame("inner", "B=$(A)x", _group("$(A)-$(B)-$(C=dflt)"), _geom(1, 1, 200, 100))
    wire = _convert(_write(tmp_path, _frame("outer", "A=outer", inner)))
    box = _find(wire["root"], "group-box")
    assert "$(A)-outerx-dflt" in box["props"].values()
    assert any("$(A)" in w for w in box["warnings"])
    assert "A" not in _macros(wire) and "B" not in _macros(wire)


def test_frame_macros_recorded_and_substituted_into_caqtdm_props(tmp_path, monkeypatch):
    """The pre-pass records the map per widget and substitutes it into caQtDM string props, not caCalc."""
    captured: dict[str, tuple[dict, dict]] = {}

    def lower(widget: CaWidget, ctx: Context) -> SourceNode:
        captured[widget.cls] = (dict(widget.props), ctx.frame_macros[id(widget)])
        return SourceNode(qt_class=None, geometry=widget.geometry, raw_class=widget.cls, raw_props=dict(widget.props))

    monkeypatch.setitem(indicators.LOWERERS, "caLed", lower)
    monkeypatch.setitem(softpv.LOWERERS, "caCalc", lower)
    body = (
        f'<widget class="caLed" name="led">{_geom(1, 1, 10, 10)}{_str("channel", "$(P):led")}</widget>'
        f'<widget class="caCalc" name="calc">{_geom(1, 1, 10, 10)}{_str("channel", "$(P):calc")}</widget>'
    )
    _convert(_write(tmp_path, _frame("f", "P=SR", body)))
    assert captured["caLed"] == ({"channel": "SR:led"}, {"P": "SR"})
    assert captured["caCalc"][0] == {"channel": "$(P):calc"}


# --------------------------------------------------------------------------
# Context.channel
# --------------------------------------------------------------------------
def _ctx() -> Context:
    root = CaWidget(cls="QWidget", name="Form", props={}, geometry=None, in_layout=False, element=None)
    return Context(screen=CaScreen(root=root, connections=[]))


def test_channel_normalises_macros_and_plugins():
    warnings: list[str] = []
    ctx = _ctx()
    assert ctx.channel("$(P):X", warnings) == "${P}:X"
    assert ctx.channel("pva://$(P):Y", warnings) == "pva://${P}:Y"
    assert warnings == []


def test_channel_internal_plugin_is_local_with_warning():
    warnings: list[str] = []
    assert _ctx().channel("internal://sum", warnings) == "loc://sum"
    assert len(warnings) == 1 and "internal" in warnings[0]


def test_channel_soft_lookup_only_without_prefix():
    ctx = _ctx()
    ctx.soft["${P}:soft"] = "loc://soft1"
    warnings: list[str] = []
    assert ctx.channel("$(P):soft", warnings) == "loc://soft1"
    assert ctx.channel("ca://$(P):soft", warnings) == "${P}:soft"


def test_channel_keeps_frame_unresolved_text():
    ctx = _ctx()
    ctx.frame_unresolved.add("$(A):x")
    assert ctx.channel("$(A):x", []) == "$(A):x"


def test_stub_modules_export_contract():
    from pydmconverter.caqtdm import colors, guards, softpv, visibility
    from pydmconverter.caqtdm.widgets import buttons, graphics, include, inputs, navigation, plots, text

    for module in (text, inputs, indicators, graphics, buttons, navigation, include, plots, softpv):
        assert isinstance(module.LOWERERS, dict)
    ctx = _ctx()
    assert softpv.collect(ctx.screen, ctx) is None
    for step in (visibility, colors, guards):
        assert step.run(ctx) is None
    assert ir_adapter.SOURCE_TYPE == "caqtdm-converter"


def test_title_without_title_property_is_the_file_name(tmp_path):
    """Without ``Title`` caQtDM titles the window with the file name (caQtDM_Lib.cpp:725), never
    the Designer ``windowTitle`` ("MainWindow")."""
    wire = _convert(_write(tmp_path, "", extra=_str("windowTitle", "MainWindow"), stem="sector_7"))
    assert wire["metadata"]["title"] == "sector_7"
