"""The converter's props are the ones the spec declares: by value, by key, and by enum.

``data/spec-widgets/*.json`` are byte copies of every widget definition canopy-spec releases, taken from the
commit the vendored screen schema comes from (``pydmconverter/ir/data/VENDORED_SCHEMA.md``).
:func:`test_prop_schema` validates the props of every node of every caQtDM, PyDM, Phoebus and EDM golden with
plain Draft-7 against its type's ``propSchema``, as canopy's linter does (the check
runs before the release is cut; ``tests/caqtdm/test_corpus.py::test_corpus_prop_schema`` is its twin over the
pinned caQtDM corpus). A rejection is fixed in the spec definition or in the converter, never by widening only
the vendored copy.

The key checks below go further where a ``propSchema`` allows extra keys: every prop the converter can write on
the checked types (its registry targets, the node props a front-end sets on any type, and the props of real
conversions) is declared by the definition or by the screen schema's common widget props, and every converted
value of an enumerated prop on those types and on the writer types is one of its enum values.

The registry half pins the props added to the spec for caQtDM screens. Each is keyed by a
caQtDM-only Qt key (``ca`` + the IR prop name), never a Qt property name and never a key the
Phoebus path maps to, so PyDM, EDM and Phoebus output cannot pick them up.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from jsonschema import Draft7Validator

from pydmconverter.bob.bob_qt import BOB_TO_QT_PROP
from pydmconverter.bob.ir_adapter import bob_file_to_ir
from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.ir.emit import to_wire_dict
from pydmconverter.ir.registry import VendoredRegistry
from pydmconverter.ir.schema import validate_screen_json
from pydmconverter.ir.source import NODE_PROPS
from pydmconverter.react import convert_bytes

SPEC_WIDGETS = Path(__file__).parent / "data" / "spec-widgets"
SCHEMA = Path(__file__).parents[2] / "pydmconverter" / "ir" / "data" / "screen-ir.schema.json"
FIXTURES = Path(__file__).parents[1]
# The goldens test_prop_schema validates: (source, glob under tests/). PyDM goldens are written from
# tests/ui/fixtures by test_pydm_unchanged.py.
GOLDENS = (
    ("caqtdm", "caqtdm/fixtures/*.screen.json"),
    ("pydm", "caqtdm/pydm_expected/*.screen.json"),
    ("phoebus", "bob/fixtures/*.screen.json"),
    ("edm", "edm/fixtures/*.screen.json"),
)

# canopy-spec: screen-ir/widgets/<type>.json at 5c22e15, the vendored screen schema's commit:
# every widget definition the spec releases.
PINNED = {
    "absolute-canvas": "f75c993922f15ec8e01c213fae2d3ef01343ffb834ffd567fbd1a2bc81237cf6",
    "analog-clock": "cadd85c9983f38ad638431f6270da88b417d831abc03d9482fc9b27953d655ca",
    "arc": "ccd802d867266679a5d153d54ff602c79deee0023180db9fa0e49bd99730b752",
    "ellipse": "f27e62d9c8aa4a046c880d784472e5e4c76aa9c00c7db261afe903baf4d3fe5e",
    "embedded-display": "69c2e7ad45eb78f28a9c8ab6fd65d587277715dbbf5d948225c6690a789628f7",
    "frame": "695d80f3dce8fb140697f6b2aea236e985f07fcec44bb48692794ac72e846833",
    "group-box": "cfbcae42cec489a4644f01e030065c3da1fe5c9305e8aa3064f5084a35e7395b",
    "group": "e8e7de9b791f5d493c45ce59668b55c1a92d0413f4fb406ac99ad1e8482adf32",
    "image-view": "81b8e86010e3c2fe8b4d626925307e17dd8097279b868019cc86fbd5b85a54fa",
    "line": "76edaabe5d5f5f6e0ac905988b7533dc80e529fd63b236f8d88b5d3237f7549a",
    "live-image": "42bb44d473295a798cf87030666e61e837a75deda58a8585a29c68bd56d8eb25",
    "macro-chooser": "0ef5b1ba572fca458c74301c6f09699b7f1cec5e0150e69055b89edf6b112078",
    "polygon": "20f3f7345af9a12488dd3f5565bdb2eb2ef32e3f401b41d99472e130a084fbdf",
    "pv-button": "d4cb8179f2007fece495f19603b9c9361cb10c0ed465bd8a7a24067ab72194b3",
    "pv-byte-led": "10861ee1714a9756ac44376bb5071fe245c442233e4c2e7e71acfb88996116f9",
    "pv-checkbox": "aced49a1f78099798b4041b7d63c4dfc50d21b4ae2c5da0487c1f2217358c15d",
    "pv-enum-combobox": "f1ef544c481d60ae6557b2c3c5e119c87727bb4d3269c92d936fc42511239a7d",
    "pv-label": "e57cd48993650568092b5763da4c4efde3a2a36f91f947804c997cc885d47f36",
    "pv-led": "f676cf90295c696956723eeeb8baf60ee43203e94f6c0b9da553867499d1ee55",
    "pv-meter": "69f788f695c1381ae10700547379101cbff24aedd3ecc1a028df6b3cd592a89d",
    "pv-multi-state-led": "e767877c1eed5afd2765a34628bb5f347d41b1f615d8badbf2f795fc73819746",
    "pv-progress-bar": "46d57fa382f4071432d4160d117bbea3f5de88c330824c3e21c1a71cf080993e",
    "pv-radio-group": "52a36139a09376bd28bebfc7f72b65e912bd008ea59ff06e945edfa3af35ee0e",
    "pv-slider": "10983946c873d853cda8e91c0900c35c5aa8d78be167a0767b838f7944c91c70",
    "pv-spinbox": "3158ba3de8e6bd0c484feeb816208a7a6eb899fb2ca1ee086f8a37a74897f91b",
    "pv-table": "66bfa18944e76b09218bfc78a840d140798ecb81bb763c3693183b9c8491c7ec",
    "pv-tank": "dd37be24f19cd889bf57d53d308436d96255d04adf62dcaff74810abe93ddfca",
    "pv-text-input": "1c9d963af06170d44809f7b110e7ae1e2de9e3d1b3b1a7ee7b167b0d30abf484",
    "qwidget-container": "2a82d6dd9762c9ce4060d0b08b2e08803fdc1b74d2c708e0d276688fcf0b7a9c",
    "rectangle": "c5221a9e466fd41a17fc7e461ecc35f19db1a6c7c822ea3f3fa948f5c356df19",
    "regular-button": "c0db28dfe2cd13ee581afd657b30cdec6869a152563c86a580502521127dcaba",
    "related-display-button": "552620b87990de94703aade0b34b087e56bd0f9b2ac8aeea1a527cf0a3ac8b7f",
    "scroll-area": "3d8181d9071b0be09e30ca0501690bbb95e873a26cc0e7188947cc93f1396401",
    "shell-command-button": "26ab51c895f48d6e97c9d70c0e6bbaee403c13e8abc28e6055637ad70aafde31",
    "strip-chart": "6008f44fc8dfc2738339a9b3a04f83462655d2ecfdfae634465f6837ba342a97",
    "tabs": "2eb21c78853ad4970f9abb2a24bc0474f0b36bb41e669b13938d51c7e6174c2e",
    "text-label": "ef5465e3697cf0e861f56beea9c1ceecbe8b868fa6332558adf8ef29cb17c2f3",
    "unknown-widget": "b4c71d5d7dda52fe18584983b9dfc8bcf7d53792091b29a5e59143bde261ef70",
    "waterfall-plot": "f2ba15ea6b71baa45c46a7f92156663750f618279efe320f21c5383243f68add",
    "waveform-plot": "08005e10a6f1b1fea15bc520d78228877b4a84c1c3fa46773986948d81c3cb43",
    "waveform-table": "583973331e5a4024db8a5b3359da728fec109511687ce9822d4a2e384426ac4d",
    "xy-plot": "795b9cfc67c1053010aaebb825ade4ff97dcf071221a3cecdcc2caed4fadd561",
}
# Pinned types with no registry entry. ``unknown-widget`` is the placeholder a front end writes for a class it
# cannot map (builder.UNKNOWN_WIDGET_TYPE), so it has no Qt mapping; a type added here must have none.
UNREGISTERED: frozenset[str] = frozenset({"unknown-widget"})
# Registry targets the spec definition does not declare. Each propSchema allows extra keys, so Draft-7 would accept
# them, but a key the runtime reads belongs in the spec definition. None is left: the check fails on any new gap and
# on an entry here that is no longer one.
UNDECLARED_TARGETS: dict[str, set[str]] = {}

# The types real conversions already produce, whose converted props are checked key by key.
CONVERTED = (
    "analog-clock",
    "pv-byte-led",
    "pv-meter",
    "pv-multi-state-led",
    "pv-table",
    "pv-tank",
    "strip-chart",
    # Every caCartesianPlot is an xy-plot.
    "xy-plot",
    # caDoubleTabWidget's pageGrid.rowBar, caLabel's runs.
    "tabs",
    "text-label",
)
# The types whose converted enum values are checked: the converted ones above and the writer types.
ENUM_CHECKED = (*CONVERTED, "pv-button", "pv-checkbox", "pv-slider", "pv-spinbox", "pv-text-input")
# Enumerated props the converter writes for caQtDM: each must be seen in a converted document, so the
# enum check is not passed vacuously.
NEW_ENUM_PROPS = {
    ("pv-spinbox", "digitStepping"),
    ("pv-spinbox", "writeOn"),
    ("pv-text-input", "entryBase"),
    ("analog-clock", "timeSource"),
    # caByte / caBitnames cells and caBitnames alignment, the dials' face.
    ("pv-byte-led", "cellStyle"),
    ("pv-byte-led", "labelAlignment"),
    ("pv-meter", "faceFill"),
    # caCircularGauge externalScale.
    ("pv-meter", "scalePlacement"),
    # caStripPlot XaxisType and units.
    ("strip-chart", "timeAxis"),
    ("strip-chart", "elapsedUnit"),
    # caCartesianPlot eraseMode and plotMode.
    ("xy-plot", "eraseMode"),
    ("xy-plot", "plotMode"),
    # A caToggleButton's disconnected look.
    ("pv-checkbox", "disconnectedStyle"),
}
# Values of enumerated props nested in an item (``(type, path, value)``): each value must be seen in a
# converted document (caStripPlot FillUnder, the strip axes' channel and stated ends, caCartesianPlot's styles).
NEW_NESTED_ENUM_VALUES = {
    ("strip-chart", "traces.traceType", "fill"),
    ("strip-chart", "yAxes.minSource", "channel"),
    ("strip-chart", "yAxes.minSource", "stated"),
    ("strip-chart", "yAxes.maxSource", "channel"),
    ("strip-chart", "yAxes.maxSource", "stated"),
    *(
        ("xy-plot", "curves.traceType", value)
        for value in ("line", "none", "sticks", "horizontalSticks", "step", "fill")
    ),
}

# Phoebus widgets that reach both types with most of their props (no Phoebus golden has one).
BOB_WIDGETS = (
    '<widget type="tank"><name>T</name><pv_name>Dev:Level</pv_name><minimum>0</minimum><maximum>5</maximum>'
    "<limits_from_pv>false</limits_from_pv>"
    '<fill_color><color red="0" green="128" blue="0"/></fill_color>'
    '<empty_color><color red="0" green="0" blue="0"/></empty_color><scale_visible>false</scale_visible>'
    "<opposite_scale_visible>true</opposite_scale_visible><log_scale>true</log_scale>"
    "<border_alarm_sensitive>true</border_alarm_sensitive>"
    '<font><font family="Liberation Sans" style="BOLD" size="14.0"/></font>'
    '<foreground_color><color red="1" green="2" blue="3"/></foreground_color>'
    '<background_color><color red="4" green="5" blue="6"/></background_color>'
    "<horizontal>true</horizontal></widget>",
    '<widget type="stripchart"><name>C</name><title>Beam</title><start>10 minutes</start>'
    "<show_legend>true</show_legend><show_grid>true</show_grid>"
    '<foreground_color><color red="1" green="2" blue="3"/></foreground_color>'
    '<background_color><color red="4" green="5" blue="6"/></background_color><y_axes>'
    "<y_axis><title>mA</title><autoscale>true</autoscale><minimum>0</minimum><maximum>500</maximum></y_axis>"
    "<y_axis><title>V</title><log_scale>true</log_scale><visible>false</visible></y_axis></y_axes>"
    "<traces><trace><name>$(traces[0].y_pv)</name><y_pv>Dev:Cur</y_pv><axis>0</axis><trace_type>1</trace_type>"
    '<color><color red="255" green="0" blue="0"/></color><line_width>3</line_width></trace>'
    "<trace><y_pv>Dev:Volt</y_pv><axis>1</axis><visible>false</visible></trace></traces></widget>",
)

# The props each spec bump added for caQtDM screens -> the caQtDM-only Qt key that carries it.
# ``frame`` keeps the keys its lowering already writes (graphics.FRAME_QT_KEYS).
CAQTDM_KEYS = {
    "image-view": {
        "caContentRotation": "contentRotation",
        "caFrameChannel": "frameChannel",
        "caFramePeriodMs": "framePeriodMs",
    },
    **{shape: {"caContentRotation": "contentRotation"} for shape in ("rectangle", "ellipse", "polygon", "line")},
    **{
        gauge: {
            f"ca{prop[0].upper()}{prop[1:]}": prop
            for prop in (
                "alarmSensitive",
                "format",
                "precision",
                "precisionFromPV",
                "formatTemplate",
                "exponentForm",
                "zones",
                "zoneLimitsFrom",
                "zoneLimits",
                "normalZoneColor",
                "warningZoneColor",
                "alarmZoneColor",
                *extra,
            )
        }
        for gauge, extra in (
            # The gauges' ticks, reference marker and gaugeFormat, the bar outline, the dial face.
            # caThermo's value and peak line, caCircularGauge's scale side.
            (
                "pv-meter",
                (
                    "sweepAngle",
                    "scaleVisible",
                    "faceColor",
                    "valueColor",
                    "scaleDivisions",
                    "scaleMinorDivisions",
                    "showReferenceMarker",
                    "reference",
                    "faceFill",
                    "gaugeFormat",
                    "scalePlacement",
                    # caCircularGauge's channel limits, with the stated range as the fallback.
                    "limitsFromPV",
                ),
            ),
            (
                "pv-tank",
                (
                    "fillMode",
                    "fillReversed",
                    "reference",
                    "scaleDivisions",
                    "scaleMinorDivisions",
                    "barOutlineColor",
                    "showReferenceMarker",
                    "gaugeFormat",
                    "showValue",
                    "peakDecayTime",
                ),
            ),
        )
    },
    # The plots' grid colour, the strip chart's time-axis title, the cartesian plot's band.
    # The strip chart's time-axis labels and ticks. The cartesian plot's axis fields are keys of
    # xAxis/yAxes, which the registry carries whole.
    "strip-chart": {
        "caSurroundColor": "surroundColor",
        "caGridColor": "gridColor",
        "caXTitle": "xTitle",
        "caTimeAxis": "timeAxis",
        "caElapsedUnit": "elapsedUnit",
        "caXTicks": "xTicks",
        # caStripPlot XaxisEnabled.
        "caShowXAxis": "showXAxis",
    },
    # caCartesianPlot's erase mode, count, plot mode and axis group; its
    # trigger, erase and count channels are in CAQTDM_CHANNEL_KEYS.
    "xy-plot": {
        "caSurroundColor": "surroundColor",
        "caGridColor": "gridColor",
        "caEraseMode": "eraseMode",
        "caCount": "count",
        "caPlotMode": "plotMode",
        "caAlignGroup": "alignGroup",
    },
    "pv-multi-state-led": {"caGradient": "gradient", "caGradientStyle": "gradientStyle"},
    "pv-byte-led": {"caCellStyle": "cellStyle", "caLabelAlignment": "labelAlignment"},
    "macro-chooser": {
        "caMacroName": "macroName",
        "caEntry": "entry",
        "caChoices": "choices",
        "caReloadOnChange": "reloadOnChange",
        "caAddsMissingMacro": "addsMissingMacro",
    },
    "pv-label": {
        "caArrayText": "arrayText",
        "caExponentForm": "exponentForm",
        "caFitText": "fitText",
        "caFontFace": "fontFace",
        "caFormatTemplate": "formatTemplate",
        "caTextDirection": "textDirection",
        "caVerticalAlign": "verticalAlign",
    },
    "pv-text-input": {"caFontFace": "fontFace", "caEntryBase": "entryBase", "caFitText": "fitText"},
    # The writers' props, and pv-table and analog-clock.
    "pv-spinbox": {
        "caDigitStepping": "digitStepping",
        "caIntegerDigits": "integerDigits",
        "caDecimalDigits": "decimalDigits",
        "caMaxChannelPrecision": "maxChannelPrecision",
        "caWriteOn": "writeOn",
    },
    "pv-checkbox": {
        "caOnValue": "onValue",
        "caOffValue": "offValue",
        # The palette Base box and the disconnected look.
        "caBackgroundColor": "backgroundColor",
        "caDisconnectedStyle": "disconnectedStyle",
    },
    # caChoice's per-button border colour and its per-button font fit.
    "pv-radio-group": {
        "caButtonBorderColor": "buttonBorderColor",
        "caFitText": "fitText",
        # caChoice's RowInverse.
        "caItemsReversed": "itemsReversed",
    },
    # caMenu's labelDisplay item.
    "pv-enum-combobox": {"caLabelItem": "labelItem"},
    # caSlider's scale and the format and colour of its value text.
    "pv-slider": {
        "caIncrement": "increment",
        "caScalePosition": "scalePosition",
        "caValueColor": "valueColor",
        "caFormat": "format",
        "caPrecision": "precision",
        "caPrecisionFromPV": "precisionFromPV",
    },
    # caRelatedDisplay's file-open icon.
    "related-display-button": {"caShowIcon": "showIcon"},
    "pv-button": {"caWritesOnPress": "writesOnPress", "caSignedWord": "signedWord"},
    "pv-table": {
        "caChannels": "channels",
        "caNames": "names",
        "caPrecision": "precision",
        "caPrecisionFromPV": "precisionFromPV",
        "caAlarmSensitive": "alarmSensitive",
        "caMinValue": "minValue",
        "caMaxValue": "maxValue",
        "caColumnWidths": "columnWidths",
    },
    "analog-clock": {
        "caTimeSource": "timeSource",
        "caFastUpdate": "fastUpdate",
        "caBaseColor": "baseColor",
        "caScaleColor": "scaleColor",
        "caAlarmSensitive": "alarmSensitive",
    },
    # caLabel rich text as runs.
    "text-label": {"caTextDirection": "textDirection", "caRuns": "runs", "caPadding": "padding"},
    "frame": {
        "caFrameLineWidth": "lineWidth",
        "caFrameMidLineWidth": "midLineWidth",
        "caFrameForeground": "lineColor",
        "caFrameBackground": "backgroundColor",
    },
}


# caQtDM-only keys that carry a channel: the scheme is stripped as on every ``channel`` -> ``pv``.
CAQTDM_CHANNEL_KEYS = {
    "macro-chooser": {
        "channel": "pv",
        "caNameChannel": "nameChannel",
        "caValueChannel": "valueChannel",
        "caIndexChannel": "indexChannel",
    },
    "analog-clock": {"channel": "pv"},
    "pv-byte-led": {"caLabelsChannel": "labelsChannel"},
    "xy-plot": {
        "caTriggerChannel": "triggerChannel",
        "caEraseChannel": "eraseChannel",
        "caCountChannel": "countChannel",
    },
}


def definition(widget_type: str) -> dict:
    return json.loads((SPEC_WIDGETS / f"{widget_type}.json").read_text(encoding="utf-8"))


# Props every widget accepts that the spec README's common-props section defines but the screen
# schema does not type (its list of action kinds lives in the README).
README_COMMON_PROPS = {"actions"}


def common_props() -> set[str]:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    return set(schema["$defs"]["WidgetNode"]["properties"]["props"]["properties"]) | README_COMMON_PROPS


def undeclared(value, schema: dict, path: str) -> list[str]:
    """Keys of ``value`` (recursing through object items and arrays) the ``schema`` does not declare."""
    found: list[str] = []
    if isinstance(value, dict) and "properties" in schema:
        for key, item in value.items():
            if key not in schema["properties"]:
                found.append(f"{path}.{key}")
            else:
                found += undeclared(item, schema["properties"][key], f"{path}.{key}")
    elif isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            found += undeclared(item, schema["items"], f"{path}[{index}]")
    return found


def off_enum(value, schema: dict, path: str) -> list[str]:
    """Values in ``value`` (recursing as :func:`undeclared` does) outside the enum their schema declares."""
    found: list[str] = []
    if "enum" in schema and value not in schema["enum"]:
        found.append(f"{path}={value!r}")
    if isinstance(value, dict) and "properties" in schema:
        for key, item in value.items():
            if key in schema["properties"]:
                found += off_enum(item, schema["properties"][key], f"{path}.{key}")
    elif isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            found += off_enum(item, schema["items"], f"{path}[{index}]")
    return found


def nodes(node: dict):
    yield node
    for child in node.get("children", []):
        yield from nodes(child)


def converted_documents():
    for path in sorted((FIXTURES / "caqtdm" / "fixtures").glob("*.ui")):
        yield f"caqtdm/{path.name}", to_wire_dict(caqtdm_file_to_ir(path))
    bob = FIXTURES / "bob" / "fixtures"
    for path in sorted(bob.glob("*.bob")):
        color_def = bob / "color.def" if path.stem == "color_def" else None
        yield f"bob/{path.name}", to_wire_dict(bob_file_to_ir(path, color_def_path=color_def))
    for index, widget in enumerate(BOB_WIDGETS):
        data = ('<display version="2.0.0"><name>S</name>' + widget + "</display>").encode()
        yield f"bob-widget-{index}", to_wire_dict(convert_bytes(data, kind="bob"))


def prop_schema_problems(node: dict, validators: dict[str, Draft7Validator], where: str) -> list[str]:
    """Draft-7 rejections of ``node``'s props by its type's ``propSchema``; a type with no definition is one."""
    validator = validators.get(node.get("type"))
    if validator is None:
        return [f"{where}#{node.get('id')}: type {node.get('type')!r} has no spec definition"]
    props = node.get("props", {})
    return [
        f"{where}#{node.get('id')} ({node['type']}) {'/'.join(map(str, e.absolute_path)) or '<props>'}: {e.message}"
        for e in sorted(validator.iter_errors(props), key=lambda e: list(map(str, e.absolute_path)))
    ]


def prop_validators() -> dict[str, Draft7Validator]:
    return {t: Draft7Validator(definition(t)["propSchema"]) for t in PINNED}


def test_spec_widgets_are_every_pinned_definition():
    """The vendored directory holds exactly the pinned definitions, so no type is validated by a stale copy."""
    assert {path.stem for path in SPEC_WIDGETS.glob("*.json")} == set(PINNED)


@pytest.mark.parametrize("source,pattern", GOLDENS, ids=[source for source, _ in GOLDENS])
def test_prop_schema(source, pattern):
    """Every node of every golden of this source validates against its type's propSchema (Draft-7)."""
    validators = prop_validators()
    paths = sorted(FIXTURES.glob(pattern))
    assert paths, pattern
    problems: list[str] = []
    count = 0
    for path in paths:
        wire = json.loads(path.read_text(encoding="utf-8"))
        for node in nodes(wire["root"]):
            count += 1
            problems += prop_schema_problems(node, validators, f"{source}/{path.name}")
    assert count, pattern
    assert problems == [], "\n".join(problems)


