"""Verify local model capture in a temporary home using an installed AgentRewind."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from agentrewind import FileStore
from agentrewind.providers import QWEN_MODEL


def main() -> None:
    """Record a synthetic triage session, then check it with Ollama unreachable."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=QWEN_MODEL)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="agentrewind-qwen-") as tmp:
        home = Path(tmp) / "store"
        env = dict(os.environ, AGENTREWIND_HOME=str(home), PYTHONUTF8="1")
        store = FileStore(home)

        def cli(*options: str, expected: int = 0) -> str:
            result = subprocess.run(
                [sys.executable, "-m", "agentrewind.cli", *options],
                cwd=tmp,
                env=env,
                capture_output=True,
                encoding="utf-8",
                timeout=600,
            )
            if result.returncode != expected:
                raise RuntimeError(result.stderr or result.stdout)
            return result.stdout

        cli("demo", "--provider", "ollama", "--model", args.model)
        run = store.latest()
        assert run.final_output and run.meta["model"] == args.model
        assert [step.provider for step in run.steps] == [
            "ollama",
            "tool",
            "ollama",
            "tool",
            "ollama",
        ]
        print(f"Recorded {args.model} with three model calls and two tools.")
        env["OLLAMA_BASE_URL"] = "http://127.0.0.1:1"
        print(cli("demo", "--replay", run.run_id))
        replay = store.latest()
        assert replay.final_output == run.final_output and not replay.divergences
        assert len(replay.steps) == 5 and all(step.replayed for step in replay.steps)
        cli("diff", run.run_id, replay.run_id)
        for override in (("--variant",), ("--model", "changed-model:offline")):
            drift = cli("demo", "--replay", run.run_id, *override, expected=1)
            assert "replay step 0" in drift
        cli("demo", "--replay", "latest")
        cli(
            "export-test",
            run.run_id,
            "--entrypoint",
            "agentrewind.demo:main",
            "-o",
            "test_triage.py",
        )
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-o",
                "asyncio_default_fixture_loop_scope=function",
                "test_triage.py",
            ],
            cwd=tmp,
            env=env,
            timeout=90,
            check=True,
        )
        print("Verified matching output, prompt and model drift, retry and exported pytest.")


if __name__ == "__main__":
    main()
