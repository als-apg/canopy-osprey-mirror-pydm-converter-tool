"""caQtDM page switching: a ``<connection>`` into a page slot becomes ``selectsPage`` / ``pageChannel``.

``caChoice clicked(int)``, ``caMenu activated(int)`` and ``caMessageButton pressClicked/releaseClicked(int)``
into a container's ``setCurrentIndex(int)`` become the sender's ``selectsPage``; ``caCalc emitSignal(int)``
becomes the container's ``pageChannel``. A ``caDoubleTabWidget``'s ``setRow``/``setCol`` select a row or a
column of its dense ``Page_<row>_<col>`` grid (``pageGrid``). The guards lift the non-current stack page
guard from a switched stack and split a sender's outcome (``writesBlockedReason`` vs ``enabled: false``).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.caqtdm import guards
from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from tests.caqtdm.test_guards import (
    _bool,
    _connection,
    _entry,
    _enum,
    _frame,
    _geom,
    _include,
    _num,
    _str,
    _warnings,
)

NOT_CONVERTED = "the function SINH has no counterpart"
EVENT = "eventSignal"


def _convert(tmp_path: Path, body: str, connections: str = "", monkeypatch=None) -> tuple[dict, object]:
    """The wire dict, and the orchestrator's context when ``monkeypatch`` is given (else None)."""
    captured: dict[str, object] = {}
    if monkeypatch is not None:
        run = guards.run

        def capture(ctx):
            captured["ctx"] = ctx
            run(ctx)

        monkeypatch.setattr(guards, "run", capture)
    path = tmp_path / "screen.ui"
    block = f"<connections>{connections}</connections>" if connections else ""
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n<class>Form</class>\n'
        f'<widget class="QWidget" name="Form">\n{_geom(0, 0, 600, 400)}\n{body}\n</widget>\n{block}\n</ui>\n',
        encoding="utf-8",
    )
    wire = to_wire_dict(caqtdm_file_to_ir(path))
    assert validate_screen_json(wire) == []
    return wire, captured.get("ctx")


def _wire(tmp_path: Path, body: str, connections: str = "") -> dict:
    return _convert(tmp_path, body, connections)[0]


# --- widgets ----------------------------------------------------------------------------------------


def _container(name: str = "tabs", cls: str = "QTabWidget", pages: str = "", current: int | None = None) -> str:
    pages = pages or '<widget class="QWidget" name="p0"/><widget class="QWidget" name="p1"/>'
    index = _num("currentIndex", current) if current is not None else ""
    return f'<widget class="{cls}" name="{name}">{_geom(200, 10, 300, 200)}{index}{pages}</widget>'


def _message(name: str = "btn", press: str | None = "1", release: str | None = None, extra: str = "") -> str:
    messages = (_str("pressMessage", press) if press is not None else "") + (
        _str("releaseMessage", release) if release is not None else ""
    )
    return (
        f'<widget class="caMessageButton" name="{name}">{_geom(5, 5, 80, 30)}'
        f"{_enum('colorMode', 'caMessageButton::Static')}{_str('channel', 'SR:set')}"
        f"{_str('label', 'Go')}{messages}{extra}</widget>"
    )


def _choice(name: str = "choice", channel: str = "SR:mode") -> str:
    return f'<widget class="caChoice" name="{name}">{_geom(5, 40, 80, 60)}{_str("channel", channel)}</widget>'


def _menu(name: str = "menu", channel: str = "SR:mode", extra: str = "") -> str:
    return f'<widget class="caMenu" name="{name}">{_geom(5, 110, 80, 25)}{_str("channel", channel)}{extra}</widget>'


def _calc(
    name: str = "calc",
    variable: str = "page",
    signal: str | None = "onAnyChange",
    initial: str | None = None,
    calc: str = "",
    channel: str = "",
) -> str:
    props = _str("variable", variable)
    if calc:
        props += _str("calc", calc)
    if channel:
        props += _str("channel", channel)
    if signal is not None:
        props += _enum("eventSignal", f"caCalc::{signal}")
    if initial is not None:
        props += f'<property name="initialValue"><double>{initial}</double></property>'
    return f'<widget class="caCalc" name="{name}">{_geom(0, 0, 0, 0)}{props}</widget>'


def _press(sender: str = "btn", receiver: str = "tabs") -> str:
    return _connection(sender, "pressClicked(int)", receiver, "setCurrentIndex(int)")


