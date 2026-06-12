"""Local viewer API — serves cassette data and the bundled single-page viewer.

Requires the `ui` extra: pip install "agentrewind[ui]".
"""

from __future__ import annotations

from importlib import resources

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse

from .diffing import diff_runs
from .schema import run_summary
from .store import AmbiguousRunError, FileStore, RunNotFoundError


def create_app(store: FileStore | None = None) -> FastAPI:
    """Build the viewer app bound to a cassette store."""
    store = store or FileStore()
    app = FastAPI(title="AgentRewind viewer", docs_url=None, redoc_url=None)

    def _load(ref: str):
        try:
            return store.load(ref)
        except RunNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except AmbiguousRunError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get("/api/runs")
    def list_runs() -> list[dict]:
        """Run summaries, newest first."""
        return [run_summary(run) for run in store.list()]

    @app.get("/api/runs/{ref}")
    def get_run(ref: str) -> dict:
        """Full cassette for one run."""
        return _load(ref).model_dump(mode="json")

    @app.get("/api/diff")
    def get_diff(a: str, b: str) -> dict:
        """Aligned diff between two runs."""
        return diff_runs(_load(a), _load(b)).model_dump(mode="json")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        """The bundled single-page viewer."""
        return resources.files("agentrewind").joinpath("viewer/index.html").read_text("utf-8")

    return app
