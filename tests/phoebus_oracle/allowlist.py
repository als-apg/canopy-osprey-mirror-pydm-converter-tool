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
}
