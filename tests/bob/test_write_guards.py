"""Write guards of the Phoebus source: confirmation dialog, password, ``enabled`` and ``bit``."""

from __future__ import annotations

import hashlib
import json
import logging

import pytest

from pydmconverter.bob.bob_qt import WRITER_TYPES
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes, convert_folder


def _display(*widgets: str) -> bytes:
    return ('<display version="2.0.0"><name>Guards</name>' + "".join(widgets) + "</display>").encode()


def _nodes(*widgets: str) -> list[dict]:
    wire = to_wire_dict(convert_bytes(_display(*widgets), kind="bob"))
    assert validate_screen_json(wire) == []
    return wire["root"]["children"]


_WRITE = (
    '<actions><action type="write_pv"><pv_name>Dev:Reset</pv_name><value>1</value>'
    "<description>Reset</description></action></actions>"
)


def _button(extra: str = "", actions: str = _WRITE) -> str:
    return f'<widget type="action_button" version="3.0.0"><name>Reset</name>{actions}{extra}</widget>'


def test_a_confirmed_action_button_asks_with_its_message():
    (button,) = _nodes(
        _button("<show_confirm_dialog>true</show_confirm_dialog><confirm_message>Reset $(DEV)?</confirm_message>")
    )
    assert button["props"]["confirmWrites"] is True
    assert button["props"]["confirmText"] == "Reset ${DEV}?"
    (node,) = convert_bytes(
        _display(_button("<show_confirm_dialog>true</show_confirm_dialog>")), kind="bob"
    ).root.children
    assert "show_confirm_dialog" not in node.dropped_props


def test_no_dialog_when_the_source_asks_for_none():
    plain, off = _nodes(_button(), _button("<show_confirm_dialog>false</show_confirm_dialog>"))
    assert "confirmWrites" not in plain["props"] and "confirmWrites" not in off["props"]


def test_a_bool_button_confirmed_on_one_edge_is_confirmed_on_every_write():
    both, push = _nodes(
        '<widget type="bool_button"><name>B</name><pv_name>Dev:On</pv_name>'
        "<show_confirm_dialog>1</show_confirm_dialog></widget>",
        '<widget type="bool_button"><name>P</name><pv_name>Dev:On</pv_name>'
        "<show_confirm_dialog>2</show_confirm_dialog></widget>",
    )
    assert both["props"]["confirmWrites"] is True and push["props"]["confirmWrites"] is True
    assert not any("confirmation" in w for w in both.get("warnings", []))
    assert any("Phoebus asks only on push" in w for w in push["warnings"])


def test_a_rule_on_the_dialog_leaves_it_always_on():
    (choice,) = _nodes(
        '<widget type="choice"><name>C</name><pv_name>Dev:Mode</pv_name>'
        '<rules><rule name="r" prop_id="show_confirm_dialog" out_exp="false">'
        '<exp bool_exp="pv0 == 1"><value>true</value></exp><pv_name>Dev:Expert</pv_name></rule></rules></widget>'
    )
    assert choice["props"]["confirmWrites"] is True
    assert any("always asked for" in w for w in choice["warnings"])


_OPEN = '<action type="open_display"><file>next.bob</file><target>tab</target><description>Next</description></action>'


def _digest(props: dict, password: str) -> str:
    """The digest ``writePasswordHash`` holds for ``password``: SHA-256 of salt + password."""
    hashed = props["writePasswordHash"]
    assert hashed["algorithm"] == "sha-256"
    return hashlib.sha256((hashed["salt"] + password).encode()).hexdigest()


def test_a_password_keeps_every_action_and_carries_its_hash():
    (button,) = _nodes(
        _button(
            "<show_confirm_dialog>true</show_confirm_dialog><password>1234</password>",
            actions=f"<actions>{_WRITE[9:-10]}{_OPEN}</actions>",
        )
    )
    assert button["type"] == "regular-button"
    assert [a["type"] for a in button["props"]["actions"]] == ["write_pv", "open_display"]
    assert button["props"]["writePasswordHash"]["digest"] == _digest(button["props"], "1234")
    assert button["props"]["confirmWrites"] is True
    assert any(w.startswith("Reset: asks for its password") for w in button["warnings"])
    assert "1234" not in json.dumps(button)


