import os
from pathlib import Path
import shutil
import subprocess

import yaml


ROOT = Path(__file__).resolve().parents[1]
ACTION = yaml.safe_load((ROOT / "action.yml").read_text())
STEPS = {step["name"]: step for step in ACTION["runs"]["steps"]}


def require_tool(testcase, binary, extra_dirs=()):
    """Return the absolute path of `binary`.

    A missing binary skips the test, or fails it when REQUIRE_TOOLS=1 so CI
    cannot silently skip.
    """
    found = shutil.which(binary)
    if found is None:
        found = next(
            (str(Path(d) / binary) for d in extra_dirs if (Path(d) / binary).exists()),
            None,
        )
    if found is not None:
        return found
    if os.environ.get("REQUIRE_TOOLS") == "1":
        testcase.fail(f"{binary} is required when REQUIRE_TOOLS=1 but was not found")
    testcase.skipTest(f"{binary} is not installed")


def fake_bin(root, scripts):
    """Create executable stand-ins named by `scripts` under root/bin; return that directory."""
    bin_dir = Path(root) / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name, body in scripts.items():
        script = bin_dir / name
        script.write_text(f"#!/bin/bash\n{body}\n")
        script.chmod(0o755)
    return bin_dir


def run_step(name, env, home):
    """Run a step's script like the runner's `shell: bash` does.

    `home` is used as HOME and holds the GITHUB_OUTPUT file. Returns the
    completed process and the outputs written so far (all steps run with the
    same `home` share the output file).
    """
    output = Path(home) / "github_output"
    output.touch()
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", STEPS[name]["run"]],
        env=os.environ | env | {"HOME": str(home), "GITHUB_OUTPUT": str(output)},
        capture_output=True, text=True, check=False,
    )
    outputs = dict(line.split("=", 1) for line in output.read_text().splitlines())
    return result, outputs
