"""The web API and the server for the built interface."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path as FilePath
from typing import Annotated, Any

from fastapi import FastAPI, Path, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from modelassay import __version__
from modelassay.config import Settings
from modelassay.schemas import Dataset, ExperimentRequest, PolicyRequest, Recording, RouteTestRequest
from modelassay.security import LocalGuard
from modelassay.service import Service
from modelassay.store import Conflict, NotFound

STATIC = FilePath(__file__).parent / "static"
ExperimentId = Annotated[str, Path(pattern=r"^[a-f0-9]{32}$")]


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def create_app(settings: Settings | None = None, service: Service | None = None) -> FastAPI:
    settings = settings or Settings()
    core = service or Service(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        core.start()
        yield
        core.close()

    app = FastAPI(
        title="ModelAssay", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None,
        openapi_url="/api/openapi.json",
    )  # fmt: skip
    app.add_middleware(LocalGuard, extra_hosts=settings.allowed_hosts)

    @app.exception_handler(NotFound)
    async def not_found(_: Request, error: NotFound) -> JSONResponse:
        return _error(404, "not_found", str(error))

    @app.exception_handler(Conflict)
    async def conflict(_: Request, error: Conflict) -> JSONResponse:
        return _error(409, "conflict", str(error))

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, error: RequestValidationError) -> JSONResponse:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"] if part != "body")
        message = first["msg"].removeprefix("Value error, ")
        return _error(422, "invalid", f"{where}: {message}" if where else message)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, error: HTTPException) -> JSONResponse:
        return _error(error.status_code, "http_error", str(error.detail))

    @app.exception_handler(Exception)
    async def unexpected(_: Request, __: Exception) -> JSONResponse:
        return _error(500, "unexpected", "Something went wrong inside ModelAssay. Your terminal has the details.")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/connections")
    def connections() -> list[dict[str, Any]]:
        return core.connections()

    @app.get("/api/datasets")
    def datasets() -> list[dict[str, Any]]:
        return core.store.datasets()

    @app.post("/api/datasets", status_code=201)
    def add_dataset(dataset: Dataset) -> dict[str, Any]:
        return {"id": dataset.id, "version": dataset.version, "added": core.store.add_dataset(dataset)}

    @app.get("/api/datasets/{dataset_id}/{version}")
    def dataset(dataset_id: str, version: int) -> dict[str, Any]:
        recorded = list(core.store.recorded_models(dataset_id, version))
        return core.store.dataset(dataset_id, version).model_dump() | {"recorded_models": recorded}

    @app.get("/api/runs")
    def runs() -> list[dict[str, Any]]:
        return core.list_experiments()

    @app.post("/api/runs", status_code=201)
    def start_run(request: ExperimentRequest) -> dict[str, str]:
        return {"id": core.start_experiment(request)}

    @app.post("/api/recordings", status_code=201)
    def add_recording(recording: Recording) -> dict[str, str]:
        return {"id": core.import_recording(recording)}

    @app.get("/api/runs/{run_id}")
    def run(run_id: ExperimentId) -> dict[str, Any]:
        return core.report(run_id)

    @app.post("/api/runs/{run_id}/cancel", status_code=202)
    def cancel(run_id: ExperimentId) -> dict[str, str]:
        core.cancel(run_id)
        return {"id": run_id}

    @app.post("/api/runs/{run_id}/resume", status_code=202)
    def resume(run_id: ExperimentId) -> dict[str, str]:
        core.resume(run_id)
        return {"id": run_id}

    @app.delete("/api/runs/{run_id}", status_code=204)
    def delete(run_id: ExperimentId) -> None:
        core.store.delete_experiment(run_id)

    @app.get("/api/runs/{run_id}/export.json")
    def export_json(run_id: ExperimentId) -> JSONResponse:
        name = f'attachment; filename="modelassay-{run_id[:8]}.json"'
        return JSONResponse(core.export_recording(run_id), headers={"content-disposition": name})

    @app.get("/api/runs/{run_id}/export.csv")
    def export_csv(run_id: ExperimentId) -> Response:
        name = f'attachment; filename="modelassay-{run_id[:8]}.csv"'
        return Response(core.export_csv(run_id), media_type="text/csv", headers={"content-disposition": name})

    @app.get("/api/routing")
    def routing() -> dict[str, Any]:
        return core.routes()

    @app.post("/api/routing/policy", status_code=201)
    def save_policy(policy: PolicyRequest) -> dict[str, Any]:
        core.save_policy(policy)
        return core.routes()

    @app.post("/api/routing/test")
    def test_route(request: RouteTestRequest) -> dict[str, Any]:
        return core.test_route(request)

    if (STATIC / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def interface(path: str) -> Response:
            if path.startswith("api/"):
                return _error(404, "not_found", "There is nothing at this address")
            if path == "icon.svg":
                return FileResponse(STATIC / "icon.svg")
            return FileResponse(STATIC / "index.html", headers={"cache-control": "no-cache"})

    return app