def test_prop_schema_check_catches_a_rejection():
    """The check reports a value its definition rejects and a type the spec does not define."""
    validators = prop_validators()
    assert prop_schema_problems({"id": "w", "type": "unknown-widget", "props": {}}, validators, "s")
    assert prop_schema_problems({"id": "w", "type": "no-such-type", "props": {}}, validators, "s") == [
        "s#w: type 'no-such-type' has no spec definition"
    ]


@pytest.mark.parametrize("widget_type", sorted(PINNED))
def test_spec_widget_definition_matches_pinned_sha256(widget_type):
    """Each definition is the exact byte copy of the spec commit's file."""
    data = (SPEC_WIDGETS / f"{widget_type}.json").read_bytes()
    assert hashlib.sha256(data).hexdigest() == PINNED[widget_type]
    assert definition(widget_type)["id"] == widget_type


@pytest.mark.parametrize("widget_type", sorted(set(PINNED) - UNREGISTERED))
def test_registry_targets_and_node_props_are_declared(widget_type):
    """Every IR prop the registry maps to, and every node prop, is declared for the type (but the known gaps)."""
    declared = set(definition(widget_type)["propSchema"]["properties"]) | common_props()
    targets = {entry["to"] for entry in VendoredRegistry().by_id(widget_type).qt_prop_map.values()}
    assert targets - declared == UNDECLARED_TARGETS.get(widget_type, set())
    assert set(NODE_PROPS) - declared == set()


