from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from diffsynth_webui.core import settings
from diffsynth_webui.datasets import editing, importing
from diffsynth_webui.training.tasks import TaskNotFoundError
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from nextjs_app.backend.routes import datasets, system, tasks
from nextjs_app.backend.routes import settings as settings_routes

settings.apply_path_settings()
app = FastAPI(title="DiffSynth-WebUI Backend")
app.include_router(system.router)
app.include_router(datasets.router)
app.include_router(tasks.router)
app.include_router(settings_routes.router)


@app.exception_handler(TaskNotFoundError)
async def missing_task(request, exc):
    return JSONResponse({"detail": "task not found"}, status_code=404)


@app.exception_handler(editing.RevisionConflict)
@app.exception_handler(importing.ImportConfigurationChanged)
async def conflict(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.exception_handler(ValueError)
@app.exception_handler(FileNotFoundError)
@app.exception_handler(FileExistsError)
async def dataset_error(request, exc):
    if not request.url.path.startswith("/api/dataset"):
        raise exc
    return JSONResponse({"detail": str(exc)}, status_code=404 if isinstance(exc, FileNotFoundError) else 400)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)
