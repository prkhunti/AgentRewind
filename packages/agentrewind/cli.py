"""agentrewind CLI — runs, show, replay, diff, export-test, ui, demo, rm."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime

from . import __version__
from .diffing import diff_runs, render_diff
from .providers import PROVIDERS
from .recorder import ReplayedCallError
from .replay import ReplayDivergenceError, describe
from .schema import Run, RunMode, run_summary, utcnow
from .store import AmbiguousRunError, FileStore, RunNotFoundError


def _table(headers: list[str], rows: list[list[str]]) -> str:
    widths = [
        max(len(headers[i]), *(len(row[i]) for row in rows)) if rows else len(headers[i])
        for i in range(len(headers))
    ]
    lines = [
        "  ".join(h.ljust(widths[i]) for i, h in enumerate(headers)),
        "  ".join("─" * w for w in widths),
    ]
    lines += ["  ".join(row[i].ljust(widths[i]) for i in range(len(headers))) for row in rows]
    return "\n".join(lines)


def _age(created_at: datetime) -> str:
    delta = utcnow() - created_at
    seconds = int(delta.total_seconds())
    if seconds < 90:
        return f"{seconds}s ago"
    if seconds < 5400:
        return f"{seconds // 60}m ago"
    if seconds < 172800:
        return f"{seconds // 3600}h ago"
    return f"{seconds // 86400}d ago"


# ── Commands ──────────────────────────────────────────────────────────────────


def cmd_runs(store: FileStore, args: argparse.Namespace) -> int:
    runs = store.list()
    if not runs:
        print("no runs recorded yet — try `agentrewind demo`")
        return 0
    rows = []
    for run in runs:
        s = run_summary(run)
        rows.append(
            [
                s["run_id"],
                s["name"][:32],
                s["mode"],
                s["status"],
                str(s["steps"]),
                f"{s['llm_calls']}/{s['tool_calls']}",
                f"{s['input_tokens']}/{s['output_tokens']}",
                str(s["divergences"]) if s["divergences"] else "·",
                _age(run.created_at),
            ]
        )
    headers = ["RUN ID", "NAME", "MODE", "STATUS", "STEPS", "LLM/TOOL", "TOK IN/OUT", "DIV", "AGE"]
    print(_table(headers, rows))
    return 0


def cmd_show(store: FileStore, args: argparse.Namespace) -> int:
    run = store.load(args.run)
    if args.step is not None:
        step = next((s for s in run.steps if s.index == args.step), None)
        if step is None:
            print(f"run {run.run_id} has no step {args.step}", file=sys.stderr)
            return 1
        print(step.model_dump_json(indent=2))
        return 0
    s = run_summary(run)
    print(f"run      {run.run_id}  ({run.name})")
    source = f"   source {run.source_run_id}" if run.source_run_id else ""
    print(f"mode     {s['mode']}   status {s['status']}{source}")
    if "provider" in run.meta and "model" in run.meta:
        print(f"model    {run.meta['provider']} / {run.meta['model']}")
    duration = f"{s['duration_ms']:.0f}ms" if s["duration_ms"] is not None else "—"
    print(f"created  {run.created_at.isoformat()}   duration {duration}")
    print(f"tokens   {s['input_tokens']} in / {s['output_tokens']} out")
    if run.error:
        print(f"error    {run.error.splitlines()[0]}")
    print()
    rows = [
        [
            str(st.index),
            st.kind.value,
            st.name[:36],
            st.fingerprint,
            f"{st.latency_ms:.0f}ms",
            "replay" if st.replayed else ("stream" if st.streamed else ""),
            (st.error or "")[:40],
        ]
        for st in run.steps
    ]
    print(_table(["IDX", "KIND", "NAME", "FINGERPRINT", "LATENCY", "FLAGS", "ERROR"], rows))
    if run.divergences:
        print(f"\ndivergences ({len(run.divergences)}):")
        for div in run.divergences:
            print("  " + describe(div).replace("\n", "\n  "))
    if run.final_output is not None:
        print(f"\nfinal output:\n{json.dumps(run.final_output, indent=2, default=str)}")
    print(f"\ncassette: {store.path_for(run.run_id)}")
    return 0


def cmd_replay(store: FileStore, args: argparse.Namespace) -> int:
    source = store.load(args.run)
    if not args.command:
        print(
            "usage: agentrewind replay <run> -- <command that runs your agent>\n"
            "e.g.   agentrewind replay latest -- python my_agent.py\n"
            "Your agent must open its session via AgentRewind().session(...).",
            file=sys.stderr,
        )
        return 2
    env = os.environ.copy()
    env["AGENTREWIND_MODE"] = "replay"
    env["AGENTREWIND_RUN"] = source.run_id
    env["AGENTREWIND_POLICY"] = args.policy
    env["AGENTREWIND_HOME"] = str(store.home)
    started = utcnow()
    proc = subprocess.run(args.command, env=env)

    replays = [
        r
        for r in store.list()
        if r.mode is RunMode.REPLAY and r.source_run_id == source.run_id and r.created_at >= started
    ]
    if not replays:
        print("\nno replay run was written — did the command open a session()?", file=sys.stderr)
        return proc.returncode or 1
    return _report_replay(store, replays[0], proc.returncode)


def _report_replay(store: FileStore, replay: Run, child_code: int) -> int:
    s = run_summary(replay)
    print(f"\nreplay {replay.run_id}  (source {replay.source_run_id})  status={s['status']}")
    print(f"steps replayed: {s['steps']}   divergences: {s['divergences']}")
    for div in replay.divergences:
        print("\n" + describe(div))
    failed = bool(replay.divergences) or s["status"] == "failed" or child_code != 0
    if not failed:
        print("replay clean - captured requests match the recording")
    return 1 if failed else 0


def cmd_diff(store: FileStore, args: argparse.Namespace) -> int:
    a, b = store.load(args.run_a), store.load(args.run_b)
    diff = diff_runs(a, b)
    print(render_diff(diff))
    return 0 if diff.first_change_index is None else 1


def cmd_export_test(store: FileStore, args: argparse.Namespace) -> int:
    from .exporting import export_test

    run = store.load(args.run)
    source = export_test(run, entrypoint=args.entrypoint, home=args.home)
    if args.output:
        with open(args.output, "x", encoding="utf-8") as fh:
            fh.write(source)
        print(f"wrote {args.output}")
        print(f"review cassette privacy before sharing: {store.path_for(run.run_id)}")
    else:
        print(source)
    return 0


def cmd_ui(store: FileStore, args: argparse.Namespace) -> int:
    try:
        import uvicorn

        from .server import create_app
    except ImportError:
        print(
            'Install the viewer from the checkout with python -m pip install ".[ui]"',
            file=sys.stderr,
        )
        return 1
    if args.host not in ("127.0.0.1", "localhost"):
        print("The viewer is local only. Use 127.0.0.1 or localhost.", file=sys.stderr)
        return 2
    app = create_app(store)
    print(f"AgentRewind viewer → http://{args.host}:{args.port}  (cassettes: {store.home})")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


def cmd_demo(store: FileStore, args: argparse.Namespace) -> int:
    from .demo import record_demo, replay_demo

    if args.replay is not None:
        ref = args.replay or "latest"
        try:
            run = replay_demo(
                str(store.home),
                run_ref=ref,
                policy=args.policy,
                variant=args.variant,
                provider=args.provider,
                model=args.model,
            )
        except ReplayDivergenceError as exc:
            print("replay diverged from the recording:\n")
            print(str(exc))
            print("\nCompare the prompt and recorded inputs above.")
            return 1
        return _report_replay(store, run, 0)

    run = record_demo(
        str(store.home),
        variant=bool(args.variant),
        provider=args.provider or "mock",
        model=args.model,
    )
    s = run_summary(run)
    print(f"recorded {run.run_id}  ({run.name})")
    print(f"provider: {run.meta['provider']}   model: {run.meta['model']}")
    print(f"steps: {s['steps']}  ({s['llm_calls']} llm, {s['tool_calls']} tool)")
    print(f"final output: {run.final_output}")
    print("\ntry next:")
    print(f"  agentrewind show {run.run_id}")
    print(f"  agentrewind demo --replay {run.run_id}        # offline, $0.00")
    if not args.variant:
        print(f"  agentrewind demo --replay {run.run_id} --variant   # changed prompt → divergence")
    if run.meta["provider"] == "mock" and not args.variant:
        print("  agentrewind demo --variant  # record the variant and compare")
    print("  agentrewind ui")
    return 0


def cmd_rm(store: FileStore, args: argparse.Namespace) -> int:
    run_id = store.delete(args.run)
    print(f"deleted {run_id}")
    return 0


# ── Entrypoint ────────────────────────────────────────────────────────────────


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agentrewind",
        description="Record, rewind, and replay AI agent runs.",
    )
    parser.add_argument("--home", default=None, help="cassette directory (default: ./.agentrewind)")
    parser.add_argument("--version", action="version", version=f"agentrewind {__version__}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("runs", help="list recorded runs")

    p_show = sub.add_parser("show", help="inspect one run")
    p_show.add_argument("run", help="run id, unique prefix, or 'latest'")
    p_show.add_argument("--step", type=int, default=None, help="print one step as JSON")

    p_replay = sub.add_parser("replay", help="re-run your agent against a cassette, offline")
    p_replay.add_argument("run")
    p_replay.add_argument("--policy", choices=["strict", "lenient"], default="strict")
    p_replay.add_argument("command", nargs="*", help="-- command to run")

    p_diff = sub.add_parser("diff", help="align two runs and show where they diverge")
    p_diff.add_argument("run_a")
    p_diff.add_argument("run_b")

    p_export = sub.add_parser("export-test", help="generate a pytest regression test from a run")
    p_export.add_argument("run")
    p_export.add_argument("-o", "--output", default=None)
    p_export.add_argument("--entrypoint", default=None, help="module:function to call in the test")

    p_ui = sub.add_parser("ui", help="launch the local trace viewer")
    p_ui.add_argument("--host", default="127.0.0.1")
    p_ui.add_argument("--port", type=int, default=7311)

    p_demo = sub.add_parser("demo", help="record a triage demo or replay offline")
    p_demo.add_argument(
        "--provider",
        choices=("mock", *PROVIDERS),
        help="default: mock on record, recorded provider on replay",
    )
    p_demo.add_argument(
        "--model", help="Ollama tag (default: qwen2.5:1.5b-instruct) or hosted model ID"
    )
    p_demo.add_argument(
        "--variant", action="store_true", default=None, help="use the mutated prompt"
    )
    p_demo.add_argument(
        "--replay",
        nargs="?",
        const="",
        default=None,
        metavar="RUN",
        help="replay the demo agent (default: last completed demo recording)",
    )
    p_demo.add_argument("--policy", choices=["strict", "lenient"], default="strict")

    p_rm = sub.add_parser("rm", help="delete a run")
    p_rm.add_argument("run")
    return parser


_COMMANDS = {
    "runs": cmd_runs,
    "show": cmd_show,
    "replay": cmd_replay,
    "diff": cmd_diff,
    "export-test": cmd_export_test,
    "ui": cmd_ui,
    "demo": cmd_demo,
    "rm": cmd_rm,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        store = FileStore(args.home, read_only=args.cmd == "ui")
        return _COMMANDS[args.cmd](store, args)
    except (RunNotFoundError, AmbiguousRunError, ReplayedCallError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
