"""The one font fit rule for caQtDM text widgets.

caQtDM text widgets (caLabel, caLineEdit, caLineDraw, caMessageButton, caChoice, ...) carry a
``fontScaleMode`` of ``None``, ``Height`` or ``WidthAndHeight`` and fit their font to the widget box at
run time. The fit is a loop, not a formula (``caQtDM_QtControls/src/fontscalingwidget.cpp``,
``calculateFontPointSizeF`` and ``rescaleFont``):

* ``Height`` (mode 1): starting from the Designer font, step the point size by 0.5 pt down while
  ``lines * lineSpacing`` exceeds ``height - botTopBorderWidth``, then up until it reaches that height.
* ``WidthAndHeight`` (mode 2): the same height step, then step down while the width of the longest line
  exceeds ``width - 2 * lateralBorderWidth``.
* caQtDM stops at ``MIN_FONT_SIZE`` (4 pt). Mode ``None`` (0) leaves the Designer font alone.
* Both border widths default to 2 px (FontScalingWidget constructor).

A converter has no font metrics, so this module replaces the loop with a closed-form estimate at design
size, in CSS pixels at 96 DPI:

* line height of a font of ``px`` pixels is ``LINE_SPACING * px`` (1.2, the usual sans-serif line
  spacing), so the height rule is ``floor((height - 2) / (lines * 1.2))``;
* the width of a line is the sum of its characters' advances (:data:`CHAR_ADVANCE`, the Helvetica /
  Liberation Sans metrics in em; a character outside the table counts as a digit), so the width limit is
  ``floor((width - 4) / em)`` for the widest line. A per-character width matters: a line of narrow letters
  (``i``, ``l``, ``t``, spaces) is far narrower than a flat average says, and caQtDM fills the box with it;
* ``WidthAndHeight`` takes the smaller of the two; with no static text (a channel readout, whose value is
  unknown at design time) it falls back to the height rule;
* rounding down keeps the text inside the box where caQtDM's last 0.5 pt step may overshoot by a pixel.

Readable floor: caQtDM's own 4 pt minimum (``MIN_FONT_PX``, 5 px) is unreadable, and the estimate reaches it
only where its metrics are pessimistic. The fit never goes below ``FLOOR_FONT_PX`` (8 px); :func:`font_fit`
reports when the box would need less, so the caller warns that the text is clipped.

The per-widget border override (caLineEdit uses ``frameLineWidth + 1``, calineedit.cpp:176-177) is not
modelled; the 2 px default is used for every widget. Rich text is measured as plain text.

Monospace readouts: caLineEdit, caLineDraw and caMultiLineString draw in a monospace face of their own
(``QFont("Lucida Sans Typewriter")``, else ``"Monospace"`` with the TypeWriter hint; calineedit.cpp:54-66,
calinedraw.cpp:47-59, camultilinestring.cpp:46-58). Every character of such a face is
:data:`MONO_ADVANCE` wide, so their fit is measured with ``mono=True``; a run of digits is about 8 %
wider than in the proportional table.

A missing ``fontScaleMode`` means ``WidthAndHeight``: it is the default of every scaling text widget, and
Designer omits default values from the ``.ui`` file.

Plain Qt text widgets (``QLabel``, ``QTextEdit``, ...) do not scale: they draw in the Designer font, or in the
application font when the ``.ui`` names none (``QT_DEFAULT_FONT_PX``, one size for every such widget, as Qt
draws them). :func:`plain_text_layout` wraps their text at word boundaries where the widget wraps and says
whether the text overflows its box (Qt clips it, or a text edit scrolls). That overflow is judged against what
the viewer draws (:func:`viewer_cuts`): a text-label with no inset and no font fit, its lines one font
size apart, cut only where a line is wider than the box or its glyphs' ink reaches past the top or bottom. A
single 20px line of capitals in a 15px box shows whole.
"""

from __future__ import annotations

import math
from typing import Any

LINE_SPACING = 1.2
"""Line height of a font as a multiple of its pixel size."""

_ADVANCE_CHARS = " !\"#$%&'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_`abcdefghijklmnopqrstuvwxyz{|}~"
_ADVANCE_UNITS = (
    [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278]
    + [556] * 10
    + [278, 278, 584, 584, 584, 556, 1015]
    + [667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833]
    + [722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611]
    + [278, 278, 278, 469, 556, 333]
    + [556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833]
    + [556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500]
    + [334, 260, 334, 584]
)
CHAR_ADVANCE: dict[str, float] = {c: u / 1000 for c, u in zip(_ADVANCE_CHARS, _ADVANCE_UNITS, strict=True)}
"""Character advance in em (Helvetica AFM widths, which Liberation Sans and Arial share)."""

DEFAULT_ADVANCE = 0.556
"""The advance of a character outside :data:`CHAR_ADVANCE` (a digit's)."""

MONO_ADVANCE = 0.6
"""The advance of every character of a monospace face in em (Lucida Sans Typewriter 0.6, DejaVu Sans Mono
0.602)."""

