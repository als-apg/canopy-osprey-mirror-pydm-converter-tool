"""Tests for the caQtDM navigation and command lowerers.

Rules encoded here:

- caRelatedDisplay splits ``labels``, ``files`` and ``args`` on ``;`` and keeps an entry per position
  every given list has, at most 16 (carowcolmenu.h:65); ``removeParent`` per entry selects the same window.
- One entry is a ``related-display-button`` (``openInNewWindow`` unless removeParent); several are a
  ``regular-button`` with one ``open_display`` action per entry shown as a menu.
- A file name loses its extension and becomes a converted screen name; ``.adl``/``.edl`` warn
  (a ``.prc`` entry is dropped with a warning instead)
  that the sub-screen is not converted; a name the screen-reference check refuses is dropped with a warning.
- ``args`` are the macros of their entry.
- ``stackingMode=Hidden`` is a transparent, label-less button holding the first entry only.
- caShellCommand / caScriptButton: the first command is carried, the others named in a warning, and the
  node warns that the web runtime runs no commands; the command's program passes the file check.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.bob.gates import FILE_REFERENCE_WARNING
from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.caqtdm.parser import parse_caqtdm_ui
from pydmconverter.caqtdm.widgets import navigation
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.ui_xml import geom as _geom, string as _str


def _enum(cls: str, name: str, value: str) -> str:
    return f'<property name="{name}"><enum>{cls}::{value}</enum></property>'


def _write(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "screen.ui"
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 400, 300)}\n{body}\n</widget>\n</ui>\n',
        encoding="utf-8",
    )
    return path


def _widget(cls: str, name: str, props: str) -> str:
    return f'<widget class="{cls}" name="{name}">{_geom(10, 10, 120, 30)}{props}</widget>'


def _convert(tmp_path: Path, body: str) -> dict:
    wire = to_wire_dict(caqtdm_file_to_ir(_write(tmp_path, body)))
    assert validate_screen_json(wire) == []
    return wire


def _only(wire: dict) -> dict:
    children = wire["root"]["children"]
    assert len(children) == 1
    return children[0]


def _related(tmp_path: Path, props: str) -> dict:
    return _only(_convert(tmp_path, _widget("caRelatedDisplay", "rd", props)))


def _lowered(tmp_path: Path, cls: str, props: str):
    """The SourceNode the lowerer returns (dropped_props are not on the wire)."""
    screen = parse_caqtdm_ui(_write(tmp_path, _widget(cls, "w", props)))
    widget = screen.root.children[0]
    return navigation.LOWERERS[cls](widget, None)


MENU_ENUM = _enum("caRowColMenu", "stackingMode", "Menu")


# --- caRelatedDisplay ----------------------------------------------------------------------------


@pytest.mark.requirement(7)
def test_one_file_is_a_related_display_button(tmp_path):
    """Row (the default stacking) captions the one button with labels[0]; the ``label`` property is
    the face only in Menu stacking (carowcolmenu.cpp:159-176, 255-310)."""
    node = _related(tmp_path, _str("label", "Open") + _str("labels", "Motor") + _str("files", "motor.ui"))
    assert node["type"] == "related-display-button"
    assert node["props"]["file"] == "motor.screen.json"
    assert node["props"]["label"] == "Motor"
    menu = _related(tmp_path, _str("label", "Open") + _str("labels", "Motor") + _str("files", "motor.ui") + MENU_ENUM)
    assert menu["props"]["label"] == "Open"
    assert node["props"]["openInNewWindow"] is True


def test_one_file_carries_an_open_display_action(tmp_path):
    """The runtime opens a display only from a node's ``actions``; a single-entry button
    carries one ``open_display`` action like the multi-entry menu, and keeps its props."""
    props = _str("label", "Limit Properties") + _str("labels", "L") + _str("files", "limits.ui") + _str("args", "P=X")
    node = _related(tmp_path, props)
    assert node["type"] == "related-display-button"
    assert node["props"]["actions"] == [
        {
            "type": "open_display",
            "file": "limits.screen.json",
            "target": "window",
            "macros": {"P": "X"},
            "description": "L",
        }
    ]
    assert node["props"]["file"] == "limits.screen.json"


def test_one_file_in_place_action_replaces(tmp_path):
    node = _related(
        tmp_path, _str("files", "motor.ui") + _str("labels", "") + _str("args", "") + _str("removeParent", "true")
    )
    assert node["props"]["actions"] == [{"type": "open_display", "file": "motor.screen.json", "target": "replace"}]


def test_prc_file_entry_opens_its_prc_screen(tmp_path):
    """caQtDM opens a ``.prc`` related display as itself (fileopenwindow.cpp:1237,
    caqtdm_lib.cpp:657), so the entry opens the screen converted from it, ``test.prc.screen.json``;
    never ``test.screen.json``, the conversion of an unrelated ``test.ui``."""
    node = _related(
        tmp_path, _str("labels", "P;U") + _str("files", "test.prc;other.ui") + _str("args", ";") + MENU_ENUM
    )
    files = [a["file"] for a in node["props"]["actions"]]
    assert files == ["test.prc.screen.json", "other.screen.json"]


def test_only_prc_file_opens_its_prc_screen(tmp_path):
    node = _related(tmp_path, _str("files", "test.prc"))
    assert node["props"]["file"] == "test.prc.screen.json"
    assert "test.screen.json" not in str(node["props"]).replace("test.prc.screen.json", "")


def test_one_file_with_remove_parent_opens_in_place(tmp_path):
    node = _related(tmp_path, _str("files", "motor.ui") + _str("removeParent", "true"))
    assert node["props"]["openInNewWindow"] is False


def test_label_falls_back_to_the_entry_label(tmp_path):
    node = _related(tmp_path, _str("labels", "Motor") + _str("files", "motor.ui"))
    assert node["props"]["label"] == "Motor"


def test_several_files_are_a_menu_of_open_display_actions(tmp_path):
    props = (
        _str("label", "Panels")
        + _str("labels", "A;B;C")
        + _str("files", "a.ui;sub/b.ui;c")
        + _str("args", ";;")
        + _str("removeParent", "false;true;false")
        + MENU_ENUM
    )
    node = _related(tmp_path, props)
    assert node["type"] == "regular-button"
    assert node["props"]["label"] == "Panels"
    assert node["props"]["actionsAsMenu"] is True
    actions = node["props"]["actions"]
    assert [a["file"] for a in actions] == ["a.screen.json", "sub/b.screen.json", "c.screen.json"]
    assert [a["target"] for a in actions] == ["window", "replace", "window"]
    assert [a["description"] for a in actions] == ["A", "B", "C"]
    assert all(a["type"] == "open_display" for a in actions)


def test_arguments_pair_with_their_entry(tmp_path):
    props = _str("labels", "A;B") + _str("files", "a.ui;b.ui") + _str("args", "P=X1,R=m;P=$(SYS)") + MENU_ENUM
    actions = _related(tmp_path, props)["props"]["actions"]
    assert actions[0]["macros"] == {"P": "X1", "R": "m"}
    assert actions[1]["macros"] == {"P": "${SYS}"}


def test_one_file_carries_its_arguments_as_macros(tmp_path):
    node = _related(tmp_path, _str("files", "a.ui") + _str("args", "DEV=M1"))
    assert node["props"]["macros"] == {"DEV": "M1"}


def test_shortest_list_limits_the_entries(tmp_path):
    props = _str("labels", "A;B;C") + _str("files", "a.ui;b.ui;c.ui") + _str("args", "X=1;X=2") + MENU_ENUM
    actions = _related(tmp_path, props)["props"]["actions"]
    assert [a["file"] for a in actions] == ["a.screen.json", "b.screen.json"]


def test_absent_args_keep_the_two_default_entries(tmp_path):
    """carowcolmenu.cpp:39-42, 87-92: an unset ``args`` is the constructor's "1;2", and the shortest list
    sets the count, so three files with no args are two entries (whose "1"/"2" define no macro)."""
    props = _str("labels", "A;B;C") + _str("files", "a.ui;b.ui;c.ui") + MENU_ENUM
    actions = _related(tmp_path, props)["props"]["actions"]
    assert [a["file"] for a in actions] == ["a.screen.json", "b.screen.json"]
    assert all("macros" not in a for a in actions)


def test_at_most_sixteen_entries(tmp_path):
    files = ";".join(f"f{i}.ui" for i in range(20))
    props = _str("files", files) + _str("labels", ";" * 19) + _str("args", ";" * 19) + MENU_ENUM
    actions = _related(tmp_path, props)["props"]["actions"]
    assert len(actions) == navigation.MAX_ENTRIES == 16


@pytest.mark.parametrize(("name", "kind"), [("old.adl", "MEDM"), ("old.edl", "EDM")])
def test_foreign_screen_loses_its_extension_and_warns(tmp_path, name, kind):
    node = _related(tmp_path, _str("files", name))
    assert node["props"]["file"] == "old.screen.json"
    expected = navigation.UNCONVERTED_SUBSCREEN_WARNING.format(widget="rd", file=name, kind=kind)
    assert expected in node["warnings"]


def test_any_extension_is_stripped(tmp_path):
    node = _related(tmp_path, _str("files", "panel.xml"))
    assert node["props"]["file"] == "panel.screen.json"


@pytest.mark.requirement(10)
def test_rejected_file_name_drops_its_entry(tmp_path):
    props = _str("labels", "Web;Local") + _str("files", "https://host/x.ui;local.ui")
    node = _related(tmp_path, props)
    assert node["type"] == "related-display-button"
    assert node["props"]["file"] == "local.screen.json"
    expected = FILE_REFERENCE_WARNING.format(widget="rd", what="related display file", reference="https://host/x.ui")
    assert expected in node["warnings"]


def test_no_files_warns(tmp_path):
    """A caRelatedDisplay with no files is still caQtDM's related-display button (inert,
    carowcolmenu.cpp:257-310), so it stays a related-display-button with no file and no action."""
    node = _related(tmp_path, _str("label", "Nothing") + _str("files", ""))
    assert node["type"] == "related-display-button"
    assert "file" not in node["props"]
    assert node["props"]["label"] == "Nothing"
    assert node["props"].get("actions", []) == []
    assert navigation.NO_FILE_WARNING.format(widget="rd") in node["warnings"]


def test_related_display_without_lists_is_caqtdm_default_buttons_1_and_2(tmp_path):
    """tests.ui carelateddisplay_4 (signals_4, only a geometry): caRowColMenu's constructor keeps
    labels/files/args "1;2" and Row stacking (carowcolmenu.cpp:39-42, 76), so caQtDM draws two buttons "1"
    and "2" in a grid with spacing 2 (carowcolmenu.cpp:47-48, 159-176), in its class colours (:49-51).
    The untrue "no file" warning is gone; a warning names the defaults."""
    from pydmconverter.caqtdm.widgets.buttons import BUTTON_DEFAULT_COLOURS

    node = _only(
        _convert(
            tmp_path, _widget("caRelatedDisplay", "rd", "").replace(_geom(10, 10, 120, 30), _geom(10, 10, 170, 70))
        )
    )
    assert node["type"] == "group"
    buttons = node["children"]
    assert [b["type"] for b in buttons] == ["related-display-button"] * 2
    assert [b["props"]["label"] for b in buttons] == ["1", "2"]
    assert [b["props"]["file"] for b in buttons] == ["1.screen.json", "2.screen.json"]
    assert [b["geometry"]["height"] for b in buttons] == [34, 34]
    assert buttons[1]["geometry"]["y"] - buttons[0]["geometry"]["y"] == 36
    _, background = BUTTON_DEFAULT_COLOURS["caRelatedDisplay"]
    assert all(b["props"]["backgroundColor"].lower().startswith(background) for b in buttons)
    assert navigation.DEFAULT_FILES_WARNING.format(widget="rd") in node["warnings"]
    assert navigation.NO_FILE_WARNING.format(widget="rd") not in node["warnings"]


def test_hidden_stacking_is_a_transparent_button_with_the_first_entry(tmp_path):
    props = (
        _str("label", "ignored")
        + _str("labels", "A;B")
        + _str("files", "a.ui;b.ui")
        + _str("args", "N=1;N=2")
        + _enum("caRowColMenu", "stackingMode", "Hidden")
    )
    node = _related(tmp_path, props)
    assert node["type"] == "regular-button"
    assert node["props"]["transparent"] is True
    assert "label" not in node["props"]
    assert node["props"]["actions"] == [
        {"type": "open_display", "file": "a.screen.json", "target": "window", "macros": {"N": "1"}, "description": "A"}
    ]
    assert not node["props"].get("actionsAsMenu")


@pytest.mark.parametrize(
    ("mode", "rects"),
    [
        ("Row", [(0, 0, 120, 14), (0, 16, 120, 14)]),
        ("Column", [(0, 0, 59, 30), (61, 0, 59, 30)]),
        ("RowColumn", [(0, 0, 120, 14), (0, 16, 120, 14)]),
    ],
)
def test_row_and_column_stacking_is_one_button_per_entry(tmp_path, mode, rects):
    """carowcolmenu.cpp:159-176: Row/Column/RowColumn stacking draws one push button per entry, captioned
    labels[i], in a QGridLayout (spacing 2, margin 0). Each is a related-display-button of its entry."""
    props = (
        _str("labels", "A;B")
        + _str("files", "a.ui;b.ui")
        + _str("args", ";")
        + _enum("caRowColMenu", "stackingMode", mode)
    )
    node = _related(tmp_path, props)
    assert node["type"] == "group"
    got = [
        (b["geometry"]["x"] - 10, b["geometry"]["y"] - 10, b["geometry"]["width"], b["geometry"]["height"])
        for b in node["children"]
    ]
    assert got == rects
    assert [b["props"]["actions"][0]["file"] for b in node["children"]] == ["a.screen.json", "b.screen.json"]
    assert not any("one menu button" in w for w in node.get("warnings", []))


def test_display_position_is_dropped(tmp_path):
    props = _str("files", "a.ui") + _str("displayPosition", "10,10")
    node = _lowered(tmp_path, "caRelatedDisplay", props)
    assert node.dropped_props == ["displayPosition"]


# --- caShellCommand / caScriptButton -------------------------------------------------------------


def test_shell_command_carries_the_first_command_and_warns(tmp_path):
    props = (
        _str("label", "Run")
        + _str("labels", "one;two")
        + _str("files", "/usr/bin/xterm;caget")
        + _str("args", "-e top;X:Y")
    )
    node = _only(_convert(tmp_path, _widget("caShellCommand", "sh", props)))
    assert node["type"] == "shell-command-button"
    assert node["props"]["command"] == "/usr/bin/xterm -e top"
    assert node["props"]["label"] == "Run"
    assert navigation.COMMAND_WARNING.format(widget="sh") in node["warnings"]
    assert navigation.EXTRA_COMMANDS_WARNING.format(widget="sh", commands="'caget X:Y'") in node["warnings"]


def test_shell_command_single_command_names_no_others(tmp_path):
    node = _only(_convert(tmp_path, _widget("caShellCommand", "sh", _str("files", "start.sh") + _str("args", ""))))
    assert node["props"]["command"] == "start.sh"
    assert node["warnings"] == [navigation.COMMAND_WARNING.format(widget="sh")]


def test_shell_command_with_a_rejected_program_is_dropped(tmp_path):
    node = _only(
        _convert(tmp_path, _widget("caShellCommand", "sh", _str("files", "https://evil/x.sh") + _str("args", "")))
    )
    assert "command" not in node["props"]
    expected = FILE_REFERENCE_WARNING.format(widget="sh", what="command", reference="https://evil/x.sh")
    assert expected in node["warnings"]


def test_script_button_runs_command_with_quoted_parameter(tmp_path):
    props = _str("label", "Script") + _str("scriptCommand", "run.sh") + _str("scriptParameter", "$(P)")
    node = _only(_convert(tmp_path, _widget("caScriptButton", "sb", props)))
    assert node["type"] == "shell-command-button"
    assert node["props"]["command"] == 'run.sh "${P}"'
    assert node["props"]["label"] == "Script"
    assert navigation.COMMAND_WARNING.format(widget="sb") in node["warnings"]


def test_script_button_without_command_warns(tmp_path):
    node = _only(_convert(tmp_path, _widget("caScriptButton", "sb", _str("label", "x"))))
    assert "command" not in node["props"]
    assert navigation.NO_COMMAND_WARNING.format(widget="sb") in node["warnings"]


# --- colours and caScriptButton ------------------------------------------------


@pytest.mark.parametrize(
    "cls, props",
    [
        ("caRelatedDisplay", '<property name="files"><string>a.ui</string></property>'),
        (
            "caRelatedDisplay",
            '<property name="files"><string>a.ui;b.ui</string></property>'
            + _enum("caRowColMenu", "stackingMode", "Menu"),
        ),
        ("caShellCommand", '<property name="files"><string>start.sh</string></property>'),
        ("caScriptButton", '<property name="scriptCommand"><string>run.sh</string></property>'),
    ],
)
def test_buttons_without_colours_show_caqtdm_class_defaults(tmp_path, cls, props):
    """With no .ui colours caQtDM draws its own class defaults (carowcolmenu.cpp:49-51 for
    caRelatedDisplay/caShellCommand, cascriptbutton.cpp:49-50), not the viewer's blue."""
    from pydmconverter.caqtdm.widgets.buttons import BUTTON_DEFAULT_COLOURS

    node = _only(_convert(tmp_path, _widget(cls, "b", props)))
    foreground, background = BUTTON_DEFAULT_COLOURS[cls]
    assert node["props"]["foregroundColor"].lower().startswith(foreground)
    assert node["props"]["backgroundColor"].lower().startswith(background)


