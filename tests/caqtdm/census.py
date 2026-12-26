"""The warning census: every message constant the caQtDM front end references, classified.

A message constant is a module-level ``*_WARNING``, ``*_REASON``, ``*_NOTE`` or ``*_LABEL`` text that a module of
``pydmconverter/caqtdm`` defines, or imports from outside the package (``pydmconverter.bob.gates``). Each is keyed
``module.CONSTANT``, by the module that defines it; a shared template that says several different things is keyed
per variant, ``module.CONSTANT (variant)``. Every entry has one classification:

* :data:`WANT` -- a want of an IR field: the Screen IR has no place for what caQtDM draws or does;
* :data:`BY_DESIGN` -- caQtDM behaves the same, the input is malformed, or the difference is the browser's and not
  the IR's (layout, fit, no shell);
* ``ND-n`` -- a named difference, an id of the viewer's named-differences page;
* :data:`REMOVED` -- a warning or hover label the front end no longer emits (``test_corpus._REMOVED_*``), frozen there by its text.

The converter README's "Warning census" section holds one line per entry that is not removed. ``test_census.py`` checks that the census,
the code and the README agree; ``test_corpus.py`` accounts for every widget over the pinned corpus with
:func:`classify`. A failure is fixed here and in the README line, never by loosening the check.

This module is data and pure functions, not a test module: pytest collects nothing from it.
"""

from __future__ import annotations

import ast
import importlib
import re
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

from pydmconverter.caqtdm import colors

#: The front end's package directory and its import name.
PACKAGE = Path(__file__).parents[2] / "pydmconverter" / "caqtdm"
PACKAGE_NAME = "pydmconverter.caqtdm"
#: The converter README, whose "Warning census" section holds the lines.
README = PACKAGE / "README.md"
README_SECTION = "Warning census"

#: A message constant's name.
NAME = re.compile(r"^[A-Z][A-Z0-9_]*_(?:WARNING|REASON|NOTE|LABEL)$")

WANT = "want-of-IR-field"
BY_DESIGN = "by design"
REMOVED = "removed"
_ND = re.compile(r"^ND-\d+$")


def is_classification(value: str) -> bool:
    return value in (WANT, BY_DESIGN, REMOVED) or bool(_ND.match(value))


def base(key: str) -> str:
    """``module.CONSTANT`` of a key, its variant dropped."""
    return key.split(" (", 1)[0]


