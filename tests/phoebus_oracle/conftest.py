"""Session setup for the Phoebus oracle tests: convert every panel, then resolve every
panel once with Phoebus (one JVM) and every conversion once with the viewer (one node).

Opt in with ``pytest -m phoebus_oracle``. Needs:

* ``PHOEBUS_ORACLE_HOME``: the cache ``setup.sh`` fills (``lib/`` jars, ``jdk/``).
* ``CANOPY_RUNTIME_DIR``: a checkout of the viewer runtime (canopy-screen-runtime).
* ``node`` 22.18 or newer on ``PATH`` (or ``NODE``), which runs TypeScript as is.

A missing one fails the run; it is never a skip.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

from pydmconverter.react import convert_folder

HERE = Path(__file__).parent
PANELS = HERE / "panels"
HOME_ENV = "PHOEBUS_ORACLE_HOME"
RUNTIME_ENV = "CANOPY_RUNTIME_DIR"
SETUP = "see tests/phoebus_oracle/setup.sh and README.md, Checking .bob conversions against Phoebus"


@dataclass
class Case:
    """One panel folder: its top display ``main.bob`` and what both sides make of it."""

    name: str
    macros: dict[str, str]
    phoebus: dict
    viewer: dict


def case_names() -> list[str]:
    return sorted(p.name for p in PANELS.iterdir() if (p / "main.bob").is_file())


def _macros(folder: Path) -> dict[str, str]:
    file = folder / "macros.json"
    return json.loads(file.read_text()) if file.is_file() else {}


def _require(condition: bool, message: str) -> None:
    if not condition:
        pytest.fail(f"Phoebus oracle: {message} ({SETUP})", pytrace=False)


def _tools() -> tuple[Path, Path, str]:
    home = os.environ.get(HOME_ENV)
    _require(bool(home), f"{HOME_ENV} is not set")
    home_dir = Path(home)
    _require((home_dir / "jdk" / "bin" / "javac").is_file(), f"no JDK at {home_dir / 'jdk'}")
    _require(any((home_dir / "lib").glob("app-display-model-*.jar")), f"no Phoebus jars in {home_dir / 'lib'}")
    runtime = os.environ.get(RUNTIME_ENV)
    _require(bool(runtime), f"{RUNTIME_ENV} is not set")
    runtime_dir = Path(runtime)
    _require(
        (runtime_dir / "packages" / "runtime" / "src" / "render" / "collectPVs.ts").is_file(),
        f"{runtime_dir} is not a canopy-screen-runtime checkout",
    )
    node = os.environ.get("NODE") or shutil.which("node")
    _require(bool(node), "node is not on PATH")
    return home_dir, runtime_dir, str(node)


def _run(command: list[str], what: str, cwd: Path | None = None) -> None:
    result = subprocess.run(command, capture_output=True, text=True, cwd=cwd)
    if result.returncode != 0:
        pytest.fail(f"Phoebus oracle: {what} failed\n{result.stdout}\n{result.stderr}", pytrace=False)


@pytest.fixture(scope="session")
def oracle_cases(tmp_path_factory) -> dict[str, Case]:
    home, runtime, node = _tools()
    work = tmp_path_factory.mktemp("phoebus_oracle")
    names = case_names()

    classes = work / "classes"
    _run(
        [
            str(home / "jdk" / "bin" / "javac"),
            "-nowarn",
            "-d",
            str(classes),
            "-cp",
            str(home / "lib" / "*"),
            str(HERE / "oracle" / "PhoebusOracle.java"),
        ],
        "compiling the Phoebus harness",
    )

    phoebus_jobs, viewer_jobs = [], []
    for name in names:
        folder = PANELS / name
        out = work / "screens" / name
        found, failed = convert_folder(folder, out, suffixes=[".bob"])
        assert not failed, f"{name}: conversion failed for {failed}"
        macros = _macros(folder)
        phoebus_jobs.append(
            "\t".join([str(work / f"{name}.phoebus.json"), str(folder / "main.bob")])
            + "".join(f"\t{k}={v}" for k, v in macros.items())
        )
        viewer_jobs.append(
            {"out": str(work / f"{name}.viewer.json"), "dir": str(out), "screen": "main.screen.json", "macros": macros}
        )
    (work / "phoebus.jobs").write_text("\n".join(phoebus_jobs) + "\n")
    (work / "viewer.jobs.json").write_text(json.dumps(viewer_jobs))

    _run(
        [str(home / "jdk" / "bin" / "java"), "-cp", f"{classes}{os.pathsep}{home / 'lib' / '*'}", "PhoebusOracle"]
        + [str(work / "phoebus.jobs")],
        "the Phoebus harness",
    )
    viewer = HERE / "viewer"
    _run(
        [node, "--import", str(viewer / "register.mjs"), str(viewer / "expand.mjs"), str(runtime)]
        + [str(work / "viewer.jobs.json")],
        "the viewer expansion",
    )
    return {
        name: Case(
            name=name,
            macros=_macros(PANELS / name),
            phoebus=json.loads((work / f"{name}.phoebus.json").read_text()),
            viewer=json.loads((work / f"{name}.viewer.json").read_text()),
        )
        for name in names
    }