def test_button_ui_colours_are_carried(tmp_path):
    """object_quad caShellCommand_0 "hook" bg (164,126,60), fg white."""
    props = (
        _str("files", "hook.sh")
        + '<property name="background"><color><red>164</red><green>126</green><blue>60</blue></color></property>'
        + '<property name="foreground"><color><red>255</red><green>255</green><blue>255</blue></color></property>'
    )
    node = _only(_convert(tmp_path, _widget("caShellCommand", "hook", props)))
    assert node["props"]["backgroundColor"].lower().startswith("#a47e3c")
    assert node["props"]["foregroundColor"].lower().startswith("#ffffff")


def test_script_button_without_label_is_captioned_action(tmp_path):
    """caScriptButton's EPushButton is created as "Action" (cascriptbutton.cpp:37); setLabel only
    runs when the .ui sets a label. Its display-output checkbox (:34-44, checkBoxVisible default true,
    setCheckboxDisplay(true) :59) has no place on the target and warns."""
    node = _only(_convert(tmp_path, _widget("caScriptButton", "sb", _str("scriptCommand", "run.sh"))))
    assert node["props"]["label"] == "Action"
    assert navigation.SCRIPT_CHECKBOX_WARNING.format(widget="sb", state="unchecked") in node["warnings"]


def test_script_button_label_and_hidden_checkbox(tmp_path):
    props = (
        _str("scriptCommand", "run.sh")
        + _str("label", "execute")
        + '<property name="checkBoxVisible"><bool>false</bool></property>'
    )
    node = _only(_convert(tmp_path, _widget("caScriptButton", "sb", props)))
    assert node["props"]["label"] == "execute"
    assert not any("checkbox" in w for w in node["warnings"])


