from __future__ import annotations

import json
import math
import shlex
import sys
import tempfile
from pathlib import Path
from typing import Any

from ..core import config
from ..datasets import storage as datasets
from ..datasets import training as dataset_training
from . import recipes


def _stringify_model_paths(model_paths: list[dict[str, Any]]) -> tuple[str, str, str, str]:
    origin_parts: list[str] = []
    local_parts: list[str] = []
    fp8_parts: list[str] = []
    quant_parts: list[str] = []
    for mp in model_paths:
        model_id = (mp.get("model_id") or "").strip()
        file_pattern = (mp.get("file_pattern") or "").strip()
        local_path = (mp.get("local_path") or "").strip()
        fp8 = bool(mp.get("fp8"))
        nf4 = bool(mp.get("nf4"))
        exclude_modules = (mp.get("exclude_modules") or "").strip()
        if local_path:
            local_parts.append(local_path)
            if fp8:
                fp8_parts.append(local_path)
            if nf4:
                quant_parts.append(f"{local_path}:bitsandbytes_nf4" + (f"/{exclude_modules}" if exclude_modules else ""))
        elif model_id:
            spec = f"{model_id}:{file_pattern}" if file_pattern else model_id
            origin_parts.append(spec)
            if fp8:
                fp8_parts.append(spec)
            if nf4:
                quant_parts.append(f"{spec}:bitsandbytes_nf4" + (f"/{exclude_modules}" if exclude_modules else ""))
    return (",".join(origin_parts), json.dumps(local_parts, ensure_ascii=False) if local_parts else "", ",".join(fp8_parts), ";".join(quant_parts))


def _resolve_extra_inputs(dataset_name: str, recipe: recipes.ModelRecipe, rows=None) -> str:
    if not dataset_name:
        return ""
    keys = dataset_training.get_extra_input_keys(dataset_name, rows)
    file_keys = set((recipe.default_data_file_keys or "").split(","))
    keys = [key for key in keys if key not in {"edit_image", "input_audio"} or key in file_keys]
    return ",".join(dict.fromkeys([*recipe.derived_extra_inputs, *keys]))


@config.dataset_scope()
def preview_command(cfg: dict[str, Any]) -> tuple[list[str], str, str]:
    """Build the displayed command without validating or writing the training snapshot."""
    preview_path = Path(tempfile.gettempdir()) / "diffsynth_webui_preview"
    snapshot = None
    if cfg.get("dataset") and cfg.get("model_type"):
        name = cfg["dataset"]
        _, rows = dataset_training.training_data(name, cfg["model_type"])
        snapshot = (preview_path / datasets.METADATA_FILENAME, rows)
    return build_command(cfg, preview_path, snapshot=snapshot)


