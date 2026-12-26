"""Canopy Screen IR data model (Pydantic v2).

Mirrors the locked Screen IR design (D1-D17) plus the additive ``formulas[]``
section from the converter handoff. Field names are snake_case in Python and
camelCase on the wire (see :mod:`pydmconverter.ir.base`).

Key decisions encoded here:

* D1  single root node (``ScreenIR.root``), children form subtrees.
* D2  ``WidgetNode.type`` is a Canopy registry id (``"pv-label"``), never a Qt class.
* D3  ids are short, stable, prefixed (``w-001``, ``r-001``, ``f-001``).
* D4  geometry is absolute-only (``x, y, width, height``).
* D6  macros declared at screen level; ``${VAR}`` syntax.
* D7/D15 rules stored in author form keyed by ``targetProperty`` (the REVISED
  2026-06-16 shape: ``pvs`` + ordered ``conditions`` + ``default``).
* D11 unknown widgets are explicit ``unknown-widget`` nodes carrying ``warnings``.
* D14 z-order is ``children`` array order.
* D17 per-node ``meta`` is preserved on round-trip, ignored by the runtime.
* formulas[] hoists ``calc://`` expressions to screen-level formula
  declarations, referenced from a channel prop as ``formula://<name>``.
"""

from __future__ import annotations

from typing import Any, Literal, Union

from pydantic import Field, model_validator

from pydmconverter.ir.base import IRModel

# Absolute geometry/size coordinates. A smart union so EDM integer pixels stay
# ints in the JSON while scaled/computed values may be floats.
Number = Union[int, float]

SchemaVersion = Literal["1.0", "1.1"]
ScreenKind = Literal["screen", "template"]
FormulaKind = Literal["scalar", "timeseries", "waveform"]
#: ``metadata.colorMode``: ``light`` draws the screen in its colours' light mode whatever the theme.
ColorMode = Literal["light"]
#: ``MacroDeclaration.hostValue``: what the viewer fills the macro with at run time.
HostValue = Literal["file-name", "file-path", "file", "start-time", "start-date"]
#: The registry id of the widget that chooses a macro's value (caQtDM's caReplaceMacro).
MACRO_CHOOSER_TYPE = "macro-chooser"
#: The scheme every ``localChannels`` entry starts with.
LOCAL_CHANNEL_PREFIX = "loc://"

# Matches the published @slaclab/canopy-screen-ir contract: accepts lowercase/
# mixed-case macros (${dev}, ${signal}) that PyDM/EDM sources author, rather than
# rejecting them here and stranding their PVs.
MACRO_NAME_PATTERN = r"^[A-Za-z][A-Za-z0-9_]*$"


class Geometry(IRModel):
    """Absolute-only geometry (D4). Origin is the parent's top-left."""

    x: Number
    y: Number
    width: Number
    height: Number


class Source(IRModel):
    """Provenance of the screen. ``type`` is e.g. ``"edl-converter"``.

    ``source_file`` (wire ``sourceFile``) is the converted file's path relative to the
    conversion root, with forward slashes; the viewer fills caQtDM's ``file*`` macros from
    it. A ``.bob`` screen has it only when a root is known. A caQtDM screen always has it: a
    display root holding the file is its root, and without any root it is the file's name.
    """

    type: str
    saved_at: str | None = None
    source_file: str | None = None


class Size(IRModel):
    width: Number
    height: Number


class Metadata(IRModel):
    title: str
    source: Source
    size: Size
    color_mode: ColorMode | None = None


class MacroDerivation(IRModel):
    """A macro whose value is another macro's, with ``pattern`` (an ECMAScript regex)
    replaced by ``replacement`` everywhere, as Qt's ``QString::replace`` does."""

    macro: str
    pattern: str
    replacement: str


class MacroDeclaration(IRModel):
    """A screen-level macro (D6 / macros design M2).

    ``default`` is required for ``kind: "screen"`` and forbidden for
    ``kind: "template"`` — enforced on :class:`ScreenIR`.
    """

    name: str = Field(pattern=MACRO_NAME_PATTERN)
    default: str | None = None
    description: str | None = None
    #: The viewer fills the macro at run time, ignoring any value passed for it.
    host_value: HostValue | None = None
    derived_from: MacroDerivation | None = None


class RulePV(IRModel):
    """A PV referenced by a rule. ``trigger`` marks it as a re-eval input."""

    name: str
    trigger: bool = True


class RuleCondition(IRModel):
    """One ordered condition -> value pair.

    ``expression`` references the rule's PVs by 0-based index (``{0}``, ``{1}``)
    so it stays stable across PV renames. ``value`` is the value written to the
    target property when the condition holds.
    """

    expression: str
    value: Any