def test_script_button_visible_display_is_a_checked_box(tmp_path):
    props = (
        _str("scriptCommand", "run.sh")
        + '<property name="scriptDisplay"><enum>caScriptButton::Visible</enum></property>'
    )
    node = _only(_convert(tmp_path, _widget("caScriptButton", "sb", props)))
    assert navigation.SCRIPT_CHECKBOX_WARNING.format(widget="sb", state="checked") in node["warnings"]


# --- caRowColMenu icon ----------------------------------------------------------


@pytest.mark.parametrize(
    "stacking, label, shown, icon",
    [
        (None, "Start", "Start", True),  # caShellCommand defaults to Menu (cashellcommand.cpp:31)
        ("Menu", "-Start", "Start", False),  # a leading "-" is removed and hides the pixmap
        ("Menu", "", None, True),  # an empty label shows the pixmap alone
        ("Row", "Start", "1", False),  # other stackings draw no pixmap; the button shows labels[0] ("1" by default)
    ],
)
def test_shell_command_icon_follows_the_caqtdm_label_rule(tmp_path, stacking, label, shown, icon):
    """tests caShellCommand page w-647..649: caRowColMenu::updateLabel
    (caQtDM_QtControls/src/carowcolmenu.cpp:255-310) draws the shell pixmap before the label in Menu or
    Hidden stacking unless the label starts with "-"; shell-command-button carries it as showIcon."""
    props = _str("files", "start.sh") + (_str("label", label) if label else "")
    if stacking:
        props += _enum("caRowColMenu", "stackingMode", stacking)
    node = _only(_convert(tmp_path, _widget("caShellCommand", "sh", props)))
    assert node["props"]["showIcon"] is icon
    assert node["props"].get("label") == shown