# --------------------------------------------------------------------------------------------------------------
# The census
# --------------------------------------------------------------------------------------------------------------
#: Every live entry: ``module.CONSTANT`` or ``module.CONSTANT (variant)`` -> (classification, why).
#: The reason-bearing frames (:data:`COMPOSITES`) are classified by the reason they name; their own entry describes
#: the frame.
CENSUS: dict[str, tuple[str, str]] = {
    # calc.py: the reasons a calc form is not carried; they fill the {reason} of the calc warnings.
    "calc.REGEX_REASON": ("ND-103", "a `%/regex/` beyond plain words is a calc form kept out"),
    "calc.MACRO_REASON": ("ND-36", "a calc holding a macro"),
    "calc.QRECT_REASON": ("ND-31", "the geometry a `%QRect` calc sets is not applied"),
    "calc.PYTHON_REASON": ("ND-37", "a `%P` Python body the converter does not lower is a calc form kept out"),
    "calc.ATAN2_REASON": ("ND-37", "`ATAN2` is a calc form kept out"),
    # channels.py
    "channels.UNSUPPORTED_PLUGIN_WARNING": (
        "ND-73",
        (
            "a channel on a caQtDM plugin CANOPY has no counterpart for (bsread, opcua, archive and any other "
            "but the two below), or a prefix caQtDM has no plugin for (http): caQtDM connects to the first; the address "
            "is kept as written, no CANOPY plugin serves it, so "
            "the converted widget shows no value"
        ),
    ),
    "channels.UNSUPPORTED_PLUGIN_WARNING (modbus)": ("ND-73", "a `modbus://` channel"),
    "channels.UNSUPPORTED_PLUGIN_WARNING (demo)": ("ND-73", "a `demo://` channel"),
    "channels.CHANNEL_FILTER_WARNING": (WANT, "a CANOPY address cannot carry an EPICS channel filter suffix"),
    # colors.py
    "colors.NO_TARGET_WARNING": (BY_DESIGN, "the target has no colour for the colour mode to change"),
    "colors.NO_CHANNEL_WARNING": (BY_DESIGN, "a colour mode on a widget with no channel colours nothing"),
    "colors.NO_SEVERITY_WARNING": (
        BY_DESIGN,
        "a name with a prefix such as `sim://` or `formula://`: caQtDM has no plugin for it, so it has no severity there either",
    ),
    "colors.USER_LIMITS_WARNING": (BY_DESIGN, "a user limit the `.ui` states is not a number"),
    "colors.STYLESHEET_WARNING": (WANT, "styleSheet rules the Screen IR has no prop for"),
    "colors.STYLESHEET_WARNING (caLineEdit)": (
        BY_DESIGN,
        (
            "a caLineEdit's own styleSheet: caQtDM clears it and sets its own whenever its colours change "
            "(`calineedit.cpp:275`), so the rules never show"
        ),
    ),
    "colors.STYLESHEET_WARNING (other classes)": (
        WANT,
        (
            "rules whose selectors all name other classes: they style the widgets inside (a caFrame's QPushButton "
            "rules), not the widget the sheet sits on, so they do not count against it"
        ),
    ),
    "colors.STYLESHEET_NODE_WARNING": (WANT, "a styleSheet key the target node cannot show"),
    "colors.GRADIENT_WARNING": (WANT, "a styleSheet gradient: the Screen IR has no gradient fill, so its mean colour"),
    "colors.PALETTE_WARNING": (WANT, "a palette role the target has no prop for"),
    # guards.py
    "guards.READ_ONLY_WARNING": (BY_DESIGN, "the frame of a read-only writer; classified by the reason it names"),
    "guards.READ_ONLY_WARNING (hide condition)": (
        "ND-69",
        "it, or a parent, has a hide condition not carried, or carried for display only",
    ),
    "guards.READ_ONLY_WARNING (connection)": ("ND-69", "it, or a parent, receives a hiding connection (ND-33)"),
    "guards.READ_ONLY_WARNING (overlay)": ("ND-69", "a widget caQtDM keeps on top covers it (ND-33, ND-37)"),
    "guards.READ_ONLY_WARNING (stack page)": (
        BY_DESIGN,
        "it sits on a page, other than the current one, of a QStackedWidget no carried page switch drives",
    ),
    "guards.READ_ONLY_WARNING (built-in or regex macro)": (
        "ND-30",
        "its channel holds a built-in or regex macro that is not carried: caQtDM fills it in and writes the channel",
    ),
    "guards.READ_ONLY_WARNING (unresolved macro)": (
        BY_DESIGN,
        "its channel holds a macro its caFrame does not define, which caQtDM leaves as text too",
    ),
    "guards.READ_ONLY_WARNING (computed soft channel)": (
        "ND-60",
        "it writes the variable of a caCalc computed from a calc or following a channel",
    ),
    "guards.READ_ONLY_WARNING (non-EPICS modbus)": ("ND-73", "it writes a `modbus://` channel"),
    "guards.READ_ONLY_WARNING (non-EPICS demo)": ("ND-73", "it writes a `demo://` channel"),
    "guards.READ_ONLY_WARNING (non-EPICS environment)": (
        BY_DESIGN,
        "it writes an `environment://` channel, which caQtDM writes nothing to (`environment_plugin.cpp:172-183`)",
    ),
    "guards.READ_ONLY_WARNING (non-EPICS plugin)": (
        "ND-73",
        (
            "it writes a channel of another plugin CANOPY has no counterpart for (bsread, opcua, archive), or "
            "with a prefix caQtDM has no plugin for (http): the converted writer is read-only, where caQtDM writes the "
            "channel (not with an archive plugin or an unknown prefix); no corpus writer"
        ),
    ),
    "guards.READ_ONLY_WARNING (enabled false)": (BY_DESIGN, "its Qt `enabled`, or a parent's, is false"),
    "guards.READ_ONLY_WARNING (soft disableChannel)": (
        "ND-84",
        "its `disableChannel` is a soft channel not carried, or carried for display only",
    ),
    "guards.INCLUDE_HIDDEN_WARNING": (BY_DESIGN, "the frame of a hidden include; classified by its reason"),
    "guards.CONNECTION_WARNING": ("ND-33", "a Qt connection not carried"),
    "guards.CONTAINER_READ_ONLY_WARNING": (BY_DESIGN, "the frame of a parent's guard; classified by its reason"),
    "guards.WRITES_BLOCKED_WARNING": (BY_DESIGN, "the frame of a page switch's blocked writes; classified by reason"),
    "guards.WRITES_BLOCKED_NEVER_CONNECTS_WARNING": (
        BY_DESIGN,
        "the same frame when its channel never connects, so it switches no pages either; classified by reason",
    ),
    "guards.CONTAINER_BLOCKED_WARNING": (BY_DESIGN, "the frame of a parent's blocked senders; classified by reason"),
    "guards.CONTAINER_BLOCKED_NEVER_CONNECTS_WARNING": (
        BY_DESIGN,
        "the same frame for the senders whose channels never connect; classified by reason",
    ),
    "guards.WRITES_BLOCKED_REASON": (BY_DESIGN, "the hover frame of a blocked writer; its reasons are classified"),
    "guards.CONTAINER_HIDDEN_WARNING": (BY_DESIGN, "the frame of a parent's hidden includes; classified by reason"),
    "guards.VALUE_CONNECTION_LABEL": ("ND-33", "a `setValue` connection not carried"),
    # hover.py
    "hover.POPUP_NO_CHANNEL_WARNING": (BY_DESIGN, "caQtDM shows no hover display on such a widget either"),
    "hover.POPUP_IN_POPUP_WARNING": (BY_DESIGN, "caQtDM shows no hover display on a popup screen either"),
    "hover.POPUP_FILE_WARNING": (BY_DESIGN, "caQtDM opens a hover display only from a `popup.ui` file"),
    "hover.POPUP_REFUSED_WARNING": (BY_DESIGN, "the hover display file is not a file path"),
    # ir_adapter.py
    "ir_adapter.LAYOUT_WARNING": (BY_DESIGN, "a widget in a Qt layout with no rect: layout, not an IR field"),
    "ir_adapter.LAYOUT_APPROX_WARNING": (BY_DESIGN, "a Qt layout's geometry approximated: layout"),
    "ir_adapter.STYLESHEET_WARNING": (WANT, "the same text as `colors.STYLESHEET_WARNING`, re-exported"),
    "ir_adapter.TOOLBOX_WARNING": ("ND-95", "a QToolBox is drawn as a tab bar; the tabs node has no page-button stack"),
    "ir_adapter.TAB_POSITION_WARNING": (WANT, "the tabs node has no place for that tab position"),
    "ir_adapter.CLIPPED_WARNING": (BY_DESIGN, "Qt clips a widget wholly outside its parent; not drawn, as in Qt"),
    "ir_adapter.OVERHANG_WARNING": (BY_DESIGN, "Qt clips the part outside the parent; so does the viewer"),
    "ir_adapter.MENU_WARNING": ("ND-29", "window chrome: the menu bar"),
    "ir_adapter.STATUSBAR_WARNING": ("ND-29", "window chrome: the status bar"),
    "ir_adapter.COMBO_ITEMS_WARNING": (BY_DESIGN, "a plain QComboBox has no channel in caQtDM either"),
    "ir_adapter.COMBO_CURRENT_WARNING": (WANT, "pv-enum-combobox has no current-item prop"),
    "ir_adapter.TOOLBOX_FRAME_WARNING": (
        "ND-95",
        "a QToolBox is drawn with the tab container's 1 px edge; the tabs node has no frame prop",
    ),
    "ir_adapter.VALIGN_WARNING": (WANT, "the target has no vertical alignment"),
    "ir_adapter.TEXT_FRAME_WARNING": (
        WANT,
        (
            "a line frame shape (HLine, VLine) has no outline to draw it. The only case that warns: a box frame is the "
            "node's outline, and on a node with its own outline (a caQtDM stylesheet border, which Qt draws instead "
            "of the frame, `qstylesheetstyle.cpp:4481-4491`) it is not drawn in caQtDM either"
        ),
    ),
    "ir_adapter.UNRESOLVED_MACRO_WARNING": (BY_DESIGN, "a macro the caFrame does not define stays text, as caQtDM"),
    "ir_adapter.PAGE_INDEX_WARNING": (BY_DESIGN, "caQtDM ignores that index, so the connection switches nothing"),
    "ir_adapter.PAGE_GRID_WARNING": ("ND-33", "a page connection with no full Page_<row>_<col> grid"),
    "ir_adapter.PAGE_NEVER_WARNING": (BY_DESIGN, "the caCalc's eventSignal never emits, in caQtDM either"),
    "ir_adapter.PAGE_SECOND_CALC_WARNING": ("ND-33", "a second page connection on one container"),
    "ir_adapter.PAGE_SECOND_TARGET_WARNING": ("ND-33", "a second container switched by one sender"),
    "ir_adapter.PAGE_SENDER_WARNING": ("ND-33", "a page connection from a sender not converted to a page switch"),
    "ir_adapter.PAGE_TARGET_WARNING": ("ND-33", "a page connection to a receiver that is not a multi-page container"),
    "ir_adapter.PAGE_DROPPED_WARNING": (BY_DESIGN, "the page switch of a container that is not drawn"),
    "ir_adapter.PAGE_NOT_COMPUTED_WARNING": (
        "ND-37",
        "a tab container whose page an uncarried calc chooses from its computed values opens on its .ui page",
    ),
    "ir_adapter.PAGE_OPEN_ONLY_WARNING": (
        "ND-37",
        "an uncarried onAnyChange calc opens its tab container where caQtDM does and never switches it afterwards",
    ),
    "ir_adapter.INTERNAL_NOT_CARRIED_WARNING": ("ND-66", "an `internal://` channel is a local channel"),
    "ir_adapter.INTERNAL_UNDEFINED_REASON": ("ND-66", "an `internal://` name no genSoftPV defines"),
    "ir_adapter.INTERNAL_FIELD_REASON": ("ND-66", "an `internal://` field"),
    # macros.py
    "macros.INTERNAL_WARNING": ("ND-30", "a built-in macro with no browser meaning"),
    "macros.REGEX_RUNTIME_WARNING": (
        "ND-30",
        "a regex macro whose pattern a browser may read differently stays as written",
    ),
    "macros.REGEX_PLAIN_WARNING": (BY_DESIGN, "a regex macro with no replacement value is the plain macro"),
    "macros.LITERAL_MACRO_WARNING": (BY_DESIGN, "a text macro the caller does not pass shows as written, as caQtDM"),
    # softpv.py
    "softpv.DUPLICATE_WARNING": (BY_DESIGN, "a second caCalc of one name: caQtDM keeps the first, and so does this"),
    "softpv.UNCARRIED_CALC_WARNING": ("ND-37", "a calc form outside the shared grammar"),
    "softpv.EMPTY_CALC_WARNING": (BY_DESIGN, "operand channels with no calc compute nothing, in caQtDM either"),
    "softpv.MISSING_OPERAND_WARNING": ("ND-37", "a calc reading an operand that is not set, which caQtDM reads as 0"),
    "softpv.VECTOR_WARNING": (BY_DESIGN, "a vector caCalc naming no channel: caQtDM monitors nothing"),
    "softpv.VECTOR_READER_WARNING": (
        "ND-76",
        "a reader other than a soft caWaveTable or a caCartesianPlot curve of a vector caCalc",
    ),
    "softpv.VECTOR_READER_LABEL": ("ND-76", "the hover of that reader"),
    "softpv.EVENT_SIGNAL_WARNING": ("ND-33", "an emitSignal connection of a caCalc is not carried"),
    "softpv.CYCLE_WARNING": ("ND-37", "a calc reading its own result through another caCalc is a calc form kept out"),
    "softpv.CONNECTION_WARNING": ("ND-33", "a connection to a caCalc not carried"),
    "softpv.UPSTREAM_WARNING": ("ND-37", "a calc reading a caCalc that is not converted"),
    "softpv.NOT_COMPUTED_REASON": ("ND-37", "a caCalc that is not converted"),
    "softpv.NOT_COMPUTED_READER_WARNING": ("ND-37", "a reader of a caCalc that is not converted"),
    "softpv.NOT_COMPUTED_WRITER_WARNING": ("ND-37", "a writer of a caCalc that is not converted"),
    "softpv.NOT_COMPUTED_LABEL": ("ND-37", "the hover of that reader"),
    "softpv.NOT_COMPUTED_WRITER_LABEL": ("ND-37", "the hover of that writer"),
    "softpv.VISIBILITY_WARNING": (BY_DESIGN, "visibility on a not-converted placeholder, which always shows"),
    "softpv.GENERATOR_MODE_REASON": ("ND-66", "a generating genSoftPV"),
    "softpv.GENERATOR_ARRAY_REASON": ("ND-66", "an array genSoftPV"),
    # visibility.py
    "visibility.CALC_NOT_CARRIED_WARNING": ("ND-37", "a visibilityCalc form kept out"),
    "visibility.MULTI_CHANNEL_WARNING": (WANT, "visibility following whichever of channels B to D updated last"),
    "visibility.SOFT_NOT_CARRIED_WARNING": ("ND-37", "visibility on a soft channel whose caCalc is not carried"),
    "visibility.BACKGROUND_NO_TARGET_WARNING": (BY_DESIGN, "the target has no background colour to toggle"),
    # widgets/buttons.py
    "buttons.NO_WRITE_WARNING": (BY_DESIGN, "both messages empty: caQtDM writes nothing either"),
    "buttons.TOGGLE_NUMBER_LIKE_REASON": ("ND-49", "a toggle value that is not integer text"),
    "buttons.TOGGLE_NUMBER_LIKE_LABEL": ("ND-49", "its hover"),
    # widgets/graphics.py
    "graphics.ARROW_WARNING": (WANT, "the line or polygon form has no arrow"),
    "graphics.NO_POINTS_WARNING": (BY_DESIGN, "a caPolyLine with no points: caQtDM draws nothing either"),
    "graphics.POINTS_WARNING": (BY_DESIGN, "a malformed `xyPairs` item"),
    "graphics.IMAGE_CALC_UNCARRIED_WARNING": (
        "ND-37",
        "an imageCalc form kept out, or one reading a soft channel that is not carried",
    ),
    "graphics.IMAGE_CALC_GAP_WARNING": ("ND-37", "an imageCalc holding a `%/regex/`"),
    "graphics.IMAGE_CALC_GAP_WARNING (macro)": ("ND-36", "an imageCalc holding a macro"),
    "graphics.DOUBLE_TAB_WARNING": (WANT, "a caDoubleTabWidget whose pages fill no dense grid (0 hits)"),
    # widgets/images.py
    "images.ROI_NOT_WRITTEN_REASON": ("ND-12", "an ROI list caQtDM writes by raw names"),
    "images.ROI_POINT_REASON": ("ND-12", "a point ROI caQtDM writes by raw names"),
    "images.COMBO_BOXES_WARNING": (WANT, "the live-image node has no combo boxes"),
    "images.OVERRIDE_CHANNEL_WARNING": (WANT, "an image override channel"),
    "images.AVERAGE_CHANNEL_WARNING": (WANT, "an image average channel"),
    "images.SAVE_DATA_WARNING": (WANT, "a caScan2D save-data channel"),
    "images.MDA_RELOAD_WARNING": (WANT, "a caScan2D MDA reload"),
    # widgets/include.py
    "include.FILE_WARNING": (BY_DESIGN, "an include file that is not a file path"),
    "include.NO_FILE_WARNING": (BY_DESIGN, "a caInclude with no file shows nothing, in caQtDM either"),
    "include.PRC_NOTE": (BY_DESIGN, "a `.prc` include, converted beside the screen and not resized, as caQtDM"),
    "include.READ_FILE_WARNING": (WANT, "a macro list read from a file at run time"),
    "include.CHANNEL_POSITION_WARNING": (WANT, "an instance position named by channels"),
    "include.DERIVED_SIZE_WARNING": (BY_DESIGN, "the included file is not read: one file at a time"),
    "include.DERIVED_POSITION_SIZE_WARNING": (BY_DESIGN, "the included file is not read: one file at a time"),
    "include.UNCONVERTED_SUBSCREEN_WARNING": (BY_DESIGN, "a sub-screen of another kind is converted on its own"),
    "include.PRC_UNSUPPORTED_WARNING": (WANT, "a `.prc` item that is not converted"),
    "include.PRC_OPTION_WARNING": (WANT, "a `.prc` option not carried"),
    "include.PRC_DIRECTIVE_WARNING": (WANT, "a `.prc` directive not carried"),
    "include.PRC_FONT_WARNING": (WANT, "a `.prc` monospaced font family"),
    # widgets/indicators.py
    "indicators.BIT_RANGE_WARNING": (BY_DESIGN, "bits outside caQtDM's 32-bit word"),
    "indicators.BIT_ORDER_WARNING": (WANT, "a caByteController's reversed bit order"),
    "indicators.BIT_ORDER_WARNING (caByte)": (REMOVED, "caByte's reversed order is carried"),
    "indicators.UNCARRIED_WARNING (valueFormat)": (BY_DESIGN, "an empty gauge valueFormat: caQtDM's setNum"),
    "indicators.UNCARRIED_WARNING (valueFormat undefined)": (
        BY_DESIGN,
        "a gauge valueFormat with no defined output in caQtDM (more than one conversion, or not a double's)",
    ),
    "indicators.UNCARRIED_WARNING (decayTime)": (BY_DESIGN, "a caThermo decayTime at or below 0: caQtDM divides by it"),
    "indicators.UNCARRIED_WARNING (reference)": (REMOVED, "carried as `reference`"),
    "indicators.UNCARRIED_WARNING (gradientEnabled)": (REMOVED, "carried as `gradient`"),
    "indicators.LED_RULE_WARNING": (BY_DESIGN, "LED values that are not numbers: the colour follows a rule"),
    # widgets/inputs.py
    "inputs.FORMAT_WARNING": (WANT, "a text entry formatType with no equivalent"),
    "inputs.NUMERIC_DIGITS_LABEL": (BY_DESIGN, "user limits outside what the digits show: caQtDM cannot write them"),
    "inputs.AUTO_DIGIT_SHIFT_REASON": ("ND-85", "the digit wheel does not move the stepped digit"),
    "inputs.AUTO_DIGIT_SHIFT_LABEL": ("ND-85", "its hover"),
    "inputs.APPLY_HIDDEN_REASON": ("ND-26", "a hidden apply button: caQtDM writes through applyValue"),
    "inputs.APPLY_HIDDEN_LABEL": ("ND-26", "its hover"),
    "inputs.SLIDER_STEP_REASON": ("ND-86", "a slider step at or below 0, which the slider cannot state"),
    "inputs.SLIDER_STEP_LABEL": ("ND-86", "its hover"),
    "inputs.DIRECTION_WARNING": ("ND-48", "an inverted slider"),
    "inputs.STACKING_WARNING": (WANT, "a caChoice stackingMode with no equivalent"),
    "inputs.QT_INPUT_WARNING": (BY_DESIGN, "a plain Qt input has no channel in caQtDM either"),
    "inputs.CHOICE_LABEL": (BY_DESIGN, "not a warning: the text caQtDM's caChoice shows with no channel"),
    # widgets/misc_displays.py
    "misc_displays.MIME_FILE_WARNING": ("ND-51", "a caMimeDisplay entry that is not http(s)"),
    "misc_displays.MIME_STACKING_WARNING": ("ND-51", "a non-Menu stackingMode drawn as the menu"),
    # pydmconverter/bob/gates.py, referenced by the caQtDM front end
    "gates.FILE_REFERENCE_WARNING": (BY_DESIGN, "a file reference that is not a file path"),
    "gates.WEB_URL_WARNING": (BY_DESIGN, "a URL that is not http, https or relative"),
    # widgets/navigation.py
    "navigation.COMMAND_WARNING": (BY_DESIGN, "the browser runs no shell commands"),
    "navigation.EXTRA_COMMANDS_WARNING": (WANT, "the shell-command button carries one command"),
    "navigation.SHORT_LIST_WARNING": (BY_DESIGN, "commands caQtDM does not offer either"),
    "navigation.NO_COMMAND_WARNING": (BY_DESIGN, "no command to carry"),
    "navigation.NO_FILE_WARNING": (BY_DESIGN, "a caRelatedDisplay with no file"),
    "navigation.DEFAULT_FILES_WARNING": (BY_DESIGN, "caQtDM's default entries '1' and '2' are kept"),
    "navigation.SCRIPT_CHECKBOX_WARNING": ("ND-96", "the shell-command button has no 'display output' box"),
    "navigation.SCRIPT_DEFAULT_LABEL": (BY_DESIGN, "not a warning: caQtDM's default caScriptButton label"),
    "navigation.UNCONVERTED_SUBSCREEN_WARNING": (BY_DESIGN, "a sub-screen of another kind is converted on its own"),
    # widgets/plots.py
    "plots.STRIP_CHANNELS_WARNING": (WANT, "more strip-chart channels than the target takes (0 hits)"),
    "plots.PERIOD_WARNING": (BY_DESIGN, "a period that is not a positive time span"),
    "plots.CHANNEL_ENTRIES_WARNING": (BY_DESIGN, "a channels entry with more than two parts"),
    "plots.X_ONLY_WARNING": (WANT, "an X-only curve against its index (0 hits)"),
    "plots.LIMITS_WARNING": (BY_DESIGN, "axis limits that are not two numbers"),
    "plots.COUNT_MACRO_WARNING": ("ND-79", "a count that is one macro reference"),
    "plots.ALIGN_GROUP_WARNING": ("ND-80", "a negative XaxisSyncGroup"),
    "plots.STRIP_SYNC_GROUP_WARNING": ("ND-81", "a caStripPlot XaxisSyncGroup"),
    "plots.WATERFALL_DEMO_WARNING": ("ND-16", "the waterfall demo curve"),
    "plots.WATERFALL_COUNT_WARNING": (BY_DESIGN, "a negative count: the array's length is drawn"),
    "plots.WATERFALL_ROWS_WARNING": (BY_DESIGN, "a negative NumberOfTraces: caQtDM's 200 rows are kept"),
    # widgets/tables.py
    "tables.SOFT_TABLE_REASON": (BY_DESIGN, "a soft caWaveTable writes nothing, as in caQtDM"),
    "tables.PLUGIN_TABLE_REASON": (BY_DESIGN, "a plugin whose array write does nothing in caQtDM"),
    "tables.PVA_TABLE_REASON": ("ND-21", "a `pva://` table"),
    "tables.FILTERED_CHANNEL_REASON": ("ND-11", "a JSON-filtered table"),
    "tables.STRING_FORMAT_REASON": ("ND-11", "a string-format table"),
    "tables.EDIT_TRIGGERS_REASON": ("ND-20", "editTriggers without DoubleClicked"),
    "tables.USER_FORMAT_WARNING": ("ND-23", "user_defined_format shown in decimal"),
    "tables.LABELS_ADAPT_WARNING": ("ND-24", "a single header string on an adapting table"),
    "tables.OFFSET_WARNING": ("ND-25", "an offset other than 1"),
    "tables.SCRIPT_COMMAND_WARNING": ("ND-52", "a caTable double-click runs no script"),
    # widgets/text.py
    "text.FORMAT_WARNING": (WANT, "a readout formatType with no equivalent"),
    "text.RICH_TEXT_WARNING": (WANT, "rich text on a plain QLabel or QTextEdit (a caLabel's is carried as runs)"),
    "text.RICH_TEXT_WARNING (caLabel)": (REMOVED, "a caLabel's rich text is carried as runs"),
    "text.RUNS_STYLE_WARNING": ("ND-75", "a rich-text style a text-label run cannot carry"),
    "text.LINE_EDIT_WARNING": ("ND-67", "a plain QLineEdit not wired to the macro chooser is static text"),
    "text.CLIPPED_WARNING": (BY_DESIGN, "fit: drawn at the readable floor and cut at the box"),
    "text.READOUT_FLOOR_WARNING": (BY_DESIGN, "fit: the size a readout's value shrinks to at the least"),
    "text.READOUT_HEIGHT_FLOOR_WARNING": (BY_DESIGN, "fit: the font floor of a readout fitted to its height only"),
    "text.QT_CLIPPED_WARNING": (BY_DESIGN, "fit: plain Qt text that does not fit, as in Qt"),
    "text.HEIGHT_CLIPPED_WARNING": (BY_DESIGN, "fit: clipped as in caQtDM"),
    "text.FONT_FAMILY_WARNING": (WANT, "the target names no font family"),
    "text.FORMAT_STRING_WARNING": (BY_DESIGN, "a formatString caQtDM cannot use either"),
    "text.SOURCE_WARNING": (BY_DESIGN, "a QTextBrowser source the converter cannot read"),
    # widgets/window.py
    "window.NO_BROWSER_MEANING_WARNING": ("ND-31", "a window command with no browser meaning"),
    "window.GEOMETRY_WARNING": ("ND-31", "a window geometry command"),
    "window.CHROME_WARNING": ("ND-29", "a menu action: window chrome"),
}

