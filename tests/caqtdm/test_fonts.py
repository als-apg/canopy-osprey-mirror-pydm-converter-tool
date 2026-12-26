"""Tests for the caQtDM font fit rule (``pydmconverter.caqtdm.fonts``).

caQtDM text widgets fit their font to the widget box in
``caQtDM_QtControls/src/fontscalingwidget.cpp`` (calculateFontPointSizeF). These tests pin the
closed-form estimate of that loop: each mode, the 4 pt floor and monotonic growth with height.
"""

from __future__ import annotations

import itertools

import pytest

from pydmconverter.caqtdm.fonts import (
    FLOOR_FONT_PX,
    MIN_FONT_PX,
    QT_DEFAULT_FONT_PX,
    fits_width,
    fitted_font_px,
    font_fit,
    plain_text_layout,
    text_em,
    viewer_cuts,
    wrap_lines,
)


def test_min_font_px_is_four_points_at_96_dpi():
    """fontscalingwidget.cpp MIN_FONT_SIZE 4 (pt) is round(4 * 96 / 72) = 5 px."""
    assert MIN_FONT_PX == 5


def test_mode_none_returns_none():
    """fontscalingwidget.cpp setScaleMode: mode 0 (None) leaves the Designer font alone."""
    assert fitted_font_px("None", 200, 40, "Hello") is None
    assert fitted_font_px("None", 200, 40, None) is None


def test_missing_mode_means_width_and_height():
    """calabel.cpp:36 / calineedit.cpp:119: the default WidthAndHeight is omitted by Designer."""
    for args in [(300, 30, "Beam current"), (40, 30, "Beam current"), (100, 25, None)]:
        assert fitted_font_px(None, *args) == fitted_font_px("WidthAndHeight", *args)


@pytest.mark.parametrize("height", [10, 16, 20, 30, 45, 80])
def test_height_mode_ignores_width_and_text(height):
    """fontscalingwidget.cpp scale mode 1: only lines x lineSpacing against the height is fitted."""
    expected = fitted_font_px("Height", 100, height, "X")
    assert fitted_font_px("Height", 10, height, "X") == expected
    assert fitted_font_px("Height", 1000, height, "a very long piece of static text") == expected
    assert fitted_font_px("Height", 100, height, None) == expected


def test_height_mode_fits_line_in_height():
    """fontscalingwidget.cpp: the line height of the fitted font stays within height - 2 px border."""
    px = fitted_font_px("Height", 100, 26, None)
    assert px is not None
    assert 5 <= px <= 26 - 2
    # a typical single-line label of 20 px gets a readable font, not the floor
    assert fitted_font_px("Height", 100, 20, None) >= 12


def test_height_mode_multiline_text_shrinks_font():
    """fontscalingwidget.cpp: txtHeight = linecnt * lineSpacing, so two lines need a smaller font."""
    one = fitted_font_px("Height", 200, 60, "first")
    two = fitted_font_px("Height", 200, 60, "first\nsecond")
    assert two < one


def test_width_and_height_limits_by_width_of_text():
    """fontscalingwidget.cpp scale mode 2: after the height step, shrink while the widest line overflows."""
    wide = fitted_font_px("WidthAndHeight", 400, 30, "Beam current")
    narrow = fitted_font_px("WidthAndHeight", 60, 30, "Beam current")
    assert wide == fitted_font_px("Height", 400, 30, "Beam current")
    assert narrow < wide


def test_width_and_height_longer_text_never_larger():
    """fontscalingwidget.cpp: the longest line is the one checked against width - 2 * border."""
    short = fitted_font_px("WidthAndHeight", 80, 30, "On")
    long = fitted_font_px("WidthAndHeight", 80, 30, "Off and on again")
    assert long <= short


def test_width_and_height_uses_longest_line():
    """fontscalingwidget.cpp: lines are sorted by length and the longest one is measured."""
    a = fitted_font_px("WidthAndHeight", 100, 200, "short\na much longer line")
    b = fitted_font_px("WidthAndHeight", 100, 200, "a much longer line\nshort")
    assert a == b
    assert a < fitted_font_px("Height", 100, 200, "short\na much longer line")


