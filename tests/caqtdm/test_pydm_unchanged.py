"""The ``.ui`` front-end's output for PyDM screens is unchanged by the caQtDM front-end.

The goldens under ``pydm_expected/`` were written from every ``tests/ui/fixtures/*.ui`` by
:func:`ui_file_to_ir` *before* ``widget_to_source`` was split out of the subtree
conversion, so any byte of drift in a PyDM screen's Screen IR fails here.

Regenerate only after an intended change to the ``.ui`` front-end with::

    .venv/bin/python -c "from tests.caqtdm.test_pydm_unchanged import regenerate; regenerate()"
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pydmconverter.ir.emit import to_json
from pydmconverter.ui.ir_adapter import ui_file_to_ir

FIXTURES = Path(__file__).parent.parent / "ui" / "fixtures"
EXPECTED = Path(__file__).parent / "pydm_expected"
FIXTURE_NAMES = sorted(p.stem for p in FIXTURES.glob("*.ui"))


def regenerate() -> None:
    """Rewrite every golden from the current ``.ui`` adapter output (LF line endings)."""
    for name in FIXTURE_NAMES:
        golden = EXPECTED / f"{name}.screen.json"
        golden.write_text(to_json(ui_file_to_ir(FIXTURES / f"{name}.ui")), encoding="utf-8", newline="")


def test_fixture_set_is_present():
    assert FIXTURE_NAMES
    assert sorted(p.name.removesuffix(".screen.json") for p in EXPECTED.glob("*.screen.json")) == FIXTURE_NAMES


@pytest.mark.parametrize("name", FIXTURE_NAMES)
def test_pydm_output_byte_identical(name):
    golden = EXPECTED / f"{name}.screen.json"
    assert golden.is_file(), f"missing golden {golden.name}"
    assert to_json(ui_file_to_ir(FIXTURES / f"{name}.ui")) == golden.read_text(encoding="utf-8")