#: Removed warnings and hover labels whose constant (or class) is gone, by their ``test_corpus._REMOVED_*`` key.
#: A removed key whose constant still exists with another text is the live entry above; its old text stays frozen
#: in ``test_corpus``.
REMOVED_KEYS: tuple[str, ...] = (
    "graphics.IMAGE_CALC_WARNING",
    "graphics.IMAGE_CYCLE_WARNING",
    "graphics.IMAGE_STILL_WARNING",
    "graphics.IMAGE_VISIBILITY_WARNING",
    "graphics.TILT_WARNING",
    "colors.METER_SURROUND_WARNING",
    "colors.METER_SCALE_WARNING",
    "colors.METER_VALUE_WARNING",
    "indicators.FILL_DIRECTION_WARNING",
    "plots.STRIP_BAND_WARNING",
    "text.HEX_CASE_WARNING",
    "text.UPPER_EXPONENT_WARNING",
    "text.ENGINEERING_WARNING",
    "text.COMPACT_ZERO_WARNING",
    "text.VERTICAL_WARNING",
    "text.MULTILINE_VALIGN_WARNING",
    "text.BORDER_WARNING",
    "ir_adapter.FRAME_LOSS_WARNING",
    "ir_adapter.FRAME_SHAPE_WARNING",
    "ir_adapter.TOOLTIP_WARNING",
    "ir_adapter.POPUP_WARNING",
    "macros.REGEX_DEFAULT_WARNING",
    "softpv.INITIAL_VALUE_WARNING",
    "softpv.PAGE_INIT_WARNING",
    "softpv.PAGE_INIT_WRITER_WARNING",
    "ir_adapter.INTERNAL_CHANNEL_WARNING",
    "builder.PLACEHOLDER_WARNING (replaceMacro)",
    "inputs.SLIDER_SCALE_WARNING",
    "graphics.ROW_TITLE_WARNING",
    "builder.PLACEHOLDER_WARNING (wmSignalPropagator)",
    "inputs.READ_ONLY_WARNING (TEXT_ENTRY_BASE_REASON)",
    "inputs.READ_ONLY_WARNING (NUMERIC_DIGIT_CAP_REASON)",
    "inputs.READ_ONLY_WARNING (SLIDER_INCREMENT_REASON)",
    "buttons.READ_ONLY_WARNING (RELEASE_ONLY_REASON)",
    "buttons.READ_ONLY_WARNING (NO_MESSAGE_REASON)",
    "buttons.READ_ONLY_WARNING (TOGGLE_VALUES_REASON)",
    "indicators.SIGN_BIT_WARNING",
    "inputs.CONFIRM_WARNING",
    "text.FONT_FAMILY_WARNING (names no)",
    "macros.INTERNAL_WARNING (does not know)",
    "macros.INTERNAL_WARNING (hosted)",
    "softpv.CONNECTION_WARNING (no connection named)",
    "graphics.IMAGE_CALC_UNCARRIED_WARNING (%P)",
    "graphics.IMAGE_CALC_UNCARRIED_WARNING (function)",
    *(
        f"builder.PLACEHOLDER_WARNING ({cls})"
        for cls in ("caTable", "caClock", "caBitnames", "caMimeDisplay", "caWaveTable", "caCamera", "caScan2D")
    ),
    "builder.PLACEHOLDER_WARNING (caWaterfallPlot)",
    "plots.STRIP_STYLE_WARNING",
    "plots.STYLE_WARNING",
    "plots.SYMBOL_WARNING",
    "plots.LEGEND_WARNING",
    "plots.LOOK_WARNING",
    "plots.CANVAS_WARNING",
    "plots.FRAME_COLOUR_WARNING",
    "plots.AXIS_CHANNEL_WARNING",
    "plots.AXIS_TYPE_WARNING",
    "plots.UNCARRIED_CHANNEL_WARNING (triggerChannel)",
    "plots.UNCARRIED_CHANNEL_WARNING (eraseChannel)",
    "plots.UNCARRIED_CHANNEL_WARNING (countNumOrChannel)",
    "inputs.CHOICE_BORDER_WARNING",
    "buttons.MESSAGE_BORDER_WARNING",
    "buttons.CHECKBOX_COLOUR_WARNING",
    "buttons.CHECKBOX_FONT_WARNING",
    "inputs.READ_ONLY_WARNING (USER_LIMITS_UNSTATED)",
    "inputs.READ_ONLY_WARNING (APPLY_HIDDEN_REASON)",
    "misc_displays.MIME_ICON_WARNING",
    "navigation.ICON_WARNING",
    "softpv.PAGE_INIT_LABEL",
    "softpv.PAGE_INIT_WRITER_LABEL",
    "inputs.TEXT_ENTRY_BASE_LABEL",
    "inputs.NUMERIC_DIGIT_CAP_LABEL",
    "inputs.SLIDER_INCREMENT_LABEL",
    "buttons.RELEASE_ONLY_LABEL",
    "buttons.NO_MESSAGE_LABEL",
    "buttons.TOGGLE_VALUES_LABEL",
    "indicators.SIGN_BIT_LABEL",
    *(
        f"reasons.fallback ({cls})"
        for cls in ("caTable", "caClock", "caBitnames", "caMimeDisplay", "caWaveTable", "caCamera", "caScan2D")
    ),
    "reasons.fallback (caWaterfallPlot)",
    "inputs.USER_LIMITS_UNSTATED_LABEL",
)
CENSUS |= {key: (REMOVED, "no longer emitted; its text is frozen in test_corpus") for key in REMOVED_KEYS}


