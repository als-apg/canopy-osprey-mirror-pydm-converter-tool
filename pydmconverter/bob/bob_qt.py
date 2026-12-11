"""Phoebus Display Builder (``.bob``) -> Qt class and prop tables for the IR adapter.

The shared IR builder resolves widgets and props by Qt vocabulary (the keys
the widget registry's ``qtMapping``/``qtPropMap`` use). The ``.bob`` front-end therefore
translates Phoebus widget types -> Qt classes and Phoebus property names -> Qt
prop names here, mirroring ``pydmconverter/edm/edm_qt.py``. Everything in this
module is data; value coercion and lowering live in ``ir_adapter.py`` and the
rule/local-PV modules.

Tables:

* :data:`BOB_TO_QT_CLASS` -- Phoebus type -> (Qt class, registry id).
* :data:`BOB_TO_QT_PROP` / :data:`BOB_TO_QT_PROP_BY_TYPE` -- Phoebus prop -> Qt prop.
* :data:`BOB_DEFAULTS` / :data:`DISPLAY_BACKGROUND_DEFAULT` -- values Phoebus does
  not serialise because they equal the widget constructor defaults.
* :data:`DEFAULT_SIZES` -- width/height when ``<width>``/``<height>`` are absent.
* :data:`DEFAULT_FONT_SIZES` -- font size when ``<font>`` is absent.
* :data:`GROUP_INSET` -- child-origin inset per group style.
* :data:`BOOL_BUTTON_MODE` -- ``bool_button`` ``<mode>`` -> ``pv-button`` props.
* :data:`RULE_DIRECT_TARGETS` / :data:`RULE_TARGET_COERCION` -- rule targets.
* :data:`WRITER_TYPES` -- the types that write their own ``pv_name``.
"""

from __future__ import annotations

from typing import Any, Callable

# --------------------------------------------------------------------------
# Class table: Phoebus widget type -> (Qt class, registry id).
#
# ``tabs`` and ``navtabs`` are absent: ``tabs.py`` and ``navtabs.py`` build them from
# existing types. ``group`` maps to ``group-box`` here; styles
# 2/3 (no border / no title) switch to the plain ``group`` id via
# :data:`GROUP_STYLE_TO_ID`.
# --------------------------------------------------------------------------
BOB_TO_QT_CLASS: dict[str, tuple[str | None, str]] = {
    # milestone types
    "action_button": ("QPushButton", "regular-button"),  # the only registry entry carrying `actions`
    "bool_button": ("PyDMPushButton", "pv-button"),
    "label": ("QLabel", "text-label"),
    "textupdate": ("PyDMLabel", "pv-label"),
    "textentry": ("PyDMLineEdit", "pv-text-input"),
    "led": ("PyDMSymbol", "pv-led"),
    "embedded": ("PyDMEmbeddedDisplay", "embedded-display"),
    "rectangle": ("PyDMDrawingRectangle", "rectangle"),
    "ellipse": ("PyDMDrawingEllipse", "ellipse"),
    "polygon": ("PyDMDrawingIrregularPolygon", "polygon"),
    "polyline": ("PyDMDrawingPolyline", "line"),
    "xyplot": ("PyDMScatterPlot", "xy-plot"),
    "group": ("QGroupBox", "group-box"),
    # secondary types with registry matches
    "combo": ("PyDMEnumComboBox", "pv-enum-combobox"),
    "choice": ("PyDMEnumButton", "pv-radio-group"),
    "radio": ("PyDMEnumButton", "pv-radio-group"),
    "checkbox": ("PyDMCheckbox", "pv-checkbox"),
    "spinner": ("PyDMSpinbox", "pv-spinbox"),
    "byte_monitor": ("PyDMByteIndicator", "pv-byte-led"),
    "picture": ("PyDMDrawingImage", "image-view"),
    "progressbar": ("PyDMScaleIndicator", "pv-progress-bar"),
    "meter": ("PyDMAnalogIndicator", "pv-meter"),
    "scaledslider": ("PyDMSlider", "pv-slider"),
    "arc": ("PyDMDrawingArc", "arc"),
    "multi_state_led": (None, "pv-multi-state-led"),
    "scrollbar": (None, "pv-scrollbar"),
    "slide_button": (None, "pv-toggle"),
    "tank": (None, "pv-tank"),
    "thermometer": (None, "pv-thermometer"),
    "stripchart": (None, "strip-chart"),
    # symbols.py: the content a rule picks by the PV's value
    "symbol": ("PyDMDrawingImage", "image-view"),
    "text-symbol": ("QLabel", "text-label"),
}

