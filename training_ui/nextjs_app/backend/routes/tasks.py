from __future__ import annotations

import mimetypes
import tempfile
from pathlib import Path
from typing import Annotated, Any

from diffsynth_webui.core import config
from diffsynth_webui.datasets import storage as ds
from diffsynth_webui.sampling import inputs
from diffsynth_webui.training import artifacts, commands, runner
from diffsynth_webui.training import recipes as recipes_core
from diffsynth_webui.training import status as run_status
from diffsynth_webui.training import tasks as task_core
from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .common import Ok, validate_page_size

router = APIRouter(prefix="/api")


class UpdateTaskReq(BaseModel):
    expected_updated_at: str | None = None
    name: str
    config: dict[str, Any]


class CreateTaskReq(UpdateTaskReq):
    start_now: bool = True


class InputGroup(BaseModel):
    index: int = Field(ge=0, strict=True)
    field: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    count: int = Field(gt=0, strict=True)


class SaveWithInputsReq(UpdateTaskReq):
    task_id: str | None = None
    uploads: list[InputGroup]


def _validate_task_config(cfg: dict[str, Any]) -> tuple[recipes_core.ModelRecipe, str]:
    model_type = str(cfg.get("model_type") or "")
    dataset = str(cfg.get("dataset") or "")
    if not model_type:
        raise HTTPException(400, "config.model_type is required")
    if not dataset:
        raise HTTPException(400, "config.dataset is required")
    try:
        recipe = recipes_core.get_recipe(model_type)
    except KeyError:
        raise HTTPException(400, f"unknown model type: {model_type}")
    try:
        ds.dataset_path(dataset)
    except (FileNotFoundError, ValueError):
        raise HTTPException(400, f"dataset not found: {dataset}")
    gpu_index = cfg.get("gpu_index")
    if isinstance(gpu_index, bool) or not isinstance(gpu_index, int) or gpu_index < 0:
        raise HTTPException(400, "config.gpu_index must be a non-negative integer")
    if cfg.get("extra_model_config_file") is not None and not isinstance(cfg["extra_model_config_file"], str):
        raise HTTPException(400, "config.extra_model_config_file must be a comma-separated string")
    checkpoint = str(cfg.get("resume_from_checkpoint") or "").strip()
    if checkpoint:
        checkpoint_path = Path(checkpoint).expanduser()
        if len(recipe.training_stages) > 1:
            raise HTTPException(400, "resume_from_checkpoint is only supported for single-stage training")
        if not checkpoint_path.is_file():
            raise HTTPException(400, f"resume_from_checkpoint does not exist: {checkpoint_path}")
    return recipe, dataset


def _refresh_active_runs():
    for run in task_core.active_runs():
        run_status.reconcile(run)


@router.get("/dashboard")
def dashboard():
    _refresh_active_runs()
    return {**task_core.dashboard(), "datasets": sum(1 for _ in ds.dataset_directories())}


@router.get("/tasks")
def api_list_tasks(
    page: int = Query(1, ge=1),
    page_size: int = Query(20),
    status: str = Query("all"),
):
    validate_page_size(page_size)
    if status not in {"all", "running", "history"}:
        raise HTTPException(400, "status must be all, running, or history")
    _refresh_active_runs()
    tasks, counts = task_core.task_page(status, page, page_size)
    total = counts[status]
    return {
        "tasks": tasks,
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
        "counts": counts,
    }


