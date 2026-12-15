"""Local viewer API — serves cassette data and the bundled single-page viewer.

Install the `ui` extra from the checkout with pip install ".[ui]".
"""

from __future__ import annotations

from importlib import resources

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .diffing import diff_runs
from .schema import run_summary
from .store import AmbiguousRunError, FileStore, RunNotFoundError


def create_app(store: FileStore | None = None) -> FastAPI:
    """Build the viewer app bound to a cassette store."""
    store = store or FileStore(read_only=True)
    app = FastAPI(title="AgentRewind viewer", docs_url=None, redoc_url=None)

    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]", "testserver"]
    )

    def _load(ref: str):
        try:
            return store.load(ref)
        except RunNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except AmbiguousRunError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.middleware("http")
    async def private_response(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.get("/health")
    def health() -> dict[str, str]:
        """Report viewer readiness without accessing recordings."""
        return {"status": "ok"}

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
