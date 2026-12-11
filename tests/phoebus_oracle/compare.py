"""Compare what Phoebus resolves a display to with what the viewer resolves its conversion to.

Both sides report the widgets that carry an authored tooltip (``hoverLabel`` once
converted), keyed by that tooltip and by the chain of embedded or opened displays
they sit in. Compared per widget: whether it exists, whether it is shown, its PV
names, its text, its position and size, whether it is enabled, and its font size where
the converted type carries one.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any

from pydmconverter.ir.registry import VendoredRegistry

#: A viewer local PV in the Phoebus form: ``loc://name<VType>(init)``, both groups optional.
_VIEWER_LOCAL = re.compile(r"^loc://(?P<name>[^<(]*)(?:<(?P<vtype>[^>]*)>)?(?:\((?P<init>.*)\))?$", re.DOTALL)

#: The position and size compared, in the display's pixels relative to the parent.
GEOMETRY = ("x", "y", "width", "height")

_REGISTRY = VendoredRegistry()


def _carries_font_size(ir_type: str) -> bool:
    definition = _REGISTRY.by_id(ir_type)
    return definition is not None and "fontSize" in definition.qt_prop_map


@dataclass(frozen=True)
class Difference:
    chain: tuple[str, ...]
    key: str
    field: str
    phoebus: Any
    viewer: Any

    def where(self) -> str:
        return "/".join((*self.chain, self.key))

    def __str__(self) -> str:
        return f"{self.where()} {self.field}: Phoebus {self.phoebus!r}, viewer {self.viewer!r}"


def phoebus_local(local: dict[str, Any]) -> tuple:
    """A Phoebus local PV (``PhoebusOracle.local``) as ``("loc", name, type, init)``."""
    if "error" in local:
        return ("loc-error", local["error"])
    typed, init = local["typed"], local["init"]
    kind = local["type"] if typed or init is not None else None
    return ("loc", local["name"], kind, init)


def _unquote(text: str) -> tuple[str, bool]:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1], True
    return text, False


def viewer_local(url: str) -> tuple:
    """A viewer local PV as ``("loc", name, VType, init)``, read as the SDK's
    ``LocalPVService`` reads the Phoebus form ``loc://name<VType>(init)``: verbatim, a
    ``VString`` initializer unquoted, any other a number unless it is quoted or not a
    finite number. The conversion writes every initialized local with its VType."""
    match = _VIEWER_LOCAL.match(url)
    if match is None:
        return ("loc", url[len("loc://") :], None, None)
    vtype, raw = match.group("vtype"), match.group("init")
    init: Any = None
    if raw is not None:
        text, quoted = _unquote(raw)
        init = text
        if vtype != "VString" and not quoted and text:
            try:
                number = float(text)
            except ValueError:
                number = math.nan
            init = number if math.isfinite(number) else text
    return ("loc", match.group("name"), vtype, init)


def _phoebus_pvs(record: dict[str, Any]) -> set:
    name = (record.get("pv_name") or "").strip()
    if not name:
        return set()
    return {phoebus_local(record["local"]) if "local" in record else name}


def _viewer_pvs(record: dict[str, Any]) -> set:
    return {viewer_local(name) if name.startswith("loc://") else name for name in record["pvs"]}


def _index(records: list[dict[str, Any]], side: str) -> dict[tuple, dict[str, Any]]:
    out: dict[tuple, dict[str, Any]] = {}
    for record in records:
        where = (tuple(record["chain"]), record["key"])
        if where in out:
            raise AssertionError(f"{side}: two widgets keyed {'/'.join((*where[0], where[1]))}; give each a tooltip")
        out[where] = record
    return out


def compare(phoebus: dict[str, Any], viewer: dict[str, Any]) -> list[Difference]:
    """Every difference between the two reports (see the module docstring)."""
    if "error" in phoebus:
        raise AssertionError(f"Phoebus could not load the display: {phoebus['error']}")
    if "error" in viewer:
        raise AssertionError(f"the viewer could not expand the screen: {viewer['error']}")
    ours = _index(phoebus["records"], "Phoebus")
    theirs = _index(viewer["records"], "viewer")
    present = {tuple(json.loads(chain)): set(keys) for chain, keys in viewer["present"].items()}
    out: list[Difference] = []
    for (chain, key), record in ours.items():
        mounted = theirs.get((chain, key))
        if not record["shown"]:
            if mounted is not None:
                out.append(Difference(chain, key, "shown", False, True))
            elif chain in present and key not in present[chain]:
                out.append(Difference(chain, key, "exists", True, False))
            continue
        if mounted is None:
            exists = chain in present and key in present[chain]
            out.append(Difference(chain, key, "shown" if exists else "exists", True, False))
            continue
        pvs, theirs_pvs = _phoebus_pvs(record), _viewer_pvs(mounted)
        if pvs != theirs_pvs:
            out.append(Difference(chain, key, "pvs", sorted(map(str, pvs)), sorted(map(str, theirs_pvs))))
        if "text" in record and record["text"] != mounted["text"]:
            out.append(Difference(chain, key, "text", record["text"], mounted["text"]))
        geometry = {name: record[name] for name in GEOMETRY if name in record}
        placed = {name: (mounted.get("geometry") or {}).get(name) for name in geometry}
        if geometry != placed:
            out.append(Difference(chain, key, "geometry", geometry, placed))
        if "font_size" in record and _carries_font_size(mounted["type"]):
            if mounted.get("font_size") is None or float(record["font_size"]) != float(mounted["font_size"]):
                out.append(Difference(chain, key, "font_size", record["font_size"], mounted.get("font_size")))
        if "enabled" in record and record["enabled"] is not mounted["enabled"]:
            out.append(Difference(chain, key, "enabled", record["enabled"], mounted["enabled"]))
    for chain, key in theirs.keys() - ours.keys():
        out.append(Difference(chain, key, "exists", False, True))
    return out
