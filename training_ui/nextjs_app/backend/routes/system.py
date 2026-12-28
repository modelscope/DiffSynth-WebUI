from __future__ import annotations

from diffsynth_webui.core import config, gpu_info
from diffsynth_webui.core import settings as settings_core
from diffsynth_webui.training import recipes as recipes_core
from fastapi import APIRouter

router = APIRouter(prefix="/api")


@router.get("/meta")
def api_meta():
    effective_settings = settings_core.get_all()
    model_base_value = effective_settings.get("DIFFSYNTH_MODEL_BASE_PATH", "").strip()
    model_base_path = config.resolve_webui_path(model_base_value or "DiffSynth-Studio/models")
    return {
        "diffsynth_studio_root": str(config.DIFFSYNTH_STUDIO_ROOT),
        "ui_data_root": str(config.UI_DATA_ROOT),
        "datasets_root": str(config.DATASETS_ROOT),
        "outputs_root": str(config.OUTPUTS_ROOT),
        "model_base_path": str(model_base_path.resolve()),
    }


@router.get("/gpu")
def api_gpu():
    return {"gpus": gpu_info.get_gpus()}


@router.get("/recipes")
def api_list_recipes():
    result = []
    for r in recipes_core.MODEL_RECIPES.values():
        result.append({
            "name": r.name,
            "label": r.label,
            "train_script": r.train_script,
            "config_path": r.config_path,
            "source_script": r.source_script,
            "generation_type": r.generation_type,
            "family": r.family,
            "dataset_kind": r.dataset_kind,
            "lora_base_model": r.lora_base_model,
            "default_lora_target": r.default_lora_target,
            "default_model_paths": [mp.__dict__ for mp in r.default_model_paths],
            "extra_defaults": r.extra_defaults,
            "default_data_file_keys": r.default_data_file_keys,
            "default_resolution_mode": r.default_resolution_mode,
            "default_max_pixels": r.default_max_pixels,
            "default_height": r.default_height,
            "default_width": r.default_width,
            "default_num_frames": r.default_num_frames,
            "fixed_training_args": r.fixed_training_args,
            "default_dataset_repeat": r.default_dataset_repeat,
            "default_lr": r.default_lr,
            "default_epochs": r.default_epochs,
            "default_lora_rank": r.default_lora_rank,
            "default_optimizer": r.default_optimizer,
            "default_enable_custom_lora_target": r.default_enable_custom_lora_target,
            "sampling": r.sampling,
            "disable_sections": r.disable_sections,
            "dataset_repeat_stage_index": r.dataset_repeat_stage_index,
            "editable_stage_parameters": r.editable_stage_parameters,
        })
    return {"recipes": result}


@router.get("/health")
def health():
    return {"ok": True}
