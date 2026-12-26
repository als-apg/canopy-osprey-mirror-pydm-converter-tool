"""The warning census agrees with the code and the converter README.

The census (:mod:`tests.caqtdm.census`) classifies every message constant the caQtDM front end references, keyed by
constant and variant, as a want of an IR field, by design, a named difference ``ND-n`` or removed. This module is
unmarked, so the default run checks that

- every referenced constant has an entry;
- every entry names a referenced constant, or is marked removed;
- every entry the converter still emits has its line in the README's "Warning census" section, stating its
  classification, and no removed one does;

and three negative self-tests prove each check fails on a hand-made gap. The corpus gate (``test_corpus.py``,
marker-gated) accounts for every widget with :func:`census.classify`. A gap is closed in the census and its
README line, or in the owning module, never by weakening this module.
"""

from __future__ import annotations

import re

import pytest

from pydmconverter.caqtdm import channels, guards
from pydmconverter.caqtdm.widgets import indicators, inputs
from tests.caqtdm import census

_README = census.README.read_text(encoding="utf-8")
_REFERENCED = set(census.referenced_constants())


# --------------------------------------------------------------------------
# The three checks on the real code and README
# --------------------------------------------------------------------------
def test_every_referenced_constant_has_an_entry():
    assert census.unentered(_REFERENCED, census.CENSUS) == []


def test_every_entry_is_referenced_or_marked_removed():
    assert census.stale(_REFERENCED, census.CENSUS) == []


def test_every_emitted_entry_has_its_readme_line():
    assert census.unwritten(census.CENSUS, _README) == []


def test_the_readme_section_lists_only_emitted_entries():
    emitted = {key for key, (kind, _) in census.CENSUS.items() if kind != census.REMOVED}
    assert sorted(set(census.readme_lines(_README)) - emitted) == []


def test_every_classification_is_one_of_the_four():
    assert [key for key, (kind, _) in census.CENSUS.items() if not census.is_classification(kind)] == []


def test_every_variant_filter_reason_and_frame_is_an_entry():
    named = [*census.VARIANTS, *census.INLINE_REASONS, *census.COMPOSITES, *census.OTHER_WIDGETS]
    assert [key for key in named if key not in census.CENSUS] == []


def test_the_census_finds_constants_outside_the_package_and_suffixes_beyond_warning():
    """The front end's imports from ``pydmconverter.bob.gates`` and its ``*_NOTE`` / ``*_LABEL`` texts count."""
    assert {
        "gates.FILE_REFERENCE_WARNING",
        "gates.WEB_URL_WARNING",
        "include.PRC_NOTE",
        "guards.VALUE_CONNECTION_LABEL",
        "calc.REGEX_REASON",
    } <= _REFERENCED


# --------------------------------------------------------------------------
# Negative self-tests: each check catches its gap
# --------------------------------------------------------------------------
def test_entry_check_catches_a_constant_with_no_entry():
    referenced = _REFERENCED | {"plots.NEW_WARNING"}
    assert census.unentered(referenced, census.CENSUS) == ["plots.NEW_WARNING"]
    # A variant entry is an entry of its constant.
    assert census.unentered({"plots.NEW_WARNING"}, {"plots.NEW_WARNING (x)": (census.WANT, "x")}) == []


def test_stale_check_catches_an_entry_no_longer_referenced_and_not_removed():
    entries = census.CENSUS | {
        "plots.GONE_WARNING": (census.BY_DESIGN, "gone"),
        "plots.GONE_WARNING (x)": (census.WANT, "gone"),
        "plots.OLD_WARNING": (census.REMOVED, "removed"),
    }
    assert census.stale(_REFERENCED, entries) == ["plots.GONE_WARNING", "plots.GONE_WARNING (x)"]


def test_readme_check_catches_an_entry_with_no_line():
    key = "plots.STRIP_CHANNELS_WARNING"
    line = census.readme_line(key)
    assert line in _README
    assert census.unwritten({key: census.CENSUS[key]}, _README) == []
    assert census.unwritten({key: census.CENSUS[key]}, _README.replace(line + "\n", "")) == [key]
    # A line that states another classification is no line for the entry.
    wrong = line.replace(f"**{census.CENSUS[key][0]}**", "**by design**")
    assert census.unwritten({key: census.CENSUS[key]}, _README.replace(line, wrong)) == [key]
    # A line outside the census section does not count.
    assert census.unwritten(
        {key: census.CENSUS[key]}, _README.replace(f"\n## {census.README_SECTION}", "\n## Other")
    ) == [key]