def test_menu_related_display_states_its_icon(tmp_path):
    """tests w-633/634/635, Menu-stacked caRelatedDisplay: caQtDM draws the
    related-display pixmap before the label unless the label starts with "-", which is removed
    (carowcolmenu.cpp:255-310): ``showIcon`` true / false. Row stacking (the caRowColMenu default,
    carowcolmenu.cpp:76) draws none and states nothing."""
    menu = _related(
        tmp_path, _str("files", "a.ui") + _str("label", "Open") + _enum("caRowColMenu", "stackingMode", "Menu")
    )
    assert menu["props"]["showIcon"] is True
    assert not any("related-display icon" in w for w in menu.get("warnings", []))
    row = _related(tmp_path, _str("files", "a.ui") + _str("label", "Open"))
    assert "showIcon" not in row["props"]
    dash = _related(
        tmp_path, _str("files", "a.ui") + _str("label", "-Open") + _enum("caRowColMenu", "stackingMode", "Menu")
    )
    assert dash["props"]["label"] == "Open"
    assert dash["props"]["showIcon"] is False
    empty = _related(tmp_path, _str("label", "Go") + _str("files", "") + _enum("caRowColMenu", "stackingMode", "Menu"))
    assert empty["props"]["showIcon"] is True


def test_menu_related_display_label_leaves_room_for_the_icon(tmp_path):
    """The label beside the icon is fitted to the width the icon leaves (ICON_RESERVE_PX), as caShellCommand's."""
    long = "Open the injector overview"
    menu = _related(
        tmp_path, _str("files", "a.ui") + _str("label", long) + _enum("caRowColMenu", "stackingMode", "Menu")
    )
    dash = _related(
        tmp_path, _str("files", "a.ui") + _str("label", "-" + long) + _enum("caRowColMenu", "stackingMode", "Menu")
    )
    assert menu["props"]["fontSize"] <= dash["props"]["fontSize"]