@pytest.mark.parametrize("widget_type", sorted(UNREGISTERED))
def test_unregistered_types_have_no_registry_entry(widget_type):
    """A pinned type left out of the registry check has no registry entry yet: once it has one, the check
    above must cover it, so it leaves ``UNREGISTERED``."""
    assert widget_type in PINNED
    assert VendoredRegistry().by_id(widget_type) is None


def test_converted_props_are_declared():
    """Every prop key of a converted pv-tank or strip-chart node is declared, at any depth."""
    schemas = {t: definition(t)["propSchema"] for t in CONVERTED}
    common = common_props()
    seen = {t: 0 for t in CONVERTED}
    problems: list[str] = []
    for name, wire in converted_documents():
        for node in nodes(wire["root"]):
            if node.get("type") not in schemas:
                continue
            seen[node["type"]] += 1
            props = {k: v for k, v in node.get("props", {}).items() if k not in common}
            problems += undeclared(props, schemas[node["type"]], f"{name}#{node['id']}")
    assert all(seen.values()), seen
    assert problems == []


def test_converted_enum_values_are_declared():
    """Every converted value of an enumerated prop, on the new types and on the writer
    types, is one of the values the definition lists (the schema checks no prop values)."""
    schemas = {t: definition(t)["propSchema"] for t in ENUM_CHECKED}
    problems: list[str] = []
    seen: set[tuple[str, str]] = set()
    for name, wire in converted_documents():
        for node in nodes(wire["root"]):
            schema = schemas.get(node.get("type"))
            if schema is None:
                continue
            props = {k: v for k, v in node.get("props", {}).items() if k in schema["properties"]}
            seen |= {(node["type"], key) for key in props if "enum" in schema["properties"][key]}
            problems += off_enum(props, schema, f"{name}#{node['id']}")
    assert NEW_ENUM_PROPS - seen == set()
    assert problems == []


