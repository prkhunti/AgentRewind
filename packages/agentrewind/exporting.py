"""Generate replay tests without importing pytest."""

from __future__ import annotations

import keyword
import re

from .schema import Run

# ── Test export ───────────────────────────────────────────────────────────────

_TEMPLATE = '''"""Generated replay regression test. Review cassette data before sharing."""

from __future__ import annotations

from agentrewind import AgentRewind

RUN_ID = {run_id!r}
HOME = {home!r}  # cassette directory (None = $AGENTREWIND_HOME or ./.agentrewind)


def test_replay_{slug}() -> None:
    rec = AgentRewind(HOME)
    recorded = rec.store.load(RUN_ID)
    with rec.replay(RUN_ID, policy="strict") as session:
{body}
    assert session.run.divergences == []
{output_assert}'''

_ENTRYPOINT_BODY = """        from {module} import {func}

        result = {func}()"""

_TODO_BODY = """        # TODO: import and call your agent entrypoint here, e.g.
        #   from my_agent import main
        #   result = main()
        raise NotImplementedError("wire your agent entrypoint into this test")"""

_OUTPUT_ASSERT = """    if recorded.final_output is not None:
        assert result == recorded.final_output
"""


def export_test(run: Run, *, entrypoint: str | None = None, home: str | None = None) -> str:
    """Generate pytest source that replays `run` as a strict regression test.

    Parameters
    ----------
    run : Run
        The recorded run to pin as a regression baseline.
    entrypoint : str | None
        Optional "module:function" to import and call inside the replay
        session. Without it, the generated test contains a TODO stub.
    home : str | None
        Cassette directory baked into the test (None keeps the default).

    Returns
    -------
    str
        Python source for the test file.
    """
    slug = re.sub(r"\W+", "_", run.name).strip("_").lower() or "agent"
    if entrypoint is not None:
        module, _, func = entrypoint.partition(":")
        if (
            not module
            or not all(
                part.isidentifier() and not keyword.iskeyword(part) for part in module.split(".")
            )
            or not func.isidentifier()
            or keyword.iskeyword(func)
        ):
            raise ValueError("entrypoint must look like 'package.module:function'")
        body = _ENTRYPOINT_BODY.format(module=module, func=func)
        output_assert = _OUTPUT_ASSERT
    else:
        body = _TODO_BODY
        output_assert = ""
    return _TEMPLATE.format(
        run_id=run.run_id,
        name=run.name,
        slug=slug,
        home=home,
        body=body,
        output_assert=output_assert,
        cassette_hint=f".agentrewind/runs/{run.run_id}.json",
    )