def _emit(sender: str = "calc", receiver: str = "tabs", slot: str = "setCurrentIndex(int)") -> str:
    return _connection(sender, "emitSignal(int)", receiver, slot)


def _named(wire: dict, kind: str) -> list[dict]:
    found: list[dict] = []

    def walk(node: dict) -> None:
        if node["type"] == kind:
            found.append(node)
        for child in node.get("children", []):
            walk(child)

    walk(wire["root"])
    return found


def _tabs_node(wire: dict, index: int = 0) -> dict:
    return _named(wire, "tabs")[index]


def _all_warnings(wire: dict) -> list[str]:
    found: list[str] = []

    def walk(node: dict) -> None:
        found.extend(_warnings(node))
        for child in node.get("children", []):
            walk(child)

    walk(wire["root"])
    return found


# --- senders -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(("message", "page"), [("", 0), ("abc", 0), ("5.0", 0), ("5", 5), (" 3 ", 3)])
def test_message_is_the_page_and_a_non_integer_one_is_page_zero(tmp_path, message, page):
    """caQtDM emits ``QString::toInt`` of the message: 0 when it is empty or not an integer."""
    wire = _wire(tmp_path, _message(press=message) + _container(), _press())
    button = _named(wire, "pv-button")[0]
    assert button["props"]["selectsPage"] == {"target": _tabs_node(wire)["id"], "page": page}


def test_press_and_release_into_one_container_take_the_release_page(tmp_path):
    connections = _press() + _connection("btn", "releaseClicked(int)", "tabs", "setCurrentIndex(int)")
    wire = _wire(tmp_path, _message(press="2", release="4") + _container(), connections)
    assert _named(wire, "pv-button")[0]["props"]["selectsPage"]["page"] == 4
    assert not any("connection" in w for w in _all_warnings(wire))


def test_target_is_the_emitted_tabs_node_id(tmp_path):
    wire = _wire(tmp_path, _container(name="first") + _message() + _container(name="second"), _press(receiver="second"))
    second = _tabs_node(wire, 1)
    assert _named(wire, "pv-button")[0]["props"]["selectsPage"]["target"] == second["id"]
    assert second["id"] != _tabs_node(wire, 0)["id"]


def test_four_senders_into_one_container_warn_nothing(tmp_path):
    body = _message() + _choice() + _menu() + _calc() + _container()
    connections = (
        _press()
        + _connection("choice", "clicked(int)", "tabs", "setCurrentIndex(int)")
        + _connection("menu", "activated(int)", "tabs", "setCurrentIndex(int)")
        + _emit()
    )
    wire = _wire(tmp_path, body, connections)
    tabs = _tabs_node(wire)
    assert not any("connection" in w for w in _all_warnings(wire))
    assert not any(EVENT in w for w in _all_warnings(wire))
    for kind in ("pv-button", "pv-radio-group", "pv-enum-combobox"):
        assert _named(wire, kind)[0]["props"]["selectsPage"]["target"] == tabs["id"]
    assert _named(wire, "pv-radio-group")[0]["props"]["selectsPage"] == {"target": tabs["id"]}
    assert tabs["props"]["pageChannel"] == {"channel": "loc://page", "trigger": "change", "initialValue": 0}


def test_menu_with_its_label_row_shown_has_offset_one(tmp_path):
    connection = _connection("menu", "activated(int)", "tabs", "setCurrentIndex(int)")
    shown = _wire(tmp_path, _menu(extra=_bool("labelDisplay", True)) + _container(), connection)
    assert _named(shown, "pv-enum-combobox")[0]["props"]["selectsPage"]["offset"] == 1
    hidden = _wire(tmp_path, _menu(extra=_bool("labelDisplay", False)) + _container(), connection)
    assert "offset" not in _named(hidden, "pv-enum-combobox")[0]["props"]["selectsPage"]


def test_one_sender_into_two_containers_carries_the_first(tmp_path):
    body = _choice() + _container(name="a") + _container(name="b")
    connections = _connection("choice", "clicked(int)", "a", "setCurrentIndex(int)") + _connection(
        "choice", "clicked(int)", "b", "setCurrentIndex(int)"
    )
    wire = _wire(tmp_path, body, connections)
    choice = _named(wire, "pv-radio-group")[0]
    assert choice["props"]["selectsPage"] == {"target": _tabs_node(wire, 0)["id"]}
    assert any("choice.clicked(int) -> b.setCurrentIndex(int) is not carried" in w for w in _warnings(choice))