# --------------------------------------------------------------------------------------------------------------
# Variants: which message of a shared template an entry means
# --------------------------------------------------------------------------------------------------------------
#: ``(match, cls) -> bool`` for each variant key: ``match`` is the template's fields as the message filled them,
#: ``cls`` the warning's caQtDM class (``None`` when unknown). A message matching the template but no variant is the
#: base entry's, and is unclassified when the constant has no base entry.
VARIANTS: dict[str, Callable[[dict[str, str], str | None], bool]] = {
    "channels.UNSUPPORTED_PLUGIN_WARNING (modbus)": lambda m, cls: m["plugin"] == "'modbus'",
    "channels.UNSUPPORTED_PLUGIN_WARNING (demo)": lambda m, cls: m["plugin"] == "'demo'",
    "indicators.BIT_ORDER_WARNING (caByte)": lambda m, cls: cls == "caByte",
    "indicators.UNCARRIED_WARNING (valueFormat)": lambda m, cls: m["prop"] == "valueFormat" and m["value"] == "''",
    "indicators.UNCARRIED_WARNING (valueFormat undefined)": lambda m, cls: (
        m["prop"] == "valueFormat" and m["effect"] == _effect("UNDEFINED_FORMAT_EFFECT")
    ),
    "indicators.UNCARRIED_WARNING (decayTime)": lambda m, cls: (
        m["prop"] == "decayTime" and m["effect"] == _effect("DECAY_TIME_EFFECT")
    ),
    "indicators.UNCARRIED_WARNING (reference)": lambda m, cls: m["prop"] == "reference",
    "indicators.UNCARRIED_WARNING (gradientEnabled)": lambda m, cls: m["prop"] == "gradientEnabled",
    "colors.STYLESHEET_WARNING (caLineEdit)": lambda m, cls: cls == "caLineEdit",
    "colors.STYLESHEET_WARNING (other classes)": lambda m, cls: cls is not None and styles_only_others(m["rules"], cls),
    "graphics.IMAGE_CALC_GAP_WARNING (macro)": lambda m, cls: m["reason"] == _constant("calc.MACRO_REASON"),
    "text.RICH_TEXT_WARNING (caLabel)": lambda m, cls: cls in ("caLabel", "caLabelVertical"),
}

