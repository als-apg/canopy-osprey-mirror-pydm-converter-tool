"""What hovering a converted caQtDM widget shows: its channel names, its authored ``toolTip`` and its hover
display (``caqtdmPopupUI``), carried as the spec's ``hoverShowsChannels``, ``hoverText`` and ``hoverDisplay``.

caQtDM sets a monitored widget's tooltip to its channel names, with an authored ``toolTip`` after them as
``name: tip`` (caqtdm_lib.cpp:4685-4697 addMonitor). It substitutes macros in the ``toolTip`` of caLineEdit,
caMultiLineString, caGraphics, caPolyLine, caMessageButton and caLed only (reaffectText). It opens a hover
display (caqtdm_lib.cpp:10563-10683) only from a file name containing ``popup.ui``, over a widget its hover
filter is installed on (caqtdm_lib.cpp:3937-3958: a ``ca`` class other than caTable and caShellCommand with a
monitor, or a caRelatedDisplay, caInclude or caScript), and never on a screen whose own file name contains
``popup.ui``. The converter's ``hoverLabel`` reasons stay their own text.
"""

from __future__ import annotations

from pathlib import Path

from pydmconverter.caqtdm import hover, ir_adapter
from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import enum as _enum, geom as _geom, string as _str


def _num(name: str, value: int) -> str:
    return f'<property name="{name}" stdset="0"><number>{value}</number></property>'


def _popup(value: str, delay: int | None = None) -> str:
    text = f'<property name="caqtdmPopupUI" stdset="0"><string>{value}</string></property>'
    return text + (_num("caqtdmPopupUI_Delay", delay) if delay is not None else "")


def _screen(tmp_path: Path, body: str, name: str = "screen.ui") -> dict:
    path = tmp_path / name
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 600, 400)}\n{body}\n</widget>\n</ui>\n',
        encoding="utf-8",
    )
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    assert validate_screen_json(wire) == []
    return wire


def _walk(node: dict):
    for child in node.get("children", []):
        yield child
        yield from _walk(child)


def _named(wire: dict, name: str) -> dict:
    """The node whose warnings or hover text name ``name``, else the only node of its type."""
    nodes = list(_walk(wire["root"]))
    (node,) = [n for n in nodes if n.get("_test_name") == name] or [
        n for n in nodes if any(w.startswith(name + ":") for w in n.get("warnings", []))
    ]
    return node


def _only(wire: dict, node_type: str) -> dict:
    (node,) = [n for n in _walk(wire["root"]) if n["type"] == node_type]
    return node


def _widget(cls: str, name: str, *props: str, rect=(10, 10, 100, 20)) -> str:
    return f'<widget class="{cls}" name="{name}">{_geom(*rect)}{"".join(props)}</widget>'


# --------------------------------------------------------------------------
# HoverShowsChannels
# --------------------------------------------------------------------------
def test_hover_shows_channels_on_a_channel_widget(tmp_path):
    wire = _screen(tmp_path, _widget("caLineEdit", "le", _str("channel", "SR:X")))
    node = _only(wire, "pv-label")
    assert node["props"]["hoverShowsChannels"] is True
    assert "hoverText" not in node["props"]


def test_hover_shows_channels_on_a_visibility_only_graphic(tmp_path):
    """caQtDM monitors a graphic's visibility channel, so its hover shows that channel too."""
    body = _widget(
        "caGraphics",
        "g",
        _str("channel", "SR:VIS"),
        _enum("visibility", "caGraphics::IfNotZero"),
        _enum("form", "caGraphics::Rectangle"),
    )
    wire = _screen(tmp_path, body)
    (node,) = [n for n in _walk(wire["root"]) if n["props"].get("hoverShowsChannels")]
    assert node["props"]["hoverShowsChannels"] is True


def test_hover_shows_no_channels_without_a_channel(tmp_path):
    body = _widget("caLabel", "static", _str("text", "hello")) + _widget(
        "QPushButton", "plain", _str("text", "go"), rect=(10, 40, 100, 20)
    )
    wire = _screen(tmp_path, body)
    assert not any("hoverShowsChannels" in n["props"] for n in _walk(wire["root"]))


# --------------------------------------------------------------------------
# HoverText
# --------------------------------------------------------------------------
def test_tooltip_becomes_hover_text_and_warns_no_more(tmp_path):
    body = _widget("caLineEdit", "clock", _str("channel", "A:B"), _str("toolTip", "automatically incremented")) + (
        _widget("QPushButton", "plain", _str("toolTip", "first tab"), _str("text", "go"), rect=(10, 40, 100, 20))
    )
    wire = _screen(tmp_path, body)
    readout = _only(wire, "pv-label")
    assert readout["props"]["hoverText"] == "automatically incremented"
    assert readout["props"]["hoverShowsChannels"] is True
    button = _only(wire, "regular-button")
    assert button["props"]["hoverText"] == "first tab"
    assert "hoverShowsChannels" not in button["props"]
    assert not any("toolTip" in w for n in _walk(wire["root"]) for w in n.get("warnings", []))
    assert not hasattr(ir_adapter, "TOOLTIP_WARNING")