# --------------------------------------------------------------------------
# Classifying a message: variants, composed reasons and the plugins of ND-73
# --------------------------------------------------------------------------
def _plugin(plugin: str) -> str:
    return channels.UNSUPPORTED_PLUGIN_WARNING.format(text=f"{plugin}://X", plugin=plugin)


@pytest.mark.parametrize(
    ("message", "cls", "key", "kind"),
    [
        (_plugin("modbus"), "caLineEdit", "channels.UNSUPPORTED_PLUGIN_WARNING (modbus)", "ND-73"),
        (_plugin("demo"), "caTextEntry", "channels.UNSUPPORTED_PLUGIN_WARNING (demo)", "ND-73"),
        (_plugin("bsread"), "caCartesianPlot", "channels.UNSUPPORTED_PLUGIN_WARNING", "ND-73"),
        (_plugin("opcua"), "caLineEdit", "channels.UNSUPPORTED_PLUGIN_WARNING", "ND-73"),
        (
            guards.READ_ONLY_WARNING.format(
                widget="w",
                reason="it writes bsread://X, a channel with the prefix 'bsread', which CANOPY does not serve",
            ),
            "caTextEntry",
            "guards.READ_ONLY_WARNING (non-EPICS plugin)",
            "ND-73",
        ),
        (
            guards.READ_ONLY_WARNING.format(
                widget="w",
                reason="it writes modbus://X, a channel with the prefix 'modbus', which CANOPY does not serve",
            ),
            "caSlider",
            "guards.READ_ONLY_WARNING (non-EPICS modbus)",
            "ND-73",
        ),
        (
            guards.READ_ONLY_WARNING.format(
                widget="w", reason="it writes demo://X, a channel with the prefix 'demo', which CANOPY does not serve"
            ),
            "caTextEntry",
            "guards.READ_ONLY_WARNING (non-EPICS demo)",
            "ND-73",
        ),
        (
            guards.READ_ONLY_WARNING.format(
                widget="w",
                reason="it writes environment://X, a channel with the prefix 'environment', which CANOPY does not serve",
            ),
            "caTextEntry",
            "guards.READ_ONLY_WARNING (non-EPICS environment)",
            census.BY_DESIGN,
        ),
        (
            guards.READ_ONLY_WARNING.format(
                widget="w", reason="its channel $(CAQTDM_INTERNAL_HOSTNAME):x has an unresolved macro"
            ),
            "caTextEntry",
            "guards.READ_ONLY_WARNING (built-in or regex macro)",
            "ND-30",
        ),
        (
            guards.READ_ONLY_WARNING.format(widget="w", reason="its channel SR:$(P) has an unresolved macro"),
            "caTextEntry",
            "guards.READ_ONLY_WARNING (unresolved macro)",
            census.BY_DESIGN,
        ),
        (
            guards.READ_ONLY_WARNING.format(widget="w", reason=inputs.APPLY_HIDDEN_REASON),
            "caApplyNumeric",
            "inputs.APPLY_HIDDEN_REASON",
            "ND-26",
        ),
        (
            guards.CONTAINER_READ_ONLY_WARNING.format(
                widget="f", reason="its hide condition is not carried", names="a, b"
            ),
            "caFrame",
            "guards.READ_ONLY_WARNING (hide condition)",
            "ND-69",
        ),
        (
            indicators.UNCARRIED_WARNING.format(
                widget="t", prop="decayTime", value="0", effect=indicators.DECAY_TIME_EFFECT
            ),
            "caThermo",
            "indicators.UNCARRIED_WARNING (decayTime)",
            census.BY_DESIGN,
        ),
        (
            indicators.UNCARRIED_WARNING.format(
                widget="g", prop="valueFormat", value="'%f %f'", effect=indicators.UNDEFINED_FORMAT_EFFECT
            ),
            "caCircularGauge",
            "indicators.UNCARRIED_WARNING (valueFormat undefined)",
            census.BY_DESIGN,
        ),
    ],
)
def test_classify_resolves_variants_and_reasons(message, cls, key, kind):
    assert census.classify(message, cls) == key
    assert census.kind(key) == kind


def test_a_stylesheet_is_classified_by_whom_it_styles():
    """A caLineEdit's own sheet never shows in caQtDM; a sheet whose rules all select other classes styles the
    widgets inside, and it does not count against the widget it sits on."""
    own = "e: styleSheet rules not carried: caLineEdit {border-radius}"
    inner = "f: styleSheet rules not carried: QPushButton {border-color}, QPushButton:hover {border-width}"
    assert census.classify(own, "caLineEdit") == "colors.STYLESHEET_WARNING (caLineEdit)"
    assert census.classify(inner, "caFrame") == "colors.STYLESHEET_WARNING (other classes)"
    assert "colors.STYLESHEET_WARNING (other classes)" in census.OTHER_WIDGETS
    assert census.classify("f: styleSheet rules not carried: caFrame {border-radius}", "caFrame") == (
        "colors.STYLESHEET_WARNING"
    )


