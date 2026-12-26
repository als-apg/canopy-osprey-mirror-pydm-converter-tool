"""caQtDM channel text to a CANOPY channel address.

caQtDM reads a channel string in ``addMonitor`` (caQtDM_Lib.cpp:4533-4791, source at bf3df34):

- An optional plugin prefix ``name://``. No prefix selects the default plugin, epics3
  (caQtDM.cpp:300). ``ca://`` and ``epics3://`` read over Channel Access; ``pva://`` and any
  plugin name containing ``epics4`` read over PV Access. ``internal://`` is the soft-PV
  plugin. Every other name (``modbus``, ``bsread``, ``opcua``, ``archive*``,
  ``environment``) selects a plugin that has no gateway counterpart, or no plugin at all (``http``).
- An optional ``PV.FIELD`` record field suffix, passed to the plugin unchanged.
- An optional JSON suffix ``PV.{...}`` (caQtDM_Lib.cpp:10202-10241). ``{"caqtdm_monitor": ...}``
  only sets the display rate and is removed; an empty ``.{}`` is stripped; any other JSON is an
  EPICS channel filter, which a CANOPY address cannot carry.

The address is written the way the other front-ends write it: Channel Access as the bare name
(EDM, Phoebus) and PV Access as ``pva://NAME`` (Phoebus). Macro text (``$(X)``, ``${X}``) is
never touched.

The registry's ``stripProtocol`` removes the scheme from a scalar widget's ``pv``, so a PV Access
channel on a readout or a control would reach the IR as a bare name, that is Channel Access, while
a plot curve on the same screen keeps ``pva://``. :func:`keep_pv_access` puts the
``pva://`` back on every prop the registry stripped it from, after the IR is built.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pydmconverter.ir.registry import RegistryClient
    from pydmconverter.ir.model import WidgetNode
    from pydmconverter.ir.source import SourceNode

#: A channel's plugin prefix (``ca://``); group 1 is the plugin.
SCHEME_RE = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*)://")
_CA_PLUGINS = frozenset({"ca", "epics3"})
_PVA_PLUGINS = frozenset({"pva"})
_INTERNAL_PLUGIN = "internal"
#: The JSON suffix key that sets a channel's display rate.
MONITOR_KEY = "caqtdm_monitor"
_PVA = "pva://"
_STRIP = "stripProtocol"

UNSUPPORTED_PLUGIN_WARNING = (
    "caQtDM channel {text!r} has the prefix {plugin!r}, which CANOPY does not serve; text kept as written"
)
CHANNEL_FILTER_WARNING = (
    "caQtDM channel {text!r} carries the channel filter {suffix!r}, which a CANOPY address cannot carry; removed"
)


def channel_address(text: str) -> tuple[str, list[str]]:
    """Return ``(address, warnings)`` for one caQtDM channel string."""
    stripped = text.strip()
    match = SCHEME_RE.match(stripped)
    plugin = match.group(1).lower() if match else None
    if plugin == _INTERNAL_PLUGIN:
        return stripped, []
    if plugin is not None and plugin not in _CA_PLUGINS and plugin not in _PVA_PLUGINS and "epics4" not in plugin:
        return stripped, [UNSUPPORTED_PLUGIN_WARNING.format(text=stripped, plugin=match.group(1))]

    name = stripped[match.end() :] if match else stripped
    warnings: list[str] = []
    name, suffix = split_json_suffix(name)
    if suffix is not None and not monitor_only(suffix):
        warnings.append(CHANNEL_FILTER_WARNING.format(text=stripped, suffix=suffix))
    if plugin is not None and plugin not in _CA_PLUGINS:
        return f"pva://{name}", warnings
    return name, warnings


def split_json_suffix(name: str) -> tuple[str, str | None]:
    """``(name, suffix)``: the name without a trailing ``.{...}`` JSON group, and that group (or None).

    caQtDM takes the group off before it names the channel (caQtDM_Lib.cpp:4554-4596, 10202-10241); a
    soft variable is named the same way (``mycalc.{"caqtdm_monitor":...}`` is ``mycalc``).
    """
    split = _json_suffix_start(name)
    if split is None:
        return name, None
    return name[:split], name[split + 1 :]


def _json_suffix_start(name: str) -> int | None:
    """Index of the ``.`` that opens a trailing ``.{...}`` group, or None.

    The group must be brace-balanced and end the string, so a macro such as ``PV.${FIELD}``
    (``.$``, not ``.{``) is never taken for one.
    """
    start = name.find(".{")
    while start != -1:
        depth = 0
        for index in range(start + 1, len(name)):
            if name[index] == "{":
                depth += 1
            elif name[index] == "}":
                depth -= 1
                if depth == 0:
                    if index == len(name) - 1:
                        return start
                    break
        start = name.find(".{", start + 1)
    return None


def monitor_only(suffix: str) -> bool:
    """True when the JSON suffix is empty or holds only the ``caqtdm_monitor`` display-rate key."""
    try:
        value = json.loads(suffix)
    except ValueError:
        return False
    return isinstance(value, dict) and set(value) <= {MONITOR_KEY}


def keep_pv_access(nodes: Sequence[WidgetNode], sources: Sequence[SourceNode], registry: RegistryClient) -> None:
    """Restore ``pva://`` on every IR prop the registry's ``stripProtocol`` took it from.

    ``nodes`` are the built widgets and ``sources`` the source nodes they were built from, in the
    same order (the builder keeps the order and the nesting). A prop is restored only when its
    source value is a ``pva://`` address and the IR value is that address without the scheme.
    """
    for node, source in zip(nodes, sources):
        definition = registry.by_id(node.type)
        if definition is not None:
            for qt_prop, spec in definition.qt_prop_map.items():
                value = source.qt_props.get(qt_prop)
                if (
                    spec.get("transform") == _STRIP
                    and isinstance(value, str)
                    and value.startswith(_PVA)
                    and node.props.get(spec["to"]) == value[len(_PVA) :]
                ):
                    node.props[spec["to"]] = value
        keep_pv_access(node.children, source.children, registry)