BORDER_PX = 2
"""fontscalingwidget.cpp default d_botTopBorderWidth and d_lateralBorderWidth."""

MIN_FONT_PX = round(4 * 96 / 72)
"""fontscalingwidget.cpp MIN_FONT_SIZE (4 pt) in pixels at 96 DPI: caQtDM's own limit, below readability."""

FLOOR_FONT_PX = 8
"""The smallest size a fit returns: below it text cannot be read, so it is drawn at this size and clipped."""

FUSION_BUTTON_INSET = 1
"""What a push button with no style sheet keeps of its box for the label, in px a side: the style's
``SE_PushButtonContents`` (epushbutton.cpp:89-98) is the rect less ``PM_DefaultFrameWidth`` (qcommonstyle.cpp:2417-2425),
1 px in Fusion (qfusionstyle.cpp:3103-3104). A style sheet's box is the rect less its margin, border and padding
instead (qstylesheetstyle.cpp:6100-6103, 1090-1123): each button class states its own."""

QT_DEFAULT_FONT_PX = round(10 * 96 / 72)
"""The application font of a Linux caQtDM (10 pt) in pixels at 96 DPI: a plain Qt widget's font when the
``.ui`` names none."""


def text_em(line: str, *, mono: bool = False) -> float:
    """The width of ``line`` in em (:data:`CHAR_ADVANCE`; :data:`MONO_ADVANCE` per character with ``mono``)."""
    if mono:
        return MONO_ADVANCE * len(line)
    return sum(CHAR_ADVANCE.get(c, DEFAULT_ADVANCE) for c in line)


def _height_px(height: int, lines: int) -> int:
    return math.floor((height - BORDER_PX) / (lines * LINE_SPACING))


def _width_px(width: int, em: float) -> int:
    return math.floor((width - 2 * BORDER_PX) / em)


def font_fit(
    mode: str | None, width: int, height: int, text: str | None, *, mono: bool = False, reserve: int = 0
) -> tuple[int | None, bool]:
    """Estimate the font size, in pixels, caQtDM fits to a ``width`` x ``height`` text widget.

    Parameters
    ----------
    mode : str or None
        The widget's ``fontScaleMode`` (``None``, ``Height`` or ``WidthAndHeight``; a ``Class::`` enum
        prefix is ignored). ``None`` (the property is absent) means ``WidthAndHeight``; an unknown value is
        treated the same way.
    width, height : int
        The widget's design size in pixels.
    text : str or None
        The widget's static text, or None (or empty) when the text comes from a channel.
    mono : bool
        Measure the text in a monospace face (:data:`MONO_ADVANCE`), as the caQtDM readouts draw it.
    reserve : int
        Pixels of the width the text cannot use (an icon drawn before a button label); the width rule fits the
        text to what is left.

    Returns
    -------
    tuple of (int or None, bool)
        The fitted size, never below ``FLOOR_FONT_PX``, and whether the box needed a smaller size (the text
        is clipped at the floor). ``(None, False)`` for mode ``None``: the caller uses the widget's own
        ``fontSize``.
    """
    mode = "WidthAndHeight" if mode is None else mode.split("::")[-1].strip()
    if mode == "None":
        return None, False
    lines = text.split("\n") if text else [""]
    px = _height_px(height, len(lines))
    widest = max(text_em(line, mono=mono) for line in lines)
    if mode != "Height" and widest > 0:
        px = min(px, _width_px(width - reserve, widest))
    return max(px, FLOOR_FONT_PX), px < FLOOR_FONT_PX


def fits_width(mode: Any) -> bool:
    """Whether ``fontScaleMode`` ``mode`` refits the font to the width as well as the height: ``WidthAndHeight``,
    an absent mode (``None``: Designer omits the default) or an unknown one, as :func:`font_fit` reads it.

    Such a widget shrinks its text until the text it shows fits (fontscalingwidget.cpp:124-210), so its node
    states the spec's ``fitText`` beside the start ``fontSize``; ``Height`` and ``None`` do not.
    """
    if mode is None:
        return True
    return str(mode).split("::")[-1].strip() not in ("None", "Height")


def fitted_font_px(
    mode: str | None, width: int, height: int, text: str | None, *, mono: bool = False, reserve: int = 0
) -> int | None:
    """The size of :func:`font_fit` alone (never below ``FLOOR_FONT_PX``; None for mode ``None``)."""
    return font_fit(mode, width, height, text, mono=mono, reserve=reserve)[0]


def contents_box(box: tuple[int, int], inset: int | tuple[int, int]) -> tuple[int, int]:
    """The area a push button fits its label to: ``box`` (width, height) less ``inset`` px on each side, one
    number or (across, down). caQtDM's EPushButton fits its text to its style's ``SE_PushButtonContents``
    (epushbutton.cpp:89-98, fontscalingwidget.cpp:173-200), inside the button's border, not to its whole box."""
    across, down = (inset, inset) if isinstance(inset, int) else inset
    return max(1, box[0] - 2 * across), max(1, box[1] - 2 * down)