#: Variants about widgets other than the one the message sits on: they do not count against a
#: status widget.
OTHER_WIDGETS: frozenset[str] = frozenset({"colors.STYLESHEET_WARNING (other classes)"})


#: One ``selector {key, key}`` item of a STYLESHEET_WARNING's ``{rules}`` list (``colors.run_stylesheets`` joins
#: them with ``, ``; a widget's bare declarations are listed under ``<own>``).
_RULE_ITEM = re.compile(r"\s*([^{}]*?)\s*\{[^{}]*\}\s*(?:,|$)")


def rule_selectors(rules: str) -> list[str]:
    """The selector of each item of a STYLESHEET_WARNING's ``{rules}`` list, in order."""
    return [match.group(1) for match in _RULE_ITEM.finditer(rules)]


def selects_another_class(selector: str, cls: str) -> bool:
    """Whether ``selector`` can only select widgets of another class than ``cls``, so it does not style the widget
    whose sheet holds it.

    Qt matches a type selector against the widget's class and every base class (``QFrame`` selects a caFrame, a
    caNumeric and a QwtPlot-based plot), and a ``.Class`` selector against the class alone; the ancestry is
    ``colors.class_chain``, read from the caQtDM and Qwt sources. A selector selects the class of its last compound
    (``caFrame QPushButton`` selects QPushButtons). A class a caQtDM widget draws its own parts with
    (``colors.PARTS``: a caChoice's QPushButtons) is the widget's own. A selector with no class (a widget's bare
    declarations, ``<own>``, ``*``, an ID selector ``#name``, an attribute selector) or one that cannot be read may
    select the widget itself, so it is never another class's."""
    if selector in ("", "<own>"):
        return False
    parsed = colors.parse_selector(selector)
    if parsed is None:
        return False
    subject = parsed.subject.type
    if subject in (None, "*"):
        return False
    own = colors.PARTS.get(cls, frozenset())
    if subject.startswith("."):
        return subject[1:] != cls and subject[1:] not in own
    return subject not in colors.class_chain(cls) and subject not in own