@pytest.mark.parametrize(
    ("rules", "cls"),
    [
        # A base class of the widget: Qt's type selector matches every subclass (caframe.h:32 caFrame : QFrame).
        ("QFrame {color, background}", "caFrame"),
        ("QWidget {background}", "caFrame"),
        # A QwtPlot-based plot (cacartesianplot.h:63, castripplot.h:75), and QwtPlot's own base QFrame.
        ("QwtPlot {background}", "caCartesianPlot"),
        ("QFrame {border-color}", "caCartesianPlot"),
        ("QFrame {color}", "caStripPlot"),
        # A caNumeric is an ENumeric is a QFrame (canumeric.h:33, enumeric.h:51); a caLabel an ESimpleLabel, a QLabel.
        ("QFrame {background}", "caNumeric"),
        ("QLabel {color}", "caLabel"),
        ("ESimpleLabel {color}", "caLabel"),
        # A Qwt dial and a thermometer (cameter.h:46, cathermo.h:41).
        ("QwtDial {background}", "caMeter"),
        ("QwtAbstractScale {color}", "caThermo"),
        # Selectors naming no class: an ID, the universal selector, an attribute only, the widget's bare declarations.
        ("#caframe_21 {background}", "caFrame"),
        ("* {color}", "caFrame"),
        ("[flat=true] {color}", "caFrame"),
        ("<own> {background}", "caFrame"),
        # The exact-class selector of the widget's own class, and a type selector on a descendant chain.
        (".caFrame {background}", "caFrame"),
        ("QWidget QFrame {background}", "caFrame"),
        # A part a caQtDM widget draws its own items with (cachoice.cpp:157-163).
        ("QPushButton {background}", "caChoice"),
        # One rule on the widget is enough, even beside rules for other classes.
        ("QPushButton {border-color}, QFrame {background}", "caFrame"),
    ],
)
def test_a_stylesheet_selecting_the_widget_or_a_base_class_is_the_widgets_own(rules, cls):
    """Only a sheet whose every selector names a concrete class outside the widget's Qt ancestry (and its parts) is
    another class's; a base-class, ID, universal, attribute or bare selector may style the widget itself."""
    assert census.classify(f"w: styleSheet rules not carried: {rules}", cls) == "colors.STYLESHEET_WARNING"


@pytest.mark.parametrize(
    ("rules", "cls"),
    [
        ("QPushButton {border-color}, QPushButton:hover {border-width}", "caFrame"),
        ("caFrame QPushButton {background}", "caFrame"),
        ("QPushButton#ok {color}", "caFrame"),
        (".QFrame {background}", "caFrame"),
        ("QLabel {color}", "caCartesianPlot"),
        ("QLineEdit {background}", "caNumeric"),
    ],
)
def test_a_stylesheet_selecting_only_other_classes_is_theirs(rules, cls):
    """Each selector's subject (its last compound) names a class that is neither the widget's, a base of it, nor a
    part it draws; ``.QFrame`` selects exactly QFrame, which a caFrame is not."""
    assert census.classify(f"w: styleSheet rules not carried: {rules}", cls) == (
        "colors.STYLESHEET_WARNING (other classes)"
    )


def test_a_frame_with_an_unknown_reason_is_unclassified():
    """A reason-naming frame is only as classified as its reason: an unknown one is no entry at all."""
    assert (
        census.classify(guards.READ_ONLY_WARNING.format(widget="w", reason="a reason no one wrote"), "caSlider") is None
    )
    assert census.classify("a message no template makes") is None


def test_named_difference_ids_are_well_formed_and_withdrawn_nd50_is_not_cited():
    ids = {kind for kind, _ in census.CENSUS.values() if kind.startswith("ND-")}
    assert all(re.fullmatch(r"ND-\d+", nd) for nd in ids)
    assert "ND-50" not in ids


def test_a_qrect_calc_is_the_geometry_difference_and_the_uncarried_calc_warning_the_calc_form_one():
    """%QRect sets geometry the viewer does not apply (ND-31); the uncarried-calc warning covers every form (ND-37)."""
    assert census.kind("calc.QRECT_REASON") == "ND-31"
    assert census.kind("softpv.UNCARRIED_CALC_WARNING") == "ND-37"