class Rule(IRModel):
    """A property rule in author form (D7/D15, REVISED 2026-06-16).

    The runtime ``FormulaSpec`` is derived client-side at subscribe time and is
    never stored here. Any bindable (scalar/enum, non ``pv-channel``) property
    may be targeted.
    """

    id: str
    name: str
    target_property: str
    pvs: list[RulePV] = Field(default_factory=list)
    conditions: list[RuleCondition] = Field(default_factory=list)
    default: Any = None


class FormulaDeclaration(IRModel):
    """A screen-level formula (converter handoff 6.3).

    Shape-compatible with ``canopy.contracts.formula.FormulaSpec`` plus a
    ``name``. ``calc://`` expressions are hoisted here (deduped) and referenced
    from a widget channel prop as ``formula://<name>``.
    """

    name: str
    kind: FormulaKind = "scalar"
    expression: str
    bindings: dict[str, str] = Field(default_factory=dict)
    #: The formula channel's value until its first computed answer (``None``: not stated).
    initial_value: Union[int, float, str, None] = None
    #: Evaluated again every ``period_ms`` ms besides on binding updates (``None``: binding updates only).
    period_ms: int | None = None


class ReloadDisplayAction(IRModel):
    """Reload the hosting screen (caQtDM's reload window command)."""

    type: Literal["reload_display"] = "reload_display"


class PrintDisplayAction(IRModel):
    """Print the hosting screen."""

    type: Literal["print_display"] = "print_display"


class MaximizeDisplayAction(IRModel):
    """Maximize the hosting screen's window, or show it full screen with ``full_screen``."""

    type: Literal["maximize_display"] = "maximize_display"
    full_screen: bool | None = None


WindowAction = Union[ReloadDisplayAction, PrintDisplayAction, MaximizeDisplayAction]


def action_dict(action: WindowAction) -> dict[str, Any]:
    """The wire form of an action, for a node's ``actions`` list (which holds plain dicts)."""
    return action.model_dump(by_alias=True, exclude_none=True)


class NodeMeta(IRModel):
    """Editor annotations preserved on round-trip, ignored by the runtime (D17)."""

    comment: str | None = None


class WidgetNode(IRModel):
    """A single widget in the tree (D1, D2, D3, D7, D11, D14, D17)."""

    id: str
    type: str
    props: dict[str, Any] = Field(default_factory=dict)
    geometry: Geometry
    rules: list[Rule] = Field(default_factory=list)
    children: list[WidgetNode] = Field(default_factory=list)
    meta: NodeMeta | None = None
    # D11: populated on unknown-widget nodes (and any other convert-time note
    # that belongs with a specific node). The IR has no screen-level warnings
    # field (D12), so the few screen-level notes the builder emits (off-canvas
    # widgets, undeclared screen size, renamed macros) ride on the root canvas.
    warnings: list[str] = Field(default_factory=list)
    # Props the conversion discarded, a diagnostic that is excluded from every dump
    # (never on the wire or in a golden). First the source prop names the front-end
    # recorded (SourceNode.dropped_props), in its order; then the Qt props the
    # builder dropped because the widget's registry entry has no qtPropMap entry
    # for them. A loss the front-end also explains in ``warnings`` may appear in
    # both: warnings are prose for people, this is the machine-readable list.
    dropped_props: list[str] = Field(default_factory=list, exclude=True)


class ScreenIR(IRModel):
    """The canonical screen representation — the converter's single output seam."""

    schema_version: SchemaVersion = "1.0"
    kind: ScreenKind = "screen"
    id: str
    metadata: Metadata
    macros: list[MacroDeclaration] = Field(default_factory=list)
    formulas: list[FormulaDeclaration] = Field(default_factory=list)
    #: ``loc://`` channels the viewer declares when the screen starts (empty: none, not emitted).
    local_channels: list[str] = Field(default_factory=list)
    root: WidgetNode

    @model_validator(mode="after")
    def _check_local_channels(self) -> ScreenIR:
        for channel in self.local_channels:
            if not channel.startswith(LOCAL_CHANNEL_PREFIX):
                raise ValueError(f"local channel {channel!r} is not a {LOCAL_CHANNEL_PREFIX} address")
        return self

    @model_validator(mode="after")
    def _check_macro_defaults(self) -> ScreenIR:
        """Macros need defaults on screens, must omit them on templates (M2)."""
        for macro in self.macros:
            if self.kind == "screen" and macro.default is None:
                raise ValueError(f"macro {macro.name!r} needs a default on a screen (kind='screen')")
            if self.kind == "template" and macro.default is not None:
                raise ValueError(f"macro {macro.name!r} must not declare a default on a template")
        return self


# Resolve the WidgetNode self-reference (children).
WidgetNode.model_rebuild()