def test_unknown_sender_still_warns_on_its_receiver(tmp_path):
    wire = _wire(tmp_path, _container(), _connection("ghost", "clicked(int)", "tabs", "setCurrentIndex(int)"))
    assert any("receives the connection ghost.clicked(int)" in w for w in _warnings(_tabs_node(wire)))


# --- caCalc page channels ----------------------------------------------------------------------------


def test_computed_calc_page_channel_is_a_formula(tmp_path):
    wire = _wire(tmp_path, _calc(calc="A+1", channel="SR:a") + _container(), _emit())
    channel = _tabs_node(wire)["props"]["pageChannel"]["channel"]
    assert channel.startswith("formula://")
    assert channel.removeprefix("formula://") in {f["name"] for f in wire.get("formulas", [])}


def test_calc_without_initial_value_emits_zero_whatever_the_current_page(tmp_path):
    wire = _wire(tmp_path, _calc() + _container(current=1), _emit())
    tabs = _tabs_node(wire)
    assert tabs["props"]["activeTab"] == 1
    assert tabs["props"]["pageChannel"]["initialValue"] == 0


def test_trigger_one_to_zero_keeps_its_initial_value(tmp_path):
    wire = _wire(tmp_path, _calc(signal="TriggerOneToZero", initial="1") + _container(), _emit())
    assert _tabs_node(wire)["props"]["pageChannel"] == {"channel": "loc://page", "trigger": "fall", "initialValue": 1}


@pytest.mark.parametrize(("signal", "trigger"), [("onFirstChange", "first"), ("TriggerZeroToOne", "rise")])
def test_event_signal_is_the_trigger(tmp_path, signal, trigger):
    wire = _wire(tmp_path, _calc(signal=signal) + _container(), _emit())
    assert _tabs_node(wire)["props"]["pageChannel"]["trigger"] == trigger


@pytest.mark.parametrize("signal", [None, "Never"])
def test_calc_that_never_emits_selects_nothing_and_warns(tmp_path, signal):
    wire = _wire(tmp_path, _calc(signal=signal) + _container(), _emit())
    assert "pageChannel" not in _tabs_node(wire)["props"]
    assert any("never emits" in w for w in _all_warnings(wire))


def test_calc_targeting_two_containers_sets_each(tmp_path):
    wire = _wire(
        tmp_path, _calc() + _container(name="a") + _container(name="b"), _emit(receiver="a") + _emit(receiver="b")
    )
    for index in (0, 1):
        assert _tabs_node(wire, index)["props"]["pageChannel"]["channel"] == "loc://page"


def test_second_calc_into_one_container_warns_and_the_first_is_carried(tmp_path):
    body = _calc() + _calc(name="other", variable="other") + _container()
    wire, ctx = _convert(tmp_path, body, _emit() + _emit(sender="other"))
    assert _tabs_node(wire)["props"]["pageChannel"]["channel"] == "loc://page"
    assert any("already follows caCalc calc" in w for w in _all_warnings(wire))
    # The second calc's signal is not carried: it keeps its eventSignal warning.
    assert any(EVENT in w and "other" in w for w in _all_warnings(wire))


@pytest.mark.parametrize(("initial", "page"), [(None, 0), ("1", 1)])
def test_first_change_calc_that_is_not_computed_still_selects_its_initial_page(tmp_path, monkeypatch, initial, page):
    """tests.ui cacalc_51 (``A=0?$(index):0`` over its own variable, onFirstChange, into tabWidget_2 on page 1):
    caQtDM gives every scalar caCalc its initialValue in the first pass, with no monitor yet
    (caqtdm_lib.cpp:1439, 1623-1626), and onFirstChange emits that first value and never another
    (cacalc.cpp:83-89). The container opens on the initialValue page whether or not the calc is converted."""
    body = _calc(variable="tab", signal="onFirstChange", calc="SINH(A)", channel="SR:a", initial=initial)
    wire, _ = _convert(tmp_path, body + _container(current=1), _emit(), monkeypatch)
    warnings = _all_warnings(wire)
    assert any(NOT_CONVERTED in w for w in warnings)
    assert not any("page switch" in w and "not carried" in w for w in warnings)
    tabs = _tabs_node(wire)
    assert tabs["props"]["pageChannel"] == {"channel": "loc://tab", "trigger": "first", "initialValue": page}


