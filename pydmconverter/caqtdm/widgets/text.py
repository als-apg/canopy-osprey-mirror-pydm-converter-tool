"""Lowerers for caQtDM text widgets: caLineEdit, caLineDraw, caMultiLineString, caLabel, caLabelVertical.

Readouts (calineedit.h:36-66, calinedraw.h:40-86,
camultilinestring.h:55-71) become a ``pv-label``:

- ``precisionMode`` User carries the widget's own ``precision`` (capped at 17, calineedit.cpp) with
  ``precisionFromPV`` false; Channel (the default) leaves the channel's precision in force. A negative
  precision with the decimal format prints ``%.{-p}le``, so it becomes the exponential format.
- ``formatType`` decimal, exponential, engr_notation, compact and string map to the IR formats; the exponent
  formats state ``exponentForm: printf``, so the viewer writes the exponent, the engineering mantissa and compact's
  zero as caQtDM does (calineedit.cpp:400-409, 447-545). truncated, utruncated, enumeric, hexadecimal and octal
  become the ``formatTemplate`` caQtDM prints them with (``%lld``, ``%llu``, ``0x%llx``, ``O%llo``;
  calineedit.cpp:411-427), and the sexagesimal formats, for which caQtDM sets no format, ``%.0f``.
  user_defined_format carries its ``formatString`` as the template when it has exactly one printf conversion the
  template accepts; any other string is dropped with a warning and the value shows in the default format.
- ``unitsEnabled`` becomes ``showUnits``, stated on every readout: false when the .ui omits it (caQtDM's default,
  calineedit.cpp:79, calinedraw.cpp:76) and always false on caMultiLineString, which shows no units; alignment
  is carried as written.
- caLineDraw ``direction`` Up/Down becomes ``textDirection`` up/down; the font is fitted to the turned box.
- ``framePresent`` with a ``frameLineWidth`` becomes the resting outline: ``outlineWidth`` and ``outlineColor``
  (``frameColor``, else the class default: black, caMultiLineString grey). caLineEdit draws it outset
  (calineedit.cpp:170-177), so it adds ``outlineStyle: outset``.
- The readouts' monospace face (calineedit.cpp:54-66) is ``fontFace: fixed-width``; caMultiLineString (a
  QPlainTextEdit) draws from the top, ``verticalAlign: top``.

caLabel and caLabelVertical become a static ``text-label`` (calabel.h:36-41, calabelvertical.h:41-48).
An ESimpleLabel centres its text by default (esimplelabel.cpp ctor), and so does caLabelVertical
(calabelvertical.cpp:42), so a label with no alignment is centred. In their static modes both draw black text
when the ``.ui`` names no foreground (calabel.cpp:38, calabelvertical.cpp:35). caLabelVertical's ``direction``
(default Down, calabelvertical.cpp:41) is ``textDirection``, and a ``borderWidth`` the label draws (calabel.cpp:71,
not in colour mode Default) is the resting outline in ``borderColor`` (default black).

Colours: only the static colours are set here (the alarm-colours step owns alarm colouring). The
readouts' ``colorMode`` defaults to Default, which takes the stylesheet colours (calineedit.cpp:85-125,
180-190), so foreground and background are carried only in Static and Alarm_Static; there a colour the
``.ui`` omits is the class default (caLineDraw transparent, caLineEdit/caMultiLineString grey, text black). caLabel's
``colMode`` Default clears the stylesheet too (calabel.cpp:59-66); its Static and Alarm modes, and both
caLabelVertical modes, keep the authored colours.

Fonts: :func:`fitted_font_px` with the ``fontScaleMode`` (missing means WidthAndHeight). A readout's text
comes from the channel, so its width is estimated from a sample value (:func:`_readout_sample`: the
integer digits, the decimals the format shows, an exponent, units) where caQtDM shrinks the font to the
real value at run time, measured in the readouts' own monospace face; the readout states ``fitText`` for
``WidthAndHeight`` (or no mode, calineedit.cpp:119), so the viewer shrinks the real value from that start
size until it fits. Mode None keeps the Designer font. A
static text is warned as clipped only where the viewer really cuts it (:func:`fonts.viewer_cuts`: the
emitted size, no fit, no inset, judged on the glyphs); a stand-in readout value at the 8px floor warns only that a
value too large for the box at the viewer's own floor is cut (6px with ``fitText``, else the 8px). Vertical
caLineDraw text is shown horizontally, so its font is fitted to the box width, the run the horizontal text actually has. The readout's face itself is not carried (pv-label has no font
family) and is warned on every readout; so is a caMultiLineString's top alignment.

Rich text: a caLabel's (ESimpleLabel is a QLabel, textFormat AutoText) or a plain QLabel's text that Qt
would render as rich text (``<html>``, ``<p>``, ... ; :func:`rich_to_plain`) becomes plain text with its
paragraph and line breaks kept. A caLabel carries its formatting as text-label ``runs`` (:func:`rich_runs`):
bold, italic, underline, colour and font size, from tags and inline styles, the ``text`` holding the runs'
plain text; each style a run cannot carry (strikethrough, a font family, paragraph spacing, ...) is warned
by name (:data:`RUNS_STYLE_WARNING`). A plain QLabel's formatting is dropped with a warning when there is any. Rich
text is detected as Qt::mightBeRichText does (the first tag of the first line), which also decides how a QTextBrowser
``source`` file is shown. ``textFormat`` PlainText keeps the markup as written.

Macros in displayed text: a plain ``$(NAME)`` stays in caQtDM's spelling and is not declared, so it shows
as written unless the caller passes ``NAME`` (:func:`~pydmconverter.caqtdm.macros.normalize_label_text`).

Plain Qt text widgets (``QLabel``, ``QTextEdit``, ``QTextBrowser``, ``QLineEdit``) are converted by the
``.ui`` front-end (``widget_to_source``, which aliases the last three to a ``text-label``) and then given
their text: ``QTextEdit``/``QTextBrowser`` from ``html`` (else ``plainText``), ``QLineEdit`` from ``text``,
always set (an empty string, never a missing prop). Only ``QTextBrowser`` takes macros (caQtDM substitutes
in it); the edit widgets get Qt's white base colour, and a ``QLineEdit`` is warned to be static. The one
exception is a ``QLineEdit`` wired to a caReplaceMacro's ``setMacroname`` / ``setMacrovalue``
(``widgets/macro_chooser.py``): it becomes a ``pv-text-input`` on its screen-local ``loc://`` channel, committed on
Enter (caQtDM sends each keystroke), keeping its colours and font. None of them scales its font in caQtDM: without a
Designer font the size starts at :data:`~pydmconverter.caqtdm.fonts.QT_DEFAULT_FONT_PX` and shrinks, after
word-wrapping where the widget wraps (:func:`~pydmconverter.caqtdm.fonts.wrapped_font_px`), until the text fits the
box. A ``QLabel`` with a pixmap is left as the ``.ui`` front-end converted it.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from html.parser import HTMLParser
from typing import TYPE_CHECKING, Any

from pydmconverter.caqtdm.fonts import (
    FLOOR_FONT_PX,
    QT_DEFAULT_FONT_PX,
    fits_width,
    font_fit,
    viewer_cuts,
    plain_text_layout,
)
from pydmconverter.caqtdm.macros import normalize_label_text
from pydmconverter.caqtdm.parser import CaWidget
from pydmconverter.ir.source import SourceNode
from pydmconverter.ui.ir_adapter import widget_to_source

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context

FORMAT_WARNING = "{widget}: formatType {format} has no equivalent; the value shows in the default format"
RICH_TEXT_WARNING = "{widget}: rich text formatting (fonts, colours, bold, lists) is dropped; the text is shown plain"
RUNS_STYLE_WARNING = (
    "{widget}: the rich text's {styles} cannot be carried (a text-label run takes only bold, italic, underline,"
    " colour and font size); the text is drawn without it"
)
LINE_EDIT_WARNING = "{widget}: QLineEdit is shown as static text; it takes no input"
CLIPPED_WARNING = (
    "{widget}: the text fits its box only below {floor}px; it is drawn at {floor}px (a readable size) and is cut"
    " at the box"
)
#: The size the viewer shrinks a channel's value to at the least, where the node states ``fitText``.
FITTED_VALUE_FLOOR_PX = 6
READOUT_FLOOR_WARNING = (
    "{widget}: a sample value fits this box only below {start}px; the viewer shrinks the font to {floor}px at the"
    " least, so a value too large for the box at that size is cut, where caQtDM shrinks the font further"
)
READOUT_HEIGHT_FLOOR_WARNING = (
    "{widget}: caQtDM fits the font to the box height, below {floor}px here; the value is drawn at {floor}px (a"
    " readable size) and is cut where it does not fit the box"
)
QT_CLIPPED_WARNING = "{widget}: the text does not fit its box at the {px}px font; {how}"
HEIGHT_CLIPPED_WARNING = (
    "{widget}: fontScaleMode Height fits the font to the box height only; at {px}px the text is wider than"
    " its box and is clipped, as in caQtDM"
)
FONT_FAMILY_WARNING = (
    "{widget}: caQtDM draws this {noun} in the {face} face; {target} names no font family, so it is drawn in the"
    " screen's sans face"
)
FORMAT_STRING_WARNING = "{widget}: formatString {fmt!r} {problem}"
SOURCE_WARNING = "{widget}: QTextBrowser source {source!r} {problem}"

# caQtDM formatType -> IR ``format`` (calineedit.h:124-125).
_FORMAT = {
    "decimal": "decimal",
    "exponential": "exponential",
    "engr_notation": "engineering",
    "compact": "compact",
    "string": "string",
}
# caQtDM formatType -> the ``formatTemplate`` it prints with (calineedit.cpp:411-431); the sexagesimal formats
# set no format, so the value prints with the decimal "%.0f" set at construction.
_TEMPLATE = {
    "truncated": "%lld",
    "enumeric": "%lld",
    "utruncated": "%llu",
    "hexadecimal": "0x%llx",
    "octal": "O%llo",
    "sexagesimal": "%.0f",
    "sexagesimal_hms": "%.0f",
    "sexagesimal_dms": "%.0f",
}
# IR formats whose exponent caQtDM writes in printf's form (``exponentForm: printf``).
_PRINTF_EXPONENT = frozenset({"exponential", "engineering", "compact"})
_MAX_PRECISION = 17
# Colour modes whose authored foreground/background are the colours shown (alarm modes start from them).
_READOUT_STATIC_MODES = frozenset({"Static", "Alarm_Static"})
_LABEL_STATIC_MODES = frozenset({"Static", "Alarm"})
# Properties a later step reads from the CaWidget (visibility, alarm colours): neither carried nor dropped.
_LATER_STEPS = frozenset(
    {
        "colorMode",
        "colMode",
        "alarmHandling",
        "limitsMode",
        "minValue",
        "maxValue",
        "visibility",
        "visibilityCalc",
        "channel",
        "channelB",
        "channelC",
        "channelD",
    }
)
# Properties this module reads, whether or not the read produces a qt prop.
_READ = frozenset({"foreground", "background", "fontScaleMode", "fontSize", "alignment"})


# The element names Qt's rich-text parser knows (QTextHtmlParser elements, qtexthtmlparser.cpp).
_QT_TAGS = frozenset(
    "a address b big blockquote body br caption center cite code dd dfn div dl dt em font h1 h2 h3 h4 h5 h6 head"
    " hr html i img kbd li link meta nobr ol p pre qt s samp small span strong style sub sup table tbody td tfoot"
    " th thead title tr tt u ul var".split()
)
# Tags that only break lines or wrap the document: converting them to plain text drops no formatting.
_STRUCTURE_TAGS = frozenset({"html", "head", "body", "qt", "meta", "title", "style", "p", "br", "div"})
_BLOCK_TAGS = frozenset(
    {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "ul", "ol", "tr", "table", "pre", "center", "hr"}
)
_SKIPPED_TAGS = frozenset({"head", "style", "script", "title"})
_WHITESPACE_RE = re.compile(r"[ \t\r\n\f]+")


class _PlainText(HTMLParser):
    """Collects the text Qt shows for a rich-text string: one line per block, ``<br>`` a line break."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.current = ""
        self.skip = 0
        self.formatted = False  # a tag or a style attribute whose formatting the plain text loses

    def _note(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in _STRUCTURE_TAGS or (tag not in ("head", "style") and any(k == "style" for k, _ in attrs)):
            self.formatted = True

    def _break(self, hard: bool) -> None:
        if hard or self.current.strip():
            self.lines.append(self.current)
            self.current = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._note(tag, attrs)
        if tag in _SKIPPED_TAGS:
            self.skip += 1
        elif tag == "br":
            self._break(hard=True)
        elif tag in _BLOCK_TAGS:
            self._break(hard=False)
            if tag == "li":
                self.current = "\u2022 "

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._note(tag, attrs)
        if tag == "br":
            self._break(hard=True)
        elif tag in _BLOCK_TAGS:
            self._break(hard=False)

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED_TAGS:
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOCK_TAGS:
            self._break(hard=False)

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.current += _WHITESPACE_RE.sub(" ", data)


# --- caLabel rich text as text-label runs -------------------------------------------------------------
# Qt's rich-text tags (QTextHtmlParser, qtexthtmlparser.cpp) whose formatting a run carries.
_BOLD_TAGS = frozenset({"b", "strong", "h1", "h2", "h3", "h4", "h5", "h6", "th"})
_ITALIC_TAGS = frozenset({"i", "em", "cite", "dfn", "var", "address"})
# Tags whose formatting no run carries, by the name the warning gives it.
_UNCARRIED_TAGS = {
    **dict.fromkeys(("s", "del", "strike"), "strikethrough"),
    "sub": "subscript",
    "sup": "superscript",
    "a": "link",
    "img": "image",
    **dict.fromkeys(("table", "tr", "td", "th", "thead", "tbody", "tfoot", "caption"), "table layout"),
    **dict.fromkeys(("ul", "ol", "li", "dl", "dt", "dd"), "list layout"),
    **dict.fromkeys(("big", "small", "h1", "h2", "h3", "h4", "h5", "h6"), "font size"),
    **dict.fromkeys(("code", "tt", "pre", "kbd", "samp"), "monospace font"),
    "blockquote": "indent",
    "hr": "horizontal rule",
}
_VOID_TAGS = frozenset({"br", "img", "hr", "meta", "link"})
# Qt's paragraph margins: 12 px above and below a <p> unless its style says otherwise (QTextHtmlParser Html_p).
_P_MARGIN = 12
_PT_RE = re.compile(r"^(-?\d+(?:\.\d+)?)\s*(pt|px)$")
_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_COLOUR_NAME_RE = re.compile(r"^[a-zA-Z]+$|^rgba?\([\d\s.,%]+\)$")
# Inline-style properties that change nothing at the value Designer writes for them.
_ZERO_STYLES = frozenset(
    {"margin-top", "margin-bottom", "margin-left", "margin-right", "-qt-block-indent", "text-indent"}
)
_IGNORED_STYLES = frozenset({"-qt-paragraph-type", "white-space", "-qt-user-state"})
_RUN_KEYS = ("bold", "italic", "underline", "color", "fontSize")


def _css(style: str | None) -> dict[str, str]:
    found: dict[str, str] = {}
    for part in (style or "").split(";"):
        key, sep, value = part.partition(":")
        if sep and key.strip():
            found[key.strip().lower()] = value.strip().strip("'\"").strip()
    return found


def _colour(value: str) -> str | None:
    value = value.strip()
    if _HEX_RE.match(value):
        digits = value[1:].lower()
        return "#" + ("".join(c * 2 for c in digits) if len(digits) == 3 else digits)
    return value.lower() if _COLOUR_NAME_RE.match(value) else None


def _horizontal(alignment: Any) -> str:
    """The horizontal part of a Qt alignment (a ``Qt::Align...|...`` set or a ``left``/``center`` word)."""
    text = str(alignment or "").lower()
    if "justify" in text:
        return "justify"
    if "hcenter" in text or "aligncenter" in text or text == "center":
        return "center"
    if "right" in text or "trailing" in text:
        return "right"
    return "left"


def _vertical(alignment: Any) -> str | None:
    """Where a QLabel places its text block for a Qt alignment set: ``top`` or ``bottom``, ``None`` for the middle.

    A set with no vertical flag draws at the top: QPainter offsets the text only for AlignVCenter or AlignBottom
    (qpainter.cpp qt_format_text), and QLabel draws with the alignment as set (esimplelabel.cpp ctor)."""
    text = str(alignment or "").lower()
    if "alignbottom" in text:
        return "bottom"
    if "aligntop" in text:
        return "top"
    if "alignvcenter" in text or "aligncenter" in text:
        return None
    return "top"


class _RichRuns(HTMLParser):
    """Collects the runs Qt draws for a rich-text string, line by line as :class:`_PlainText` does."""

    def __init__(self, alignment: str) -> None:
        super().__init__(convert_charrefs=True)
        self.alignment = alignment
        self.lines: list[list[tuple[str, tuple[Any, ...]]]] = []
        self.current: list[tuple[str, tuple[Any, ...]]] = []
        self.stack: list[tuple[str, dict[str, Any]]] = []
        self.skip = 0
        self.uncarried: list[str] = []
        self.paragraphs = 0
        self.bottom = 0  # the bottom margin of the last paragraph

    # Styles -----------------------------------------------------------------------------------------
    def _lost(self, name: str) -> None:
        if name not in self.uncarried:
            self.uncarried.append(name)

    def _style(self) -> tuple[Any, ...]:
        merged: dict[str, Any] = {}
        for _, style in self.stack:
            merged.update(style)
        return tuple(merged.get(key) for key in _RUN_KEYS)

    def _font_size(self, value: str) -> int | None:
        match = _PT_RE.match(value.strip().lower())
        if match is None:
            self._lost("font size")
            return None
        size = float(match.group(1))
        px = round(size * 96 / 72) if match.group(2) == "pt" else round(size)
        return px if px > 0 else None

    def _own(self, tag: str, attrs: dict[str, str | None]) -> dict[str, Any]:
        """The run styles ``tag`` sets for its content, noting what no run carries."""
        own: dict[str, Any] = {}
        if tag in _BOLD_TAGS:
            own["bold"] = True
        if tag in _ITALIC_TAGS:
            own["italic"] = True
        if tag == "u":
            own["underline"] = True
        if tag in _UNCARRIED_TAGS:
            self._lost(_UNCARRIED_TAGS[tag])
        if tag == "font":
            if attrs.get("color") and (colour := _colour(str(attrs["color"]))) is not None:
                own["color"] = colour
            elif attrs.get("color"):
                self._lost("colour")
            if attrs.get("size"):
                self._lost("font size")
            if attrs.get("face"):
                self._lost("font family")
        align = attrs.get("align") or ("center" if tag == "center" else None)
        css = _css(attrs.get("style"))
        if css.get("text-align"):
            align = css["text-align"]
        if align is not None and _horizontal(align) != self.alignment:
            self._lost("paragraph alignment")
        document = tag in ("html", "body", "qt")
        for key, value in css.items():
            low = value.lower()
            if key == "font-weight":
                own["bold"] = low in ("bold", "bolder") or (low.isdigit() and int(low) >= 600)
            elif key == "font-style":
                own["italic"] = low in ("italic", "oblique")
            elif key == "text-decoration":
                words = low.split()
                own["underline"] = "underline" in words
                if "line-through" in words:
                    self._lost("strikethrough")
                if "overline" in words:
                    self._lost("overline")
            elif key == "color":
                colour = _colour(value)
                if colour is None:
                    self._lost("colour")
                else:
                    own["color"] = colour
            elif key == "font-size":
                if (px := self._font_size(value)) is not None:
                    own["fontSize"] = px
            elif key == "font-family":
                if not document:  # the document font is the widget's own, which the label states itself
                    self._lost("font family")
            elif key == "background-color":
                self._lost("background colour")
            elif key == "vertical-align":
                if low in ("sub", "super"):
                    self._lost("subscript" if low == "sub" else "superscript")
                elif low not in ("baseline", "middle"):
                    self._lost("vertical alignment")
            elif key in _ZERO_STYLES:
                if not re.fullmatch(r"-?0+(?:\.0+)?(?:px|pt)?", low):
                    self._lost("indent" if "indent" in key or key == "margin-left" else "paragraph spacing")
            elif key in ("text-align",) or key in _IGNORED_STYLES:
                continue
            else:
                self._lost(key)
        if tag == "p":
            top = _P_MARGIN if "margin-top" not in css else (0 if _zero(css["margin-top"]) else _P_MARGIN)
            bottom = _P_MARGIN if "margin-bottom" not in css else (0 if _zero(css["margin-bottom"]) else _P_MARGIN)
            if self.paragraphs and max(top, self.bottom) > 0:
                self._lost("paragraph spacing")
            self.paragraphs += 1
            self.bottom = bottom
        return own

    # Lines ------------------------------------------------------------------------------------------
    def _break(self, hard: bool) -> None:
        if hard or "".join(text for text, _ in self.current).strip():
            self.lines.append(self.current)
            self.current = []

    def _pop(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                return

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        own = self._own(tag, dict(attrs)) if not self.skip else {}
        if tag in _SKIPPED_TAGS:
            self.skip += 1
            return
        if tag in ("p", "div", "li") and self.stack and self.stack[-1][0] == "p":
            self._pop("p")  # an open paragraph ends where the next block starts
        if tag == "br":
            self._break(hard=True)
        elif tag in _BLOCK_TAGS:
            self._break(hard=False)
        if tag not in _VOID_TAGS:
            self.stack.append((tag, own))
        if tag == "li":
            self.current = [("• ", self._style())]

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if not self.skip:
            self._own(tag, dict(attrs))
        if tag == "br":
            self._break(hard=True)
        elif tag in _BLOCK_TAGS:
            self._break(hard=False)

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED_TAGS:
            self.skip = max(0, self.skip - 1)
            return
        if tag in _BLOCK_TAGS:
            self._break(hard=False)
        self._pop(tag)

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.current.append((_WHITESPACE_RE.sub(" ", data), self._style()))

    def runs(self) -> list[dict[str, Any]]:
        lines = [*self.lines, self.current]
        texts = ["".join(text for text, _ in line).strip() for line in lines]
        while texts and not texts[0]:
            texts.pop(0)
            lines.pop(0)
        while texts and not texts[-1]:
            texts.pop()
            lines.pop()
        runs: list[list[Any]] = []  # [text, style]
        for number, line in enumerate(lines):
            segments = [[text, style] for text, style in line if text]
            while segments and not segments[0][0].lstrip():
                segments.pop(0)
            while segments and not segments[-1][0].rstrip():
                segments.pop()
            if segments:
                segments[0][0] = segments[0][0].lstrip()
                segments[-1][0] = segments[-1][0].rstrip()
            if number:
                runs[-1][0] += "\n"
            for text, style in segments:
                if runs and runs[-1][1] == style:
                    runs[-1][0] += text
                else:
                    runs.append([text, style])
        return [
            {"text": text, **{key: value for key, value in zip(_RUN_KEYS, style) if value is not None}}
            for text, style in runs
        ]


def _zero(value: str) -> bool:
    return re.fullmatch(r"-?0+(?:\.0+)?(?:px|pt)?", value.strip().lower()) is not None


def rich_runs(text: str, alignment: Any = "left") -> tuple[list[dict[str, Any]], list[str]]:
    """The text-label ``runs`` of a Qt rich-text string, and the names of the styles no run carries.

    Lines break as :func:`rich_to_plain` breaks them, so the runs' texts joined are its plain text. A run
    carries bold, italic, underline, colour and font size (pt at 96 DPI) from tags (``<b>``, ``<i>``,
    ``<u>``, ``<font color>``, headings' bold) and inline styles; a field is present only where the rich
    text sets it. ``alignment`` is the label's: a paragraph aligned otherwise is a style no run carries.
    """
    parser = _RichRuns(_horizontal(alignment))
    parser.feed(text)
    parser.close()
    return parser.runs(), parser.uncarried


def is_rich_text(text: str) -> bool:
    """Whether Qt renders ``text`` as rich text in an AutoText label or a loaded text browser source.

    Qt::mightBeRichText (qtextdocument.cpp): after leading white space, ``<!doctype`` is rich; otherwise the
    first ``<`` of the first line (``&lt;`` before it counts as rich) must open a tag Qt's HTML parser knows.
    So ``read by Qt. <br>`` is rich, while a ``<`` on a later line, or ``a < b``, is not.
    """
    start = len(text) - len(text.lstrip())
    if text[start : start + 9].lower() == "<!doctype":
        return True
    first_line = text[start:].split("\n", 1)[0]
    lt = first_line.find("<")
    entity = first_line.find("&lt;")
    if entity != -1 and (lt == -1 or entity < lt):
        return True
    if lt == -1:
        return False
    close = text.find(">", start + lt)
    if close == -1:
        return False
    tag = ""
    body = text[start + lt + 1 : close]
    for i, ch in enumerate(body):
        if ch.isalnum():
            tag += ch
        elif tag and ch.isspace():
            break
        elif tag and ch == "/" and i + 1 == len(body):
            break
        elif not ch.isspace() and (tag or ch != "!"):
            return False
    return tag.lower() in _QT_TAGS


def rich_to_plain(text: str) -> str:
    return _rich_to_plain(text)[0]


def _rich_to_plain(text: str) -> tuple[str, bool]:
    """The plain text of a Qt rich-text string: block elements and ``<br>`` become line breaks.

    An empty paragraph (``<p><br /></p>``, Designer's blank line) is kept as an empty line; whitespace runs
    inside a line collapse to one space; list items get a bullet; ``<head>``/``<style>`` content is dropped;
    entities are decoded. Leading and trailing empty lines are removed. The flag says whether formatting (a
    tag beyond paragraphs and line breaks, or a style attribute) was dropped.
    """
    parser = _PlainText()
    parser.feed(text)
    parser.close()
    lines = [line.strip() for line in [*parser.lines, parser.current]]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines), parser.formatted


def _displayed_text(raw: str, widget_name: str, text_format: Any, warnings: list[str]) -> str:
    """``raw`` as the label shows it: rich text made plain (with a warning) unless textFormat is PlainText."""
    fmt = str(text_format).split("::")[-1].strip() if text_format is not None else "AutoText"
    if fmt == "PlainText" or (fmt != "RichText" and not is_rich_text(raw)):
        return raw
    plain, formatted = _rich_to_plain(raw)
    if formatted:
        warnings.append(RICH_TEXT_WARNING.format(widget=widget_name))
    return plain


def _mode(widget: CaWidget, default: str) -> str:
    value = widget.props.get("colorMode", widget.props.get("colMode"))
    return str(value).split("::")[-1].strip() if value is not None else default


def _colours(widget: CaWidget, qt_props: dict[str, Any], static_modes: frozenset[str], default: str) -> None:
    if _mode(widget, default) not in static_modes:
        return
    for prop, key in (("foreground", "foregroundColor"), ("background", "backgroundColor")):
        if widget.props.get(prop) is not None:
            qt_props[key] = widget.props[prop]


def _font(
    widget: CaWidget,
    qt_props: dict[str, Any],
    text: str | None,
    warnings: list[str],
    *,
    swap: bool = False,
    mono: bool = False,
    known: bool = True,
) -> None:
    """Fit the font; ``known`` is False when ``text`` is a stand-in for a channel value (no Height warning)."""
    px = None
    if widget.geometry is not None:
        _, _, w, h = widget.geometry
        if swap:  # turned text: its run is the box height, its line the box width
            w, h = h, w
        box_h = h
        mode = widget.props.get("fontScaleMode")
        px, clipped = font_fit(mode, w, h, text, mono=mono)
        name = widget.label
        # Judged as the viewer draws it: the font as emitted, no fit, the viewer's own face; a static
        # text warns only where its glyphs are really cut, a channel value (a stand-in) only conditionally.
        cut = known and bool(text) and px is not None and viewer_cuts(str(text).split("\n"), w, box_h, px)
        if clipped and not known:
            if fits_width(mode):
                warnings.append(
                    READOUT_FLOOR_WARNING.format(widget=name, start=FLOOR_FONT_PX, floor=FITTED_VALUE_FLOOR_PX)
                )
            else:
                warnings.append(READOUT_HEIGHT_FLOOR_WARNING.format(widget=name, floor=FLOOR_FONT_PX))
        elif clipped and cut:
            warnings.append(CLIPPED_WARNING.format(widget=name, floor=FLOOR_FONT_PX))
        elif cut and str(mode).split("::")[-1].strip() == "Height":
            warnings.append(HEIGHT_CLIPPED_WARNING.format(widget=name, px=px))
    if px is None:
        px = widget.props.get("fontSize")
    if px is not None:
        qt_props["fontSize"] = px


def _macro_text(raw: str, widget: CaWidget, ctx: Context, warnings: list[str]) -> str:
    """caQtDM's macro handling of displayed text (frame-unresolved text is left as the pre-pass wrote it).

    The enclosing caFrame's map is the static macro values a regex macro is applied to. The file macros
    (``$(CAQTDM_INTERNAL_UIFILENAME)`` and its kin) are screen macros the viewer fills from
    ``metadata.source.sourceFile``, so the same text shows in the screen and wherever it is embedded.
    """
    if raw in ctx.frame_unresolved:
        return raw
    values = ctx.frame_macros.get(id(widget)) or None
    text, found = normalize_label_text(raw, values=values)
    for message in found:
        if message not in warnings:
            warnings.append(message)
    return text


def _static_text(widget: CaWidget, ctx: Context, warnings: list[str], *, rich_warning: bool = True) -> str:
    """The displayed text; ``rich_warning`` False leaves the dropped-formatting warning to the caller."""
    raw = str(widget.props.get("text", ""))
    found: list[str] = []
    shown = _displayed_text(raw, widget.label, widget.props.get("textFormat"), found)
    warnings.extend(found if rich_warning else [])
    if raw in ctx.frame_unresolved:
        return shown
    return _macro_text(shown, widget, ctx, warnings)


def _readout_sample(qt_props: dict[str, Any]) -> str:
    """A stand-in value whose width the font is fitted to: caQtDM fits the real value at run time.

    Two integer digits, then the decimals of a User precision (two when the channel's precision
    applies), an exponent for the exponential and engineering formats, four hex digits for hexadecimal, and
    four characters of units when they are shown.
    """
    fmt = qt_props.get("displayFormat", "decimal")
    template = qt_props.get("caFormatTemplate")
    if template is not None:
        sample = _template_sample(template)
    else:
        decimals = qt_props.get("precision", 2) if qt_props.get("precisionFromPV") is False else 2
        sample = "00" + ("." + "0" * decimals if decimals else "")
        if fmt in ("exponential", "engineering"):
            sample += "e+00"
    if qt_props.get("showUnits"):
        sample += " 000"
    return sample


# One conversion a ``formatTemplate`` takes (Screen IR pv-label formatTemplate), and ``%%``.
_TEMPLATE_RE = re.compile(r"%[-+ 0#]*[0-9]*(?:\.[0-9]+)?(?:hh|h|l|ll)?[diuoxXeEfgG]")
_LENGTH_RE = re.compile(r"(%[-+ 0#]*[0-9]*(?:\.[0-9]+)?)(?:hh|h|ll|l)([diuoxXeEfgG])")


def _is_template(fmt: str) -> bool:
    """Whether ``fmt`` holds exactly one conversion the template accepts, besides ``%%`` literals."""
    rest = fmt.replace("%%", "")
    return rest.count("%") == 1 and _TEMPLATE_RE.search(rest) is not None


def _template_sample(template: str) -> str:
    """The template printed with a stand-in value: 99 (65535 for hex and octal digits), as a float for a float
    conversion."""
    plain = _LENGTH_RE.sub(r"\1\2", template)
    match = _TEMPLATE_RE.search(plain.replace("%%", "  "))
    conv = match.group(0)[-1] if match else "f"
    value: float | int = 65535 if conv in "xXo" else 99 if conv in "diu" else 99.0
    try:
        return plain % value
    except (TypeError, ValueError):
        return "00.00"


_MONO_FAMILY_RE = re.compile(r"mono|typewriter|courier|fixed|console", re.IGNORECASE)
# Faces the viewer draws a converted screen's text in (its screen face and the faces metric-compatible with it).
_SCREEN_FACE_RE = re.compile(r"^\s*(liberation sans|arial|helvetica)\s*$", re.IGNORECASE)


def _ui_family(widget: CaWidget) -> str | None:
    family = widget.element.find("property[@name='font']/font/family") if widget.element is not None else None
    text = (family.text or "").strip() if family is not None else ""
    return text or None


def font_family_warning(
    widget: CaWidget, warnings: list[str], *, target: str = "pv-label", noun: str = "readout"
) -> None:
    """Warn that a face the ``.ui`` names is lost: a monospace face is carried as ``fontFace: fixed-width`` and the
    screen face is the viewer's own, so only a named proportional face (Utopia) warns. caTextEntry is a caLineEdit
    (catextentry.h:38) and takes its face (calineedit.cpp:54-66), so it uses this too, with ``target="pv-text-input"``
    and ``noun="entry"``."""
    family = _ui_family(widget)
    if family is None or _MONO_FAMILY_RE.search(family) or _SCREEN_FACE_RE.match(family):
        return
    warnings.append(FONT_FAMILY_WARNING.format(widget=widget.label, noun=noun, face=family, target=target))


def _monospace(widget: CaWidget) -> bool:
    """Whether a readout draws in a monospace face: its own (calineedit.cpp:54-66), unless the ``.ui`` font names
    a family that is not monospace."""
    family = _ui_family(widget)
    return family is None or bool(_MONO_FAMILY_RE.search(family))


def _dropped(widget: CaWidget, read: frozenset[str] | set[str]) -> list[str]:
    return [name for name in widget.props if name not in read and name not in _LATER_STEPS]


def _readout_format(widget: CaWidget, qt_props: dict[str, Any], warnings: list[str], dropped: set[str]) -> None:
    raw = widget.props.get("formatType")
    fmt = str(raw).split("::")[-1].strip() if raw is not None else "decimal"
    if fmt in _TEMPLATE:
        qt_props["caFormatTemplate"] = _TEMPLATE[fmt]
    elif fmt == "user_defined_format":
        _format_string(widget, qt_props, warnings, dropped)
    elif fmt in _FORMAT:
        if raw is not None:
            qt_props["displayFormat"] = _FORMAT[fmt]
    else:
        warnings.append(FORMAT_WARNING.format(widget=widget.name, format=fmt))
        dropped.add("formatType")
    if fmt in _TEMPLATE or fmt == "user_defined_format":
        # The printf format is the whole of what caQtDM prints: its precision is never read (calineedit.cpp:411-435).
        if widget.props.get("precision") is not None:
            dropped.add("precision")
        return
    mode = str(widget.props.get("precisionMode", "Channel")).split("::")[-1].strip()
    # caQtDM's precision defaults to 0 (calineedit.cpp ctor setPrecision(0), calinedraw.cpp m_Precision = 0),
    # and Designer omits a default value, so precisionMode User with no precision shows no decimals.
    precision = widget.props.get("precision", 0)
    if mode == "User" and isinstance(precision, (int, float)) and not isinstance(precision, bool):
        precision = int(precision)
        if precision < 0 and fmt == "decimal" and qt_props.get("displayFormat", "decimal") == "decimal":
            qt_props["displayFormat"] = "exponential"
        qt_props["precision"] = min(abs(precision), _MAX_PRECISION)
        qt_props["precisionFromPV"] = False
    elif widget.props.get("precision") is not None:
        dropped.add("precision")
    if qt_props.get("displayFormat") in _PRINTF_EXPONENT:
        qt_props["caExponentForm"] = "printf"


def _format_string(widget: CaWidget, qt_props: dict[str, Any], warnings: list[str], dropped: set[str]) -> None:
    """formatType user_defined_format: the printf ``formatString`` is the ``formatTemplate``, text around the
    conversion included (calineedit.cpp:432-435, 546-561), when it holds exactly one conversion the template takes.
    Any other string is dropped with a warning, and the value shows in the default format."""
    raw = widget.props.get("formatString")
    fmt = str(raw) if raw is not None else ""
    if _is_template(fmt):
        qt_props["caFormatTemplate"] = fmt
        return
    warnings.append(
        FORMAT_STRING_WARNING.format(
            widget=widget.label, fmt=fmt, problem="has no IR format; the value shows in the default format"
        )
    )
    dropped.add("formatString")


# The outline colour a readout draws when the .ui sets no frameColor: caLineEdit and caLineDraw black
# (calineedit.cpp:87, calinedraw.cpp:68), caMultiLineString Qt::gray (camultilinestring.cpp:73).
_FRAME_DEFAULT_COLOURS = {"caLineEdit": "#000000", "caLineDraw": "#000000", "caMultiLineString": "#a0a0a4"}


def _outline(widget: CaWidget, qt_props: dict[str, Any]) -> None:
    """The resting outline: a readout's ``framePresent`` with its ``frameLineWidth`` in ``frameColor``
    (calineedit.cpp:170-177; caLineEdit draws it outset), a caLabel/caLabelVertical ``borderWidth`` in
    ``borderColor`` (calabel.cpp:71, drawn unless the colour mode is Default; calabelvertical.cpp:138-140)."""
    if widget.cls in ("caLabel", "caLabelVertical"):
        width = widget.props.get("borderWidth", 0)
        if not (isinstance(width, int) and width > 0 and _mode(widget, "Static") != "Default"):
            return
        colour = widget.props.get("borderColor", "#000000")
    else:
        width = widget.props.get("frameLineWidth", 0)
        if widget.props.get("framePresent") is not True or not (isinstance(width, int) and width > 0):
            return
        colour = widget.props.get("frameColor", _FRAME_DEFAULT_COLOURS[widget.cls])
        if widget.cls == "caLineEdit":
            qt_props["caOutlineStyle"] = "outset"
    qt_props["caOutlineWidth"] = width
    qt_props["caOutlineColor"] = colour


# caQtDM's default limits (calineedit.cpp ctor setMinValue(0.0)/setMaxValue(0.0); calinedraw.cpp:82-83).
_DEFAULT_LIMITS = {"minValue": 0.0, "maxValue": 0.0}
# The colours a readout draws in its Static and Alarm_Static modes when the .ui sets none (Designer omits a
# default): caLineEdit and caMultiLineString thisBackColor Qt::gray, thisForeColor black (calineedit.cpp:81-82,
# camultilinestring.cpp:69-70); caLineDraw m_BackColor QColor(255,255,255,0), transparent, m_ForeColor black
# (calinedraw.cpp:64-65).
_STATIC_DEFAULT_COLOURS = {
    "caLineEdit": {"foreground": "#000000", "background": "#a0a0a4"},
    "caMultiLineString": {"foreground": "#000000", "background": "#a0a0a4"},
    "caLineDraw": {"foreground": "#000000", "background": "#ffffff00"},
}
# A stand-in for a caMultiLineString's content (a string or char waveform, unknown at design time): two lines.
MULTILINE_SAMPLE = "0" * 12 + "\n" + "0" * 12


def _lower_readout(widget: CaWidget, ctx: Context) -> SourceNode:
    warnings: list[str] = []
    qt_props: dict[str, Any] = {}
    not_carried: set[str] = set()
    text = widget.props.get("channel", "")
    has_channel = isinstance(text, str) and bool(text.strip())
    if has_channel:
        qt_props["channel"] = ctx.channel(text, warnings)
    elif isinstance(widget.props.get("text"), str) and widget.props["text"].strip():
        # A caLineEdit without a channel shows its own text (calineedit.cpp setTextLine).
        qt_props["text"] = _macro_text(widget.props["text"], widget, ctx, warnings)
    if _mode(widget, "Default").startswith("Alarm"):
        # The user-limit alarm reads both limits; caQtDM's default for one Designer omits is 0.
        for key, value in _DEFAULT_LIMITS.items():
            widget.props.setdefault(key, value)
    if widget.cls == "caMultiLineString":
        qt_props["displayFormat"] = "string"
    else:
        _readout_format(widget, qt_props, warnings, not_carried)
        # A string array shows its first string only (caLineEdit, caqtdm_lib.cpp:6005-6009; caLineDraw,
        # calinedraw.cpp:1079-1082); caMultiLineString shows each on its own line, the spec default.
        qt_props["caArrayText"] = "first"
    # The IR always says whether the units show, so no viewer default decides it: caLineEdit and caLineDraw
    # show them only when the .ui sets unitsEnabled (calineedit.cpp:79, calinedraw.cpp:76 default false);
    # caMultiLineString has no units property and never shows them.
    qt_props["showUnits"] = widget.cls != "caMultiLineString" and bool(widget.props.get("unitsEnabled", False))
    if widget.props.get("alignment") is not None:
        qt_props["alignment"] = widget.props["alignment"]
    elif widget.cls == "caLineDraw":
        qt_props["alignment"] = "Qt::AlignCenter"  # calinedraw.cpp:74 m_Alignment = Center
    if _mode(widget, "Default") in _READOUT_STATIC_MODES:
        for key, colour in _STATIC_DEFAULT_COLOURS[widget.cls].items():
            widget.props.setdefault(key, colour)
    _colours(widget, qt_props, _READOUT_STATIC_MODES, "Default")
    direction = str(widget.props.get("direction", "Horizontal")).split("::")[-1].strip()
    known = False
    if widget.cls == "caMultiLineString":
        sample = MULTILINE_SAMPLE
    elif "text" in qt_props:
        sample, known = qt_props["text"], True
    else:
        sample = _readout_sample(qt_props)
    mono = _monospace(widget)
    turned = direction in ("Up", "Down")
    _font(widget, qt_props, sample, warnings, swap=turned, mono=mono, known=known)
    if fits_width(widget.props.get("fontScaleMode")):
        qt_props["caFitText"] = True  # The viewer shrinks the shown text until it fits, as caQtDM does
    if mono:
        qt_props["caFontFace"] = "fixed-width"
    font_family_warning(widget, warnings)
    if widget.cls == "caMultiLineString":
        qt_props["caVerticalAlign"] = "top"  # a QPlainTextEdit draws from the top (camultilinestring.h:33)
    if turned:
        qt_props["caTextDirection"] = direction.lower()
    _outline(widget, qt_props)
    read = (
        _READ
        | {"formatType", "formatString", "precision", "precisionMode", "unitsEnabled", "direction", "text"}
        | {"framePresent", "frameColor", "frameLineWidth"}
    ) - not_carried
    return SourceNode(
        qt_class="PyDMLabel",
        registry_id="pv-label",
        qt_props=qt_props,
        geometry=widget.geometry or (0, 0, 0, 0),
        raw_class=widget.cls,
        warnings=warnings,
        dropped_props=_dropped(widget, read),
    )


def _label_runs(widget: CaWidget, ctx: Context, alignment: Any, warnings: list[str]) -> list[dict[str, Any]] | None:
    """A caLabel's rich text as ``runs`` (ESimpleLabel is a QLabel, AutoText), or None for plain text or runs with
    no formatting; styles no run carries are warned by name. Displayed-text macros apply to each run's text."""
    raw = str(widget.props.get("text", ""))
    fmt = widget.props.get("textFormat")
    fmt = str(fmt).split("::")[-1].strip() if fmt is not None else "AutoText"
    if fmt == "PlainText" or (fmt != "RichText" and not is_rich_text(raw)):
        return None
    runs, uncarried = rich_runs(raw, alignment)
    if uncarried:
        warnings.append(RUNS_STYLE_WARNING.format(widget=widget.label, styles=", ".join(uncarried)))
    if not any(len(run) > 1 for run in runs):
        return None
    if raw not in ctx.frame_unresolved:
        for run in runs:
            run["text"] = _macro_text(run["text"], widget, ctx, warnings)
    return runs


def _lower_label(widget: CaWidget, ctx: Context) -> SourceNode:
    warnings: list[str] = []
    # Both classes centre their text by default (esimplelabel.cpp ctor; calabelvertical.cpp:42 setAlignment(Center)).
    alignment = widget.props.get("alignment", "Qt::AlignCenter")
    runs = _label_runs(widget, ctx, alignment, warnings)
    if runs is None:
        # Any formatting the plain text loses was warned by name (RUNS_STYLE_WARNING), not as RICH_TEXT_WARNING.
        text = _static_text(widget, ctx, warnings, rich_warning=False)
    else:
        text = "".join(run["text"] for run in runs)
    qt_props: dict[str, Any] = {"text": text}
    if runs is not None:
        qt_props["caRuns"] = runs
    qt_props["alignment"] = alignment
    if widget.cls == "caLabel":
        # caLabelVertical's alignment is its own left/center/right enum (calabelvertical.cpp:42).
        vertical_align = _vertical(alignment)
        if vertical_align is not None:
            qt_props["verticalAlign"] = vertical_align
    if _mode(widget, "Static") in _LABEL_STATIC_MODES:
        # In its static modes the label's own sheet draws thisForeColor, black unless the .ui names one
        # (calabel.cpp:38, calabelvertical.cpp:35).
        widget.props.setdefault("foreground", "#000000")
    _colours(widget, qt_props, _LABEL_STATIC_MODES, "Static")
    vertical = widget.cls == "caLabelVertical"
    _font(widget, qt_props, text, warnings, swap=vertical)
    if vertical:
        # caLabelVertical reads top to bottom unless told otherwise (calabelvertical.cpp:41 setDirection(Down)).
        qt_props["caTextDirection"] = str(widget.props.get("direction", "Down")).split("::")[-1].strip().lower()
    _outline(widget, qt_props)
    read = _READ | {"text", "direction", "textFormat", "borderWidth", "borderColor"}
    return SourceNode(
        qt_class="QLabel",
        registry_id="text-label",
        qt_props=qt_props,
        geometry=widget.geometry or (0, 0, 0, 0),
        raw_class=widget.cls,
        warnings=warnings,
        dropped_props=_dropped(widget, read),
    )


# Plain Qt text classes and the prop their content is read from, in order.
_QT_TEXT_PROPS = {
    "QLabel": ("text",),
    "QTextEdit": ("html", "plainText"),
    "QTextBrowser": ("html", "plainText"),
    "QLineEdit": ("text",),
}
QT_TEXT_CLASSES: frozenset[str] = frozenset(_QT_TEXT_PROPS)
"""The plain Qt classes this module lowers (not caQtDM classes: they never mark a file as caQtDM)."""
# Classes that wrap their text at the box width (QTextEdit lineWrapMode WidgetWidth).
_WRAPPING = frozenset({"QTextEdit", "QTextBrowser"})
# QTextDocument's default documentMargin, the inset of a QTextEdit's text from its viewport (Qt 5/6: 4 px).
_DOCUMENT_MARGIN = 4
# Classes drawn on Qt's white Base palette colour.
_EDIT_CLASSES = frozenset({"QTextEdit", "QTextBrowser", "QLineEdit"})


def _lower_qt_text(widget: CaWidget, ctx: Context) -> SourceNode:
    """A plain Qt text widget: the ``.ui`` front-end's node, given its text and a fitted font."""
    (node,) = widget_to_source(widget.element)
    props = node.qt_props
    name = widget.label
    if widget.geometry is not None and node.geometry != widget.geometry:
        # The CaWidget's geometry is the orchestrator's (a layout placement may have set it).
        node.geometry = widget.geometry
        node.warnings = [w for w in node.warnings if "has no geometry rect" not in w]
    if widget.cls == "QLabel" and widget.element.find("property[@name='pixmap']") is not None:
        return node
    raw = ""
    for key in _QT_TEXT_PROPS[widget.cls]:
        value = widget.props.get(key) if widget.cls == "QTextBrowser" else props.get(key)
        if isinstance(value, str) and value:
            raw = value
            break
    for key in _QT_TEXT_PROPS[widget.cls]:
        if key != "text":
            props.pop(key, None)
    if widget.cls == "QLabel":
        shown = _displayed_text(raw, name, props.get("textFormat"), node.warnings)
        props.pop("textFormat", None)
    elif widget.cls == "QLineEdit":
        shown = raw
        if id(widget) not in getattr(ctx, "macro_senders", {}):
            node.warnings.append(LINE_EDIT_WARNING.format(widget=name))
    else:  # QTextEdit/QTextBrowser: AutoText content
        shown = _displayed_text(raw, name, None, node.warnings)
    if widget.cls == "QTextBrowser" and not raw:
        raw = _browser_source(widget, ctx, node.warnings)
        shown = _displayed_text(raw, name, None, node.warnings) if raw else ""
    if widget.cls == "QTextBrowser" and raw not in ctx.frame_unresolved:
        shown = _macro_text(shown, widget, ctx, node.warnings)
    props["text"] = shown
    if widget.cls in _EDIT_CLASSES:
        props.setdefault("backgroundColor", "#ffffff")
    if widget.cls in _WRAPPING:
        # A QTextEdit / QTextBrowser lays its document out 4 px inside the frame (QTextDocument documentMargin).
        props["caPadding"] = _DOCUMENT_MARGIN
    _qt_font(widget, node, shown)
    address = getattr(ctx, "macro_senders", {}).get(id(widget)) if widget.cls == "QLineEdit" else None
    if address is not None:
        return _macro_line_edit(widget, node, address, ctx)
    return node


# The text-label props a line edit wired to a macro chooser keeps as a pv-text-input.
_TEXT_INPUT_KEYS = ("foregroundColor", "backgroundColor", "fontSize", "fontWeight", "fontStyle", "caFontFace")


def _macro_line_edit(widget: CaWidget, node: SourceNode, address: str, ctx: Context) -> SourceNode:
    """A QLineEdit wired to a caReplaceMacro: a text input writing its local channel.

    Recorded in ``ctx.writers`` so the guards make it read-only where caQtDM would hide or disable it.
    """
    ctx.writers[id(widget)] = address
    qt_props = {key: node.qt_props[key] for key in _TEXT_INPUT_KEYS if key in node.qt_props}
    qt_props.update(channel=address, writeOnPress=True)
    return SourceNode(
        qt_class="PyDMLineEdit",
        registry_id="pv-text-input",
        qt_props=qt_props,
        geometry=node.geometry,
        raw_class=widget.cls,
        warnings=node.warnings,
        dropped_props=list(node.dropped_props),
    )


def _browser_source(widget: CaWidget, ctx: Context, warnings: list[str]) -> str:
    """The text of a QTextBrowser's ``source`` file, read from beside the ``.ui`` file.

    Qt loads the URL into the browser. The file is looked up only in the display's directory, by its
    relative path or, for an absolute path (often a site path such as AFS), by its file name; a file found
    that way is warned about, and a missing file is warned about and leaves the box empty.
    """
    element = widget.element.find("property[@name='source']/url/string")
    source = (element.text or "").strip() if element is not None else ""
    if not source:
        return ""
    name = widget.label
    path_text = re.sub(r"^file://", "", source)
    source_dir = getattr(ctx, "source_dir", None)
    relative = Path(path_text)
    candidate = None
    if source_dir is not None:
        candidate = Path(source_dir) / (relative.name if relative.is_absolute() else relative)
    if candidate is None or not candidate.is_file():
        warnings.append(
            SOURCE_WARNING.format(
                widget=name, source=source, problem="is not found beside the display; the box is empty"
            )
        )
        return ""
    if relative.is_absolute():
        warnings.append(
            SOURCE_WARNING.format(
                widget=name, source=source, problem=f"is read from {candidate.name} beside the display"
            )
        )
    return candidate.read_text(encoding="utf-8", errors="replace")


def _qt_font(widget: CaWidget, node: SourceNode, shown: str) -> None:
    """A plain Qt widget's font: the Designer font, else Qt's one default font; never scaled to the box.

    Qt draws a QLabel, QTextEdit, ... in its font whatever the box (only caQtDM classes scale), so every such
    widget without a Designer font gets the same :data:`QT_DEFAULT_FONT_PX`. Wrapping widgets break the text
    at the box width; text that still overflows is warned about (Qt clips a label, a text edit scrolls).
    """
    explicit = node.qt_props.get("fontSize")
    px = explicit if isinstance(explicit, int) else QT_DEFAULT_FONT_PX
    node.qt_props["fontSize"] = px
    if widget.geometry is None or not shown:
        return
    _, _, w, h = widget.geometry
    wrap = widget.cls in _WRAPPING or (widget.cls == "QLabel" and node.qt_props.get("wordWrap") is True)
    lines, overflow = plain_text_layout(shown, w, h, px, wrap=wrap)
    if wrap:
        node.qt_props["text"] = "\n".join(lines)
    if overflow:
        how = "caQtDM scrolls it; here it is clipped" if widget.cls in _WRAPPING else "it is clipped, as in Qt"
        node.warnings.append(QT_CLIPPED_WARNING.format(widget=widget.label, px=px, how=how))


LOWERERS: dict[str, Callable[[CaWidget, Context], SourceNode | None]] = {
    "caLineEdit": _lower_readout,
    "caLineDraw": _lower_readout,
    "caMultiLineString": _lower_readout,
    "caLabel": _lower_label,
    "caLabelVertical": _lower_label,
    "QLabel": _lower_qt_text,
    "QTextEdit": _lower_qt_text,
    "QTextBrowser": _lower_qt_text,
    "QLineEdit": _lower_qt_text,
}
