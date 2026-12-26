"""Lowerers for caQtDM navigation and command widgets: caRelatedDisplay, caShellCommand, caScriptButton.

caRelatedDisplay (carowcolmenu.h:42-65, carelateddisplay.h:38-41, lib:7635-7703):

- ``labels``, ``files`` and ``args`` are split on ``;``; one that the .ui does not set keeps caRowColMenu's
  constructor value "1;2" (carowcolmenu.cpp:39-42). There are as many entries as the shortest
  list, at most 16 (carowcolmenu.cpp:87-92, carowcolmenu.h:65).
- ``removeParent`` is split the same way; an entry whose item contains ``true`` replaces the current window,
  any other opens a new one.
- Each file name loses its extension, whatever it is, and becomes a converted screen name; a name that was
  ``.adl`` or ``.edl`` warns that the sub-screen itself is not converted, and a name the Phoebus
  screen-reference check refuses drops its entry with a warning. A ``.prc`` file keeps its name: caQtDM
  opens it as itself (fileopenwindow.cpp:1237, caqtdm_lib.cpp:657), so the entry opens the screen
  ``<stem>.prc.screen.json`` the converter builds from it, never its stem's ``.ui``
  conversion. ``args`` (``A=1,B=2``) are the macros of their entry.
- No entry (an empty ``files``, or every file refused) is an inert ``related-display-button`` with no
  file, which the viewer draws with the related-display icon as caQtDM draws its pixmap.
- Menu stacking: one entry is a ``related-display-button`` showing the ``label``; several are a
  ``regular-button`` with one ``open_display`` action per entry, shown as a menu. Row/Column/RowColumn
  stacking: one entry is a ``related-display-button`` captioned ``labels[0]``; several are a ``group`` of
  one ``related-display-button`` per entry, captioned ``labels[i]``, in caRowColMenu's grid
  (carowcolmenu.cpp:159-176, spacing 2). ``displayPosition`` is dropped.
- ``stackingMode=Hidden`` is an invisible, clickable area that opens the first entry only: a transparent
  ``regular-button`` without a label holding that one entry.
- ``stackingMode`` defaults to Row (carowcolmenu.cpp:76). In Menu or Hidden stacking caRowColMenu draws the
  related-display pixmap before the label unless the label starts with "-" (removed; no pixmap), and alone on
  an empty label (carowcolmenu.cpp:255-310). A Menu ``related-display-button`` states it as ``showIcon``
  (true unless the label started with "-"), its label fitted to the width the icon leaves
  (:data:`ICON_RESERVE_PX`); a menu of several entries is a ``regular-button``, which states it as its
  ``icon``, :data:`MENU_ICON`, shipped in the converter's package data and written beside the screen as the
  caMimeDisplay icon is, its label fitted the same way.

caShellCommand / caScriptButton (cashellcommand.h:32, cascriptbutton.h:42-62,
lib:8045-8085, 8180-8279) become a ``shell-command-button``. A caShellCommand entry runs
``files[i] + " " + args[i]``; a caScriptButton runs ``scriptCommand`` plus ``"scriptParameter"``. The first
command is carried, the others caQtDM offers are named in a warning, and every node warns that the web
runtime runs no commands. A command the .ui lists but caQtDM never offers (a shorter ``labels``/``args``,
an ``args`` set to "" being one item, or Hidden stacking: carowcolmenu.cpp:87-94, caqtdm_lib.cpp:8180-8220)
is named in :data:`SHORT_LIST_WARNING`, which claims no loss (tests.ui caShellCommand_0). The program of the carried
command must pass the Phoebus file-reference check, else it is dropped with a warning.
caShellCommand is a caRowColMenu (same list defaults) that stacks as Menu by default (cashellcommand.cpp:31);
the same pixmap rule is carried as ``showIcon`` (a spec prop of shell-command-button), and in Menu or Hidden
stacking the face is the ``label`` alone, never ``labels[0]``. A label beside the icon is fitted
to the width the icon leaves (:data:`ICON_RESERVE_PX`).

Fonts: :func:`fitted_font_px` with the ``fontScaleMode`` (missing means WidthAndHeight) and the label text.
Colours: :func:`~pydmconverter.caqtdm.widgets.buttons.button_colours` gives the ``.ui``
``foreground``/``background`` or caQtDM's class default, carried on every target (``regular-button``,
``related-display-button``, ``shell-command-button``) except the invisible Hidden button. The last two
take them under caQtDM-only Qt keys (:data:`BUTTON_COLOUR_KEYS`), so an EDM or PyDM widget's own
``foregroundColor``/``backgroundColor`` never reaches them and their output is unchanged.

caScriptButton (cascriptbutton.cpp:28-60): a button captioned ``Action`` unless ``label`` is set, beside a
"display output" checkbox (``checkBoxVisible``, default true; checked when ``scriptDisplay`` is Visible or
CloseOnExit0). The caption is carried; the checkbox has no place on ``shell-command-button`` and warns.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from pydmconverter.bob.actions import display_macros
from pydmconverter.bob.gates import FILE_REFERENCE_WARNING, file_reference, screen_file
from pydmconverter.caqtdm.fonts import FUSION_BUTTON_INSET, contents_box, fitted_font_px, set_font_size
from pydmconverter.caqtdm.macros import parse_macro_definitions, static_text
from pydmconverter.caqtdm.passes import opened_file
from pydmconverter.caqtdm.widgets.buttons import button_colours
from pydmconverter.ir.source import SourceNode

if TYPE_CHECKING:
    from pydmconverter.caqtdm.ir_adapter import Context
    from pydmconverter.caqtdm.parser import CaWidget

__all__ = [
    "BUTTON_COLOUR_KEYS",
    "DEFAULT_FILES_WARNING",
    "ICON_RESERVE_PX",
    "ROW_COL_DEFAULT",
    "MENU_ICON",
    "COMMAND_WARNING",
    "SCRIPT_CHECKBOX_WARNING",
    "SCRIPT_DEFAULT_LABEL",
    "EXTRA_COMMANDS_WARNING",
    "SHORT_LIST_WARNING",
    "LOWERERS",
    "MAX_ENTRIES",
    "NO_COMMAND_WARNING",
    "NO_FILE_WARNING",
    "UNCONVERTED_SUBSCREEN_WARNING",
]

COMMAND_WARNING = "{widget}: shell command carried; the web runtime does not run shell commands"
EXTRA_COMMANDS_WARNING = "{widget}: only the first command is carried; not carried: {commands}"
#: Commands the .ui lists that caQtDM itself never offers (tests.ui caShellCommand_0), because a
#: shorter list or Hidden stacking limits the entries (carowcolmenu.cpp:87-94, caqtdm_lib.cpp:8180-8220).
SHORT_LIST_WARNING = (
    "{widget}: caQtDM offers {offered} of the {listed} commands, as {why}; neither caQtDM nor this button runs "
    "{commands}"
)
NO_COMMAND_WARNING = "{widget}: no command to carry"
NO_FILE_WARNING = "{widget}: caRelatedDisplay has no file to open"
DEFAULT_FILES_WARNING = (
    "{widget}: no files are set, so caQtDM keeps its default entries: buttons '1' and '2' that open the files "
    "'1' and '2'"
)
SCRIPT_CHECKBOX_WARNING = (
    "{widget}: the 'display output' checkbox beside the button ({state}) is not drawn; the "
    "shell-command-button target has no such part"
)
#: The caQtDM-only Qt keys the related-display-button and shell-command-button registry entries map to
#: their ``foregroundColor``/``backgroundColor`` IR props.
BUTTON_COLOUR_KEYS = {"foregroundColor": "caButtonForeground", "backgroundColor": "caButtonBackground"}


def _keyed_colours(widget: CaWidget) -> dict[str, str]:
    return {BUTTON_COLOUR_KEYS[key]: value for key, value in button_colours(widget).items()}


#: caScriptButton's caption when the .ui sets no label (cascriptbutton.cpp:37).
SCRIPT_DEFAULT_LABEL = "Action"
#: The related-display icon a Menu regular-button states as its ``icon`` (carowcolmenu.cpp:255-310): the
#: runtime's related-display-button glyph, shipped in the package data (``caqtdm/data``) and written beside
#: the screen by ``react.copy_image_assets``.
MENU_ICON = "related-display-icon.svg"
UNCONVERTED_SUBSCREEN_WARNING = (
    "{widget}: related display file {file!r} is a {kind} file; the sub-screen itself is not converted"
)

#: The room the viewer's launcher icon takes before a label ("execute image" was clipped).
ICON_RESERVE_PX = 20

#: caRowColMenu's outset sheet borders, which :func:`sheet_border` gives and its buttons fit their labels inside
#: (no padding; epushbutton.cpp:89-98): a Row/Column push button and a Menu button of several entries 2 px
#: (carowcolmenu.cpp:320-333, 381-390), a Menu button of one entry ``borderSize`` 3 px (carowcolmenu.cpp:146-148,
#: 366-367).
ROW_COL_BORDER = 2
MENU_BORDER = 3
#: caScriptButton's outset sheet border, set once the .ui gives it a colour (cascriptbutton.cpp:83-118).
SCRIPT_BORDER = 3

#: caRowColMenu holds at most 16 entries (carowcolmenu.h:65, 114).
MAX_ENTRIES = 16

_MENU_MODES = frozenset({"Menu", "Hidden"})
# Properties a later step reads from the CaWidget: neither carried nor dropped.
_LATER_STEPS = frozenset({"colorMode", "visibility", "visibilityCalc", "channel", "channelB", "channelC", "channelD"})


#: caRowColMenu's constructor lists (carowcolmenu.cpp:39-42): a .ui that does not set ``labels``,
#: ``files`` or ``args`` keeps "1;2" (tests.ui carelateddisplay_4 shows buttons "1" and "2").
ROW_COL_DEFAULT = "1;2"
#: The spacing of caRowColMenu's grid (carowcolmenu.cpp:47-48, margin 0).
_GRID_SPACING = 2


def _list(widget: CaWidget, prop: str) -> list[str]:
    """A caRowColMenu list: the property split on ``;``, or the constructor's "1;2" when the .ui does not set it."""
    value = widget.props.get(prop)
    return (value if isinstance(value, str) else ROW_COL_DEFAULT if prop not in widget.props else "").split(";")


