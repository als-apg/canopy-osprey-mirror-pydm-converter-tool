"""Tests for the caQtDM ``.ui`` parser and the class-name sets.

Each behaviour test names the caQtDM rule it encodes (from the caQtDM source at commit
bf3df34).
"""

from __future__ import annotations

import pytest

from pydmconverter.caqtdm.classes import CAQTDM_CLASSES
from pydmconverter.caqtdm.parser import CaqtdmParseError, CaScreen, is_caqtdm_ui, parse_caqtdm_ui
from tests.caqtdm.ui_xml import geom as _geom


def _ui(body: str, connections: str = "") -> bytes:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n'
        '<property name="geometry"><rect><x>0</x><y>0</y><width>400</width><height>300</height></rect></property>\n'
        f"{body}\n</widget>\n{connections}\n</ui>\n"
    ).encode()


def _only_child(screen: CaScreen):
    assert len(screen.root.children) == 1
    return screen.root.children[0]


@pytest.mark.parametrize(
    "enum_text",
    ["caLineEdit::Static", "caLineEdit::colMode::Static"],
)
def test_enum_both_spellings_reduce_to_last_segment(enum_text: str) -> None:
    """Designer writes caQtDM enums as Class::Value or Class::Enum::Value."""
    body = (
        f'<widget class="caLineEdit" name="le">{_geom(1, 2, 3, 4)}'
        f'<property name="colorMode"><enum>{enum_text}</enum></property></widget>'
    )
    w = _only_child(parse_caqtdm_ui(_ui(body)))
    assert w.props["colorMode"] == "Static"


def test_set_property_kept_as_written() -> None:
    body = (
        '<widget class="caLabel" name="l">'
        '<property name="alignment"><set>Qt::AlignLeft|Qt::AlignVCenter</set></property></widget>'
    )
    w = _only_child(parse_caqtdm_ui(_ui(body)))
    assert w.props["alignment"] == "Qt::AlignLeft|Qt::AlignVCenter"


@pytest.mark.parametrize(
    "color_xml,expected",
    [
        ('<color alpha="255"><red>255</red><green>0</green><blue>16</blue></color>', "#ff0010"),
        ('<color alpha="128"><red>1</red><green>2</green><blue>3</blue></color>', "#01020380"),
        ('<color alpha="0"><red>10</red><green>20</green><blue>30</blue></color>', "#0a141e00"),
        ("<color><red>0</red><green>255</green><blue>0</blue></color>", "#00ff00"),
    ],
)
def test_colour_keeps_alpha(color_xml: str, expected: str) -> None:
    """QColor serialises as <color alpha=N>; no alpha attribute means 255."""
    body = f'<widget class="caLabel" name="l"><property name="background">{color_xml}</property></widget>'
    w = _only_child(parse_caqtdm_ui(_ui(body)))
    assert w.props["background"] == expected


@pytest.mark.parametrize(
    "font_xml,expected",
    [
        ("<font><pointsize>12</pointsize></font>", 16),
        ("<font><pointsize>9</pointsize><weight>75</weight></font>", 12),
        ("<font><pixelsize>13</pixelsize></font>", 13),
    ],
)
def test_font_size_in_pixels(font_xml: str, expected: int) -> None:
    """A <font> becomes fontSize by the .ui front-end rule: pixelsize, else round(pt*96/72)."""
    body = f'<widget class="caLabel" name="l"><property name="font">{font_xml}</property></widget>'
    w = _only_child(parse_caqtdm_ui(_ui(body)))
    assert w.props["fontSize"] == expected
    assert "font" not in w.props


def test_no_font_no_font_size() -> None:
    w = _only_child(parse_caqtdm_ui(_ui('<widget class="caLabel" name="l"/>')))
    assert "fontSize" not in w.props


def test_scalar_props_and_no_geometry_prop() -> None:
    body = (
        f'<widget class="caLineEdit" name="le">{_geom(5, 6, 70, 20)}'
        '<property name="channel"><string>$(P):VAL</string></property>'
        '<property name="precision"><number>3</number></property>'
        '<property name="minValue"><double>-1.5</double></property>'
        '<property name="unitsEnabled"><bool>true</bool></property>'
        "</widget>"
    )
    w = _only_child(parse_caqtdm_ui(_ui(body)))
    assert w.cls == "caLineEdit"
    assert w.name == "le"
    assert w.props == {"channel": "$(P):VAL", "precision": 3, "minValue": -1.5, "unitsEnabled": True}
    assert w.geometry == (5, 6, 70, 20)
    assert w.in_layout is False
    assert w.element.get("name") == "le"


def test_nested_geometry_is_relative_to_parent() -> None:
    """Qt geometry is relative to the parent widget; the parser keeps it as written."""
    body = (
        f'<widget class="caFrame" name="frame">{_geom(100, 50, 200, 100)}'
        f'<widget class="caLabel" name="inner">{_geom(10, 20, 30, 40)}</widget>'
        "</widget>"
    )
    screen = parse_caqtdm_ui(_ui(body))
    assert screen.root.geometry == (0, 0, 400, 300)
    frame = _only_child(screen)
    assert frame.geometry == (100, 50, 200, 100)
    assert len(frame.children) == 1
    inner = frame.children[0]
    assert inner.name == "inner"
    assert inner.geometry == (10, 20, 30, 40)
    assert inner.in_layout is False


