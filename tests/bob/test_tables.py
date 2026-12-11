"""Tests for the data tables in ``pydmconverter.bob.bob_qt``."""

from __future__ import annotations

import pytest

from pydmconverter.bob import bob_qt
from pydmconverter.ir.registry import VendoredRegistry


# --- default sizes ---------------------------------------------------------------

# The width and height every Phoebus 6.0 widget type has when the file leaves them
# out (Phoebus writes no property that equals its default), read from its widget
# descriptors.
PHOEBUS_DEFAULT_SIZES = {
    "3dviewer": (600, 600),
    "action_button": (100, 30),
    "arc": (100, 100),
    "array": (100, 300),
    "bool_button": (100, 30),
    "byte_monitor": (160, 20),
    "checkbox": (100, 20),
    "choice": (100, 43),
    "clock": (120, 120),
    "combo": (100, 30),
    "databrowser": (400, 300),
    "digital_clock": (170, 90),
    "ellipse": (100, 50),
    "embedded": (400, 300),
    "fileselector": (40, 25),
    "group": (300, 200),
    "image": (400, 300),
    "label": (100, 20),
    "led": (20, 20),
    "linearmeter": (240, 120),
    "meter": (240, 120),
    "multi_state_led": (20, 20),
    "navtabs": (500, 300),
    "picture": (150, 100),
    "polygon": (100, 20),
    "polyline": (100, 20),
    "progressbar": (100, 20),
    "radio": (100, 60),
    "rectangle": (100, 20),
    "scaledslider": (400, 55),
    "scrollbar": (100, 20),
    "slide_button": (100, 30),
    "spinner": (100, 20),
    "stripchart": (400, 300),
    "symbol": (100, 100),
    "table": (500, 300),
    "tabs": (400, 300),
    "tank": (150, 200),
    "template": (400, 300),
    "text-symbol": (32, 32),
    "textentry": (100, 20),
    "textupdate": (100, 20),
    "thermometer": (40, 160),
    "thumbwheel": (400, 100),
    "webbrowser": (800, 600),
    "xyplot": (400, 300),
}


#: Phoebus 6.0's default ``font`` per type: the named font "Default", 14 px Liberation Sans
#: regular, for every type that has one.
PHOEBUS_DEFAULT_FONT_SIZES = {
    "action_button": 14,
    "bool_button": 14,
    "byte_monitor": 14,
    "checkbox": 14,
    "choice": 14,
    "combo": 14,
    "group": 14,
    "label": 14,
    "led": 14,
    "linearmeter": 14,
    "meter": 14,
    "multi_state_led": 14,
    "navtabs": 14,
    "radio": 14,
    "scaledslider": 14,
    "slide_button": 14,
    "spinner": 14,
    "table": 14,
    "tabs": 14,
    "tank": 14,
    "text-symbol": 14,
    "textentry": 14,
    "textupdate": 14,
    "thumbwheel": 14,
}


@pytest.mark.parametrize(("widget_type", "expected"), sorted(PHOEBUS_DEFAULT_SIZES.items()))
def test_default_size_is_phoebus_default(widget_type, expected):
    assert bob_qt.default_size(widget_type) == expected


def test_the_size_table_holds_every_phoebus_type():
    assert set(bob_qt.DEFAULT_SIZES) == set(PHOEBUS_DEFAULT_SIZES)


@pytest.mark.parametrize(("widget_type", "expected"), sorted(PHOEBUS_DEFAULT_FONT_SIZES.items()))
def test_default_font_size_is_phoebus_default(widget_type, expected):
    assert bob_qt.default_font_size(widget_type) == expected


def test_the_font_table_holds_every_phoebus_type_with_a_font():
    assert set(bob_qt.DEFAULT_FONT_SIZES) == set(PHOEBUS_DEFAULT_FONT_SIZES)


def test_a_type_without_a_font_has_no_default_font_size():
    assert bob_qt.default_font_size("rectangle") is None


def test_an_unknown_type_falls_back_to_100_by_20():
    assert bob_qt.default_size("no_such_widget") == (100, 20)


def test_display_default_size():
    assert bob_qt.default_size(None) == (800, 600)
    assert bob_qt.default_size("display") == (800, 600)


# --- group inset -------------------------------------------------------------


