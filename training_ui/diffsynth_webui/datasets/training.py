"""Project metadata onto model inputs and create the snapshot for a run."""

from __future__ import annotations

import json
from typing import Any

from ..core import config
from . import storage as ds
from .schema import (
    MEDIA,
    input_fields,
    missing,
    training_layout,
)
from .validation import check


def get_extra_input_keys(name: str, rows: list[dict[str, Any]] | None = None) -> list[str]:
    excluded = {"image", "video", "audio", "prompt"}
    keys: set = set()
    for it in ds.read_metadata(name) if rows is None else rows:
        keys.update(it.keys())
    return sorted(k for k in keys if k not in excluded)


def training_data(name, model):
    items = ds.read_metadata(name)
    layout = training_layout(ds.info(name), model, items)
    return layout, training_rows(layout, items)


def training_rows(layout, items):
    fields = input_fields(layout)
    rows = []
    for item in items:
        row = {}
        for field in fields:
            key = field["name"]
            value = item.get(key)
            if key in ("prompt", "lyrics"):
                row[key] = "" if value is None else value
            elif missing(field, value):
                if field.get("nullable"):
                    row[key] = None
            elif field["type"] in MEDIA and not field.get("multiple") and isinstance(value, list) and len(value) == 1:
                row[key] = value[0]
            else:
                row[key] = value
        rows.append(row)
    return rows


def for_training(name, model):
    layout, rows = training_data(name, model)
    checked = check(name, rows, layout)
    for rec in checked:
        row = rec["item"]
        if row.get("references") and not rec["errors"]:

            def block(v):
                if isinstance(v, dict):
                    return v
                kind = config.media_type(v)
                return {"type": kind, kind: v}

            refs = row["references"]
            row["references"] = [block(v) for v in (refs if isinstance(refs, list) else [refs])]
    return checked


def snapshot(cfg, directory):
    name = cfg["dataset"]
    with ds.lock(name):
        checked = for_training(name, cfg["model_type"])
        bad = [r for r in checked if r["errors"]]
        if bad:
            raise ValueError(
                f"{len(bad)} invalid samples. Row {bad[0]['index'] + 1}: {bad[0]['errors'][0]}. Check the dataset before training."
            )
        rows = [r["item"] for r in checked]
        if not rows:
            raise ValueError("No usable training samples")
        path = directory / ds.METADATA_FILENAME
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        return path, rows