def set_font_size(
    qt_props: dict[str, Any],
    props: dict[str, Any],
    box: tuple[int, int] | None,
    text: str | None,
    *,
    mono: bool = False,
    reserve: int = 0,
    inset: int | tuple[int, int] = 0,
) -> None:
    """Set ``qt_props["fontSize"]``: the font ``props``' ``fontScaleMode`` fits to ``box`` (width, height)
    for ``text`` (no fit when ``box`` is ``None``), else ``props``' own ``fontSize``; unset when neither gives one.
    ``inset`` is what a push button's style takes from each side of ``box`` (:func:`contents_box`)."""
    px = None
    if box is not None:
        w, h = contents_box(box, inset)
        px = fitted_font_px(props.get("fontScaleMode"), w, h, text, mono=mono, reserve=reserve)
    if px is None:
        px = props.get("fontSize")
    if px is not None:
        qt_props["fontSize"] = px


VIEWER_LINE_HEIGHT = 1.0
"""The viewer's line box as a multiple of the font size: a converted text-label's lines are stacked one font size
apart (canopy-screen-runtime registerBuiltins.tsx StaticLabelWidget: the inherited line box is as high as the
font size), not Qt's 1.2."""

_FACE_ASCENT = 0.905
_FACE_DESCENT = 0.212
_BASELINE = (VIEWER_LINE_HEIGHT - (_FACE_ASCENT + _FACE_DESCENT)) / 2 + _FACE_ASCENT
"""Where a line's baseline sits in its line box, in em: Liberation Sans (hhea ascent 0.905, descent 0.212) centred
in a one-em line box."""

INK_RISE = 0.73
"""How far the tallest glyphs (capitals, digits, ascenders) reach above the baseline, in em."""

INK_DROP = 0.21
"""How far a descender (g, j, p, q, y, a comma, a bracket) reaches below the baseline, in em."""

_DESCENDERS = frozenset("gjpqy,;()[]{}|_$@Q")

INK_TOLERANCE_PX = 1.0
"""A glyph that crosses the box edge by less than a pixel (the antialiased edge of a descender's tail) loses no
legible ink."""


def viewer_cuts(lines: list[str], width: int, height: int, px: int, *, inset: int = 0) -> bool:
    """Whether the viewer cuts ``lines`` drawn at ``px`` pixels in a ``width`` x ``height`` text-label.

    This is what the operator sees, not a line-box test: the viewer centres the block of lines (one
    :data:`VIEWER_LINE_HEIGHT` each) in the box and clips at the box (overflow hidden), so the text is cut only
    when a line is wider than the box less ``inset`` a side, when the first line's tallest glyphs
    (:data:`INK_RISE`) reach above the top, or when the last line's glyphs reach below the bottom
    (:data:`INK_DROP` when it has a descender, else its baseline). A 20px ``A345`` in a 15px box shows whole: its
    line box is clipped, its ink is not.
    """
    widest = max((text_em(line) for line in lines), default=0.0)
    if widest * px > width - 2 * inset:
        return True
    inked = [i for i, line in enumerate(lines) if line.strip()]
    if not inked:
        return False
    top = (height - len(lines) * VIEWER_LINE_HEIGHT * px) / 2
    first, last = inked[0], inked[-1]
    ink_top = top + (first * VIEWER_LINE_HEIGHT + _BASELINE - INK_RISE) * px
    drop = INK_DROP if any(c in _DESCENDERS for c in lines[last]) else 0.0
    ink_bottom = top + (last * VIEWER_LINE_HEIGHT + _BASELINE + drop) * px
    return ink_top < -INK_TOLERANCE_PX or ink_bottom > height + INK_TOLERANCE_PX


def wrap_lines(text: str, width_em: float) -> list[str]:
    """``text`` broken at spaces into lines at most ``width_em`` wide, as a word-wrapping widget does.

    Existing line breaks are kept (an empty line stays empty); a word wider than ``width_em`` gets a line of
    its own and is not split.
    """
    out: list[str] = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split(" "):
            if not word:
                continue
            candidate = f"{line} {word}" if line else word
            if line and text_em(candidate) > width_em:
                out.append(line)
                line = word
            else:
                line = candidate
        out.append(line)
    return out


def plain_text_layout(text: str, width: int, height: int, px: int, *, wrap: bool) -> tuple[list[str], bool]:
    """The lines a plain Qt widget draws ``text`` in at ``px`` pixels, and whether they overflow the box.

    With ``wrap`` the text is broken at spaces to the box width less ``BORDER_PX`` a side (Qt's document
    margin; :func:`wrap_lines`); otherwise its own lines are kept. The overflow test is what the viewer's
    text-label shows (:func:`viewer_cuts`: no inset, lines one font size apart, judged on the glyphs' ink). A line
    box taller than its box is not a clip: the viewer centres the line, and its glyphs show.
    The size is never changed: Qt does not scale these widgets.
    """
    if wrap:
        lines = wrap_lines(text, (width - 2 * BORDER_PX) / px)
    else:
        lines = text.split("\n")
    return lines, viewer_cuts(lines, width, height, px)