# The Phoebus types the milestone set exercises (pinned; see PROPOSAL.md).
MILESTONE_TYPES: frozenset[str] = frozenset(
    {
        "action_button",
        "bool_button",
        "label",
        "textupdate",
        "textentry",
        "led",
        "embedded",
        "rectangle",
        "ellipse",
        "polygon",
        "polyline",
        "xyplot",
        "group",
    }
)

# Phoebus group ``<style>``: 0 GROUP_BOX, 1 TITLE, 2 LINE, 3 NONE.
GROUP_STYLE_TO_ID: dict[int, tuple[str | None, str]] = {
    0: ("QGroupBox", "group-box"),
    1: ("QGroupBox", "group-box"),
    2: (None, "group"),
    3: (None, "group"),
}
# The frame a group style draws (GroupRepresentation): GROUP a box inset by half the title
# height with the title on its top edge, TITLE a title bar in the line colour inside a line,
# LINE a line at the edge, NONE nothing.
GROUP_FRAME_STYLE: dict[int, str] = {0: "box", 1: "title", 2: "line", 3: "none"}

# --------------------------------------------------------------------------
# Prop table: Phoebus prop -> Qt prop (as used by the registry qtPropMaps).
#
# Generic entries apply to every type; BOB_TO_QT_PROP_BY_TYPE overrides them
# per type, where ``None`` means "deliberately not mapped". Props needing
# structural lowering (``transparent`` -> ``brushFill = not transparent``,
# ``actions``, ``traces``/``y_axes``, ``rules``, ``scripts``) are handled in
# the adapter, not here.
# --------------------------------------------------------------------------
BOB_TO_QT_PROP: dict[str, str] = {
    "pv_name": "channel",
    "text": "text",
    "foreground_color": "foregroundColor",
    "fallback_color": "fallbackColor",
    "background_color": "backgroundColor",
    "line_color": "penColor",
    "line_width": "penWidth",
    "font": "fontSize",  # font size only
    "horizontal_alignment": "alignment",
    "format": "displayFormat",
    "precision": "precision",
    "show_units": "showUnits",
    "points": "points",
    "file": "filename",
    "macros": "macros",
    "on_label": "onLabel",
    "off_label": "offLabel",
    "on_color": "onColor",
    "off_color": "offColor",
    "title": "title",
    "minimum": "userMinimum",
    "maximum": "userMaximum",
    "horizontal": "orientation",
    "label": "text",  # checkbox label
}