def test_several_menu_entries_draw_the_related_display_icon(tmp_path):
    """tests w-638 (caRelatedDisplay "choice", Menu, three files): caQtDM draws the related-display pixmap
    before the label unless the label starts with "-" (carowcolmenu.cpp:255-310). A menu of several entries
    is a regular-button, which states it as its ``icon``: the converter's copy of the related-display icon,
    written beside the screen as the caMimeDisplay icon is. Its label is fitted beside it."""
    menu = "".join(
        (
            _str("files", "a.ui;b.ui"),
            _str("labels", "A;B"),
            _str("args", ";"),
            _enum("caRowColMenu", "stackingMode", "Menu"),
        )
    )
    node = _related(tmp_path, menu + _str("label", "Go"))
    assert node["type"] == "regular-button"
    assert node["props"]["icon"] == navigation.MENU_ICON == "related-display-icon.svg"
    assert not any("related-display icon" in w for w in node.get("warnings", []))
    dash = _related(tmp_path, menu + _str("label", "-Go"))
    assert dash["props"]["label"] == "Go"
    assert "icon" not in dash["props"]
    long = "Open the injector overview"
    with_icon = _related(tmp_path, menu + _str("label", long))
    without = _related(tmp_path, menu + _str("label", "-" + long))
    assert with_icon["props"]["fontSize"] <= without["props"]["fontSize"]