@pytest.mark.parametrize(("initial", "page"), [(None, 0), ("1", 1)])
def test_any_change_calc_that_is_not_computed_opens_on_its_initial_page(tmp_path, monkeypatch, initial, page):
    """onAnyChange emits the initialValue caQtDM gives the calc at open (caqtdm_lib.cpp:1623-1626,
    cacalc.cpp:90-111): the container opens on that page. Its later switches follow computed values, which are
    not converted: no pageChannel, and the calc warns that it never switches the container afterwards."""
    body = _calc(variable="tab", signal="onAnyChange", calc="SINH(A)", channel="SR:a", initial=initial)
    wire, _ = _convert(tmp_path, body + _container(current=1 - page), _emit(), monkeypatch)
    tabs = _tabs_node(wire)
    assert "pageChannel" not in tabs["props"]
    assert tabs["props"]["activeTab"] == page
    expected = (
        f"calc: page switch calc.emitSignal(int) -> tabs.setCurrentIndex(int) is carried at open only: the "
        f"container opens on page {page}, the calc's initial value, as in caQtDM; nothing here computes loc://tab, "
        "so this calc never switches it afterwards"
    )
    assert expected in _all_warnings(wire)


def test_any_change_calc_with_an_initial_value_that_is_no_page_keeps_the_ui_page(tmp_path, monkeypatch):
    """caQtDM ignores setCurrentIndex with an index that names no page: the container keeps currentIndex."""
    body = _calc(variable="tab", signal="onAnyChange", calc="SINH(A)", channel="SR:a", initial="5")
    wire, _ = _convert(tmp_path, body + _container(current=1), _emit(), monkeypatch)
    assert _tabs_node(wire)["props"]["activeTab"] == 1
    assert any("page switch" in w and "opens on its current page" in w for w in _all_warnings(wire))


@pytest.mark.parametrize("signal", ["TriggerZeroToOne", "TriggerOneToZero"])
def test_calc_that_is_not_computed_switches_nothing_and_the_container_keeps_its_page(tmp_path, monkeypatch, signal):
    """A rise or fall switches only on computed edges (cacalc.cpp:112-125), never at open (initialValue is also
    its previous value, cacalc.h:116), and nothing computes the calc: the container opens on currentIndex and
    the calc warns."""
    body = _calc(variable="tab", signal=signal, calc="SINH(A)", channel="SR:a", initial="0")
    wire, _ = _convert(tmp_path, body + _container(current=1), _emit(), monkeypatch)
    warnings = _all_warnings(wire)
    assert any(NOT_CONVERTED in w for w in warnings)
    assert any("page switch" in w and "not carried" in w for w in warnings)
    tabs = _tabs_node(wire)
    assert "pageChannel" not in tabs["props"]
    assert tabs["props"]["activeTab"] == 1
    assert not any("tabs" in w for w in _warnings(tabs))


def test_carried_signal_calc_leaves_soft_uncarried(tmp_path, monkeypatch):
    wire, ctx = _convert(tmp_path, _calc() + _container(), _emit(), monkeypatch)
    assert "loc://page" not in ctx.soft_uncarried


def test_calc_with_an_uncarried_emit_signal_keeps_its_warning(tmp_path, monkeypatch):
    label = f'<widget class="caLabel" name="lbl">{_geom(5, 5, 50, 20)}{_str("text", "x")}</widget>'
    connections = _emit() + _connection("calc", "emitSignal(int)", "lbl", "setText(QString)")
    wire, ctx = _convert(tmp_path, _calc() + _container() + label, connections, monkeypatch)
    assert any(EVENT in w for w in _all_warnings(wire))
    assert "loc://page" not in ctx.soft_uncarried
    assert "loc://page" in ctx.soft_display_only
    assert "pageChannel" in _tabs_node(wire)["props"]


def test_page_channel_is_not_a_shown_value(tmp_path):
    """A container is not a reader of its page channel: no reader warning names it."""
    pages = f'<widget class="QWidget" name="p0"/><widget class="QWidget" name="p1">{_calc(initial="1")}</widget>'
    wire = _wire(tmp_path, _container(pages=pages), _emit())
    assert not any("starts at" in w for w in _warnings(_tabs_node(wire)))