def _save_task(req: UpdateTaskReq, task_id: str | None = None, staged: Path | None = None):
    name = req.name.strip()
    if not name:
        raise HTTPException(400, "name is required")
    recipe, dataset = _validate_task_config(req.config)
    custom = inputs.custom_files(req.config, recipe.sampling.get("input_schema") or [])
    try:
        if task_id:
            if custom:
                inputs.validate_files(Path(task_core.get_task(task_id).task_dir), custom)
            return task_core.edit_task(task_id, name, recipe.name, dataset, req.config,
                                       staged_inputs=staged, expected_updated_at=req.expected_updated_at)
        if custom:
            raise ValueError("Upload sampling files when creating a new task.")
        return task_core.create_task(name, recipe.name, dataset, req.config, staged_inputs=staged)
    except ValueError as exc:
        raise HTTPException(409 if task_id else 400, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(400, f"Cannot save task: {exc}") from exc


@router.post("/tasks/with-inputs")
async def save_task_with_inputs(
    payload: Annotated[str, Form()],
    files: Annotated[list[UploadFile], File()],
):
    """Save a new or edited task only after validating every upload against the chosen model."""
    try:
        req = SaveWithInputsReq.model_validate_json(payload)
        try:
            recipe = recipes_core.get_recipe(str(req.config.get("model_type", "")))
        except KeyError as exc:
            raise HTTPException(400, "Unknown model for sampling inputs") from exc
        if req.task_id:
            parent = Path(task_core.get_task(req.task_id).task_dir).parent
        else:
            parent = config.OUTPUTS_ROOT
            parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=parent, prefix=".sampling-") as temp:
            batch = await inputs.stage_batch(Path(temp), recipe, req.config.get("samples"), req.uploads, files)
            task = await run_in_threadpool(_save_task, req, req.task_id, batch)
        return task.to_dict()
    except OSError as exc:
        raise HTTPException(400, f"Cannot stage sampling inputs: {exc}") from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


def _start_task(task_id: str, error_message: str):
    try:
        return runner.start_task(task_id)
    except task_core.TaskNotFoundError:
        raise
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(500, f"{error_message}: {exc}") from exc


@router.post("/tasks")
def api_create_task(req: CreateTaskReq):
    task = _save_task(req)
    if req.start_now:
        task = _start_task(task.id, "start task failed")
    return task.to_dict()


@router.put("/tasks/{task_id}")
def api_update_task(task_id: str, req: UpdateTaskReq):
    return _save_task(req, task_id).to_dict()


@router.get("/tasks/{task_id}")
def api_get_task(task_id: str):
    return run_status.refresh_status(task_id).to_dict()


@router.post("/tasks/{task_id}/start")
def api_start_task(task_id: str):
    return _start_task(task_id, "start failed").to_dict()


@router.post("/tasks/{task_id}/stop")
def api_stop_task(task_id: str):
    try:
        return runner.stop_task(task_id).to_dict()
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.delete("/tasks/{task_id}")
def api_delete_task(task_id: str, keep_files: bool = False):
    try:
        if keep_files:
            task_core.delete_task_records(task_id)
        else:
            task_core.delete_task(task_id)
    except task_core.UnverifiedTaskDirectory as exc:
        raise HTTPException(412, str(exc)) from exc
    except task_core.ActiveTaskError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(500, str(exc)) from exc
    return Ok(message=f"deleted {task_id}")


@router.get("/tasks/{task_id}/overview")
def api_task_overview(task_id: str):
    return artifacts.overview(run_status.refresh_status(task_id))


@router.get("/tasks/{task_id}/log", response_class=PlainTextResponse)
def api_get_log(task_id: str):
    return artifacts.read_log(task_id)


@router.get("/tasks/{task_id}/artifact")
def api_task_artifact(task_id: str, path: str, download: bool = False):
    try:
        p = artifacts.read_artifact(task_id, path)
    except FileNotFoundError:
        raise HTTPException(404, "not found")
    except PermissionError as e:
        raise HTTPException(403, str(e))
    preview = artifacts.preview_kind(p)
    if download:
        return FileResponse(
            p,
            filename=p.name,
            media_type="application/octet-stream",
            content_disposition_type="attachment",
        )
    if preview == "download":
        raise HTTPException(400, "checkpoint and weight files can only be downloaded")
    media_type = "text/plain; charset=utf-8" if preview == "text" else None
    if media_type is None:
        media_type = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    return FileResponse(
        p,
        filename=p.name,
        media_type=media_type,
        content_disposition_type="inline",
        headers={"X-Content-Type-Options": "nosniff"},
    )


class PreviewReq(BaseModel):
    config: dict[str, Any]


@router.post("/preview_command")
def api_preview_command(req: PreviewReq):
    try:
        argv, output_path, log_path = commands.preview_command(req.config)
    except Exception as e:
        raise HTTPException(400, f"build_command failed: {e}")
    return {"argv": argv, "output_path": output_path, "log_path": log_path}