BOB_TO_QT_PROP_BY_TYPE: dict[str, dict[str, str | None]] = {
    # action_button pv_name is tooltip/alarm-border metadata in Phoebus; the
    # local-PV declarer (adapter) is the only consumer.
    "action_button": {"pv_name": None},
    # bool_button: the runtime derives on/off from the readback alone, so the
    # adapter also copies `channel` to `readbackChannel`.
    "bool_button": {"show_led": "showLed", "labels_from_pv": "labelsFromPV"},
    # shapes: background is the brush, not a widget background
    # RectangleRepresentation: the arc of a corner is twice its corner size.
    "rectangle": {"background_color": "brushColor", "corner_width": "cornerWidth", "corner_height": "cornerHeight"},
    "ellipse": {"background_color": "brushColor"},
    "polygon": {"background_color": "brushColor"},
    "polyline": {},
    "arc": {"background_color": "brushColor", "start_angle": "startAngle", "total_angle": "spanAngle"},
    # led: a round or square LED outlined in line_color, its on or off label inside in
    # the widget's foreground. The label, foreground and font keys are the led's own,
    # so that a read-only bool_button drawn as a pv-led keeps showing no text, and an
    # EDM or .ui PyDMSymbol keeps its output.
    "led": {
        "line_color": "lineColor",
        "square": "square",
        "on_label": "ledOnLabel",
        "off_label": "ledOffLabel",
        "labels_from_pv": "ledLabelsFromPV",
        "foreground_color": "ledForegroundColor",
    },
    "multi_state_led": {"line_color": "lineColor", "square": "square", "fallback_label": "fallbackLabel"},
    # byte_monitor: ``bitReverse`` and ``labels`` are read by the adapter.
    "byte_monitor": {
        "line_color": None,
        "numBits": "numBits",
        "startBit": "shift",
        "square": "square",
        "foreground_color": "ledForegroundColor",
    },
    # Read by rules (pv-label's registry slot); the adapter writes the static value as
    # the node's alarmBorder (see ALARM_BORDER_TYPES).
    "textupdate": {"border_alarm_sensitive": "alarmSensitiveBorder"},
    # A picture and a symbol turn about their centre, clockwise (PictureRepresentation,
    # SymbolRepresentation). Its own Qt key, so that the rotation of a .ui PyDMDrawingImage
    # (counter-clockwise in PyDM) stays unmapped there.
    "picture": {"file": "filename", "rotation": "pictureRotation"},
    "symbol": {"rotation": "pictureRotation"},
    # ChoiceButtonWidget / RadioWidget; their ``items`` list is read by the adapter.
    "choice": {"selected_color": "selectedColor", "items_from_pv": "itemsFromPV"},
    "radio": {"items_from_pv": "itemsFromPV"},
    # Its own Qt keys, so that the ``showUnits`` the EDM front-end puts on every line
    # edit, and the alignment of a .ui line edit, stay unmapped there, as before.
    "textentry": {"show_units": "entryShowUnits", "horizontal_alignment": "entryAlignment"},
    "spinner": {"increment": "increment", "limits_from_pv": "limitsFromPV", "buttons_on_left": "buttonsOnLeft"},
    "scrollbar": {"increment": "increment", "limits_from_pv": "limitsFromPV", "bar_length": "barLength"},
    "slide_button": {"label": "label"},
    "stripchart": {"show_legend": "showLegend", "show_grid": "showGrid"},
    "thermometer": {"fill_color": "fillColor", "limits_from_pv": "limitsFromPV"},
    "tank": {
        "fill_color": "fillColor",
        "empty_color": "emptyColor",
        "scale_visible": "scaleVisible",
        "opposite_scale_visible": "oppositeScaleVisible",
        "log_scale": "logScale",
        "limits_from_pv": "limitsFromPV",
    },
}

# Qt prop that stands for the widget's primary PV readback when one exists.
READBACK_COPY: dict[str, tuple[str, str]] = {
    "bool_button": ("channel", "readbackChannel"),
}

# Phoebus types that draw an alarm-coloured border while their PV is in alarm
# (``border_alarm_sensitive``, on unless set false; RegionBaseRepresentation) and whose
# runtime widget draws one too: the adapter writes the flag as the node's
# ``alarmBorder``. A radio is drawn by a plain JFXBaseRepresentation: no border.
ALARM_BORDER_TYPES: frozenset[str] = frozenset(
    {
        "textupdate",
        "textentry",
        "meter",
        "led",
        "multi_state_led",
        "combo",
        "choice",
        "checkbox",
        "bool_button",
        "slide_button",
        "spinner",
        "scrollbar",
        "scaledslider",
        "progressbar",
        "byte_monitor",
        "tank",
        "thermometer",
    }
)

# Phoebus types whose widget writes the operator's input to its own ``pv_name``
# (Phoebus ``WritePVActionInfo`` aside, which the adapter reads from ``<actions>``).
# Such a widget is a writer in the local-PV census, and its ``pv_name`` can never be
# retargeted to a read-only formula.
WRITER_TYPES: frozenset[str] = frozenset(
    {
        "textentry",
        "bool_button",
        "slide_button",
        "combo",
        "choice",
        "radio",
        "checkbox",
        "spinner",
        "scaledslider",
        "slider",
        "knob",
        "scrollbar",
        "thumbwheel",
        "fileselector",
    }
)