def styles_only_others(rules: str, cls: str) -> bool:
    """Whether every rule of a STYLESHEET_WARNING's ``{rules}`` list selects only another class than ``cls``."""
    selectors = rule_selectors(rules)
    return bool(selectors) and all(selects_another_class(selector, cls) for selector in selectors)


#: The inline reasons ``guards.py`` composes (they are f-strings, not constants), as whole-reason regexes.
INLINE_REASONS: dict[str, re.Pattern[str]] = {
    key: re.compile(regex, re.DOTALL)
    for key, regex in {
        "guards.READ_ONLY_WARNING (hide condition)": (
            r"(?:its|it sits in .+, whose) hide condition is (?:not carried|carried for display only)"
        ),
        "guards.READ_ONLY_WARNING (connection)": r"(?:it|it sits in .+, which) receives a connection",
        "guards.READ_ONLY_WARNING (overlay)": r"it lies under .+, which caQtDM keeps on top .+",
        "guards.READ_ONLY_WARNING (stack page)": (
            r"(?:it sits on )?page \d+ (?:of .+, which )?is not its current page .+"
        ),
        "guards.READ_ONLY_WARNING (built-in or regex macro)": (
            r"its channel .*\$\((?:CAQTDM_INTERNAL_|[A-Za-z_]\w*\{).* has an unresolved macro"
        ),
        "guards.READ_ONLY_WARNING (unresolved macro)": r"its channel .+ has an unresolved macro",
        "guards.READ_ONLY_WARNING (computed soft channel)": r"it writes .+, a computed soft channel",
        "guards.READ_ONLY_WARNING (non-EPICS modbus)": r"it writes .+, a channel with the prefix 'modbus', which CANOPY does not serve",
        "guards.READ_ONLY_WARNING (non-EPICS demo)": r"it writes .+, a channel with the prefix 'demo', which CANOPY does not serve",
        "guards.READ_ONLY_WARNING (non-EPICS environment)": (
            r"it writes .+, a channel with the prefix 'environment', which CANOPY does not serve"
        ),
        "guards.READ_ONLY_WARNING (non-EPICS plugin)": r"it writes .+, a channel with the prefix '[^']+', which CANOPY does not serve",
        "guards.READ_ONLY_WARNING (enabled false)": r"(?:its|it sits in .+, whose) Qt enabled property is false",
        "guards.READ_ONLY_WARNING (soft disableChannel)": (
            r"its disableChannel .+ is (?:a soft channel that is not carried|carried for display only)"
        ),
    }.items()
}