def test_menu_icon_is_package_data_written_beside_the_screen(tmp_path):
    """The related-display icon ships with the converter and is written beside the converted screen once,
    as the caMimeDisplay icon is; the runtime resolves it like any image a screen names."""
    from pydmconverter import react

    pyproject = (Path(__file__).parents[2] / "pyproject.toml").read_text(encoding="utf-8")
    assert '"caqtdm/data/related-display-icon.svg", "caqtdm/data/related-display-icon.NOTICE"' in pyproject
    data = react.packaged_icon(navigation.MENU_ICON)
    assert data.startswith(b'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="13"')
    # An original drawing: none of caQtDM's fileopen.png pixels.
    assert not any(colour in data for colour in (b"#bfc2bf", b"#808304", b"#f3f704", b"#f3f7f3", b"#040404"))
    menu = "".join(
        (
            _str("files", "a.ui;b.ui"),
            _str("labels", "A;B"),
            _str("args", ";"),
            _enum("caRowColMenu", "stackingMode", "Menu"),
        )
    )
    (tmp_path / "src").mkdir()
    source = _write(tmp_path / "src", _widget("caRelatedDisplay", "rd", menu + _str("label", "Go")))
    out = react.convert_file(source, tmp_path / "out" / "s.screen.json")
    assert (out.parent / navigation.MENU_ICON).read_bytes() == data


