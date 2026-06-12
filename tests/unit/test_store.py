from __future__ import annotations

import pytest
from agentrewind.schema import Run, RunMode, RunStatus
from agentrewind.store import AmbiguousRunError, FileStore, RunNotFoundError, new_run_id


def _run(run_id: str, name: str = "r") -> Run:
    return Run(run_id=run_id, name=name, status=RunStatus.COMPLETED)


def test_save_load_roundtrip(tmp_path):
    store = FileStore(tmp_path)
    run = _run(new_run_id())
    store.save(run)
    loaded = store.load(run.run_id)
    assert loaded == run


def test_prefix_resolution(tmp_path):
    store = FileStore(tmp_path)
    store.save(_run("20260612-100000-aaa111"))
    assert store.load("20260612-100000").run_id == "20260612-100000-aaa111"
    # suffix people copy from `runs` output also resolves
    assert store.load("aaa111").run_id == "20260612-100000-aaa111"


def test_ambiguous_prefix_raises(tmp_path):
    store = FileStore(tmp_path)
    store.save(_run("20260612-100000-aaa111"))
    store.save(_run("20260612-100001-bbb222"))
    with pytest.raises(AmbiguousRunError):
        store.load("20260612-1000")


def test_missing_run_raises(tmp_path):
    with pytest.raises(RunNotFoundError):
        FileStore(tmp_path).load("nope")


def test_latest_filters(tmp_path):
    store = FileStore(tmp_path)
    store.save(_run("20260612-100000-aaa111"))
    replay = _run("20260612-100001-bbb222")
    replay.mode = RunMode.REPLAY
    replay.source_run_id = "20260612-100000-aaa111"
    store.save(replay)
    assert store.latest().run_id == "20260612-100001-bbb222"
    assert store.latest(mode=RunMode.RECORD).run_id == "20260612-100000-aaa111"
    assert store.latest(source_run_id="20260612-100000-aaa111").run_id == "20260612-100001-bbb222"