def _split(value: Any) -> list[str] | None:
    """A ``;``-separated list, or ``None`` when the property is absent or empty."""
    if not isinstance(value, str) or not value.strip():
        return None
    return value.split(";")


def _dropped(widget: CaWidget, used: set[str]) -> list[str]:
    """caQtDM properties neither carried nor left for a later step, in source order."""
    return [key for key in widget.props if key not in used and key not in _LATER_STEPS]


def _stacking(widget: CaWidget) -> str:
    """The stacking mode: caRowColMenu's default Row (carowcolmenu.cpp:76), caShellCommand's Menu
    (cashellcommand.cpp:31)."""
    default = "Menu" if widget.cls == "caShellCommand" else "Row"
    return str(widget.props.get("stackingMode") or default).split("::")[-1]


def _cell_count(widget: CaWidget, mode: str) -> int:
    """populateCells' cell count (carowcolmenu.cpp:87-94): the shortest list, at most 16, one in Hidden stacking."""
    shortest = min(len(_list(widget, "files")), len(_list(widget, "args")), len(_list(widget, "labels")))
    return 1 if mode == "Hidden" and shortest > 0 else min(shortest, MAX_ENTRIES)


def sheet_border(widget: CaWidget) -> int | None:
    """The outset border, in px, that caQtDM's own sheet draws on a push button of ``widget``.

    caRelatedDisplay and caShellCommand (caRowColMenu) always set one (updateColors from populateCells,
    carowcolmenu.cpp:180, 315-400): :data:`MENU_BORDER` on the button of a Menu of one entry, 0 on Hidden
    stacking's invisible button (carowcolmenu.cpp:144-148), :data:`ROW_COL_BORDER` on every other button.
    caScriptButton sets :data:`SCRIPT_BORDER` once the .ui gives it a colour (cascriptbutton.cpp:83-118); with
    none it has no sheet and ``None`` is returned, as for every other class: Qt's own frame.
    """
    if widget.cls == "caScriptButton":
        return SCRIPT_BORDER if "foreground" in widget.props or "background" in widget.props else None
    if widget.cls not in ("caRelatedDisplay", "caShellCommand"):
        return None
    mode = _stacking(widget)
    if mode in _MENU_MODES and _cell_count(widget, mode) <= 1:
        return 0 if mode == "Hidden" else MENU_BORDER
    return ROW_COL_BORDER