def test_tooltip_stays_out_of_the_reason_label(tmp_path):
    """A read-only node's hoverLabel is the reason alone; the tip is its own hoverText."""
    body = _widget("caTextEntry", "te", _str("channel", "demo://X"), _str("toolTip", "Set the gap"))
    node = _only(_screen(tmp_path, body), "pv-text-input")
    assert (
        node["props"]["hoverLabel"]
        == "Read-only: it writes demo://X, a channel with the prefix 'demo', which CANOPY does not serve"
    )
    assert node["props"]["hoverText"] == "Set the gap"


def test_tooltip_on_a_placeholder_is_carried_beside_its_reason(tmp_path):
    body = _widget("caAlarmTree", "clk", _str("toolTip", "Local&#10;time"), rect=(10, 10, 100, 100))
    node = _only(_screen(tmp_path, body), "unknown-widget")
    assert node["props"]["hoverLabel"] == "Not converted: the Screen IR has no widget for caAlarmTree"
    assert node["props"]["hoverText"] == "Local\ntime"


def test_blank_tooltip_is_not_carried(tmp_path):
    node = _only(
        _screen(tmp_path, _widget("caLineEdit", "le", _str("channel", "A"), _str("toolTip", "  "))), "pv-label"
    )
    assert "hoverText" not in node["props"]


def test_tooltip_macros_follow_caqtdm_per_class(tmp_path):
    """caLineEdit substitutes macros in its toolTip (a screen macro is declared); caTextEntry does not, so
    its tip shows ``$(DEV)`` as written."""
    body = _widget("caLineEdit", "le", _str("channel", "A"), _str("toolTip", "$(DEV) gap")) + _widget(
        "caTextEntry", "te", _str("channel", "B"), _str("toolTip", "$(OTHER) gap"), rect=(10, 40, 100, 20)
    )
    wire = _screen(tmp_path, body)
    assert _only(wire, "pv-label")["props"]["hoverText"] == "${DEV} gap"
    assert _only(wire, "pv-text-input")["props"]["hoverText"] == "\\$(OTHER) gap"
    declared = {m["name"] for m in wire.get("macros", [])}
    assert "DEV" in declared and "OTHER" not in declared


def test_tooltip_macros_inside_a_frame(tmp_path):
    """Inside a caFrame the frame's map reaches a substituting class's tip only."""
    inner = _widget("caLineEdit", "le", _str("channel", "A"), _str("toolTip", "$(DEV) gap")) + _widget(
        "caTextEntry", "te", _str("channel", "B"), _str("toolTip", "$(DEV) gap"), rect=(10, 40, 100, 20)
    )
    body = f'<widget class="caFrame" name="fr">{_geom(0, 0, 300, 200)}{_str("macro", "DEV=SR01")}{inner}</widget>'
    wire = _screen(tmp_path, body)
    assert _only(wire, "pv-label")["props"]["hoverText"] == "SR01 gap"
    assert _only(wire, "pv-text-input")["props"]["hoverText"] == "\\$(DEV) gap"


# --------------------------------------------------------------------------
# HoverDisplay (caqtdmPopupUI)
# --------------------------------------------------------------------------
def test_popup_becomes_hover_display(tmp_path):
    body = _widget("caLineEdit", "le", _str("channel", "SR:X"), _popup("sub/my_popup.ui;A=1,B=$(P)", 500))
    wire = _screen(tmp_path, body)
    node = _only(wire, "pv-label")
    assert node["props"]["hoverDisplay"] == {
        "file": "sub/my_popup.screen.json",
        "macros": {"A": "1", "B": "${P}"},
        "delayMs": 500,
    }
    assert not any("caqtdmPopupUI" in w for n in _walk(wire["root"]) for w in n.get("warnings", []))
    assert not hasattr(hover, "POPUP_WARNING")


def test_popup_without_delay_or_macros_opens_at_once(tmp_path):
    body = _widget("caLed", "led", _str("channel", "SR:X"), _popup("popup.ui"))
    node = _only(_screen(tmp_path, body), "pv-multi-state-led")
    assert node["props"]["hoverDisplay"] == {"file": "popup.screen.json"}