def build_command(
    cfg: dict[str, Any],
    prepared_output_path: Path | None = None,
    *, snapshot=None,
) -> tuple[list[str], str, str]:
    recipe = recipes.get_recipe(cfg["model_type"])
    ds_name = cfg.get("dataset") or ""
    ds_dir = datasets.dataset_path(ds_name)
    metadata_path, rows = snapshot or (datasets.metadata_path(ds_name), None)

    origin, model_paths_str, fp8_str, quant_str = _stringify_model_paths(cfg.get("model_paths") or [])
    extra_model_config_file = recipe.resolve_extra_model_config_file(cfg)

    if cfg.get("enable_custom_lora_target"):
        lora_target = (cfg.get("lora_target_modules") or "").strip()
    else:
        lora_target = recipe.default_lora_target

    optimizer = (cfg.get("optimizer") or recipe.default_optimizer).strip()
    remove_prefix = recipe.remove_prefix

    if prepared_output_path is None:
        raise ValueError("build_command requires a run output directory")
    output_path = prepared_output_path
    output_path.mkdir(parents=True, exist_ok=True)
    log_path = output_path / "train.log"

    script = config.DIFFSYNTH_STUDIO_ROOT / recipe.train_script
    argv: list[str] = [sys.executable, str(script)]

    def add(k: str, v: Any | None) -> None:
        if v is None:
            return
        if isinstance(v, bool):
            if v:
                argv.append(f"--{k}")
            return
        s = str(v)
        if s == "":
            return
        argv.extend([f"--{k}", s])

    add("dataset_base_path", str(ds_dir))
    add("dataset_metadata_path", str(metadata_path))
    add("dataset_repeat", cfg.get("dataset_repeat", recipe.default_dataset_repeat))
    if recipe.default_data_file_keys:
        add("data_file_keys", recipe.default_data_file_keys)

    if origin:
        add("model_id_with_origin_paths", origin)
    if model_paths_str:
        add("model_paths", model_paths_str)
    add("extra_model_config_file", extra_model_config_file)
    if fp8_str:
        add("fp8_models", fp8_str)
    if quant_str:
        add("quant_options", quant_str)

    resume_from_checkpoint = str(cfg.get("resume_from_checkpoint") or "").strip()
    if resume_from_checkpoint:
        checkpoint_path = Path(resume_from_checkpoint).expanduser()
        if not checkpoint_path.is_file():
            raise ValueError(f"resume_from_checkpoint does not exist: {checkpoint_path}")
        add("lora_checkpoint", str(checkpoint_path.resolve()))

    add("lora_rank", cfg.get("lora_rank", recipe.default_lora_rank))
    argv.extend(["--lora_target_modules", lora_target])
    add("lora_base_model", recipe.lora_base_model)

    if "resolution" not in recipe.disable_sections:
        resolution_mode = cfg.get("resolution_mode") or recipe.default_resolution_mode
        if resolution_mode == "max_pixels":
            add("max_pixels", cfg.get("max_pixels", recipe.default_max_pixels))
            add("min_pixels", recipe.default_min_pixels)
        else:
            add("height", cfg.get("height", recipe.default_height))
            add("width", cfg.get("width", recipe.default_width))
    if recipe.dataset_kind == "video":
        add("num_frames", cfg.get("num_frames", recipe.default_num_frames))

    add("num_epochs", cfg.get("num_epochs", recipe.default_epochs))
    add("learning_rate", cfg.get("learning_rate", recipe.default_lr))
    add("customized_optimizer", optimizer)
    add("output_path", str(output_path))
    add("remove_prefix_in_ckpt", remove_prefix)
    argv.append("--enable_csv_log")
    if recipe.default_use_gradient_checkpointing:
        argv.append("--use_gradient_checkpointing")

    fixed = recipe.fixed_training_args
    extra_inputs = (
        _resolve_extra_inputs(ds_name, recipe, rows)
        if recipe.extra_inputs_override is None
        else recipe.extra_inputs_override
    )
    if extra_inputs:
        add("extra_inputs", extra_inputs)

    add("gradient_accumulation_steps", fixed.get("gradient_accumulation", 1))
    add("dataset_num_workers", fixed.get("dataset_num_workers", 0))
    if fixed.get("find_unused_parameters"):
        argv.append("--find_unused_parameters")

    for k, v in recipe.extra_defaults.items():
        if k == "lora_checkpoint" and resume_from_checkpoint:
            continue
        if k == "extra_model_config_file":
            continue
        add(k, v)

    if len(recipe.training_stages) > 1:
        if resume_from_checkpoint:
            raise ValueError("resume_from_checkpoint is only supported for single-stage training")
        argv = _build_staged_command(argv, recipe, ds_dir, metadata_path, Path(output_path), cfg)

    return argv, str(output_path), str(log_path)


