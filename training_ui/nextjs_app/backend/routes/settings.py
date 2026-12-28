from __future__ import annotations

import sqlite3

from diffsynth_webui.captioning import models as caption_models
from diffsynth_webui.core import settings as settings_core
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .common import Ok

router = APIRouter(prefix="/api")


@router.get("/settings")
def api_get_settings():
    public = settings_core.get_public()
    return {**public, "keys": settings_core.SETTING_KEYS}


class SettingsReq(BaseModel):
    settings: dict[str, str]


@router.put("/settings")
def api_set_settings(req: SettingsReq):
    try:
        settings_core.set_many(req.settings or {})
        settings_core.apply_path_settings()
    except OSError as e:
        raise HTTPException(400, f"path is not writable: {e}")
    return settings_core.get_public()


class CaptionModelReq(BaseModel):
    name: str
    base_url: str
    api_key: str = ""
    model_id: str
    supports_image: bool = True
    supports_video: bool = False
    supports_audio: bool = False


@router.get("/caption-models")
def api_list_caption_models():
    return {"models": [model.public_dict() for model in caption_models.list_models()]}


@router.post("/caption-models")
def api_create_caption_model(req: CaptionModelReq):
    try:
        return caption_models.create_model(req.model_dump()).public_dict()
    except sqlite3.IntegrityError:
        raise HTTPException(409, "A model with this name already exists")
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.put("/caption-models/{model_id}")
def api_update_caption_model(model_id: str, req: CaptionModelReq):
    try:
        return caption_models.update_model(model_id, req.model_dump()).public_dict()
    except KeyError:
        raise HTTPException(404, "prompt model not found")
    except sqlite3.IntegrityError:
        raise HTTPException(409, "A model with this name already exists")
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.delete("/caption-models/{model_id}")
def api_delete_caption_model(model_id: str):
    try:
        caption_models.delete_model(model_id)
    except KeyError:
        raise HTTPException(404, "prompt model not found")
    return Ok(message="prompt model deleted")