#: The frames that name a reason: a message of one is classified by the reason in its ``{reason}`` field.
COMPOSITES: tuple[str, ...] = (
    "guards.READ_ONLY_WARNING",
    "guards.INCLUDE_HIDDEN_WARNING",
    "guards.CONTAINER_READ_ONLY_WARNING",
    "guards.CONTAINER_HIDDEN_WARNING",
    "guards.CONTAINER_BLOCKED_WARNING",
    "guards.CONTAINER_BLOCKED_NEVER_CONNECTS_WARNING",
    "guards.WRITES_BLOCKED_WARNING",
    "guards.WRITES_BLOCKED_NEVER_CONNECTS_WARNING",
)


# --------------------------------------------------------------------------------------------------------------
# What the code references
# --------------------------------------------------------------------------------------------------------------
def _module_names() -> dict[str, str]:
    """Module stem -> import name, for every module of the front end."""
    found: dict[str, str] = {}
    for path in sorted(PACKAGE.rglob("*.py")):
        name = ".".join((PACKAGE_NAME, *path.relative_to(PACKAGE).with_suffix("").parts))
        stem = path.stem
        if stem == "__init__":
            continue
        assert stem not in found, f"two front-end modules share the stem {stem!r}; the census key would be ambiguous"
        found[stem] = name
    return found