def test_new_nested_enum_values_are_converted():
    """Each nested enum value the converter now writes appears in a converted document, so the enum
    check above is not passed vacuously for it."""
    seen: set[tuple[str, str, object]] = set()
    for _name, wire in converted_documents():
        for node in nodes(wire["root"]):
            props = node.get("props", {})
            for key in ("traces", "yAxes", "curves"):
                for item in props.get(key, []) if isinstance(props.get(key), list) else []:
                    if isinstance(item, dict):
                        seen |= {(node.get("type"), f"{key}.{k}", v) for k, v in item.items() if isinstance(v, str)}
    assert NEW_NESTED_ENUM_VALUES - seen == set()


def test_enum_check_catches_an_undeclared_value():
    """The enum check fails on a value its definition does not list, at the top and nested."""
    spinbox = definition("pv-spinbox")["propSchema"]
    assert off_enum({"writeOn": "release", "digitStepping": "per-digit"}, spinbox, "s") == ["s.writeOn='release'"]
    chart = definition("strip-chart")["propSchema"]
    assert off_enum({"traces": [{"traceType": "bar"}]}, chart, "c") == ["c.traces[0].traceType='bar'"]


def test_phoebus_widgets_validate():
    """The Phoebus widgets above convert to valid screens (they stay a meaningful input)."""
    for widget in BOB_WIDGETS:
        data = ('<display version="2.0.0"><name>S</name>' + widget + "</display>").encode()
        assert validate_screen_json(to_wire_dict(convert_bytes(data, kind="bob"))) == []