def test_inset_style0_default_font():
    assert bob_qt.inset(0, 14) == (18, 18)


def test_inset_style1_default_font():
    assert bob_qt.inset(1, 14) == (1, 19)


def test_inset_style2_and_3():
    assert bob_qt.inset(2, 14) == (1, 1)
    assert bob_qt.inset(3, 14) == (0, 0)


def test_inset_font_size_scales_and_defaults():
    assert bob_qt.inset(0, 20) == (26, 26)
    assert bob_qt.inset(0) == (18, 18)
    assert bob_qt.inset(0, None) == (18, 18)


# --- class table ---------------------------------------------------------------


def test_every_class_table_registry_id_exists():
    registry = VendoredRegistry()
    ids = set(registry.widget_ids)
    for widget_type, (qt_class, registry_id) in bob_qt.BOB_TO_QT_CLASS.items():
        assert registry_id in ids, widget_type
        assert registry.by_id(registry_id).qt_class == qt_class, widget_type
    for style, (qt_class, registry_id) in bob_qt.GROUP_STYLE_TO_ID.items():
        assert registry_id in ids, style
        assert registry.by_id(registry_id).qt_class == qt_class, style


def test_class_table_covers_milestones_and_excludes_tabs():
    assert bob_qt.MILESTONE_TYPES <= set(bob_qt.BOB_TO_QT_CLASS)
    assert "tabs" not in bob_qt.BOB_TO_QT_CLASS
    assert bob_qt.qt_class_for("tabs") is None


@pytest.mark.parametrize(
    ("widget_type", "registry_id"),
    [
        ("action_button", "regular-button"),
        ("bool_button", "pv-button"),
        ("label", "text-label"),
        ("textupdate", "pv-label"),
        ("textentry", "pv-text-input"),
        ("led", "pv-led"),
        ("embedded", "embedded-display"),
        ("rectangle", "rectangle"),
        ("ellipse", "ellipse"),
        ("polygon", "polygon"),
        ("polyline", "line"),
        ("xyplot", "xy-plot"),
        ("group", "group-box"),
        ("picture", "image-view"),
        ("arc", "arc"),
    ],
)
def test_pinned_class_mapping(widget_type, registry_id):
    assert bob_qt.qt_class_for(widget_type)[1] == registry_id


def test_group_style_ids():
    assert bob_qt.GROUP_STYLE_TO_ID[0][1] == "group-box"
    assert bob_qt.GROUP_STYLE_TO_ID[1][1] == "group-box"
    assert bob_qt.GROUP_STYLE_TO_ID[2][1] == "group"
    assert bob_qt.GROUP_STYLE_TO_ID[3][1] == "group"


# --- prop table ----------------------------------------------------------------


def test_prop_targets_exist_in_registry_qt_prop_map():
    registry = VendoredRegistry()
    for widget_type, (_, registry_id) in bob_qt.BOB_TO_QT_CLASS.items():
        prop_map = registry.by_id(registry_id).qt_prop_map
        for phoebus_prop, qt_prop in bob_qt.BOB_TO_QT_PROP_BY_TYPE.get(widget_type, {}).items():
            if qt_prop is not None:
                assert qt_prop in prop_map, (widget_type, phoebus_prop, qt_prop)


def test_prop_lookup_overrides():
    assert bob_qt.qt_prop_for("textupdate", "pv_name") == "channel"
    assert bob_qt.qt_prop_for("action_button", "pv_name") is None
    assert bob_qt.qt_prop_for("rectangle", "background_color") == "brushColor"
    assert bob_qt.qt_prop_for("label", "background_color") == "backgroundColor"
    assert bob_qt.qt_prop_for("led", "line_color") == "lineColor"
    assert bob_qt.qt_prop_for("byte_monitor", "line_color") is None
    assert bob_qt.qt_prop_for("rectangle", "line_color") == "penColor"
    assert bob_qt.qt_prop_for("label", "no_such_prop") is None


# --- defaults table ----------------------------------------------------------