def _font(widget: CaWidget, qt_props: dict[str, Any], text: str | None, reserve: int = 0, inset: int = 0) -> None:
    box = widget.geometry[2:] if widget.geometry is not None else None
    set_font_size(qt_props, widget.props, box, text, reserve=reserve, inset=inset)


def _node(
    widget: CaWidget, qt_class: str, registry_id: str, qt_props: dict[str, Any], warnings: list[str], used: set[str]
) -> SourceNode:
    return SourceNode(
        qt_class=qt_class,
        qt_props=qt_props,
        registry_id=registry_id,
        geometry=widget.geometry or (0, 0, 0, 0),
        raw_class=widget.cls,
        warnings=warnings,
        dropped_props=_dropped(widget, used),
    )


# --- caRelatedDisplay ------------------------------------------------------------------------------


def _screen(raw: str, label: str, warnings: list[str]) -> str | None:
    """The converted screen ``raw`` names (extension stripped), or ``None`` when the check refuses it."""
    opened, kind = opened_file(static_text(raw.strip(), warnings))
    if kind is not None:
        warnings.append(UNCONVERTED_SUBSCREEN_WARNING.format(widget=label, file=raw.strip(), kind=kind))
    file = screen_file(opened) if opened else None
    if file is None:
        warnings.append(FILE_REFERENCE_WARNING.format(widget=label, what="related display file", reference=raw))
    return file