@pytest.mark.parametrize("widget_type", sorted(CAQTDM_KEYS))
def test_new_props_have_caqtdm_only_registry_keys(widget_type):
    """The spec's caQtDM props are mapped, each by its caQtDM-only Qt key and without a transform."""
    prop_map = VendoredRegistry().by_id(widget_type).qt_prop_map
    for key, prop in CAQTDM_KEYS[widget_type].items():
        assert prop_map.get(key) == {"to": prop}, (widget_type, key)


@pytest.mark.parametrize("widget_type", sorted(CAQTDM_CHANNEL_KEYS))
def test_new_channel_props_strip_the_scheme(widget_type):
    """A caQtDM channel prop is mapped by its key and loses its ``ca://`` scheme, as ``pv`` does."""
    prop_map = VendoredRegistry().by_id(widget_type).qt_prop_map
    for key, prop in CAQTDM_CHANNEL_KEYS[widget_type].items():
        assert prop_map.get(key) == {"to": prop, "transform": "stripProtocol"}, (widget_type, key)


@pytest.mark.parametrize("widget_type", ["analog-clock", "pv-table"])
def test_registry_maps_every_prop_of_the_new_types(widget_type):
    """The registry reaches every prop the spec declares for pv-table and analog-clock."""
    targets = {entry["to"] for entry in VendoredRegistry().by_id(widget_type).qt_prop_map.values()}
    assert targets == set(definition(widget_type)["propSchema"]["properties"])


def test_registry_maps_every_macro_chooser_prop():
    """The registry reaches every prop the spec's macro-chooser declares, so a front end can set each."""
    targets = {entry["to"] for entry in VendoredRegistry().by_id("macro-chooser").qt_prop_map.values()}
    assert targets == set(definition("macro-chooser")["propSchema"]["properties"])


def test_caqtdm_only_keys_are_no_qt_or_phoebus_key():
    """No caQtDM-only key is a key the Phoebus path writes, nor an IR prop name used as a Qt key."""
    phoebus_keys = set(BOB_TO_QT_PROP) | set(BOB_TO_QT_PROP.values())
    channel_keys = [
        (key, prop) for keys in CAQTDM_CHANNEL_KEYS.values() for key, prop in keys.items() if key != "channel"
    ]
    for keys in [*CAQTDM_KEYS.values(), dict(channel_keys)]:
        for key, prop in keys.items():
            assert key.startswith("ca") and key[2].isupper(), key
            assert key not in phoebus_keys and key != prop, key
