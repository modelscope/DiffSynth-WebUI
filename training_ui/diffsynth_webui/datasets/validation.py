"""Validate field values and report sample issues without modifying the dataset."""

from __future__ import annotations

import math
from pathlib import Path

from ..core import config
from . import storage as ds
from .schema import (
    MEDIA,
    input_fields,
    is_empty,
    missing,
)


def accepts(field, path):
    if field["type"] not in MEDIA:
        return path.suffix.lower() == ".txt"
    actual = config.media_type(path)
    if not actual:
        return False
    return field["type"] in ("media", actual) or (
        not field.get("primary") and field["type"] == "audio" and actual == "video"
    )


def validate_value(field, value, i):
    """Check provided values without requiring optional or unfinished inputs."""
    key, kind = field["name"], field["type"]
    if missing(field, value):
        return []
    if kind == "text" and not isinstance(value, str):
        raise ValueError(f"Expected text for {key} on row {i}")
    if kind == "number" and not (type(value) is int or type(value) is float and math.isfinite(value)):
        raise ValueError(f"Expected a number for {key} on row {i}")
    if kind not in MEDIA:
        return []
    values = value if isinstance(value, list) else [value]
    limit = field.get("max_count") if field.get("multiple") else 1
    if limit and len(values) > limit:
        raise ValueError(f"Check file count for {key} on row {i} (maximum {limit})")
    paths = []
    for item in values:
        if key == "references":
            try:
                files = reference_files(item)
            except ValueError as exc:
                raise ValueError(f"Invalid references on row {i}: {exc}") from exc
            if isinstance(item, dict):
                for media_type in item["type"].split("_"):
                    if not accepts({"type": media_type}, Path(item[media_type])):
                        raise ValueError(f"Expected {media_type} in references on row {i}")
        else:
            files = [item]
        for file in files:
            if not isinstance(file, str) or not file.strip():
                raise ValueError(f"Expected a file path for {key} on row {i}")
            path = ds.relative_media_path(file)
            if ds.is_system_file(path) or not accepts(field, path):
                raise ValueError(f"Expected {kind} for {key} on row {i}: {file}")
            if field.get("primary") and ds.FIELDS_DIR in path.parts:
                raise ValueError(f"Reserved target path on row {i}: {file}")
            paths.append(path)
    return paths


def required_fields(fields, items):
    # Studio uses a single extra_inputs list. Prompt, lyrics and nullable inputs have defaults.
    required = {f["name"] for f in fields if f.get("required")}
    for field in fields:
        key = field["name"]
        if key in required or key in ("prompt", "lyrics") or field.get("nullable"):
            continue
        if any(not missing(field, row.get(key)) for row in items):
            required.add(key)
    return required


def row_issues(row, fields, required):
    errors = [f"Missing {f['name']}" for f in fields if f["name"] in required and missing(f, row.get(f["name"]))]
    layers = row.get("layer_num")
    if "layer_num" in required and not is_empty(layers):
        images = row.get("image")
        if type(layers) is not int or layers < 0:
            errors.append("layer_num must be a non-negative integer")
        elif not isinstance(images, list) or len(images) != layers + 1:
            errors.append(f"Expected {layers + 1} images for layer_num={layers}")
    return errors


def check(name, items, layout):
    fields = input_fields(layout)
    required = required_fields(fields, items)
    results = []
    for index, row in enumerate(items):
        errors = row_issues(row, fields, required)
        record = {"index": index, "item": row, "media": ds.primary_media(row, layout["kind"]), "errors": errors}
        for field in fields:
            key = field["name"]
            try:
                for file in validate_value(field, row.get(key), index + 1):
                    ds.resolve_media_path(name, file.as_posix())
            except ValueError as exc:
                errors.append(str(exc))
            except OSError:
                errors.append(f"Missing or unreadable {key} · {file}")
        results.append(record)
    return results


def reference_files(spec):
    if isinstance(spec, str):
        return [spec]
    if isinstance(spec, dict) and spec.get("type") in ("image", "video", "audio", "video_audio"):
        names = spec["type"].split("_")
        if all(isinstance(spec.get(k), str) for k in names):
            return [spec[k] for k in names]
    raise ValueError("Invalid MiniMax reference block")