def _macros(arg: str, raw_file: str, label: str, warnings: list[str]) -> tuple[dict[str, str], bool]:
    """The macros an entry's ``args`` hand to its screen, and whether the file is still formed."""
    definitions = parse_macro_definitions(static_text(arg, warnings))
    if not definitions:
        return {}, True
    return display_macros(definitions, raw_file, label, warnings.append)


def _icon_label(text: str, mode: str) -> tuple[str, bool]:
    """caRowColMenu::updateLabel (carowcolmenu.cpp:255-310): in Menu or Hidden stacking the button
    draws its pixmap before the label, unless the label starts with "-", which is removed and hides
    the pixmap; an empty label shows the pixmap alone. Other stackings draw no pixmap. Returns the
    shown label and whether the pixmap is drawn."""
    if mode not in _MENU_MODES:
        return text, False
    if text.startswith("-"):
        return text[1:].strip(), False
    return text, True


def _entries(widget: CaWidget, label: str, warnings: list[str]) -> list[dict[str, Any]]:
    """The entries the widget opens, in order: ``label``, ``file``, ``macros`` and ``replace``."""
    files = _list(widget, "files")
    labels = _list(widget, "labels")
    args = _list(widget, "args")
    if "files" not in widget.props:
        warnings.append(DEFAULT_FILES_WARNING.format(widget=label))
    if not any(item.strip() for item in files):
        warnings.append(NO_FILE_WARNING.format(widget=label))
        return []
    # populateCells (carowcolmenu.cpp:87-92): as many cells as the shortest list, at most 16.
    count = min(len(labels), len(files), len(args), MAX_ENTRIES)
    parents = _split(widget.props.get("removeParent")) or []
    entries: list[dict[str, Any]] = []
    for index in range(count):
        raw = files[index].strip()
        if not raw:
            continue
        file = _screen(raw, label, warnings)
        if file is None:
            continue
        macros, formed = _macros(args[index], file, label, warnings)
        if not formed:
            warnings.append(FILE_REFERENCE_WARNING.format(widget=label, what="related display file", reference=raw))
            continue
        entries.append(
            {
                "label": static_text(labels[index], warnings).strip(),
                "file": file,
                "macros": macros,
                "replace": index < len(parents) and "true" in parents[index].lower(),
            }
        )
    return entries