@pytest.mark.parametrize("text", [None, ""])
def test_width_and_height_without_text_falls_back_to_height(text):
    """A channel readout has no static text at design time, so only the height rule applies."""
    assert fitted_font_px("WidthAndHeight", 20, 30, text) == fitted_font_px("Height", 20, 30, None)


@pytest.mark.parametrize(
    "mode, width, height, text",
    [
        ("Height", 100, 1, None),
        ("Height", 100, 0, "x"),
        ("Height", 100, -5, None),
        ("WidthAndHeight", 2, 40, "very long label text"),
        ("WidthAndHeight", 0, 0, "x"),
        (None, 10, 4, "\n\n\n\n"),
    ],
)
def test_result_never_below_four_points(mode, width, height, text):
    """fontscalingwidget.cpp rescaleFont: if(fontSize < MIN_FONT_SIZE) fontSize = MIN_FONT_SIZE."""
    # caQtDM's 4 pt minimum is unreadable; the fit stops at the 8 px floor and reports clipping.
    assert font_fit(mode, width, height, text) == (FLOOR_FONT_PX, True)


@pytest.mark.parametrize("mode, text", [("Height", None), ("WidthAndHeight", None), ("WidthAndHeight", "Hi")])
def test_monotonic_growth_with_height(mode, text):
    """A taller box never gets a smaller fitted font (the loop grows the font while it fits)."""
    sizes = [fitted_font_px(mode, 500, h, text) for h in range(200)]
    assert all(b >= a for a, b in itertools.pairwise(sizes))
    assert sizes[-1] > sizes[0]


def test_enum_prefixed_mode_is_accepted():
    """Enum values may still carry a class prefix (caLabel::WidthAndHeight); the last segment counts."""
    assert fitted_font_px("caLabel::None", 100, 30, "x") is None
    assert fitted_font_px("caLineEdit::ScaleMode::Height", 10, 30, "long text") == fitted_font_px(
        "Height", 10, 30, None
    )


def test_returns_int():
    """The caller writes the result into the IR fontSize prop, which is a whole pixel count."""
    assert isinstance(fitted_font_px("Height", 100, 33, None), int)
    assert isinstance(fitted_font_px("WidthAndHeight", 77, 33, "abc"), int)


# --------------------------------------------------------------------------
# Plain Qt widgets: Qt's default font, shrunk and wrapped to the box


def test_qt_default_font_is_ten_points():
    assert QT_DEFAULT_FONT_PX == 13


def test_wrap_lines_breaks_at_spaces_and_keeps_breaks():
    assert wrap_lines("aa bb cc\n\ndd", text_em("aa bb")) == ["aa bb", "cc", "", "dd"]
    assert wrap_lines("averyverylongword x", 2.0) == ["averyverylongword", "x"]


def test_text_em_uses_per_character_advances():
    """Narrow letters are narrower than digits, wide ones wider (Helvetica / Liberation Sans metrics)."""
    assert text_em("il") < text_em("00") < text_em("MW")
    assert text_em("0") == pytest.approx(0.556)


def test_calabel_73_fits_about_twelve_px():
    """tests.ui calabel_73 (270x24, WidthAndHeight) is filled at about 12 px in caQtDM;
    a flat 0.6 em average gave 8 px."""
    px, clipped = font_fit(None, 270, 24, "set tab currentindex by an external macro (index):")
    assert 11 <= px <= 13 and not clipped


def test_fit_floor_is_readable():
    assert FLOOR_FONT_PX == 8
    assert font_fit("Height", 100, 6, None) == (8, True)
    assert font_fit("Height", 100, 30, None) == (23, False)


def test_plain_text_layout_never_changes_size_and_reports_overflow():
    lines, overflow = plain_text_layout("ok", 200, 40, 13, wrap=False)
    assert lines == ["ok"] and not overflow
    _, overflow = plain_text_layout("visibilityCalc:", 40, 13, 13, wrap=False)
    assert overflow