def test_a_password_on_a_script_only_button_keeps_the_script_and_its_guard():
    # As the reboot buttons of the control-room screens: one embedded script, a dialog
    # and a password. The script is carried as run_script, which the runtime does not run;
    # the guard stays with it, so a runtime that ran it would still ask.
    script = (
        '<actions execute_as_one="true"><action type="execute"><script file="EmbeddedPy">'
        "<text>PVUtil.writePV('Dev:Power', 2, 1000)</text></script>"
        "<description>Power off and on</description></action></actions>"
    )
    (button,) = _nodes(
        _button(
            "<show_confirm_dialog>true</show_confirm_dialog><confirm_message>Reboot?</confirm_message>"
            "<password>1234</password>",
            actions=script,
        )
    )
    props = button["props"]
    assert button["type"] == "regular-button"
    assert props["actions"] == [{"type": "run_script", "description": "Power off and on"}]
    assert "actionsAsMenu" not in props and "actionsOn" not in props
    assert props["confirmWrites"] is True and props["confirmText"] == "Reboot?"
    assert props["writePasswordHash"]["digest"] == _digest(props, "1234")
    assert any("written as run_script" in w for w in button["warnings"])
    assert any(w.startswith("Reset: asks for its password") for w in button["warnings"])
    assert "1234" not in json.dumps(button)


def test_a_password_on_a_bool_button_keeps_it_a_button():
    (button,) = _nodes(
        '<widget type="bool_button"><name>B</name><pv_name>Dev:On</pv_name><password>x</password>'
        "<show_confirm_dialog>1</show_confirm_dialog>"
        '<on_color><color red="0" green="255" blue="0"/></on_color></widget>'
    )
    assert button["type"] == "pv-button"
    assert button["props"]["pv"] == "Dev:On"
    assert button["props"]["writePasswordHash"]["digest"] == _digest(button["props"], "x")
    assert not any("read-only" in w for w in button["warnings"])


def test_one_password_hashes_apart_on_two_widgets():
    a, b = _nodes(
        '<widget type="bool_button"><name>A</name><pv_name>Dev:On</pv_name><password>x</password></widget>',
        '<widget type="bool_button"><name>B</name><pv_name>Dev:On</pv_name><password>x</password></widget>',
    )
    assert a["props"]["writePasswordHash"]["salt"] != b["props"]["writePasswordHash"]["salt"]
    assert a["props"]["writePasswordHash"]["digest"] != b["props"]["writePasswordHash"]["digest"]


def test_the_hash_is_the_same_on_every_conversion():
    widget = '<widget type="bool_button"><name>B</name><pv_name>Dev:On</pv_name><password>x</password></widget>'
    assert _nodes(widget) == _nodes(widget)


def test_a_password_without_the_dialog_is_asked_for_all_the_same():
    (button,) = _nodes(_button("<password>1234</password>"))
    assert "writePasswordHash" in button["props"]
    assert any("Phoebus asks for it only with the confirmation dialog" in w for w in button["warnings"])


def test_a_password_written_with_a_macro_disables_the_widget():
    (button,) = _nodes(_button("<show_confirm_dialog>true</show_confirm_dialog><password>$(PW)</password>"))
    assert button["props"]["enabled"] is False
    assert "writePasswordHash" not in button["props"]
    assert any("its password is a macro" in w for w in button["warnings"])


_SECRET = "s3cr3t-pw"


def test_no_output_file_and_no_report_holds_the_password(tmp_path, caplog):
    source = tmp_path / "in"
    source.mkdir()
    (source / "guarded.bob").write_bytes(
        _display(
            _button(f"<show_confirm_dialog>true</show_confirm_dialog><password>{_SECRET}</password>"),
            f'<widget type="bool_button"><name>B</name><pv_name>Dev:On</pv_name><password>{_SECRET}</password></widget>',
            f'<widget type="choice"><name>C</name><pv_name>Dev:Mode</pv_name><password>{_SECRET}</password></widget>',
            f'<widget type="no_such_widget"><name>U</name><password>{_SECRET}</password></widget>',
        )
    )
    out = tmp_path / "out"
    with caplog.at_level(logging.DEBUG):
        found, failed = convert_folder(source, out)
    assert (found, failed) == (1, [])
    written = [path.read_text() for path in out.rglob("*") if path.is_file()]
    assert written and all(_SECRET not in text for text in written)
    assert _SECRET not in caplog.text
    wire = to_wire_dict(convert_bytes((source / "guarded.bob").read_bytes(), kind="bob"))
    assert _SECRET not in json.dumps(wire)


def test_a_bool_button_on_one_bit_keeps_writing_that_bit():
    (button,) = _nodes('<widget type="bool_button"><name>B</name><pv_name>Dev:Word</pv_name><bit>5</bit></widget>')
    assert button["type"] == "pv-button"
    assert (button["props"]["pv"], button["props"]["readbackPV"], button["props"]["bit"]) == ("Dev:Word", "Dev:Word", 5)
    assert not any("read-only" in w for w in button.get("warnings", []))


def test_a_checkbox_on_one_bit_keeps_writing_that_bit():
    (box,) = _nodes('<widget type="checkbox"><name>C</name><pv_name>Dev:Word</pv_name><bit>2</bit></widget>')
    assert (box["type"], box["props"]["bit"]) == ("pv-checkbox", 2)