def _action(entry: dict[str, Any]) -> dict[str, Any]:
    action: dict[str, Any] = {
        "type": "open_display",
        "file": entry["file"],
        "target": "replace" if entry["replace"] else "window",
    }
    if entry["macros"]:
        action["macros"] = entry["macros"]
    if entry["label"]:
        action["description"] = entry["label"]
    return action


def _lower_related_display(widget: CaWidget, ctx: Context) -> SourceNode:
    label = widget.label
    warnings: list[str] = []
    used = {"labels", "files", "args", "removeParent", "stackingMode", "label", "fontScaleMode", "fontSize"}
    entries = _entries(widget, label, warnings)
    mode = _stacking(widget)
    text, icon = _icon_label(static_text(widget.props.get("label"), warnings).strip(), mode)

    if mode == "Hidden":
        qt_props: dict[str, Any] = {"flat": True, "actions": [_action(entry) for entry in entries[:1]]}
        return _node(widget, "QPushButton", "regular-button", qt_props, warnings, used)

    if len(entries) > 1 and mode not in _MENU_MODES:
        # Row/Column/RowColumn: one push button per entry, captioned labels[i], in a grid
        # (carowcolmenu.cpp:159-176); no pixmap, and the ``label`` property is not shown.
        node = SourceNode(
            qt_class=None,
            qt_props={"layoutMode": "absolute"},
            registry_id="group",
            geometry=widget.geometry or (0, 0, 0, 0),
            raw_class=widget.cls,
            warnings=warnings,
            dropped_props=_dropped(widget, used | {"foreground", "background"}),
            children=[
                _entry_button(widget, entry, cell) for entry, cell in zip(entries, _cells(widget, mode, len(entries)))
            ],
        )
        return node

    if len(entries) == 1:
        entry = entries[0]
        # Menu: the face is the label (with the pixmap); Row/Column: the entry's own caption.
        text = text if mode in _MENU_MODES else entry["label"]
        qt_props = _entry_props(entry)
        if text:
            qt_props["text"] = text
        if mode in _MENU_MODES:
            qt_props["caShowIcon"] = icon
        _font(widget, qt_props, text, reserve=ICON_RESERVE_PX if icon and text else 0, inset=sheet_border(widget) or 0)
        qt_props.update(_keyed_colours(widget))
        used |= {"foreground", "background"}
        node = _node(widget, "PyDMRelatedDisplayButton", "related-display-button", qt_props, warnings, used)
        # The runtime opens a display only from a node's actions; the props stay for the schema.
        node.node_props["actions"] = [_action(entry)]
        return node

    if not entries:
        # With no file to open caQtDM still draws the related-display button and
        # its pixmap (carowcolmenu.cpp:257-310), inert; a related-display button with no file keeps
        # that look, where a bare regular-button was a blank grey box.
        qt_props = {"text": text} if text else {}
        if mode in _MENU_MODES:
            qt_props["caShowIcon"] = icon
        _font(widget, qt_props, text, reserve=ICON_RESERVE_PX if icon and text else 0, inset=sheet_border(widget) or 0)
        qt_props.update(_keyed_colours(widget))
        used |= {"foreground", "background"}
        return _node(widget, "PyDMRelatedDisplayButton", "related-display-button", qt_props, warnings, used)

    qt_props = {"actions": [_action(entry) for entry in entries], "actionsAsMenu": True}
    if text:
        qt_props["text"] = text
    if icon:
        # The pixmap before the label, as on a one-entry Menu button (carowcolmenu.cpp:255-310).
        qt_props["caMenuIcon"] = MENU_ICON
    _font(widget, qt_props, text, reserve=ICON_RESERVE_PX if icon and text else 0, inset=sheet_border(widget) or 0)
    qt_props.update(button_colours(widget))
    used |= {"foreground", "background"}
    return _node(widget, "QPushButton", "regular-button", qt_props, warnings, used)


