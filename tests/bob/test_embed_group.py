"""An embedded display's ``group_name`` -> the embed's ``group``; group nodes carry ``name``.

Phoebus shows only the children of the named top-level group of the embedded display
(the whole display when no group has that name). The EDM converter's symbol script, which
switches ``group_name`` on a PV value, is lowered to a rule on ``group``.
"""

from __future__ import annotations

from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.react import convert_bytes

_SYMBOL_SCRIPT = """<scripts><script file="EmbeddedPy"><text><![CDATA[# pvs[0] = $(device):LOCK
from org.csstudio.display.builder.runtime.script import PVUtil
val = PVUtil.getDouble(pvs[0])
if -1.0 <= val < 0.0:
    widget.setPropertyValue('group_name', 'EDM Group 0')
elif 1.0 <= val < 99.0:
    widget.setPropertyValue('group_name', 'EDM Group 1')
elif 0.0 <= val < 1.0:
    widget.setPropertyValue('group_name', 'EDM Group 2')
else:
    widget.setPropertyValue('group_name', 'EDM Group 0')
]]></text><pv_name>$(device):LOCK</pv_name></script></scripts>"""


def _nodes(*widgets: str) -> list[dict]:
    data = ('<display version="2.0.0"><name>Embed</name>' + "".join(widgets) + "</display>").encode()
    wire = to_wire_dict(convert_bytes(data, kind="bob"))
    assert validate_screen_json(wire) == []
    return wire["root"]["children"]


def _embed(extra: str) -> str:
    return (
        '<widget type="embedded"><name>E</name><file>child.bob</file><width>32</width><height>24</height>'
        + extra
        + "</widget>"
    )


def test_the_group_name_is_the_embeds_group_without_a_warning():
    (embed,) = _nodes(_embed("<group_name>G1</group_name>"))
    assert embed["props"]["group"] == "G1"
    assert not embed.get("warnings")


def test_a_group_name_macro_is_carried_in_the_one_spelling():
    (embed,) = _nodes(_embed("<group_name>$(G)</group_name>"))
    assert embed["props"]["group"] == "${G}"


def test_no_group_name_no_group():
    (embed,) = _nodes(_embed(""))
    assert "group" not in embed["props"]


def test_every_group_carries_its_name():
    plain, boxed = _nodes(
        '<widget type="group"><name>EDM Group 0</name><style>3</style>'
        '<widget type="label"><name>L</name><text>t</text></widget></widget>',
        '<widget type="group"><name>Box</name><style>0</style>'
        '<widget type="label"><name>L</name><text>t</text></widget></widget>',
    )
    assert (plain["type"], plain["props"]["name"]) == ("group", "EDM Group 0")
    assert (boxed["type"], boxed["props"]["name"]) == ("group-box", "Box")


def test_the_edm_symbol_script_is_a_rule_on_the_group():
    (embed,) = _nodes(_embed("<group_name>EDM Group 0</group_name>" + _SYMBOL_SCRIPT))
    assert embed["props"]["group"] == "EDM Group 0"
    (rule,) = embed["rules"]
    assert rule["targetProperty"] == "group"
    assert rule["pvs"] == [{"name": "${device}:LOCK", "trigger": True}]
    assert [c["value"] for c in rule["conditions"]] == ["EDM Group 0", "EDM Group 1", "EDM Group 2"]
    assert [c["expression"] for c in rule["conditions"]] == [
        "{0} >= -1.0 and {0} < 0.0",
        "{0} >= 1.0 and {0} < 99.0",
        "{0} >= 0.0 and {0} < 1.0",
    ]
    assert rule["default"] == "EDM Group 0"
    assert not embed.get("warnings")
    assert "EmbeddedPy" not in (embed.get("meta") or {}).get("comment", "")


def test_a_script_that_does_more_stays_unlowered():
    script = _SYMBOL_SCRIPT.replace("else:\n", "else:\n    print(val)\n")
    (embed,) = _nodes(_embed("<group_name>EDM Group 0</group_name>" + script))
    assert not embed.get("rules")
    assert embed["warnings"]