def test_layout_children_marked_in_layout() -> None:
    """Widgets placed by a Qt layout (also a nested one) get in_layout=True and keep order."""
    body = (
        '<widget class="QFrame" name="box">'
        '<layout class="QVBoxLayout" name="v">'
        '<item><widget class="caLabel" name="a"/></item>'
        '<item><layout class="QHBoxLayout" name="h">'
        '<item><widget class="caLed" name="b"/></item>'
        '<item><spacer name="s"/></item>'
        "</layout></item>"
        "</layout>"
        f'<widget class="caLabel" name="free">{_geom(1, 1, 1, 1)}</widget>'
        "</widget>"
    )
    box = _only_child(parse_caqtdm_ui(_ui(body)))
    by_name = {c.name: c for c in box.children}
    assert [c.name for c in box.children] == ["a", "b", "free"]
    assert by_name["a"].in_layout is True
    assert by_name["b"].in_layout is True
    assert by_name["a"].geometry is None
    assert by_name["free"].in_layout is False


def test_connections_returned_uninterpreted() -> None:
    """The <connections> block is returned as written; meaning is left to the lowerers."""
    conns = (
        "<connections>"
        "<connection><sender>calc1</sender><signal>emitSignal(bool)</signal>"
        "<receiver>frame1</receiver><slot>hideObject(bool)</slot>"
        "<hints><hint type='sourcelabel'><x>1</x><y>2</y></hint></hints></connection>"
        "<connection><sender>a</sender><signal>emitSignal(double)</signal>"
        "<receiver>b</receiver><slot>setValue(double)</slot></connection>"
        "</connections>"
    )
    screen = parse_caqtdm_ui(_ui('<widget class="caCalc" name="calc1"/>', conns))
    assert [(c.sender, c.signal, c.receiver, c.slot) for c in screen.connections] == [
        ("calc1", "emitSignal(bool)", "frame1", "hideObject(bool)"),
        ("a", "emitSignal(double)", "b", "setValue(double)"),
    ]


def test_no_connections_block_gives_empty_list() -> None:
    assert parse_caqtdm_ui(_ui("")).connections == []


@pytest.mark.requirement(11)
def test_malformed_xml_raises() -> None:
    with pytest.raises(CaqtdmParseError):
        parse_caqtdm_ui(b"<ui><widget class='caLabel'></ui>")


def test_parse_error_is_value_error() -> None:
    assert issubclass(CaqtdmParseError, ValueError)


def test_no_root_widget_raises() -> None:
    with pytest.raises(CaqtdmParseError):
        parse_caqtdm_ui(b"<ui version='4.0'><class>X</class></ui>")


def test_parse_from_path(tmp_path) -> None:
    path = tmp_path / "screen.ui"
    path.write_bytes(_ui('<widget class="caLabel" name="l"/>'))
    assert _only_child(parse_caqtdm_ui(path)).cls == "caLabel"
    assert _only_child(parse_caqtdm_ui(str(path))).cls == "caLabel"


def test_pydm_file_is_not_caqtdm(tmp_path) -> None:
    path = tmp_path / "pydm.ui"
    path.write_bytes(
        _ui(
            '<widget class="PyDMLabel" name="l">'
            '<property name="channel"><string>ca://X</string></property></widget>'
            '<widget class="QLabel" name="q"/>'
        )
    )
    assert is_caqtdm_ui(path) is False


def test_caqtdm_file_detected(tmp_path) -> None:
    path = tmp_path / "ca.ui"
    path.write_bytes(_ui('<widget class="QFrame" name="f"><widget class="caLineEdit" name="le"/></widget>'))
    assert is_caqtdm_ui(path) is True
    assert is_caqtdm_ui(str(path)) is True
    assert is_caqtdm_ui(path.read_bytes()) is True


@pytest.mark.parametrize("cls", ["replaceMacro", "wmSignalPropagator", "wmSignalRescale", "genSoftPV"])
def test_class_without_ca_prefix_detected(cls: str) -> None:
    """The plugin registers non-"ca" classes too (the utilities and monitors plugins)."""
    assert is_caqtdm_ui(_ui(f'<widget class="{cls}" name="only"/>')) is True


@pytest.mark.parametrize("bad", [b"<ui><widget", b"", b"not xml at all"])
def test_unparsable_is_not_caqtdm(bad: bytes) -> None:
    assert is_caqtdm_ui(bad) is False


def test_missing_file_is_not_caqtdm(tmp_path) -> None:
    assert is_caqtdm_ui(tmp_path / "missing.ui") is False


def test_unregistered_classes_not_caqtdm() -> None:
    """EApplyButton and caVisibility exist in caQtDM but are not registered."""
    assert is_caqtdm_ui(_ui('<widget class="EApplyButton" name="e"/><widget class="caVisibility" name="v"/>')) is False


def test_every_class_caqtdm_registers_is_known() -> None:
    assert len(CAQTDM_CLASSES) == 48