# --------------------------------------------------------------------------
# Per-type defaults for props Phoebus does not serialise (widget constructor
# defaults). Keys are Phoebus prop names; the adapter applies them whenever the
# element is absent, before the prop table.
#
# A colour default Phoebus takes from a named widget colour is written as that
# name ("Text", "Read_Background"), so it follows a configured ``color.def`` (as in
# Phoebus) and can become a scheme role; with neither it is the built-in RGB.
# Colours with no Phoebus name (shape fills and lines, LED and bool_button on/off)
# stay literal hex.
# --------------------------------------------------------------------------
BOB_DEFAULTS: dict[str, dict[str, Any]] = {
    "rectangle": {
        "transparent": False,
        "line_width": 3,
        "line_color": "#0000ff",
        "background_color": "#1e90ff",
    },
    "ellipse": {
        "transparent": False,
        "line_width": 3,
        "line_color": "#0000ff",
        "background_color": "#1e90ff",
    },
    "polygon": {
        "transparent": False,
        "line_width": 3,
        "line_color": "#0000ff",
        "background_color": "#3232ff",
    },
    "polyline": {"line_width": 3},
    "arc": {
        "transparent": False,
        "line_width": 3,
        "line_color": "#0000ff",
        "background_color": "#1e90ff",
        "total_angle": 90,
    },
    # LabelWidget's text default (Messages.LabelWidget_Text).
    "label": {"transparent": True, "foreground_color": "Text", "text": "Label text"},
    # TextUpdateWidget and TextEntryWidget show the channel's units unless ``show_units``
    # is false.
    "textupdate": {
        "transparent": False,
        "foreground_color": "Text",
        "background_color": "Read_Background",
        "border_alarm_sensitive": True,
        "show_units": True,
    },
    "textentry": {
        "border_alarm_sensitive": True,
        "foreground_color": "Text",
        "background_color": "Write_Background",
        "show_units": True,
    },
    # The named colours Phoebus paints these writers with when the file sets none
    # (ActionButtonWidget, ComboWidget, ChoiceButtonWidget, RadioWidget,
    # ScaledSliderWidget).
    "action_button": {"foreground_color": "Text", "background_color": "Button_Background"},
    "combo": {"foreground_color": "Text", "background_color": "Button_Background", "border_alarm_sensitive": True},
    # ChoiceButtonWidget and RadioWidget are horizontal and take their items from an
    # enum channel unless set otherwise; a choice paints its selected button grey 200.
    "choice": {
        "foreground_color": "Text",
        "background_color": "Button_Background",
        "selected_color": "#c8c8c8",
        "horizontal": True,
        "items_from_pv": True,
        "border_alarm_sensitive": True,
    },
    "radio": {"foreground_color": "Text", "horizontal": True, "items_from_pv": True},
    "scaledslider": {"foreground_color": "Text", "border_alarm_sensitive": True},
    # PVWidget's alarm border is on unless the file sets it off.
    "checkbox": {"border_alarm_sensitive": True},
    "progressbar": {"border_alarm_sensitive": True},
    "spinner": {"foreground_color": "Text", "background_color": "Write_Background", "border_alarm_sensitive": True},
    "meter": {"border_alarm_sensitive": True},
    # SlideButtonWidget (its label default is Messages.SlideButton_Label).
    "slide_button": {
        "label": "Label",
        "foreground_color": "Text",
        "off_color": "Button_Background",
        "on_color": "OK",
        "border_alarm_sensitive": True,
    },
    "stripchart": {"foreground_color": "Text", "background_color": "Background"},
    "xyplot": {"foreground_color": "Text", "background_color": "Background"},
    "thermometer": {"fill_color": "#3cff3c", "border_alarm_sensitive": True},
    # TankWidget: blue on silver, vertical.
    "tank": {
        "foreground_color": "Text",
        "background_color": "Read_Background",
        "fill_color": "#0000ff",
        "empty_color": "#c0c0c0",
        "horizontal": False,
        "border_alarm_sensitive": True,
    },
    # ScrollBarWidget: horizontal unless set false.
    "scrollbar": {"horizontal": True, "border_alarm_sensitive": True},
    # BoolButtonWidget: a small LED beside the label shows the on or off colour on a
    # Button_Background face; with show_led false the face takes that colour.
    "bool_button": {
        "on_label": "On",
        "off_label": "Off",
        "on_color": "#3cff3c",
        "off_color": "#3c643c",
        "show_led": True,
        "foreground_color": "Text",
        "background_color": "Button_Background",
        "border_alarm_sensitive": True,
    },
    # LEDWidget, MultiStateLEDWidget and ByteMonitorWidget are round unless ``square``;
    # ``square`` is always written, which tells the runtime to draw the LED as Phoebus does.
    "led": {
        "on_color": "#00ff00",
        "off_color": "#3c643c",
        "square": False,
        "foreground_color": "Text",
        "border_alarm_sensitive": True,
    },
    "byte_monitor": {
        "on_color": "#3cff3c",
        "off_color": "#3c643c",
        "square": False,
        "horizontal": True,
        "bitReverse": False,
        "foreground_color": "Text",
        "border_alarm_sensitive": True,
    },
    "multi_state_led": {
        "square": False,
        "foreground_color": "Text",
        "fallback_label": "Err",
        "fallback_color": "INVALID",
        "border_alarm_sensitive": True,
    },
    "text-symbol": {
        "transparent": True,
        "foreground_color": "Text",
        "background_color": "Background",
        "horizontal_alignment": "1",
        "vertical_alignment": "1",
    },
}