# --- double tabs -------------------------------------------------------------------------------------


def _double(names: list[str], name: str = "dt") -> str:
    pages = "".join(f'<widget class="QWidget" name="{page}"/>' for page in names)
    items = _str("itemsHorizontal", "A;B") + _str("itemsVertical", "one;two")
    return f'<widget class="caDoubleTabWidget" name="{name}">{_geom(200, 10, 300, 200)}{items}{pages}</widget>'


def test_out_of_order_double_tab_is_row_major_with_a_page_grid(tmp_path):
    body = _choice() + _double(["Page_1_1", "Page_0_0", "Page_1_0", "Page_0_1"])
    wire = _wire(tmp_path, body, _connection("choice", "clicked(int)", "dt", "setRow(int)"))
    dt = _tabs_node(wire)
    assert dt["props"]["pageGrid"] == {"columns": 2, "rowBar": True, "rowTitles": ["one", "two"]}
    # Two bars: column c is titled by page (0, c), row r by rowTitles[r] (spec README, pageGrid.rowTitles).
    assert dt["props"]["tabs"] == ["A", "B", "two", "two / B"]
    assert len(dt["children"]) == 4
    assert _named(wire, "pv-radio-group")[0]["props"]["selectsPage"] == {"target": dt["id"], "axis": "row"}


def test_double_tab_pages_are_reordered_by_name(tmp_path):
    """The page named Page_r_c is emitted at r * columns + c."""
    names = ["Page_1_1", "Page_0_0", "Page_1_0", "Page_0_1"]
    pages = "".join(
        f'<widget class="QWidget" name="{page}">{_entry(name="e_" + page, channel="SR:" + page)}</widget>'
        for page in names
    )
    items = _str("itemsHorizontal", "A;B") + _str("itemsVertical", "one;two")
    body = f'<widget class="caDoubleTabWidget" name="dt">{_geom(200, 10, 300, 200)}{items}{pages}</widget>'
    wire = _wire(tmp_path, body)
    dt = _tabs_node(wire)
    channels = [page["children"][0]["props"]["pv"] for page in dt["children"]]
    assert channels == ["SR:Page_0_0", "SR:Page_0_1", "SR:Page_1_0", "SR:Page_1_1"]


def test_calc_into_a_double_tab_column_has_axis_column(tmp_path):
    wire = _wire(tmp_path, _calc() + _double(["Page_0_0", "Page_0_1"]), _emit(receiver="dt", slot="setCol(int)"))
    dt = _tabs_node(wire)
    assert dt["props"]["pageChannel"]["axis"] == "column"
    assert dt["props"]["pageGrid"] == {"columns": 2, "rowBar": True, "rowTitles": ["one"]}


@pytest.mark.parametrize("names", [["Page_0_0", "Page_1_1"], ["p0", "p1"], ["Page_0_0", "Page_0_0"]])
def test_sparse_or_unparsed_double_tab_selects_nothing_and_warns(tmp_path, names):
    wire = _wire(tmp_path, _choice() + _double(names), _connection("choice", "clicked(int)", "dt", "setRow(int)"))
    dt = _tabs_node(wire)
    assert "pageGrid" not in dt["props"]
    choice = _named(wire, "pv-radio-group")[0]
    assert "selectsPage" not in choice["props"]
    assert any("Page_<row>_<col>" in w for w in _warnings(choice))


def test_set_current_index_into_a_double_tab_warns_and_selects_nothing(tmp_path):
    body = _choice() + _double(["Page_0_0", "Page_0_1"])
    wire = _wire(tmp_path, body, _connection("choice", "clicked(int)", "dt", "setCurrentIndex(int)"))
    choice = _named(wire, "pv-radio-group")[0]
    assert "selectsPage" not in choice["props"]
    assert any("ignores the index" in w for w in _warnings(choice))


# --- guards (guarded senders) -----------------------------------------------------------------


def _stack(page0: str, page1: str, name: str = "stack", current: int = 0) -> str:
    pages = f'<widget class="QWidget" name="s0">{page0}</widget><widget class="QWidget" name="s1">{page1}</widget>'
    return f'<widget class="QStackedWidget" name="{name}">{_geom(200, 10, 300, 200)}{_num("currentIndex", current)}{pages}</widget>'