def _build_staged_command(
    base_argv: list[str],
    recipe: recipes.ModelRecipe,
    dataset_dir: Path,
    metadata_path: Path,
    output_path: Path,
    cfg: dict[str, Any],
) -> list[str]:
    # Rebuild each stage from one base command so stage-specific flags cannot leak.
    def remove_arg(command: list[str], key: str) -> None:
        flag = f"--{key}"
        while flag in command:
            index = command.index(flag)
            del command[index]
            if index < len(command) and not command[index].startswith("--"):
                del command[index]

    def set_arg(command: list[str], key: str, value: Any) -> None:
        remove_arg(command, key)
        if isinstance(value, bool):
            if value:
                command.append(f"--{key}")
        elif value is not None and value != "":
            command.extend([f"--{key}", str(value)])

    commands: list[list[str]] = []
    previous_cache: Path | None = None
    data_process_then_train = (
        len(recipe.training_stages) == 2
        and str(recipe.training_stages[0].get("task", "")).endswith(":data_process")
        and str(recipe.training_stages[1].get("task", "")).endswith(":train")
    )
    model_args = ("model_id_with_origin_paths", "model_paths", "fp8_models", "quant_options")
    default_models = [f"{model.model_id}:{model.file_pattern}" for model in recipe.default_model_paths]
    model_paths = cfg.get("model_paths") or []
    stage_specific = (
        *model_args,
        "find_unused_parameters",
        "offload_models",
        "task",
        "max_timestep_boundary",
        "min_timestep_boundary",
        "processor_config",
        "noise_scale",
        "num_epochs",
    )
    for index, stage in enumerate(recipe.training_stages):
        stage = dict(stage)
        if "model_id_with_origin_paths" in stage:
            stage_models = stage.pop("model_id_with_origin_paths").split(",")
            if set(stage_models) != set(default_models):
                if len(model_paths) != len(default_models):
                    raise ValueError("Stages selecting model subsets require keeping the preset model rows; edit their paths instead.")
                selected = [model for source, model in zip(default_models, model_paths) if source in stage_models]
                origin, local, fp8, quant = _stringify_model_paths(selected)
                stage.update(model_id_with_origin_paths=origin, model_paths=local, fp8_models=fp8, quant_options=quant)
        if "offload_models" in stage:
            offloaded = [model for source, model in zip(default_models, model_paths) if source in stage["offload_models"].split(",")]
            origin, local, _, _ = _stringify_model_paths(offloaded)
            stage["offload_models"] = ",".join(([origin] if origin else []) + (json.loads(local) if local else []))
        raw_configured_stages = cfg.get("stage_parameters") or []
        configured_stages = raw_configured_stages if isinstance(raw_configured_stages, list) else []
        configured_stage = (
            configured_stages[index]
            if index < len(configured_stages) and isinstance(configured_stages[index], dict)
            else {}
        )
        if "num_epochs" in configured_stage and configured_stage["num_epochs"] is not None:
            value = int(configured_stage["num_epochs"])
            if value <= 0:
                raise ValueError(f"num_epochs in stage {index + 1} must be a positive integer")
            stage["num_epochs"] = value
        if data_process_then_train:
            stage["num_epochs"] = 1 if index == 0 else cfg.get("num_epochs", recipe.default_epochs)
        elif configured_stage.get("num_epochs") is None and cfg.get("num_epochs") is not None:
            stage["num_epochs"] = cfg["num_epochs"]
        for key in ("max_timestep_boundary", "min_timestep_boundary"):
            if key in stage and configured_stage.get(key) is not None:
                value = float(configured_stage[key])
                if not math.isfinite(value) or not 0 <= value <= 1:
                    raise ValueError(f"{key} in stage {index + 1} must be between 0 and 1")
                stage[key] = str(value)
        if "num_epochs" not in stage:
            stage["num_epochs"] = (
                cfg.get("num_epochs", recipe.default_epochs)
                if str(stage.get("task", "")).endswith(":train")
                else 1
            )
        minimum = stage.get("min_timestep_boundary")
        maximum = stage.get("max_timestep_boundary")
        if minimum is not None and maximum is not None and float(minimum) > float(maximum):
            raise ValueError(f"min_timestep_boundary cannot exceed max_timestep_boundary in stage {index + 1}")
        command = list(base_argv)
        for key in stage_specific:
            if key in stage:
                set_arg(command, key, stage[key])
            elif key not in model_args:
                remove_arg(command, key)

        uses_cache = previous_cache is not None
        set_arg(command, "dataset_base_path", previous_cache if uses_cache else dataset_dir)
        if uses_cache:
            remove_arg(command, "dataset_metadata_path")
        else:
            set_arg(command, "dataset_metadata_path", metadata_path)

        is_last = index == len(recipe.training_stages) - 1
        stage_output = output_path if is_last else output_path / f"stage_{index + 1}"
        set_arg(command, "output_path", stage_output)
        if recipe.dataset_repeat_stage_index == index or (
            not data_process_then_train and cfg.get("dataset_repeat") is not None
        ):
            set_arg(command, "dataset_repeat", cfg.get("dataset_repeat", recipe.default_dataset_repeat))
        elif "dataset_repeat" in stage:
            set_arg(command, "dataset_repeat", stage["dataset_repeat"])
        else:
            set_arg(command, "dataset_repeat", cfg.get("dataset_repeat", recipe.default_dataset_repeat))

        commands.append(command)
        task = str(stage.get("task", ""))
        previous_cache = stage_output if task.endswith(":data_process") else None

    return ["bash", "-lc", " && ".join(shlex.join(command) for command in commands)]
