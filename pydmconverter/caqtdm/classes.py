"""The names of caQtDM's widget classes.

``CAQTDM_CLASSES`` is every class caQtDM registers with Qt Designer, taken from the
plugin collections at caQtDM commit bf3df34 (controllers plugin:346-356, graphics
plugin:372-380, utilities plugin:235-241, monitors plugin:670-690). It includes the
classes without a ``ca`` prefix (``replaceMacro``, ``wmSignalPropagator``,
``wmSignalRescale``, ``genSoftPV``); ``EApplyButton`` and ``caVisibility`` exist in the
source but are not registered, so a ``.ui`` file never names them.

The other sets say what the converter does with a class: ``IN_SCOPE_CLASSES`` are converted, ``WRITING_CLASSES``
are those of them whose node writes a channel, ``PLACEHOLDER_CLASSES`` become a placeholder, and
``QT_INPUT_CLASSES`` names the plain Qt classes the caQtDM path lowers itself.
"""

from __future__ import annotations

_CONTROLLERS = (
    "caNumeric",
    "caApplyNumeric",
    "caSlider",
    "caMenu",
    "caChoice",
    "caRelatedDisplay",
    "caTextEntry",
    "caMessageButton",
    "caToggleButton",
    "caSpinbox",
    "caByteController",
)
_GRAPHICS = (
    "caFrame",
    "caLabel",
    "caLabelVertical",
    "caGraphics",
    "caPolyLine",
    "caImage",
    "caInclude",
    "caDoubleTabWidget",
    "caClock",
)
_UTILITIES = (
    "replaceMacro",
    "wmSignalPropagator",
    "caShellCommand",
    "caScriptButton",
    "caMimeDisplay",
    "caHMIConfig",
    "wmSignalRescale",
)
_MONITORS = (
    "caLed",
    "caLinearGauge",
    "caCircularGauge",
    "caMeter",
    "caLineEdit",
    "caMultiLineString",
    "caThermo",
    "caCartesianPlot",
    "caStripPlot",
    "caByte",
    "caTable",
    "caWaveTable",
    "caBitnames",
    "caCamera",
    "caCalc",
    "genSoftPV",
    "caWaterfallPlot",
    "caScan2D",
    "caLineDraw",
    "caAlarmTree",
    "caAlarmLog",
)

CAQTDM_CLASSES: frozenset[str] = frozenset(_CONTROLLERS + _GRAPHICS + _UTILITIES + _MONITORS)

# No equivalent in the screen format: converted to a placeholder naming the class.
PLACEHOLDER_CLASSES: frozenset[str] = frozenset(
    {
        "caAlarmTree",
        "caAlarmLog",
        "caHMIConfig",
        "wmSignalRescale",
        "genSoftPV",
    }
)

# Inputs and controls: the in-scope classes whose converted node writes a channel.
# caByteController writes too: a group of one bit-writing pv-button per bit.
# caWaveTable writes an element of its array (a waveform-table).
# caCamera writes its region of interest (a live-image).
WRITING_CLASSES: frozenset[str] = frozenset(
    {
        "caTextEntry",
        "caNumeric",
        "caApplyNumeric",
        "caSpinbox",
        "caSlider",
        "caMenu",
        "caChoice",
        "caToggleButton",
        "caMessageButton",
        "caByteController",
        "caWaveTable",
        "caCamera",
    }
)

# The classes the converter lowers; caCalc among them for its soft channels and rules.
IN_SCOPE_CLASSES: frozenset[str] = WRITING_CLASSES | frozenset(
    {
        # readouts and text
        "caLineEdit",
        "caLineDraw",
        "caLabel",
        "caLabelVertical",
        "caMultiLineString",
        # indicators
        "caLed",
        "caByte",
        "caByteController",
        "caThermo",
        "caLinearGauge",
        "caCircularGauge",
        "caMeter",
        # graphics and containers
        "caGraphics",
        "caPolyLine",
        "caImage",
        "caFrame",
        "caDoubleTabWidget",
        # navigation and commands
        "caInclude",
        "caRelatedDisplay",
        "caShellCommand",
        "caScriptButton",
        # macros: caReplaceMacro becomes a macro-chooser (widgets/macro_chooser.py)
        "replaceMacro",
        # window commands: wmSignalPropagator draws its label; a button into it carries the command
        # (widgets/window.py)
        "wmSignalPropagator",
        # plots
        "caStripPlot",
        "caCartesianPlot",
        # caWaterfallPlot becomes a waterfall-plot (widgets/plots.py)
        "caWaterfallPlot",
        # tables: caTable becomes a pv-table (widgets/tables.py); caWaveTable, a writer above, becomes a
        # waveform-table there too
        "caTable",
        # images: caScan2D becomes a live-image in scan mode (widgets/images.py); caCamera, a writer above,
        # becomes a live-image there too
        "caScan2D",
        # misc displays: caClock an analog-clock, caBitnames a pv-byte-led, caMimeDisplay a regular-button
        # (widgets/misc_displays.py)
        "caClock",
        "caBitnames",
        "caMimeDisplay",
        # dynamics
        "caCalc",
    }
)

# Plain Qt classes the caQtDM path lowers itself: caQtDM screens use them without a
# channel, and the PyDM path would make each an unknown-widget placeholder. They are not caQtDM classes,
# so they stay out of ``CAQTDM_CLASSES`` (file detection) and ``IN_SCOPE_CLASSES``.
QT_INPUT_CLASSES: frozenset[str] = frozenset({"QCheckBox", "QRadioButton", "QListWidget"})