def test_an_led_on_one_bit_keeps_its_led_look():
    whole, one = _nodes(
        '<widget type="led"><name>L</name><pv_name>Dev:Word</pv_name><bit>-1</bit></widget>',
        '<widget type="led"><name>M</name><pv_name>Dev:Word</pv_name><bit>3</bit></widget>',
    )
    assert whole["type"] == one["type"] == "pv-led"
    assert "bit" not in whole["props"]
    assert one["props"]["bit"] == 3
    assert (one["props"]["onColor"], one["props"]["offColor"]) == ("#00ff00", "#3c643c")
    assert not one.get("warnings")


def test_a_password_on_a_bool_button_on_one_bit_keeps_writing_that_bit():
    (button,) = _nodes(
        '<widget type="bool_button"><name>B</name><pv_name>Dev:Word</pv_name><bit>4</bit><password>x</password></widget>'
    )
    assert (button["type"], button["props"]["bit"]) == ("pv-button", 4)
    assert "writePasswordHash" in button["props"]


def test_an_enabled_writer_is_unchanged():
    (entry,) = _nodes(
        '<widget type="textentry"><name>E</name><pv_name>Dev:Set</pv_name><enabled>true</enabled></widget>'
    )
    assert entry["type"] == "pv-text-input"


@pytest.mark.parametrize("kind", ["bool_button", "checkbox", "slide_button"])
@pytest.mark.parametrize("bit", ["<bit>0</bit>", ""])
def test_bit_0_the_phoebus_default_writes_only_bit_0(kind, bit):
    (control,) = _nodes(f'<widget type="{kind}"><name>B</name><pv_name>Dev:On</pv_name>{bit}</widget>')
    assert control["type"] != "pv-led"
    assert control["props"]["bit"] == 0


def test_bit_0_on_an_led_selects_bit_0():
    (led,) = _nodes('<widget type="led"><name>L</name><pv_name>Dev:Word</pv_name><bit>0</bit></widget>')
    assert (led["type"], led["props"]["bit"]) == ("pv-led", 0)


def _entry(body: str) -> str:
    return f'<widget type="textentry"><name>E</name><pv_name>Dev:Set</pv_name>{body}</widget>'


def _enabled_rule(exp: str, value: str = "<value>false</value>", pv: str = "Dev:Lock", out_exp: str = "false") -> str:
    return (
        f'<rules><rule name="lock" prop_id="enabled" out_exp="{out_exp}">'
        f'<exp bool_exp="{exp}">{value}</exp><pv_name>{pv}</pv_name></rule></rules>'
    )


def test_an_enabled_rule_that_is_not_lowered_disables_the_writer():
    unsupported, computed, formula = _nodes(
        _entry(_enabled_rule("pvStr0.startsWith(&quot;A&quot;)")),
        _entry(_enabled_rule("pv0 == 1", "<expression>pv0 == 0</expression>", out_exp="true")),
        _entry(_enabled_rule("pv0 == 1", pv="=pv('A')+foo('B')")),
    )
    for entry in (unsupported, computed, formula):
        assert entry["type"] == "pv-text-input"
        assert entry["props"]["enabled"] is False
        assert "rules" not in entry
        assert any("disabled: its rule on enabled" in w for w in entry["warnings"])


def test_an_enabled_rule_that_is_not_lowered_also_drops_the_lowered_ones():
    two = _enabled_rule("pv0 == 1").replace(
        "</rules>",
        '<rule name="odd" prop_id="enabled" out_exp="false"><exp bool_exp="pvStr0.startsWith(&quot;A&quot;)">'
        "<value>false</value></exp><pv_name>Dev:Mode</pv_name></rule></rules>",
    )
    (entry,) = _nodes(_entry(two))
    assert entry["props"]["enabled"] is False
    assert "rules" not in entry


def test_a_lowered_enabled_rule_alone_decides():
    (entry,) = _nodes(_entry(_enabled_rule("pv0 == 1")))
    assert "enabled" not in entry["props"]
    assert [rule["targetProperty"] for rule in entry["rules"]] == ["enabled"]


def test_an_enabled_rule_whose_value_is_not_a_bool_is_not_carried():
    arm, default, word = _nodes(
        _entry(_enabled_rule("pv0 == 1", "<value>$(LOCKVAL)</value>")),
        _entry("<enabled>$(EN)</enabled>" + _enabled_rule("pv0 == 1")),
        _entry(_enabled_rule("pv0 == 1", "<value>maybe</value>")),
    )
    for entry in (arm, default, word):
        assert entry["props"]["enabled"] is False
        assert "rules" not in entry
        assert any("is not true or false" in w for w in entry["warnings"])


