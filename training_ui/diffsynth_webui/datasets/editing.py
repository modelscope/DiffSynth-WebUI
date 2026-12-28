"""Edit samples under the dataset lock and commit attachments with metadata."""

from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from ..core import config
from . import storage as ds
from .schema import (
    MEDIA,
    input_fields,
    media_fields,
    missing,
    saved_layout,
    schema,
)
from .validation import accepts, validate_value


class RevisionConflict(ValueError):
    """The client edited a different revision."""


def check_revision(name, version):
    if not version:
        raise ValueError("Missing metadata version")
    if ds.revision(name) != version:
        raise RevisionConflict(
            "Dataset changed in another editor. Reload before saving. Your edits have not been applied."
        )


def save_training_inputs(name, template, model):
    with ds.lock(name):
        info = ds.info(name)
        template = schema(info.get("kind", "image"), template, model)["template"]
        info.update(template=template, model=model)
        ds.write_info(ds.dataset_path(name), info)
    return {"template": template, "model": model}


def _save_edits(name, rows, changes, previous, copies=()):
    """Validate edited records before writing metadata or retiring any files."""
    layout = saved_layout(ds.info(name))
    kind = layout["kind"]
    ds.validate_unique_targets(rows, kind)
    fields = {f["name"]: f for f in input_fields(layout)}
    media = media_fields(kind)
    originals = {ds.primary_media(row, kind): row for row in previous}
    pending = {dest for dest, _ in copies}
    replace = set()
    removed = ds.managed_files(previous, kind)
    for index, row in changes:
        # Only check other samples for files no longer referenced by the edited rows.
        if removed:
            removed.difference_update(ds.sample_files(rows[index]))
        # Check replacements before retiring originals. Leave unrelated, unchanged fields alone.
        old = originals.get(ds.primary_media(row, kind))
        for key in row.keys() | {kind}:
            field = fields.get(key)
            if (
                key != kind and old and row[key] == old.get(key)
                and (field is None or (not pending and field["type"] in MEDIA))
            ):
                continue
            if field is None:
                if key not in media or not previous:
                    continue
                field = {"name": key, "type": media[key], "multiple": True}
            paths = validate_value(field, row.get(key), index + 1)
            if field.get("primary") and not paths:
                raise ValueError(f"Missing {key} on row {index + 1}")
            for path in paths:
                if path not in pending:
                    ds.resolve_media_path(name, path.as_posix())
                elif old and path.parts[0] == ds.FIELDS_DIR and old.get(key) == path.as_posix():
                    generated = (key == "input_audio" and path.name == "segment.wav") or (
                        "mask" in key and path.name == "mask.png"
                    )
                    if generated:
                        replace.add(path)
    if replace:
        references = list(ds.sample_files(rows))
        if any(references.count(path) > 1 for path in replace):
            raise ValueError("Cannot replace a shared attachment. Choose another filename.")
    ds.save_media_and_metadata(name, rows, copies, removed=removed, replace=replace)


def save_metadata(name, items, revision):
    with ds.lock(name):
        check_revision(name, revision)
        _save_edits(name, items, enumerate(items), ds.read_metadata(name))
    return {"ok": True, "message": f"saved {len(items)} items"}


def patch_samples(name: str, body: dict[str, Any]):
    with ds.lock(name):
        check_revision(name, body.get("revision"))
        rows = ds.read_metadata(name)
        previous = []
        updates, remove = body.get("changes", []), body.get("remove", [])
        if not isinstance(updates, list) or not isinstance(remove, list):
            raise ValueError("Invalid sample selection")
        if remove and updates:
            raise ValueError("Save edits separately before deleting samples")

        def valid_index(i):
            return type(i) is int and 0 <= i < len(rows)

        if remove:
            if not all(map(valid_index, remove)):
                raise ValueError("Invalid sample selection")
            ds.delete_samples(name, rows, set(remove))
        elif updates:
            changes = {}
            for change in updates:
                if not isinstance(change, dict) or not isinstance(change.get("item"), dict):
                    raise ValueError("Invalid sample update")
                i = change.get("index")
                if not valid_index(i) or i in changes:
                    raise ValueError("Invalid or duplicate sample index")
                previous.append(rows[i])
                rows[i] = changes[i] = change["item"]
            _save_edits(name, rows, changes.items(), previous)
        return {"revision": ds.revision(name)}


