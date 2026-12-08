"""Known, accepted differences between Phoebus and the converted screen in the viewer.

Keyed by ``(panel, "chain/.../key", field)``; the value says why the difference is
accepted. An entry a run does not need fails that panel, so the list stays exact.
"""

from __future__ import annotations

# The IR has one spelling for a macro reference, ``${NAME}``; a reference nothing sets
# is shown in it where Phoebus shows the author's ``$(NAME)``.
_SPELLING = "an unset macro shows in the IR's one spelling, ${NAME}, not $(NAME)"

# Phoebus's $(DID) is an opaque per-instance id ("WD" plus a counter and a hash); the
# runtime makes its own ("WD1"). Both are unique per open display; neither is meant to be read.
_DID = "$(DID) is an opaque display id; the runtime makes its own"

# The runtime's embedded display has no group selection: it shows the whole file
# (the conversion warns), where Phoebus shows only the named group's widgets.
_GROUP_NAME = "an embedded display's group_name is not carried; the whole file is shown (warned)"

# Phoebus reads a name no macro sets from Java system properties, then the environment
# of the process. The runtime has neither; a dotted name is reported by the conversion.
_SYSTEM = "Java system properties and environment variables are Phoebus's process, not the runtime's"

ALLOWED: dict[tuple[str, str, str], str] = {
    ("builtins", "did", "text"): _DID,
    ("builtins", "child/child_did", "text"): _DID,
    ("unset", "paren", "text"): _SPELLING,
    ("unset", "pv", "pvs"): _SPELLING,
    ("embed_vs_display", "E_plain/w", "text"): _SPELLING,
    ("local_forms", "word", "pvs"): (
        "Phoebus refuses loc://word(abc) (not a number); the conversion warns and keeps the plain local PV"
    ),
    ("local_forms", "ampersand", "pvs"): (
        "the runtime reads loc://name?init= without percent-decoding, so '&' can only be carried as %26 (warned)"
    ),
    ("embed_group_name", "E/G1", "exists"): _GROUP_NAME,
    ("embed_group_name", "E/G2", "exists"): _GROUP_NAME,
    ("embed_group_name", "E/in_g2", "exists"): _GROUP_NAME,
    ("embed_group_name", "E/outside", "exists"): _GROUP_NAME,
    ("embed_group_name", "E/in_g1", "geometry"): _GROUP_NAME,
    ("system", "env_var", "text"): _SYSTEM,
    ("system", "system_property", "text"): _SYSTEM,
    ("button_pv", "with_pv", "pvs"): (
        "the IR's button has no channel; Phoebus uses an action button's pv_name for its alarm border "
        "and its $(pv_name), which the conversion substitutes into the actions"
    ),
    ("sim_passthrough", "pva", "pvs"): "the IR's channel is the PV name; the gateway picks the protocol",
    ("sim_passthrough", "ca", "pvs"): "the IR's channel is the PV name; the gateway picks the protocol",
    ("caller_flows", "B#open1/c", "text"): (
        "the runtime opens a display with the action's own macros only; Phoebus hands on the "
        "button's effective macros (those the caller opened the display with included) under them"
    ),
    ("handed_vs_embed", "E/z", "text"): (
        "the runtime reads a reference in an embed's macro list from the list when the list sets "
        "that name; Phoebus expands the list in order, so Z=$(P)_z, which comes first, reads the "
        "P the display was handed"
    ),
    ("group_actions", "G#open1/w", "exists"): (
        "a group's actions are dropped (warned): Phoebus offers them in the context menu of the "
        "group's own area, and the runtime has no container whose click skips its children"
    ),
    ("builtins", "child/child_dname", "text"): (
        "$(DNAME) is substituted with each file's own display name; inside an embed Phoebus shows "
        "the top display's name, which only the runtime knows"
    ),
}