def _entry_props(entry: dict[str, Any]) -> dict[str, Any]:
    qt_props: dict[str, Any] = {"filenames": [entry["file"]], "openInNewWindow": not entry["replace"]}
    if entry["macros"]:
        qt_props["macros"] = entry["macros"]
    return qt_props


def _cells(widget: CaWidget, mode: str, count: int) -> list[tuple[int, int, int, int]]:
    """Each button's rect in the widget, as caRowColMenu's QGridLayout places it (carowcolmenu.cpp:84-176):
    Row is one column, Column one row, RowColumn fills max(2, ceil(sqrt(n))) rows a column at a time."""
    _, _, width, height = widget.geometry or (0, 0, 0, 0)
    if mode == "Row":
        rows, positions = count, [(i, 0) for i in range(count)]
    elif mode == "Column":
        rows, positions = 1, [(0, i) for i in range(count)]
    else:
        rows = max(2, math.ceil(math.sqrt(count)))
        positions = [(i % rows, i // rows) for i in range(count)]
    rows = max(row for row, _ in positions) + 1
    columns = max(column for _, column in positions) + 1

    def span(total: int, n: int, i: int) -> tuple[int, int]:
        cell = (total - _GRID_SPACING * (n - 1)) / n
        start = round(i * (cell + _GRID_SPACING))
        return start, max(1, round(i * (cell + _GRID_SPACING) + cell) - start)

    cells = []
    for row, column in positions:
        x, w = span(width, columns, column)
        y, h = span(height, rows, row)
        cells.append((x, y, w, h))
    return cells


def _entry_button(widget: CaWidget, entry: dict[str, Any], cell: tuple[int, int, int, int]) -> SourceNode:
    qt_props = _entry_props(entry)
    if entry["label"]:
        qt_props["text"] = entry["label"]
    w, h = contents_box(cell[2:], sheet_border(widget) or 0)
    px = fitted_font_px(widget.props.get("fontScaleMode"), w, h, entry["label"])
    if px is not None:
        qt_props["fontSize"] = px
    qt_props.update(_keyed_colours(widget))
    node = SourceNode(
        qt_class="PyDMRelatedDisplayButton",
        qt_props=qt_props,
        registry_id="related-display-button",
        geometry=cell,
        raw_class=widget.cls,
    )
    node.node_props["actions"] = [_action(entry)]
    return node


# --- caShellCommand / caScriptButton -------------------------------------------------------------


def _program(command: str) -> str:
    return command.strip().split(None, 1)[0] if command.strip() else ""


def _command_node(
    widget: CaWidget,
    commands: list[str],
    text: str,
    warnings: list[str],
    used: set[str],
    icon: bool | None = None,
    inset: int = 0,
) -> SourceNode:
    label = widget.label
    qt_props: dict[str, Any] = {} if icon is None else {"showIcon": icon}
    if not commands:
        warnings.append(NO_COMMAND_WARNING.format(widget=label))
    else:
        first = commands[0]
        if file_reference(_program(first)) is None:
            warnings.append(FILE_REFERENCE_WARNING.format(widget=label, what="command", reference=first))
        else:
            qt_props["command"] = first
        if len(commands) > 1:
            warnings.append(EXTRA_COMMANDS_WARNING.format(widget=label, commands="; ".join(map(repr, commands[1:]))))
        warnings.append(COMMAND_WARNING.format(widget=label))
    if text:
        qt_props["text"] = text
    # caRowColMenu::updateLabel (carowcolmenu.cpp:281-285) prefixes the label with blanks to keep it
    # beside the pixmap; the viewer draws the showIcon icon before the label the same way.
    _font(widget, qt_props, text, reserve=ICON_RESERVE_PX if icon and text else 0, inset=inset)
    qt_props.update(_keyed_colours(widget))
    used |= {"foreground", "background"}
    return _node(widget, "PyDMShellCommand", "shell-command-button", qt_props, warnings, used)


def _lower_shell_command(widget: CaWidget, ctx: Context) -> SourceNode:
    warnings: list[str] = []
    used = {"labels", "files", "args", "label", "fontScaleMode", "fontSize"}
    # caShellCommand is a caRowColMenu (cashellcommand.cpp:27): the same "1;2" defaults and shortest-list count.
    files, args, labels = _list(widget, "files"), _list(widget, "args"), _list(widget, "labels")
    used.add("stackingMode")
    mode = _stacking(widget)
    shortest = min(len(files), len(args), len(labels))
    count = _cell_count(widget, mode)
    commands: list[str] = []
    unoffered: list[str] = []
    for index, raw in enumerate(files):
        program = static_text(raw, warnings).strip()
        if not program:
            continue
        arg = static_text(args[index], warnings).strip() if index < len(args) else ""
        (commands if index < count else unoffered).append(f"{program} {arg}" if arg else program)
    if unoffered:
        # caQtDM's own entry count leaves these out, so they are not a loss of the conversion.
        if mode == "Hidden" and shortest > 1:
            why = "stackingMode Hidden offers only the first"
        elif shortest > MAX_ENTRIES:
            why = f"caQtDM holds at most {MAX_ENTRIES} entries"
        else:
            short = min(("labels", len(labels)), ("files", len(files)), ("args", len(args)), key=lambda item: item[1])
            why = f"{short[0]} lists {short[1]} entr{'y' if short[1] == 1 else 'ies'}"
        warnings.append(
            SHORT_LIST_WARNING.format(
                widget=widget.label,
                offered=count,
                listed=len(commands) + len(unoffered),
                why=why,
                commands="; ".join(map(repr, unoffered)),
            )
        )
    text = static_text(widget.props.get("label"), warnings).strip()
    # Menu/Hidden: the one button's face is the label alone (carowcolmenu.cpp:255-310); the labels name
    # the menu entries (object_quad caShellCommand_0 read "ho" from labels[0]). A Row/Column
    # stacking captions each button with its labels[i] (carowcolmenu.cpp:159-176).
    if mode not in _MENU_MODES:
        text = static_text(labels[0], warnings).strip()
    text, icon = _icon_label(text, mode)
    return _command_node(widget, commands, text, warnings, used, icon, sheet_border(widget) or 0)


def _lower_script_button(widget: CaWidget, ctx: Context) -> SourceNode:
    warnings: list[str] = []
    used = {
        "scriptCommand",
        "scriptParameter",
        "label",
        "fontScaleMode",
        "fontSize",
        "checkBoxVisible",
        "scriptDisplay",
    }
    command = static_text(widget.props.get("scriptCommand"), warnings).strip()
    parameter = static_text(widget.props.get("scriptParameter"), warnings).strip()
    commands = [f'{command} "{parameter}"' if parameter else command] if command else []
    label = widget.props.get("label")
    # setLabel sets the caption as given; with no label property the constructor's "Action" stays.
    text = SCRIPT_DEFAULT_LABEL if label is None else static_text(label, warnings).strip()
    if widget.props.get("checkBoxVisible") is not False:
        display = str(widget.props.get("scriptDisplay") or "Invisible").split("::")[-1]
        state = "checked" if display in ("Visible", "CloseOnExit0") else "unchecked"
        warnings.append(SCRIPT_CHECKBOX_WARNING.format(widget=widget.label, state=state))
    border = sheet_border(widget)
    return _command_node(
        widget, commands, text, warnings, used, inset=FUSION_BUTTON_INSET if border is None else border
    )


LOWERERS: dict[str, Callable[[CaWidget, Context], SourceNode | None]] = {
    "caRelatedDisplay": _lower_related_display,
    "caShellCommand": _lower_shell_command,
    "caScriptButton": _lower_script_button,
}