def test_plain_text_layout_wraps_at_the_box_width():
    text = " ".join(["word"] * 30)
    lines, overflow = plain_text_layout(text, 120, 200, 13, wrap=True)
    assert len(lines) > 1 and not overflow
    assert all(text_em(line) * 13 <= 120 - 4 for line in lines)


def test_monospace_text_em_is_flat():
    """caQtDM readouts draw in a monospace face (calineedit.cpp:54-66): 0.6 em per character."""
    assert text_em("56.565676336", mono=True) == pytest.approx(12 * 0.6)
    assert text_em("56.565676336", mono=True) > text_em("56.565676336")


def test_monospace_fit_is_smaller_for_a_long_number():
    assert font_fit(None, 100, 20, "00.000000000", mono=True) == (13, False)
    assert font_fit(None, 100, 20, "00.000000000") == (15, False)


def test_plain_layout_judges_the_viewers_box():
    """A QLabel has no margin and centres its line, and the viewer's text-label has no
    inset, so "Level1" at 13px in 59x16 shows whole. A line overflows only when wider than the whole box, or
    (viewer_cuts) when its glyphs' ink reaches past the box."""
    assert plain_text_layout("Level1", 59, 16, 13, wrap=False)[1] is False
    assert plain_text_layout("send 1", 51, 17, 13, wrap=False)[1] is False
    assert plain_text_layout("Apply", 416, 15, 20, wrap=False)[1] is True  # its descenders reach below 15 px


def test_fit_reserves_width_for_an_icon():
    """caQtDM's EPushButton fits a label drawn after an icon to the width left (carowcolmenu.cpp:56,63);
    ``reserve`` takes the icon's width off the width rule. "execute image" in 171x31 fits at 24px alone."""
    assert fitted_font_px(None, 171, 31, "execute image") == 24
    assert fitted_font_px(None, 171, 31, "execute image", reserve=20) < 24


def test_viewer_cuts_judges_ink_not_the_line_box():
    """The viewer centres one-em line boxes in the box and clips at it (registerBuiltins.tsx
    StaticLabelWidget: overflow hidden, overflowY visible on the span). macrotest's 20px "A345" in a 15px box has a
    clipped line box but whole glyphs; a descender, or a capital pushed past the top, is cut."""
    assert viewer_cuts(["A345"], 416, 15, 20) is False
    assert viewer_cuts(["not resolved Macro !!!!!!"], 416, 15, 20) is False
    assert viewer_cuts(["Apply"], 416, 15, 20) is True  # p and y reach 4 px below the box
    assert viewer_cuts(["A345"], 416, 10, 20) is True  # the capitals reach above the top
    assert viewer_cuts(["a", "b"], 100, 28, 13) is False  # one em apart: 26 px of line boxes in 28
    assert viewer_cuts(["A", "B", "C"], 100, 28, 13) is True
    assert viewer_cuts(["TRIGGERCOUNT.SCAN"], 126, 16, 11) is False  # MAIN caLabel_334: 122 px in 126
    assert viewer_cuts(["set TEST-LT-MODE"], 91, 16, 11) is True  # MAIN caLabel_281: wider than its box
    assert viewer_cuts(["", ""], 10, 2, 20) is False  # no ink, nothing to cut


@pytest.mark.parametrize(
    ("mode", "fits"),
    [
        (None, True),
        ("WidthAndHeight", True),
        ("caLineEdit::WidthAndHeight", True),
        ("Unknown", True),
        ("Height", False),
        ("EPushButton::Height", False),
        ("None", False),
        ("caLineEdit::None", False),
    ],
)
def test_fits_width_reads_the_scale_mode_as_font_fit_does(mode, fits):
    """fitText follows the width rule of font_fit: absent or WidthAndHeight (or unknown) fits."""
    assert fits_width(mode) is fits