def test_related_display_default_stacking_is_row(tmp_path):
    """carowcolmenu.cpp:76 setStacking(Row): several files with no stackingMode are one button per entry."""
    node = _related(tmp_path, _str("files", "a.ui;b.ui"))
    assert node["type"] == "group" and len(node["children"]) == 2


def test_shell_command_without_args_runs_the_default_argument(tmp_path):
    """caShellCommand is a caRowColMenu (cashellcommand.cpp:27): an unset ``args`` is "1;2"
    (carowcolmenu.cpp:39-42), and an entry runs files[i] + " " + args[i]."""
    node = _only(_convert(tmp_path, _widget("caShellCommand", "sh", _str("files", "start.sh"))))
    assert node["props"]["command"] == "start.sh 1"


def test_menu_shell_command_face_is_the_label_alone(tmp_path):
    """object_quad caShellCommand_0 (2 commands, no label, Menu): caRowColMenu::updateLabel
    (carowcolmenu.cpp:255-310) puts only the ``label`` property on the face, and with an empty label draws
    the pixmap alone; labels[0] ("hook") names a menu entry, not the face. The icon is carried by the
    spec's shell-command-button ``showIcon``."""
    props = _str("labels", "hook;info") + _str("files", "a.tcl;b.sh") + _str("args", "x;y")
    node = _only(_convert(tmp_path, _widget("caShellCommand", "sh", props)))
    assert "label" not in node["props"]
    assert node["props"]["showIcon"] is True