# The named colour Phoebus paints a display with no ``<background_color>``
# (``DisplayModel``: ``NamedWidgetColors.BACKGROUND``), resolved like the named
# defaults above.
DISPLAY_BACKGROUND_DEFAULT = "Background"

# --------------------------------------------------------------------------
# Default sizes (width, height) when ``<width>``/``<height>`` are absent: Phoebus
# 6.0's own default for every widget type (it writes no property that equals its
# default, so a widget left at its default size has neither). polyline/polygon
# derive their box from the points' bounding box in the adapter; the table entry
# is the fallback for an empty point list.
# --------------------------------------------------------------------------
FALLBACK_SIZE: tuple[int, int] = (100, 20)
DISPLAY_DEFAULT_SIZE: tuple[int, int] = (800, 600)

DEFAULT_SIZES: dict[str, tuple[int, int]] = {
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
    # NavigationTabsWidget: a 100 px tab column beside a 400 x 300 embedded display.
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


def default_size(widget_type: str | None) -> tuple[int, int]:
    """Default (width, height) for a Phoebus type; ``None`` is the display root."""
    if widget_type is None or widget_type == "display":
        return DISPLAY_DEFAULT_SIZE
    return DEFAULT_SIZES.get(widget_type, FALLBACK_SIZE)


# --------------------------------------------------------------------------
# Default font size when ``<font>`` is absent: Phoebus 6.0's default ``font`` is the
# named font "Default" (14 px Liberation Sans, regular) on every type that has one.
# This table gives the size; the text types carry an authored family, bold and italic,
# and ``PHOEBUS_DEFAULT_FAMILY`` when no family is written.
# --------------------------------------------------------------------------
DEFAULT_FONT_SIZES: dict[str, int] = {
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

# The family of the "Default" named font (NamedWidgetFonts.DEFAULT), which a text type
# with no font, or a font with no family, is drawn in.
PHOEBUS_DEFAULT_FAMILY = "Liberation Sans"


def default_font_size(widget_type: str) -> int | None:
    """Phoebus's default font size for ``widget_type``; ``None`` for a type with no font."""
    return DEFAULT_FONT_SIZES.get(widget_type)


# --------------------------------------------------------------------------
# Group inset, ported from Phoebus GroupRepresentation.updateChanges: child
# origins are offset by (dx, dy) depending on the group style, with
# ``i = 2 + int(1.2 * font_size)`` (font size from the group's <font>, else 14,
# so 18 px by default).
# --------------------------------------------------------------------------
GROUP_DEFAULT_FONT_SIZE = 14

GROUP_INSET: dict[int, Callable[[int], tuple[int, int]]] = {
    0: lambda i: (i, i),  # GROUP_BOX
    1: lambda i: (1, i + 1),  # TITLE
    2: lambda i: (1, 1),  # LINE
    3: lambda i: (0, 0),  # NONE
}


def title_height(font_size: float | None = GROUP_DEFAULT_FONT_SIZE) -> int:
    """GroupRepresentation's ``inset``: the title bar of a TITLE group, twice the frame inset of a GROUP."""
    size = GROUP_DEFAULT_FONT_SIZE if font_size is None else font_size
    return 2 + int(1.2 * size)


def inset(style: int, font_size: float | None = GROUP_DEFAULT_FONT_SIZE) -> tuple[int, int]:
    """Child-origin inset (dx, dy) for a group of ``style``; unknown styles use 0."""
    return GROUP_INSET.get(style, GROUP_INSET[0])(title_height(font_size))


# --------------------------------------------------------------------------
# embedded <resize> (EmbeddedDisplayWidget.Resize, by ordinal or name) -> the
# embedded-display ``resize`` the runtime draws: 0 None (content at its own size,
# scroll bars when it is larger; the Phoebus default), 1 ResizeContent (scaled to
# fit, aspect kept), 2 SizeToContent (the widget takes the content's size),
# 3 StretchContent (scaled to fill), 4 Crop (own size, cut at the widget).
# --------------------------------------------------------------------------
EMBED_RESIZE: dict[str, str] = {
    "0": "scroll",
    "1": "fit",
    "2": "size-to-content",
    "3": "stretch",
    "4": "crop",
    "NONE": "scroll",
    "RESIZECONTENT": "fit",
    "SIZETOCONTENT": "size-to-content",
    "STRETCHCONTENT": "stretch",
    "CROP": "crop",
}

# --------------------------------------------------------------------------
# bool_button <mode> -> pv-button props (absent == 0).
# --------------------------------------------------------------------------
BOOL_BUTTON_MODE: dict[int, dict[str, Any]] = {
    0: {"buttonType": "toggle"},
    1: {"buttonType": "push", "pressValue": 1, "releaseValue": 0},
    2: {"buttonType": "push", "pressValue": 0, "releaseValue": 1},
}

# --------------------------------------------------------------------------
# Rule targets. Direct targets land on the IR rule target as-is; every other
# Phoebus prop goes through the prop table and must then appear in the node's
# registry qtPropMap, else the adapter warns "unsupported rule target".
# RULE_TARGET_COERCION picks the value coercion for a rule's arm values.
# --------------------------------------------------------------------------
RULE_DIRECT_TARGETS: dict[str, str] = {
    "visible": "visible",
    "x": "x",
    "y": "y",
    "width": "width",
    "height": "height",
    # The node prop the runtime reads on every node (ir.source.NODE_PROPS).
    "enabled": "enabled",
}

RULE_TARGET_COERCION: dict[str, str] = {
    "visible": "bool",
    "transparent": "bool",
    "border_alarm_sensitive": "bool",
    "enabled": "bool",
    "x": "number",
    "y": "number",
    "width": "number",
    "height": "number",
    "line_width": "number",
    "start_angle": "number",
    "total_angle": "number",
    "precision": "number",
    "minimum": "number",
    "maximum": "number",
    "foreground_color": "color",
    "background_color": "color",
    "line_color": "color",
    "on_color": "color",
    "off_color": "color",
    "fallback_color": "color",
    "fill_color": "color",
    "empty_color": "color",
    "selected_color": "color",
    "text": "str",
    "on_label": "str",
    "off_label": "str",
    "file": "str",
    "title": "str",
}

RULE_TARGET_UNSUPPORTED_WARNING = "{widget}: unsupported rule target {target}"
TRANSPARENT_BG_RULE_TYPES: frozenset[str] = frozenset({"label", "textupdate", "text-symbol"})
TRANSPARENT_BG_RULE_WARNING = "{widget}: background_color rule ignored on a transparent widget (Phoebus semantics)"


def rule_coercion(target: str) -> str:
    """Coercion kind (``bool``/``number``/``color``/``str``) for a rule target."""
    return RULE_TARGET_COERCION.get(target, "str")


def qt_class_for(widget_type: str) -> tuple[str | None, str] | None:
    """(Qt class, registry id) for a Phoebus type, or ``None`` when unmapped."""
    return BOB_TO_QT_CLASS.get(widget_type)


def qt_prop_for(widget_type: str, prop: str) -> str | None:
    """Qt prop name for a Phoebus prop on ``widget_type``; ``None`` when unmapped."""
    overrides = BOB_TO_QT_PROP_BY_TYPE.get(widget_type, {})
    if prop in overrides:
        return overrides[prop]
    return BOB_TO_QT_PROP.get(prop)
