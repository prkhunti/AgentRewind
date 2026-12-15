"""Run against a base-only installed wheel, outside the source checkout."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
from pathlib import Path

assert importlib.util.find_spec("pytest") is None, "use a fresh base-only wheel environment"
with tempfile.TemporaryDirectory() as directory:
    env = dict(os.environ, AGENTREWIND_HOME=str(Path(directory) / "cassettes"))
    env.pop("PYTHONPATH", None)
    env["PYTHONUTF8"] = "1"

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "agentrewind.cli", *args],
            cwd=directory,
            env=env,
            encoding="utf-8",
            timeout=45,
            capture_output=True,
        )

    for args in [("demo",), ("demo", "--replay", "latest")]:
        result = run(*args)
        assert result.returncode == 0, result.stderr
    generated = run("export-test", "latest", "--entrypoint", "example:main")
    assert generated.returncode == 0, generated.stderr
    compile(generated.stdout, "<generated-test>", "exec")
    mismatch = run("demo", "--replay", "latest", "--variant")
    assert mismatch.returncode == 1 and "replay step 0" in mismatch.stdout, mismatch.stderr
    assert run("demo", "--replay", "latest").returncode == 0
print("Base wheel: record, replay, divergence and pytest-free test export passed")
