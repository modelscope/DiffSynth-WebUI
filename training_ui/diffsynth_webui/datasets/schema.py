"""Training inputs. Each model declares its own dataset schema(s) in default.json."""

from __future__ import annotations

from functools import lru_cache

from ..core import config
from ..training import recipes

MEDIA = {*config.MEDIA_EXTENSIONS, "media"}


def _field(name, kind, required=True, **options):
    return {"name": name, "type": kind, "required": required, **options}


# Stable defaults for "Any model". Use the most frequent user-supplied layout
# at review time, retaining the current layout on ties. Do not change existing
# datasets when models are added. Common target and prompt fields are implicit.
TEMPLATES = {
    "general": ("General", "", []),
    "text_to_image": ("Text to Image", "image", []),
    "image_edit": ("Image Editing", "image", [_field("edit_image", "image")]),
    "multi_edit": (
        "Multi-Image Editing",
        "image",
        [_field("edit_image", "image", multiple=True)],
    ),
    "image_control": ("Image Control", "image", [_field("controlnet_image", "image")]),
    "text_to_video": ("Text to Video", "video", []),
    "image_to_video": ("Image to Video", "video", []),
    "video_edit": ("Video Editing", "video", [_field("input_video", "video")]),
    "video_control": (
        "Video Control",
        "video",
        [_field("vace_video", "video"), _field("vace_reference_image", "image")],
    ),
    "audio_video": (
        "Audio & Video",
        "video",
        [
            _field("input_audio", "audio"),
            _field("frame_rate", "number", required=False),
        ],
    ),
    "music": (
        "Music Generation",
        "audio",
        [
            _field("lyrics", "text", required=False),
            _field("bpm", "number", required=False),
            _field("keyscale", "text", required=False),
            _field("timesignature", "text", required=False),
            _field("vocal_language", "text", required=False),
            _field("duration", "number", required=False),
        ],
    ),
}

DESCRIPTIONS = {
    "image": "Path to the target image the model should generate.",
    "video": "Path to the target video the model should generate.",
    "audio": "Path to the target audio recording.",
    "edit_image": "Path to the original image before editing.",
    "input_video": "Path to the original video before editing.",
    "input_audio": "Path to the audio file or video with the audio track used for training.",
    "input_image": "First frame of video, extracted automatically. Omit from JSONL.",
    "end_image": "Last frame of video, extracted automatically. Omit from JSONL.",
    "mask": "Path to the mask marking the region to edit in edit_image.",
    "kontext_images": "Paths to the source images used for the edit.",
    "references": "Ordered reference objects with a media type and matching file paths.",
    "reference_image": "Path to the image that guides the appearance of the video.",
    "context_image": "Path to the image that provides visual context for generation.",
    "controlnet_image": "Path to the image used to guide ControlNet.",
    "controlnet_inpaint_mask": "Path to the mask marking the region to repaint in controlnet_image.",
    "controlnet_processor_id": "ControlNet preprocessing mode, such as canny.",
    "blockwise_controlnet_image": "Path to the control image for Blockwise ControlNet.",
    "blockwise_controlnet_inpaint_mask": "Path to the mask marking the region to repaint in blockwise_controlnet_image.",
    "flux_fill_image": "Path to the original image to fill.",
    "flux_fill_mask": "Path to the mask marking the area to fill in flux_fill_image.",
    "flux_redux_image": "Path to the reference image used by FLUX Redux.",
    "ipadapter_images": "Paths to the reference images used by IP-Adapter.",
    "infinityou_id_image": "Path to the face image that provides the subject’s identity.",
    "infinityou_guidance": "Strength of the identity guidance from infinityou_id_image.",
    "nexus_gen_reference_image": "Path to the reference image that guides the generated subject.",
    "step1x_reference_image": "Path to the original image to edit.",
    "insert_anything_source_image": "Path to the scene where the object will be inserted.",
    "insert_anything_source_mask": "Path to the mask marking the insertion area in the scene.",
    "insert_anything_ref_image": "Path to the image containing the object to insert.",
    "insert_anything_ref_mask": "Path to the mask isolating the object in insert_anything_ref_image.",
    "eligen_entity_masks": "Mask paths in the same order as eligen_entity_prompts.",
    "eligen_entity_prompts": "One description per entity mask, in matching order.",
    "value_controller_inputs": "Numeric value or list of values controlling the target attributes.",
    "layer_input_image": "Path to the original image to separate into layers.",
    "layer_num": "Number of additional layers. The image list must contain layer_num + 1 entries.",
    "template_inputs": "Parameters for the super-resolution prompt template, including scale.",
    "seed": "Random seed used to generate the initial noise.",
    "rand_device": "Device used to generate random noise, such as cpu.",
    "num_inference_steps": "Number of denoising steps used for distillation.",
    "cfg_scale": "Classifier-free guidance strength used for distillation.",
    "control_video": "Path to the video that guides the target motion or structure.",
    "vace_video": "Path to the video used as the VACE control input.",
    "vace_reference_image": "Path to the image that guides the subject’s appearance in VACE.",
    "vap_video": "Path to the reference video used as a visual prompt.",
    "animate_face_video": "Path to the video providing facial expressions.",
    "animate_pose_video": "Path to the pose video that guides body motion.",
    "animate2_reference_image": "Path to the image of the character to animate.",
    "animate2_reference_video": "Path to the reference video that provides motion.",
    "animate2_prompt_ref": "Text describing the action in animate2_reference_video.",
    "s2v_pose_video": "Path to the pose video used alongside the driving audio.",
    "camera_control_direction": "Direction of camera movement, such as Left.",
    "camera_control_speed": "Speed of camera movement in the specified direction.",
    "motion_bucket_id": "Motion category ID used to control movement intensity.",
    "frame_rate": "Video frame rate in frames per second.",
    "in_context_videos": "Paths to the videos used as visual conditions for the target clip.",
    "in_context_downsample_factor": "Spatial downsampling factor for in_context_videos.",
    "wantodance_music_path": "Path to the music track that drives the dance.",
    "wantodance_reference_image": "Path to the image that defines the dancer’s appearance.",
    "wantodance_fps": "Dance video frame rate in frames per second.",
    "wantodance_keyframes": "Path to the video containing the dance keyframes.",
    "wantodance_keyframes_mask": "Use 1 for keyframes and 0 otherwise. The five flags are illustrative. For N loaded target frames, use N flags for Local or 4 × (N − 1) + 1 for Global.",
    "framewise_decoding": "Set to true to process video frames individually in the VAE.",
    "lyrics": "Lyrics to sing. Leave blank for instrumental tracks.",
    "bpm": "Tempo in beats per minute.",
    "keyscale": "Musical key and mode, such as B minor.",
    "timesignature": "Meter as a string, such as 4 for 4/4 time.",
    "vocal_language": "Language code for the vocals, such as en or zh.",
    "duration": "Track length in seconds. The loaded audio length takes precedence.",
}


