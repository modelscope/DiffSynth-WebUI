from __future__ import annotations

import json
import random
import shutil
import tempfile
import zipfile
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from diffsynth_webui.captioning import client as captioning
from diffsynth_webui.captioning import models as caption_models
from diffsynth_webui.core import config
from diffsynth_webui.datasets import editing, importing, index, media, training
from diffsynth_webui.datasets import schema as layouts
from diffsynth_webui.datasets import storage as ds
from diffsynth_webui.training import recipes as recipes_core
from fastapi import (
    APIRouter,
    Body,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from .common import Ok, validate_page_size

router = APIRouter(prefix="/api")


class CreateDatasetReq(BaseModel):
    name: str
    kind: str = "image"
    template: str = "general"
    model: str = ""


@router.get("/datasets")
def api_list_datasets(
    page: int = Query(1, ge=1),
    page_size: int = Query(20),
):
    validate_page_size(page_size)
    datasets, total = ds.list_datasets(page=page, page_size=page_size)
    return {
        "datasets": [d.__dict__ for d in datasets],
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
    }


@router.post("/datasets")
def api_create_dataset(req: CreateDatasetReq):
    try:
        layout = layouts.schema(req.kind, req.template, req.model)
        d = ds.create_dataset(req.name, kind=req.kind, template=layout["template"], model=req.model)
    except FileExistsError as e:
        raise HTTPException(400, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return d.__dict__


@router.delete("/datasets/{name}")
def api_delete_dataset(name: str):
    ds.delete_dataset(name)
    return Ok(message=f"deleted {name}")


@router.get("/datasets/{name}")
def api_dataset_detail(name: str):
    try:
        p = ds.dataset_path(name)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    items = ds.read_metadata(name)
    return {
        "name": name,
        "path": str(p),
        "kind": ds.dataset_kind(name),
        "media": ds.list_media(name, items),
        "revision": ds.revision(name),
        "metadata": items,
        "extra_input_keys": training.get_extra_input_keys(name, items),
    }


class GeneratePromptReq(BaseModel):
    media_path: str
    caption_model_id: str
    current_prompt: str = ""
    instruction: str = ""


@router.post("/datasets/{name}/generate_prompt")
def api_generate_dataset_prompt(name: str, req: GeneratePromptReq):
    try:
        path = ds.resolve_media_path(name, req.media_path)
        model = caption_models.get_model(req.caption_model_id)
        prompt = captioning.generate_prompt(
            path,
            model=model,
            instruction=req.instruction,
            current_prompt=req.current_prompt,
        )
    except KeyError:
        raise HTTPException(404, "prompt model not found")
    except captioning.CaptioningConfigurationError as e:
        raise HTTPException(409, str(e))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    except Exception as e:
        detail = str(e).strip() or repr(e)
        raise HTTPException(502, f"Caption generation failed ({type(e).__name__}): {detail}") from e
    return {"prompt": prompt}


@router.get("/datasets/{name}/media/{filename:path}")
def api_get_media(name: str, filename: str):
    try:
        d = ds.dataset_path(name)
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    p = (d / filename).resolve()
    try:
        p.relative_to(d.resolve())
    except ValueError:
        raise HTTPException(404, "file not found")
    if not p.is_file():
        raise HTTPException(404, "file not found")
    return FileResponse(p)


@router.get("/dataset-templates")
def templates():
    return {
        "formats": {
            "media": config.MEDIA_EXTENSIONS,
            "archives": config.COMPRESSED_EXTS,
            "folder_types": sorted(importing.FOLDER_TYPES),
        },
        "templates": [
            layouts.schema(kind, k)
            for k, (_, media, _) in layouts.TEMPLATES.items()
            for kind in ([media] if media else ds.DATASET_KINDS)
        ],
        "models": {
            r.name: [layouts.schema(r.dataset_kind, s["template"], r.name) for s in r.dataset_schemas]
            for r in recipes_core.MODEL_RECIPES.values()
        },
    }


@router.put("/datasets/{name}/training-inputs")
def save_training_inputs(name: str, template: Annotated[str, Body()], model: Annotated[str, Body()]):
    return editing.save_training_inputs(name, template, model)


@router.get("/datasets/{name}/samples")
def samples(
    name: str,
    page: int = Query(1, ge=1),
    size: int = Query(24, ge=1, le=100),
    status: str = "",
    search: str = "",
    indices_only: bool = False,
    refresh: bool = False,
):
    with ds.lock(name):
        layout = layouts.saved_layout(ds.info(name))
        version = ds.revision(name)
        result = index.browse(name, version, layout, status, search, page, size, refresh, indices_only)
        if indices_only:
            return dict(revision=version, **result)
        return dict(layout=layout, revision=version, **result)


@lru_cache(maxsize=4)
def _prompts(name: str, revision: str):
    return tuple(v for row in ds.read_metadata(name) if isinstance(v := row.get("prompt"), str) and v.strip())


@router.get("/datasets/{name}/random-prompt")
def random_prompt(name: str):
    values = _prompts(name, ds.revision(name))
    return {"prompt": random.choice(values) if values else ""}


@router.get("/datasets/{name}/metadata")
def metadata(name: str):
    with ds.lock(name):
        return {"revision": ds.revision(name), "items": ds.read_metadata(name)}


@router.post("/datasets/{name}/metadata/selection")
def selected_metadata(name: str, revision: Annotated[str, Body()], indices: Annotated[list[int], Body()]):
    with ds.lock(name):
        editing.check_revision(name, revision)
        layout = layouts.saved_layout(ds.info(name))
        items = index.selected_items(name, revision, layout, sorted(set(indices)))
        return {"revision": revision, "items": items}


@router.put("/datasets/{name}/metadata")
def save_metadata(name: str, items: Annotated[list[dict[str, Any]], Body()], revision: Annotated[str, Body()] = ""):
    return editing.save_metadata(name, items, revision)


@router.patch("/datasets/{name}/samples")
def patch_samples(name: str, body: dict[str, Any]):
    return editing.patch_samples(name, body)


@router.get("/datasets/{name}/export")
def export(name: str):
    return FileResponse(ds.metadata_path(name), filename="metadata.jsonl")


@router.get("/datasets/{name}/thumbnail/{file:path}")
def thumbnail(
    name: str, file: str, width: int = Query(0, ge=0, le=4096), height: int = Query(0, ge=0, le=4096)
):
    return FileResponse(media.thumbnail(name, file, width, height))


@router.post("/datasets/{name}/upload")
def upload_targets(name: str, files: Annotated[list[UploadFile], File()]):
    return importing.upload_targets(name, files)


@router.post("/datasets/{name}/imports")
async def scan(name: str, request: Request):
    try:
        async with request.form(max_files=20000) as form:
            paths = json.loads(form.get("paths", "[]"))
            return await run_in_threadpool(
                importing.scan,
                name,
                form.getlist("files"),
                paths,
                bool(form.get("example")),
            )
    except (ImportError, OSError) as exc:
        raise HTTPException(400, f"Cannot import files: {exc}") from exc


@router.get("/datasets/{name}/imports/{token}/media/{file:path}")
def preview(name: str, token: str, file: str):
    root, index = importing.source(name, token)
    if not config.media_type(file) or file not in index["files"]:
        raise HTTPException(404, "Not a media file")
    return FileResponse(importing.checked_file(root, file))


@router.get("/datasets/{name}/imports/{token}/reports/{report}")
def import_report(name: str, token: str, report: Literal["unmatched", "unresolved"]):
    root, _ = importing.source(name, token)
    path = root.parent / (report + ".txt")
    if not path.is_file():
        raise HTTPException(404, "No report available for this preview")
    return FileResponse(path, filename=path.name, media_type="text/plain")


@router.get("/datasets/{name}/imports/{token}/download")
def download(name: str, token: str):
    root, index = importing.source(name, token)
    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as f, zipfile.ZipFile(f, "w") as archive:
        for file in index["files"]:
            archive.write(importing.checked_file(root, file), file)
    return FileResponse(
        f.name, filename="example.zip", background=BackgroundTask(Path(f.name).unlink, missing_ok=True)
    )


@router.delete("/datasets/{name}/imports/{token}")
def cancel(name: str, token: str):
    importing.source(name, token)
    shutil.rmtree(importing.folder(token))
    return {"ok": True}


@router.post("/datasets/{name}/preview-import")
def preview_import(name: str, body: dict, page: int = Query(1, ge=1)):
    return importing.preview(name, body.get("token"), page)


@router.post("/datasets/{name}/commit-import")
def commit_import(name: str, body: dict):
    return importing.commit(name, body.get("token"), body.get("confirm_targets"))


@router.post("/datasets/{name}/sample")
def save_sample(
    name: str,
    revision: str = Form(...),
    index: int = Form(...),
    item: str = Form(...),
    files: Annotated[list[UploadFile] | None, File()] = None,
):
    """Commit the edited record and any replacement media together."""
    return editing.save_sample(name, revision, index, json.loads(item), files)


@router.get("/dataset-options")
def options():
    return [
        {
            "name": item.name,
            "kind": item.kind,
            "template_title": layouts.TEMPLATES[item.template][0],
            "num_items": item.num_items,
        }
        for item in ds.list_datasets()
    ]


@router.post("/datasets/{name}/repair")
def repair(
    name: str,
    revision: str = Form(...),
    field: str = Form(...),
    files: Annotated[list[UploadFile] | None, File()] = None,
    filenames: Annotated[list[str] | None, Form()] = None,
    use_video: bool = Form(False),
    apply: bool = Form(False),
):
    """Fill missing inputs by exact stem only. Preview counts matches without uploading files."""
    return editing.fill_missing_inputs(name, revision, field, files, filenames, use_video, apply)


@router.get("/datasets/{name}/transform/{file:path}")
def transform(
    name: str, file: str, action: str, start: float = Query(0, ge=0), duration: float = Query(5, gt=0, le=600)
):
    result, mime = media.transform(name, file, action, start, duration)
    return Response(result, media_type=mime)