def test_popup_zero_delay_and_quoted_macros(tmp_path):
    """caQtDM removes double quotes from the macro field; a zero delay opens at once."""
    body = _widget("caLineEdit", "le", _str("channel", "SR:X"), _popup('popup.ui;"A=1"', 0))
    node = _only(_screen(tmp_path, body), "pv-label")
    assert node["props"]["hoverDisplay"] == {"file": "popup.screen.json", "macros": {"A": "1"}}


def test_popup_on_a_related_display_without_a_channel(tmp_path):
    body = _widget(
        "caRelatedDisplay", "rd", _str("label", "go"), _str("files", "other.ui"), _popup("detail_popup.ui;X=2")
    )
    wire = _screen(tmp_path, body)
    (node,) = [n for n in _walk(wire["root"]) if "hoverDisplay" in n["props"]]
    assert node["props"]["hoverDisplay"] == {"file": "detail_popup.screen.json", "macros": {"X": "2"}}


def test_popup_on_an_include_without_a_channel(tmp_path):
    body = _widget("caInclude", "inc", _str("filename", "part.ui"), _popup("popup.ui"), rect=(10, 10, 200, 100))
    wire = _screen(tmp_path, body)
    (node,) = [n for n in _walk(wire["root"]) if "hoverDisplay" in n["props"]]
    assert node["type"] == "group"
    assert node["props"]["hoverDisplay"] == {"file": "popup.screen.json"}


def test_popup_on_a_widget_without_a_channel_stays_warned(tmp_path):
    body = _widget("caLabel", "pop", _str("text", "pop"), _popup("popup.ui; DEVICE=ACM:COUNT:1"))
    wire = _screen(tmp_path, body)
    node = _named(wire, "pop")
    assert "hoverDisplay" not in node["props"]
    assert hover.POPUP_NO_CHANNEL_WARNING.format(name="pop", value="popup.ui; DEVICE=ACM:COUNT:1") in node["warnings"]


def test_popup_on_a_plain_qt_widget_stays_warned(tmp_path):
    body = _widget("QPushButton", "plain", _str("text", "go"), _popup("popup.ui"))
    node = _named(_screen(tmp_path, body), "plain")
    assert "hoverDisplay" not in node["props"]
    assert hover.POPUP_NO_CHANNEL_WARNING.format(name="plain", value="popup.ui") in node["warnings"]


def test_popup_on_a_table_stays_warned(tmp_path):
    """caQtDM installs no hover filter on a caTable, channel or not; converted, it is a pv-table."""
    body = _widget("caTable", "tab", _str("channels", "A;B"), _popup("popup.ui"), rect=(10, 10, 200, 100))
    node = _named(_screen(tmp_path, body), "tab")
    assert node["type"] == "pv-table"
    assert "hoverDisplay" not in node["props"]
    assert hover.POPUP_NO_CHANNEL_WARNING.format(name="tab", value="popup.ui") in node["warnings"]


def test_popup_file_without_popup_ui_stays_warned(tmp_path):
    body = _widget("caLineEdit", "le", _str("channel", "SR:X"), _popup("detail.ui;A=1"))
    node = _named(_screen(tmp_path, body), "le")
    assert "hoverDisplay" not in node["props"]
    assert hover.POPUP_FILE_WARNING.format(name="le", value="detail.ui;A=1") in node["warnings"]


def test_popup_file_that_is_not_a_path_stays_warned(tmp_path):
    body = _widget("caLineEdit", "le", _str("channel", "SR:X"), _popup("http://host/popup.ui"))
    node = _named(_screen(tmp_path, body), "le")
    assert "hoverDisplay" not in node["props"]
    assert hover.POPUP_REFUSED_WARNING.format(name="le", file="http://host/popup.ui") in node["warnings"]


def test_popup_inside_a_popup_screen_stays_warned(tmp_path):
    """caQtDM installs no hover filter on a screen whose file name contains popup.ui."""
    body = _widget("caLineEdit", "le", _str("channel", "SR:X"), _popup("other_popup.ui"))
    wire = _screen(tmp_path, body, name="detail_popup.ui")
    node = _named(wire, "le")
    assert "hoverDisplay" not in node["props"]
    assert hover.POPUP_IN_POPUP_WARNING.format(name="le", value="other_popup.ui") in node["warnings"]
    assert node["props"]["hoverShowsChannels"] is True


def test_popup_on_a_placeholder_with_a_channel(tmp_path):
    body = _widget("caAlarmTree", "clk", _str("channel", "SR:T"), _popup("popup.ui", 200), rect=(10, 10, 100, 100))
    node = _only(_screen(tmp_path, body), "unknown-widget")
    assert node["props"]["hoverDisplay"] == {"file": "popup.screen.json", "delayMs": 200}