def save_sample(name, revision, index, row, files):
    """Commit the edited record and any replacement media together."""
    files = files or []
    if not isinstance(row, dict):
        raise ValueError("Invalid sample")
    with ds.lock(name):
        check_revision(name, revision)
        rows = ds.read_metadata(name)
        if not 0 <= index < len(rows):
            raise ValueError("Missing sample")
        kind = ds.dataset_kind(name)
        copies = []
        stored = {}

        def attachment_dir(primary, field):
            targets = (path for item in rows for path in ds.primary_files(item, kind))
            previous = rows[index] if primary == ds.primary_media(rows[index], kind) else None
            return ds.field_directory(primary, field, row=previous, other_targets=targets)

        def store(v, field):
            if not isinstance(v, str):
                return v
            if not v.startswith("upload:") or not v[7:].isdigit():
                if field != kind and v.startswith(f"{ds.FIELDS_DIR}/") and row.get(kind) != rows[index].get(kind):
                    primary = ds.primary_media(row, kind)
                    if primary:
                        dest = attachment_dir(primary, field) / Path(v).name
                        if dest.as_posix() != v:
                            copies.append((dest, ds.resolve_media_path(name, v)))
                            return dest.as_posix()
                return v
            if field == "input_audio" and kind == "video" and v in stored:
                return stored[v]
            i = int(v[7:])
            if not 0 <= i < len(files):
                raise ValueError("Missing attachment")
            file = files[i]
            filename = Path((file.filename or "").replace("\\", "/")).name
            if not config.media_type(filename):
                raise ValueError("Choose a supported media file")
            if field == kind:
                dest = Path("samples") / uuid.uuid4().hex / filename
                stored[v] = dest.as_posix()
            else:
                primary = ds.primary_media(row, kind)
                if not primary:
                    raise ValueError("Select a target file first")
                dest = attachment_dir(primary, field) / filename
            copies.append((dest, file.file))
            return dest.as_posix()

        # Resolve the target before naming its additional inputs.
        for key in sorted(row, key=lambda k: k != kind):
            if key != "prompt":
                v = row[key]
                row[key] = [store(x, key) for x in v] if isinstance(v, list) else store(v, key)
        previous = rows[index]
        rows[index] = row
        _save_edits(name, rows, [(index, row)], [previous], copies)
        return {"revision": ds.revision(name), "item": row}


def fill_missing_inputs(name, revision, field, files=None, filenames=None, use_video=False, apply=False):
    """Fill missing inputs by exact stem only. Preview counts matches without uploading files."""
    with ds.lock(name):
        check_revision(name, revision)
        layout = saved_layout(ds.info(name))
        spec = next(
            (
                f
                for f in input_fields(layout)
                if f["name"] == field
                and not f.get("primary")
                and (f["type"] in MEDIA or field == "prompt")
            ),
            None,
        )
        if not spec:
            raise ValueError("Select an input field")
        if use_video and (field != "input_audio" or layout["kind"] != "video"):
            raise ValueError("Invalid audio input")
        rows = ds.read_metadata(name)
        paths = [ds.primary_media(row, layout["kind"]) or "" for row in rows]
        counts = Counter(Path(path).stem for path in paths)
        supplied = defaultdict(list)
        # Preview needs only filenames. Always recompute matches from actual uploads on apply.
        if filenames and (apply or files):
            raise ValueError("Filenames alone are only accepted for preview")
        for file in files or filenames or []:
            filename = file if isinstance(file, str) else file.filename
            path = Path((filename or "").replace("\\", "/")).name
            if not accepts(spec, Path(path)):
                raise ValueError(f"Wrong media type for {field}: {path}")
            matches = supplied[Path(path).stem]
            if any(filename == path for filename, _ in matches):
                raise ValueError(f"Duplicate filename: {path}")
            matches.append((path, file))
        pending = {}
        for i, (row, path) in enumerate(zip(rows, paths)):
            if not missing(spec, row.get(field)):
                continue
            key = Path(path).stem
            if use_video and path:
                pending[i] = path
            elif counts[key] == 1 and len(supplied.get(key, [])) == 1:
                filename, file = supplied[key][0]
                if field == "prompt" and apply:
                    text = file.file.read().decode("utf-8-sig").strip()
                    if not text:
                        continue
                    pending[i] = text
                else:
                    pending[i] = (filename, file)
        if apply and pending:
            copies = []
            for i, entry in pending.items():
                if use_video or field == "prompt":
                    value = entry
                else:
                    filename, file = entry
                    dest = ds.field_directory(paths[i], field, row=rows[i]) / filename
                    copies.append((dest, file.file))
                    value = dest.as_posix()
                rows[i][field] = [value] if spec.get("multiple") else value
            ds.save_media_and_metadata(name, rows, copies)
        skipped = 0 if use_video else len(files or filenames or []) - len(pending)
        return {"matched": len(pending), "skipped": skipped}