def test_switched_stack_lifts_the_page_guard_for_writers_and_includes(tmp_path):
    body = _calc() + _stack("", _entry() + _include())
    wire = _wire(tmp_path, body, _emit(receiver="stack"))
    stack = _tabs_node(wire)
    entry, include = stack["children"][1]["children"]
    assert entry["props"].get("enabled") is not False
    assert include.get("props", {}).get("visible") is not False
    assert not any("not its current page" in w for w in _all_warnings(wire))


@pytest.mark.parametrize(
    ("signal", "calc"), [("onFirstChange", ""), ("onFirstChange", "SINH(A)"), ("onAnyChange", "SINH(A)")]
)
def test_stack_opened_once_guards_every_page_but_its_initial_one(tmp_path, signal, calc):
    """A first-change calc selects the initialValue page at open and never another (cacalc.cpp:83-89), so caQtDM
    shows that page only, whether the calc is converted or not. An any-change calc that is not converted opens
    the stack on that page too, and the converted stack never switches after it; the pages caQtDM reaches later
    are not known. Either way the initialValue page is the current one, and a writer on any other page of the
    switchable converted stack stays read-only (fail-closed)."""
    body = _calc(signal=signal, initial="1", calc=calc, channel="SR:a" if calc else "")
    body += _stack(_entry(name="e0"), _entry(name="e1"))
    wire = _wire(tmp_path, body, _emit(receiver="stack"))
    stack = _tabs_node(wire)
    assert stack["props"]["activeTab"] == (1 if signal == "onAnyChange" else 0)
    if signal == "onFirstChange":
        assert stack["props"]["pageChannel"]["trigger"] == "first"
    (on_zero,) = stack["children"][0]["children"]
    (on_one,) = stack["children"][1]["children"]
    assert on_zero["props"]["enabled"] is False
    assert on_one["props"].get("enabled") is not False
    assert "stack: page 0 is not its current page 1; the writers inside are made read-only: e0" in _all_warnings(wire)


def test_unswitched_stack_keeps_the_page_guard(tmp_path):
    wire = _wire(tmp_path, _stack("", _entry()))
    (entry,) = _tabs_node(wire)["children"][1]["children"]
    assert entry["props"]["enabled"] is False


def test_hidden_page_sender_keeps_selects_page_and_blocks_its_writes(tmp_path):
    """A sender on a page nothing switches to: caQtDM never shows it, but the converted stack is a
    switchable container, so the sender's writes are blocked while it still switches pages."""
    body = _container() + _stack("", _message())
    wire = _wire(tmp_path, body, _press())
    button = _named(wire, "pv-button")[0]
    assert button["props"]["selectsPage"]["target"] == _tabs_node(wire)["id"]
    assert button["props"].get("enabled") is not False
    assert "not its current page" in button["props"]["writesBlockedReason"]
    stack = _tabs_node(wire, 1)
    assert any("have their writes blocked" in w and "btn" in w for w in _warnings(stack))


def test_sender_on_a_computed_channel_blocks_its_writes(tmp_path):
    body = _calc(name="sum", variable="sum", calc="A+1", channel="SR:a", signal=None) + _container()
    body += _message(extra="").replace(_str("channel", "SR:set"), _str("channel", "sum"))
    wire = _wire(tmp_path, body, _press())
    button = _named(wire, "pv-button")[0]
    assert "computed soft channel" in button["props"]["writesBlockedReason"]
    assert "selectsPage" in button["props"]
    assert any("its writes are blocked, and it still switches pages" in w for w in _warnings(button))


#: A sender's channel that never connects: a prefix CANOPY does not serve, or a macro the caFrame leaves unresolved.
_NEVER_CONNECTS = {
    "prefix": lambda name: _on(name, "modbus://a/1"),
    "macro": lambda name: _frame(_on(name, "SR:$(NOBODY)"), _str("macro", "A=1")),
}


def _on(name: str, channel: str) -> str:
    return _message(name).replace(_str("channel", "SR:set"), _str("channel", channel))