def input_fields(layout):
    return [f for f in layout["fields"] if not f.get("source")]


@lru_cache
def media_fields(kind):
    """Registered media retain their type even after the user switches templates."""
    fields = [f for _, k, specs in TEMPLATES.values() if k == kind for f in specs]
    for recipe in recipes.MODEL_RECIPES.values():
        if recipe.dataset_kind == kind:
            for spec in recipe.dataset_schemas:
                fields.extend(spec["fields"])
    return {kind: kind, **{f["name"]: f["type"] for f in fields if f.get("type") in MEDIA and not f.get("source")}}


def is_empty(value):
    return value is None or (isinstance(value, str) and not value.strip())


def missing(field, value):
    return is_empty(value) or (field.get("type") in MEDIA and value == [])


def saved_layout(info):
    return schema(info.get("kind", "image"), info.get("template", "general"), info.get("model", ""))


def training_layout(info, model, rows):
    """Choose one set of inputs for the entire command, before filtering metadata."""
    kind = info.get("kind", "image")
    recipe = recipes.get_recipe(model)
    template = info.get("template", "general")
    if len(recipe.dataset_schemas) == 1:
        template = recipe.default_dataset_schema["template"]
    elif template != "general":
        if not any(spec["template"] == template for spec in recipe.dataset_schemas):
            raise ValueError(f"{model} does not support {template}. Select a compatible Training Template in the dataset.")
    else:
        fields = {f["name"]: f for spec in recipe.dataset_schemas for f in spec["fields"]}
        keys = {k for row in rows for k, v in row.items() if k in fields and not missing(fields[k], v)}
        multi = any(isinstance(row.get("edit_image"), list) and len(row["edit_image"]) > 1 for row in rows)

        def score(spec):
            inputs = {f["name"] for f in spec["fields"]}
            required = {f["name"] for f in spec["fields"] if f.get("required")}
            return (
                len(inputs & keys),
                multi and spec["template"] == "multi_edit",
                -len(required - keys),
            )

        template = max(recipe.dataset_schemas, key=score)["template"]
    return schema(kind, template, model)


def schema(kind: str, template="general", model="") -> dict:
    config = {}
    derived = []
    if model:
        try:
            recipe = recipes.get_recipe(model)
        except KeyError as exc:
            raise ValueError(f"Unknown dataset model: {model}") from exc
        if recipe.dataset_kind != kind:
            raise ValueError(f"{model} requires a dataset of type {recipe.dataset_kind}")
        config = next(
            (s for s in recipe.dataset_schemas if s.get("template") == template), recipe.default_dataset_schema
        )
        if template != "general" and config["template"] != template:
            raise ValueError("The selected model does not support this training template.")
        template = config["template"]
        derived = recipe.derived_extra_inputs
    elif template == "image_to_video":
        derived = ["input_image"]

    if template not in TEMPLATES or TEMPLATES[template][1] not in ("", kind):
        raise ValueError(f"Invalid {kind} dataset template: {template}")
    title, _, defaults = TEMPLATES[template]
    inputs = config.get("fields", defaults)
    editing = template in {"multi_edit", "image_edit", "video_edit"} or any(
        field["name"].endswith("_inpaint_mask") for field in inputs
    )
    fields = {
        kind: _field(kind, kind, primary=True),
        "prompt": {
            "name": "prompt",
            "type": "text",
            "description": "Instruction describing the change to make."
            if editing
            else f"Text describing the target {kind}.",
        },
    }
    for spec in inputs:
        key = spec["name"]
        fields.setdefault(key, {}).update(spec)
    for key in derived:
        fields[key] = _field(
            key,
            "image",
            required=False,
            source="first_frame" if key == "input_image" else "last_frame",
        )
    if fields[kind].get("multiple") and "layer_num" in fields:
        fields[kind].setdefault("description", "Ordered paths to the target images for the layer stack.")
    if fields.get("edit_image", {}).get("multiple"):
        fields["edit_image"].setdefault("description", "Paths to the source images in reference order.")
    if "template_inputs" in fields and "edit_image" in fields:
        fields["edit_image"].setdefault("description", "Path to the low-resolution image to upscale.")
    for key, field in fields.items():
        if key in DESCRIPTIONS:
            field.setdefault("description", DESCRIPTIONS[key])
    return {
        "template": template,
        "title": title,
        "fields": list(fields.values()),
        "model": model,
        "kind": kind,
    }