def test_labelled_menu_shell_command_fits_beside_its_icon(tmp_path):
    """tests.ui "execute image": updateLabel prefixes the label with blanks to keep it beside the
    pixmap (carowcolmenu.cpp:281-285); the font fits the width left beside the icon."""
    from pydmconverter.caqtdm.fonts import fitted_font_px

    props = _str("files", "a.sh") + _str("args", "") + _str("label", "execute image")
    node = _only(_convert(tmp_path, _widget("caShellCommand", "sh", props)))
    # A one-command Menu fits inside its 3 px sheet border (carowcolmenu.cpp:146-148, 366-367).
    inset = navigation.MENU_BORDER
    assert node["props"]["fontSize"] == fitted_font_px(
        None, 120 - 2 * inset, 30 - 2 * inset, "execute image", reserve=navigation.ICON_RESERVE_PX
    )
    assert node["props"]["fontSize"] <= fitted_font_px(None, 120, 30, "execute image")


def test_shell_menu_with_an_empty_args_offers_only_its_first_command(tmp_path):
    """tests.ui caShellCommand_0: labels and files list 3 entries, ``args`` is set and empty.
    setArgs splits "" into one empty item (carowcolmenu.cpp:212-216), populateCells counts the shortest list
    (carowcolmenu.cpp:87-89), and the click handler runs files[i] only for i < args.count()
    (caqtdm_lib.cpp:8180-8220). caQtDM itself offers one command, so the first is carried in full; the
    warning says why the other two are absent there too, and no "only the first command" loss is claimed."""
    props = (
        _str("label", "set values")
        + _str("labels", "set 1;set 2;set 3")
        + _str("files", "caput ACM:TEST:AO 10;caput ACM:TEST:AO 20; caput ACM:TEST:AO 30")
        + _str("args", "")
    )
    node = _only(_convert(tmp_path, _widget("caShellCommand", "caShellCommand_0", props)))
    assert node["props"]["command"] == "caput ACM:TEST:AO 10"
    expected = navigation.SHORT_LIST_WARNING.format(
        widget="caShellCommand_0",
        offered="1",
        listed=3,
        why="args lists 1 entry",
        commands="'caput ACM:TEST:AO 20'; 'caput ACM:TEST:AO 30'",
    )
    assert expected in node["warnings"]
    assert not any("only the first command is carried" in w for w in node["warnings"])
    assert expected == (
        "caShellCommand_0: caQtDM offers 1 of the 3 commands, as args lists 1 entry; neither caQtDM nor this "
        "button runs 'caput ACM:TEST:AO 20'; 'caput ACM:TEST:AO 30'"
    )


def test_hidden_shell_command_offers_only_its_first_command(tmp_path):
    """stackingMode Hidden: populateCells sets numCells to 1 (carowcolmenu.cpp:94), so caQtDM runs only the
    first command; the others are named as absent in caQtDM too, not as a loss."""
    props = (
        _str("labels", "a;b")
        + _str("files", "one.sh;two.sh")
        + _str("args", "x;y")
        + _enum("caRowColMenu", "stackingMode", "Hidden")
    )
    node = _only(_convert(tmp_path, _widget("caShellCommand", "sh", props)))
    assert node["props"]["command"] == "one.sh x"
    assert (
        navigation.SHORT_LIST_WARNING.format(
            widget="sh", offered="1", listed=2, why="stackingMode Hidden offers only the first", commands="'two.sh y'"
        )
        in node["warnings"]
    )
    assert not any("only the first command is carried" in w for w in node["warnings"])


def test_shell_menu_with_three_offered_commands_names_the_two_lost(tmp_path):
    """A Menu that caQtDM offers in full (3 entries) is one button here: the loss names the other two."""
    props = _str("labels", "a;b;c") + _str("files", "one.sh;two.sh;three.sh") + _str("args", "1;2;3")
    node = _only(_convert(tmp_path, _widget("caShellCommand", "sh", props)))
    assert (
        navigation.EXTRA_COMMANDS_WARNING.format(widget="sh", commands="'two.sh 2'; 'three.sh 3'") in node["warnings"]
    )
    assert not any("caQtDM offers" in w for w in node["warnings"])
