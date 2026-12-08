"""What a macro's value makes of a screen file is the viewer's decision: checked here
with the viewer runtime's own code.

The conversion keeps a screen file that starts with macros (``$(A)/$(B)/leaf.bob``)
for each of the four kinds that name a screen: an embedded display, a template, a
navigation tab and an ``open_display`` action. Handed values that would make the name
a host, a scheme, a backslash or a climb out of the screens (or empty ones, which make
``//leaf``), the viewer loads and opens nothing. The same values after a literal
segment (``sub/${B}``) make at most a path below the screens. Handed plain values it
loads or opens the screen (an opened one with the macros it was handed), so the check
can see one.

Needs ``CANOPY_RUNTIME_DIR`` and ``node`` as the rest of this folder does.
"""

from __future__ import annotations

import json
import os
import posixpath
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

import pytest

from pydmconverter.react import convert_folder

pytestmark = pytest.mark.phoebus_oracle

HERE = Path(__file__).parent
KINDS = ("embedded", "template", "navtabs", "open_display")
LEAF = "sub/inner/leaf.screen.json"
HOSTILE = ("//host.invalid", "..", "%2e%2e", "a\\b", "https:", "https://host.invalid")
#: (A, B) pairs that lead the name: empty, and each hostile value as the first macro.
LEADING = [("", "")] + [(value, "inner") for value in HOSTILE]
#: Each hostile value as the second macro, after the first gave ``sub``.
INNER = [("sub", value) for value in HOSTILE]


@pytest.fixture(scope="module")
def viewer_runs(tmp_path_factory) -> dict[tuple[str, str, str], dict]:
    runtime = os.environ.get("CANOPY_RUNTIME_DIR")
    node = os.environ.get("NODE") or shutil.which("node")
    if not runtime or not node:
        pytest.fail("CANOPY_RUNTIME_DIR and node are needed (see README.md)", pytrace=False)
    work = tmp_path_factory.mktemp("contract")
    found, failed = convert_folder(HERE / "contract", work / "screens", suffixes=[".bob"])
    assert not failed, f"conversion failed for {failed}"
    jobs, keys = [], []
    for kind in KINDS:
        for a, b in [("sub", "inner"), *LEADING, *INNER]:
            out = work / f"{len(jobs)}.json"
            jobs.append({"out": str(out), "dir": str(work / "screens"), "screen": f"{kind}.screen.json",
                         "macros": {"A": a, "B": b}})  # fmt: skip
            keys.append((kind, a, b))
    (work / "jobs.json").write_text(json.dumps(jobs))
    viewer = HERE / "viewer"
    result = subprocess.run(
        [
            node,
            "--import",
            str(viewer / "register.mjs"),
            str(viewer / "contract.mjs"),
            runtime,
            str(work / "jobs.json"),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return {key: json.loads(Path(job["out"]).read_text()) for key, job in zip(keys, jobs)}


@pytest.mark.parametrize("kind", KINDS)
def test_the_conversion_keeps_a_screen_file_that_starts_with_two_macros(kind, viewer_runs):
    run = viewer_runs[(kind, "sub", "inner")]
    assert "error" not in run, run.get("error")
    if kind == "open_display":
        [url] = run["urls"]
        path, _, query = url.partition("?")
        assert path == f"/s/contract/{LEAF}"
        assert parse_qs(query) == {"A": ["sub"], "B": ["inner"]}
    else:
        assert run["loaded"] == [LEAF]


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(("a", "b"), LEADING)
def test_the_viewer_loads_and_opens_nothing_a_leading_hostile_or_empty_value_makes(kind, a, b, viewer_runs):
    run = viewer_runs[(kind, a, b)]
    assert "error" not in run, run.get("error")
    assert run["loaded"] == []
    assert run["urls"] == []


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(("a", "b"), INNER)
def test_a_hostile_value_after_a_literal_segment_makes_at_most_a_path_below_the_screens(kind, a, b, viewer_runs):
    run = viewer_runs[(kind, a, b)]
    assert "error" not in run, run.get("error")
    base = "http://viewer.invalid/screens/"
    for name in run["loaded"]:
        url = urlsplit(urljoin(base, name))
        assert (url.scheme, url.netloc) == ("http", "viewer.invalid"), name
        assert posixpath.normpath(url.path).startswith("/screens/"), name
    assert run["urls"] == []
