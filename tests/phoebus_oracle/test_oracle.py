"""Each panel under ``panels/``, resolved by Phoebus and by the viewer from its conversion,
shows the same widgets with the same PV names, texts, visibility and enabled state."""

from __future__ import annotations

import pytest

from tests.phoebus_oracle.allowlist import ALLOWED
from tests.phoebus_oracle.compare import compare
from tests.phoebus_oracle.conftest import case_names

pytestmark = pytest.mark.phoebus_oracle


@pytest.mark.parametrize("panel", case_names())
def test_the_viewer_resolves_the_panel_as_phoebus_does(panel, oracle_cases):
    case = oracle_cases[panel]
    assert case.phoebus["records"], f"{panel}: no widget with a tooltip; nothing to compare"
    allowed = {(where, field): reason for (name, where, field), reason in ALLOWED.items() if name == panel}
    differences = [d for d in compare(case.phoebus, case.viewer) if (d.where(), d.field) not in allowed]
    used = {(d.where(), d.field) for d in compare(case.phoebus, case.viewer)}
    unused = sorted(f"{where} {field}" for where, field in allowed.keys() - used)
    assert not differences, "\n".join(map(str, differences))
    assert not unused, f"allow-list entries this panel no longer needs: {unused}"