@pytest.mark.parametrize("sender", _NEVER_CONNECTS.values(), ids=_NEVER_CONNECTS)
def test_sender_whose_channel_never_connects_is_not_said_to_switch(tmp_path, sender):
    """The viewer selects no page while the channel is not connected, so the warning says so. The button keeps
    its page switch and its blocked writes."""
    wire = _wire(tmp_path, _container() + sender("btn"), _press())
    button = _named(wire, "pv-button")[0]
    assert "selectsPage" in button["props"]
    assert button["props"].get("enabled") is not False
    reason = button["props"]["writesBlockedReason"].removeprefix("Writes blocked: ")
    assert guards.WRITES_BLOCKED_NEVER_CONNECTS_WARNING.format(widget="btn", reason=reason) in _warnings(button)
    assert not any("still switch" in w for w in _all_warnings(wire))


@pytest.mark.parametrize("sender", _NEVER_CONNECTS.values(), ids=_NEVER_CONNECTS)
def test_hidden_sender_whose_channel_never_connects_is_not_said_to_switch(tmp_path, sender):
    """The parent's warning names it apart from a sender whose channel can connect."""
    body = _container() + _stack("", _message("good") + sender("bad"))
    wire = _wire(tmp_path, body, _press("good") + _press("bad"))
    reason = "page 1 is not its current page 0"
    blocked = [w for w in _warnings(_tabs_node(wire, 1)) if "have their writes blocked" in w]
    assert blocked == [
        guards.CONTAINER_BLOCKED_WARNING.format(widget="stack", reason=reason, names="good"),
        guards.CONTAINER_BLOCKED_NEVER_CONNECTS_WARNING.format(widget="stack", reason=reason, names="bad"),
    ]
    assert all("selectsPage" in b["props"] for b in _named(wire, "pv-button"))


def test_disable_channel_sender_keeps_its_rule(tmp_path):
    """A carried disableChannel rule is caQtDM's own disabling: the runtime neither writes nor switches
    while it disables the button; no enabled false, no blocked writes."""
    wire = _wire(tmp_path, _message(extra=_str("disableChannel", "SR:busy")) + _container(), _press())
    button = _named(wire, "pv-button")[0]
    assert any(rule["targetProperty"] == "enabled" for rule in button.get("rules", []))
    assert button["props"].get("enabled") is not False
    assert "writesBlockedReason" not in button["props"]
    assert "selectsPage" in button["props"]


def test_sender_under_a_disabled_ancestor_is_disabled(tmp_path):
    body = _frame(_message(), _bool("enabled", False)) + _container()
    wire = _wire(tmp_path, body, _press())
    button = _named(wire, "pv-button")[0]
    assert button["props"]["enabled"] is False
    assert "writesBlockedReason" not in button["props"]


def test_channel_less_sender_under_a_disabled_ancestor_is_disabled(tmp_path):
    button = _message().replace(_str("channel", "SR:set"), "")
    wire = _wire(tmp_path, _frame(button, _bool("enabled", False)) + _container(), _press())
    assert _named(wire, "pv-button")[0]["props"]["enabled"] is False


def test_sender_with_an_uncarried_soft_disable_channel_is_disabled_with_a_warning(tmp_path):
    body = _calc(name="busy", variable="busy", calc="A+", channel="SR:a", signal=None)
    body += _message(extra=_str("disableChannel", "busy")) + _container()
    wire = _wire(tmp_path, body, _press())
    button = _named(wire, "pv-button")[0]
    assert button["props"]["enabled"] is False
    assert any("disableChannel" in w for w in _warnings(button))
    assert "writesBlockedReason" not in button["props"]


@pytest.mark.parametrize("signal", ["onAnyChange", "TriggerZeroToOne"])
def test_stack_a_mixed_and_or_calc_switches_keeps_its_other_pages_guarded(tmp_path, monkeypatch, signal):
    """The page switch is carried; a writer on a page that is not shown at open stays read-only."""
    entry = f'<widget class="caTextEntry" name="entry">{_geom(5, 5, 80, 20)}{_str("channel", "SR:set")}</widget>'
    stack = (
        f'<widget class="QStackedWidget" name="tabs">{_geom(0, 0, 200, 100)}'
        f'<widget class="QWidget" name="p0"/><widget class="QWidget" name="p1">{entry}</widget></widget>'
    )
    for calc, writable in (("A=1", True), ("A=1||A=2&&A#3", False)):
        body = _calc(variable="tab", signal=signal, calc=calc, channel="SR:a") + stack
        wire, _ = _convert(tmp_path, body, _emit(), monkeypatch)
        assert "pageChannel" in _tabs_node(wire)["props"]
        (node,) = _named(wire, "pv-text-input")
        assert (node["props"].get("enabled") is not False) is writable
