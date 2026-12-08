"""Known, accepted differences between Phoebus and the converted screen in the viewer.

Keyed by ``(panel, "chain/.../key", field)``; the value says why the difference is
accepted. An entry a run does not need fails that panel, so the list stays exact.
"""

from __future__ import annotations

ALLOWED: dict[tuple[str, str, str], str] = {}