def test_defaults_match_proposal():
    shape = {"transparent": False, "line_width": 3, "line_color": "#0000ff"}
    assert bob_qt.BOB_DEFAULTS["rectangle"] == {**shape, "background_color": "#1e90ff"}
    assert bob_qt.BOB_DEFAULTS["ellipse"] == {**shape, "background_color": "#1e90ff"}
    assert bob_qt.BOB_DEFAULTS["polygon"] == {**shape, "background_color": "#3232ff"}
    assert bob_qt.BOB_DEFAULTS["polyline"] == {"line_width": 3}
    # Phoebus-named widget colours are written as their names (resolved through
    # color.def / the built-ins: Text = #000000, Read_Background = #f0f0f0).
    assert bob_qt.BOB_DEFAULTS["label"] == {"transparent": True, "foreground_color": "Text", "text": "Label text"}
    assert bob_qt.BOB_DEFAULTS["textupdate"] == {
        "transparent": False,
        "foreground_color": "Text",
        "background_color": "Read_Background",
        "border_alarm_sensitive": True,
        "show_units": True,
    }
    assert bob_qt.BOB_DEFAULTS["meter"] == {"border_alarm_sensitive": True}
    assert bob_qt.BOB_DEFAULTS["textentry"] == {
        "border_alarm_sensitive": True,
        "foreground_color": "Text",
        "background_color": "Write_Background",
        "show_units": True,
    }
    button_colors = {"foreground_color": "Text", "background_color": "Button_Background"}
    assert bob_qt.BOB_DEFAULTS["action_button"] == button_colors
    assert bob_qt.BOB_DEFAULTS["combo"] == {**button_colors, "border_alarm_sensitive": True}
    assert bob_qt.BOB_DEFAULTS["choice"] == {
        **button_colors,
        "selected_color": "#c8c8c8",
        "horizontal": True,
        "items_from_pv": True,
        "border_alarm_sensitive": True,
    }
    assert bob_qt.BOB_DEFAULTS["radio"] == {"foreground_color": "Text", "horizontal": True, "items_from_pv": True}
    assert bob_qt.BOB_DEFAULTS["scaledslider"] == {"foreground_color": "Text", "border_alarm_sensitive": True}
    assert bob_qt.BOB_DEFAULTS["bool_button"] == {
        "on_label": "On",
        "off_label": "Off",
        "on_color": "#3cff3c",
        "off_color": "#3c643c",
        "show_led": True,
        "foreground_color": "Text",
        "background_color": "Button_Background",
        "border_alarm_sensitive": True,
    }
    assert bob_qt.BOB_DEFAULTS["led"] == {
        "on_color": "#00ff00",
        "off_color": "#3c643c",
        "square": False,
        "foreground_color": "Text",
        "border_alarm_sensitive": True,
    }
    assert bob_qt.BOB_DEFAULTS["byte_monitor"] == {
        "on_color": "#3cff3c",
        "off_color": "#3c643c",
        "square": False,
        "horizontal": True,
        "bitReverse": False,
        "foreground_color": "Text",
        "border_alarm_sensitive": True,
    }
    assert bob_qt.DISPLAY_BACKGROUND_DEFAULT == "Background"


# --- bool_button mode ------------------------------------------------------------


def test_bool_button_modes():
    assert bob_qt.BOOL_BUTTON_MODE[0] == {"buttonType": "toggle"}
    assert bob_qt.BOOL_BUTTON_MODE[1] == {"buttonType": "push", "pressValue": 1, "releaseValue": 0}
    assert bob_qt.BOOL_BUTTON_MODE[2] == {"buttonType": "push", "pressValue": 0, "releaseValue": 1}


def test_bool_button_mode_props_exist_on_pv_button():
    prop_map = VendoredRegistry().by_id("pv-button").qt_prop_map
    for props in bob_qt.BOOL_BUTTON_MODE.values():
        assert set(props) <= set(prop_map)


# --- rule targets --------------------------------------------------------------


def test_rule_direct_targets():
    assert set(bob_qt.RULE_DIRECT_TARGETS) == {"visible", "x", "y", "width", "height", "enabled"}


@pytest.mark.parametrize(
    ("target", "kind"),
    [
        ("visible", "bool"),
        ("transparent", "bool"),
        ("x", "number"),
        ("line_width", "number"),
        ("background_color", "color"),
        ("foreground_color", "color"),
        ("text", "str"),
        ("something_else", "str"),
    ],
)
def test_rule_target_coercion(target, kind):
    assert bob_qt.rule_coercion(target) == kind