def referenced_constants(package: Path = PACKAGE) -> dict[str, str]:
    """Every message constant the front end references: ``module.CONSTANT`` -> import name of its module.

    A constant is keyed by the module that defines it (a module-level assignment); one imported from outside the
    front end (``pydmconverter.bob.gates``) is keyed by that module. A re-export from inside the front end is not a
    second constant."""
    found: dict[str, str] = {}
    for path in sorted(package.rglob("*.py")):
        module = ".".join((PACKAGE_NAME, *path.relative_to(package).with_suffix("").parts))
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            targets: list[str] = []
            if isinstance(node, ast.Assign):
                targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                targets = [node.target.id]
            elif (
                isinstance(node, ast.ImportFrom)
                and node.level == 0
                and node.module
                and not node.module.startswith(PACKAGE_NAME)
            ):
                for alias in node.names:
                    if NAME.match(alias.name):
                        found[f"{node.module.rsplit('.', 1)[-1]}.{alias.name}"] = node.module
            for target in targets:
                if NAME.match(target):
                    found[f"{path.stem}.{target}"] = module
    return found


def _constant(key: str) -> str:
    stem, name = base(key).split(".", 1)
    module = _MODULES.get(stem) or referenced_constants().get(base(key))
    if module is None:
        raise KeyError(key)
    return getattr(importlib.import_module(module), name)


def _effect(name: str) -> str:
    module: ModuleType = importlib.import_module(f"{PACKAGE_NAME}.widgets.indicators")
    return getattr(module, name)


_MODULES = _module_names()


# --------------------------------------------------------------------------------------------------------------
# The three checks, as pure functions (test_census.py runs them on the real code and on hand-made inputs)
# --------------------------------------------------------------------------------------------------------------
def unentered(referenced: set[str], census: dict[str, tuple[str, str]]) -> list[str]:
    """Each referenced constant with no entry, base or variant."""
    entered = {base(key) for key in census}
    return sorted(referenced - entered)


def stale(referenced: set[str], census: dict[str, tuple[str, str]]) -> list[str]:
    """Each entry whose constant is no longer referenced and that is not marked removed."""
    return sorted(key for key, (kind, _) in census.items() if base(key) not in referenced and kind != REMOVED)


def readme_lines(text: str) -> dict[str, str]:
    """The README census section's lines, by the backticked key that opens each."""
    marker = f"\n## {README_SECTION}"
    if marker not in text:
        return {}
    section = text.split(marker, 1)[1].split("\n## ", 1)[0]
    lines: dict[str, str] = {}
    for line in section.splitlines():
        match = re.match(r"^- `([^`]+)`", line)
        if match:
            lines[match.group(1)] = line
    return lines


def unwritten(census: dict[str, tuple[str, str]], text: str) -> list[str]:
    """Each entry the converter still emits with no README line, or whose line does not state its classification."""
    lines = readme_lines(text)
    return sorted(
        key
        for key, (kind, _) in census.items()
        if kind != REMOVED and (key not in lines or f"**{kind}**" not in lines[key])
    )


def readme_line(key: str) -> str:
    kind, why = CENSUS[key]
    # A sentence starts with a capital, but a caQtDM name keeps its spelling.
    first = why if re.match(r"ca[A-Z]", why) else why[0].upper() + why[1:]
    return f"- `{key}`: **{kind}**. {first}."


# --------------------------------------------------------------------------------------------------------------
# Classifying a message (for the corpus gate)
# --------------------------------------------------------------------------------------------------------------
def _pattern(template: str) -> re.Pattern[str]:
    """A message template as a whole-message regex (as ``test_corpus._pattern``)."""
    parts = re.split(r"\{(\w+)(?:![rsa])?(?::[^}]*)?\}", template)
    regex, seen = "", set()
    for i, part in enumerate(parts):
        if i % 2 == 0:
            regex += re.escape(part.replace("{{", "{").replace("}}", "}"))
        else:
            regex += f"(?P={part})" if part in seen else f"(?P<{part}>.*?)"
            seen.add(part)
    return re.compile(regex, re.DOTALL)


def _literal(template: str) -> int:
    return len(re.sub(r"\{\w+(?:![rsa])?(?::[^}]*)?\}", "", template))


_TEMPLATES: dict[str, tuple[re.Pattern[str], int]] = {}


def _templates() -> dict[str, tuple[re.Pattern[str], int]]:
    if not _TEMPLATES:
        for key in sorted({base(k) for k, (kind, _) in CENSUS.items() if kind != REMOVED}):
            template = _constant(key)
            _TEMPLATES[key] = (_pattern(template), _literal(template))
    return _TEMPLATES


def _reason_key(reason: str) -> str | None:
    """The entry of a reason a frame names: a ``*_REASON`` constant's, or an inline reason's."""
    for key, (pattern, _) in _templates().items():
        if key.endswith("_REASON") and pattern.fullmatch(reason):
            return key
    return next((key for key, pattern in INLINE_REASONS.items() if pattern.fullmatch(reason)), None)


def _resolve(key: str, fields: dict[str, str], cls: str | None) -> str | None:
    if key in COMPOSITES:
        return _reason_key(fields.get("reason", ""))
    variant = next((v for v, accepts in VARIANTS.items() if base(v) == key and accepts(fields, cls)), None)
    if variant is not None:
        return variant
    return key if key in CENSUS else None


def classify(message: str, cls: str | None = None) -> str | None:
    """The census entry a front-end message is, or ``None`` when it is unclassified.

    A message is read against every template it fits. A reason-naming frame (:data:`COMPOSITES`) resolves to the
    entry of the reason it names, a shared template to the variant whose filter accepts the message, else to its base
    entry; a template that resolves to no entry does not count. Of the rest, the template with the most literal text
    wins, so a bare ``{prop} {value} is not carried`` shape yields to a fuller one."""
    resolved = [
        (literal, entry)
        for key, (pattern, literal) in _templates().items()
        if (match := pattern.fullmatch(message)) is not None
        and (entry := _resolve(key, match.groupdict(), cls)) is not None
    ]
    return max(resolved, key=lambda fit: fit[0])[1] if resolved else None


def kind(key: str) -> str:
    return CENSUS[key][0]