@pytest.mark.parametrize("value", ["$(EN)", "$(EN=false)", "${EN=true}", "nope", ""])
@pytest.mark.parametrize("kind", sorted(WRITER_TYPES))
def test_an_enabled_that_is_not_true_or_false_disables_every_writer(kind, value):
    (node,) = _nodes(
        f'<widget type="{kind}"><name>W</name><pv_name>Dev:Set</pv_name><enabled>{value}</enabled></widget>'
    )
    if node["type"] == "unknown-widget":
        return  # a placeholder, which writes nothing
    if value == "":
        assert "enabled" not in node["props"]  # an empty prop is Phoebus's default: enabled
        return
    assert node["props"]["enabled"] is False
    assert any("disabled: its enabled" in w for w in node["warnings"])


def test_an_action_button_whose_enabled_is_a_macro_is_disabled():
    (button,) = _nodes(_button("<enabled>$(EN)</enabled>"))
    assert button["props"]["enabled"] is False
    assert [a["type"] for a in button["props"]["actions"]] == ["write_pv"]


@pytest.mark.parametrize(("value", "enabled"), [("false", False), (" FALSE ", False), ("0", False), ("true", None)])
def test_a_literal_enabled_is_read_as_phoebus_does(value, enabled):
    (entry,) = _nodes(_entry(f"<enabled>{value}</enabled>"))
    assert entry["props"].get("enabled") is enabled
    assert not any("disabled" in w for w in entry.get("warnings", []))


@pytest.mark.parametrize("kind", ["bool_button", "checkbox", "slide_button"])
@pytest.mark.parametrize("bit", ["40", "32", "-2", "two"])
def test_a_writer_on_a_bit_the_runtime_cannot_address_is_read_only(kind, bit):
    (led,) = _nodes(f'<widget type="{kind}"><name>B</name><pv_name>Dev:Word</pv_name><bit>{bit}</bit></widget>')
    assert led["type"] == "pv-led"
    assert any("shown read-only: its bit" in w for w in led["warnings"])
    assert "bit" not in led["props"]


@pytest.mark.parametrize("kind", ["bool_button", "checkbox", "slide_button"])
@pytest.mark.parametrize(("bit", "carried"), [("$(BIT)", "${BIT}"), ("${BIT=3}", "${BIT=3}"), (" $(BIT) ", "${BIT}")])
def test_a_writer_on_a_macro_bit_carries_it_for_the_runtime(kind, bit, carried):
    (control,) = _nodes(f'<widget type="{kind}"><name>B</name><pv_name>Dev:Word</pv_name><bit>{bit}</bit></widget>')
    assert control["type"] != "pv-led"
    assert control["props"]["bit"] == carried
    assert not any("read-only" in w for w in control.get("warnings", []))


@pytest.mark.parametrize("kind", ["bool_button", "checkbox", "slide_button"])
def test_a_writer_on_the_whole_value_or_bit_31_stays_a_writer(kind):
    whole, top = _nodes(
        f'<widget type="{kind}"><name>A</name><pv_name>Dev:Word</pv_name><bit>-1</bit></widget>',
        f'<widget type="{kind}"><name>B</name><pv_name>Dev:Word</pv_name><bit>31</bit></widget>',
    )
    assert whole["type"] == top["type"] != "pv-led"
    assert "bit" not in whole["props"] and top["props"]["bit"] == 31


def test_an_led_on_a_macro_bit_carries_it():
    (led,) = _nodes('<widget type="led"><name>L</name><pv_name>Dev:Word</pv_name><bit>$(N)</bit></widget>')
    assert (led["type"], led["props"]["bit"]) == ("pv-led", "${N}")


def _script(text: str, pv: str = "Dev:Lock") -> str:
    return (
        f'<scripts><script file="EmbeddedPy"><text><![CDATA[{text}]]></text><pv_name>{pv}</pv_name></script></scripts>'
    )


@pytest.mark.parametrize(
    "text",
    [
        'widget.setPropertyValue("enabled", PVUtil.getInt(pvs[0]) == 1)',
        "widget.setPropertyValue( 'enabled' , False)",
        "w = ScriptUtil.findWidgetByName(widget, 'E')\nw.setPropertyValue('enabled', True)",
        "widget.propEnabled().setValue(PVUtil.getInt(pvs[0]) == 1)",
    ],
)
def test_a_script_that_sets_enabled_disables_the_widget(text):
    entry, button = _nodes(_entry(_script(text)), _button(_script(text)))
    for node in (entry, button):
        assert node["props"]["enabled"] is False
        assert any("disabled: a script sets its enabled" in w for w in node["warnings"])


def test_a_script_that_sets_another_property_leaves_enabled_alone():
    (entry,) = _nodes(_entry(_script('widget.setPropertyValue("visible", PVUtil.getInt(pvs[0]) == 1)')))
    assert "enabled" not in entry["props"]
