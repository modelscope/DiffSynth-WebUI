"""Preview and commit a batch of training samples."""

from __future__ import annotations

import csv
import filecmp
import json
import re
import shutil
import tempfile
import time
import uuid
from collections import defaultdict
from itertools import islice
from pathlib import Path

from ..core import config
from ..training import recipes
from . import storage as ds
from .schema import MEDIA, input_fields, missing, saved_layout
from .validation import accepts, required_fields, row_issues, validate_value

META = {".csv", ".json", ".jsonl"}
FOLDER_TYPES = {*config.MEDIA_EXTENSIONS, "text"}
PREVIEW_SIZE = 8
REPORT_LIMIT = 20
ROOT_PREFIX = ".import-plan-"


class ImportConfigurationChanged(ValueError):
    pass


def _configuration(saved):
    return [saved.get("kind", "image"), saved.get("template", "general"), saved.get("model", "")]


def folder(token):
    if not isinstance(token, str) or not re.fullmatch("[a-f0-9]{32}", token):
        raise ValueError("Invalid import ID")
    path = config.dataset_root() / (ROOT_PREFIX + token)
    if not path.is_dir():
        raise ValueError("Import expired. Scan again.")
    return path


def _target_row(primary, path, prompt=""):
    return {primary["name"]: [path] if primary.get("multiple") else path, "prompt": prompt}


@ds.serialized
def upload_targets(name, uploads):
    """Files adds targets directly. Only folder and Studio imports need staging."""
    primary = saved_layout(ds.info(name))["fields"][0]
    kind = primary["name"]
    copies = []
    for upload in uploads:
        path = ds.relative_media_path(upload.filename or "")
        if len(path.parts) != 1 or ds.is_system_file(path) or config.media_type(path) != kind:
            raise ValueError(f"Expected a target {kind} file, got {path}. Use Folder for structured datasets.")
        copies.append((path, upload.file))
    if not copies:
        raise ValueError("No files found")
    copies.sort(key=lambda pair: pair[0].name)
    saved = [path.name for path, _ in copies]
    rows = [_target_row(primary, filename) for filename in saved]
    items = ds.read_metadata(name)
    _validate_sample_targets(rows, items, kind, unique_stems=True)
    ds.save_media_and_metadata(name, items + rows, copies)
    return {"saved": saved}


@config.dataset_scope()
def scan(name, uploads, paths, example=False):
    configuration = _configuration(ds.info(name))
    for old in config.dataset_root().glob(ROOT_PREFIX + "*"):
        if (
            re.fullmatch(ROOT_PREFIX + "[a-f0-9]{32}", old.name)
            and old.is_dir()
            and time.time() - old.stat().st_mtime > 86400
        ):
            shutil.rmtree(old, ignore_errors=True)
    token = uuid.uuid4().hex
    base = config.dataset_root() / (ROOT_PREFIX + token)
    root = base / "files"
    root.mkdir(parents=True)
    try:
        if example:
            _, template, model = configuration
            if model not in recipes.MODEL_RECIPES:
                raise ValueError("Unknown Studio example")
            recipe = recipes.get_recipe(model)
            layout = next((s for s in recipe.dataset_schemas if s["template"] == template), None)
            if not layout or not layout.get("dataset") or not layout.get("include", "").endswith("/*"):
                raise ValueError("No Studio example configured for this model and training template.")
            from modelscope import snapshot_download

            sub = ds.relative_media_path(layout["include"][:-2])
            cache = snapshot_download(
                layout["dataset"], repo_type="dataset", allow_patterns=[layout["include"]]
            )
            shutil.copytree(Path(cache) / sub, root, dirs_exist_ok=True)
        else:
            if len(paths) != len(uploads):
                raise ValueError("Expected one path per uploaded file")
            for file, path in zip(uploads, paths):
                _store(root, path, file.file)
        files = sorted(
            p.relative_to(root).as_posix()
            for p in root.rglob("*")
            if p.is_file() and not ds.is_system_file(p) and p.resolve().is_relative_to(root)
        )
        if not files:
            raise ValueError("No files found")
        # Keep source paths intact until preview resolves metadata references.
        wrapper = files[0].split("/")[0] + "/"
        if example or wrapper == ds.FIELDS_DIR + "/" or not all(path.startswith(wrapper) for path in files):
            wrapper = ""
        tables = [p for p in files if Path(p).suffix.lower() in META]
        candidates = [
            p for p in tables
            if Path(p).stem.lower() == "metadata" and "/" not in p.removeprefix(wrapper)
        ]
        if len(candidates) > 1:
            raise ValueError("Keep only one metadata.csv, metadata.json or metadata.jsonl in the dataset folder.")
        if not candidates and any(
            Path(p).suffix.lower() != ".json" or Path(p).stem.lower() == "metadata" for p in tables
        ):
            raise ValueError("Place metadata.csv, metadata.json or metadata.jsonl at the root of the selected folder.")
        index = {
            "configuration": configuration,
            "name": name, "files": files, "example": example, "wrapper": wrapper,
            "metadata": candidates[0] if candidates else "",
        }
        (base / "index.json").write_text(json.dumps(index), encoding="utf-8")
        ignored_json = [
            p.removeprefix(wrapper) for p in tables
            if not candidates and Path(p).name.lower() not in {"_dataset_info.json", "config.json", "package.json"}
        ]
        return {"token": token, "ignored_json": ignored_json}
    except Exception:
        shutil.rmtree(base, ignore_errors=True)
        raise


def _store(root, path, stream):
    path = ds.relative_media_path(path)
    if ds.is_system_file(path):
        return
    if path.name.lower().endswith(config.COMPRESSED_EXTS):
        raise ValueError(f"Extract {path.name} locally and upload the uncompressed folder.")
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as out:
        shutil.copyfileobj(stream, out)


def source(name, token):
    base = folder(token)
    index = json.loads((base / "index.json").read_text(encoding="utf-8"))
    if index["name"] != name:
        raise ValueError("Import belongs to another dataset")
    return base / "files", index


def checked_file(root, relative):
    path = (root / ds.relative_media_path(relative)).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"File not found within import: {relative}")
    return path


def parse_metadata(path, kind):
    with path.open(encoding="utf-8-sig", newline="") as f:
        if path.suffix.lower() == ".csv":
            reader = csv.DictReader(f)
            seen = set()
            for key in reader.fieldnames or []:
                if key in seen:
                    raise ValueError(f"Duplicate column name: {key}")
                seen.add(key)
            rows = list(reader)
        elif path.suffix.lower() == ".jsonl":
            rows = []
            for i, line in enumerate(f, 1):
                if not line.strip():
                    continue
                try:
                    rows.append(json.loads(line))
                except ValueError as exc:
                    raise ValueError(f"Invalid JSON at line {i}") from exc
        else:
            rows = json.load(f)
            if isinstance(rows, dict):
                if kind not in rows and isinstance(rows.get("data"), list):
                    rows = rows["data"]
                else:
                    rows = [rows]
    if (
        not isinstance(rows, list)
        or not rows
        or not all(isinstance(row, dict) and None not in row for row in rows)
    ):
        raise ValueError("Expected a non-empty table of sample objects")
    return rows


def parse_media_folder(root, files, primary):
    captions = {}
    for path in files:
        if Path(path).suffix.lower() == ".txt":
            stem = Path(path).with_suffix("")
            if stem in captions:
                raise ValueError(f"Multiple TXT files for {stem}. Keep only one.")
            captions[stem] = path
    rows = []
    for path in files:
        if accepts(primary, Path(path)):
            stem = Path(path).with_suffix("")
            caption = captions.get(stem)
            text = checked_file(root, caption).read_text(encoding="utf-8-sig").strip() if caption else ""
            rows.append(_target_row(primary, path, text))
    return rows


def parse_field_folders(root, files, fields, wrapper, used):
    """Match field/ID.ext or field/ID/file.ext for multi-value media."""
    by_field = defaultdict(list)
    for path in files:
        parts = Path(path.removeprefix(wrapper)).parts
        if len(parts) >= 2:
            by_field[parts[0]].append((path, parts))

    groups = {}
    # Only targets create samples. Skip orphan inputs before checking their type or reading their contents.
    for field in sorted(fields, key=lambda f: not f.get("primary")):
        key = field["name"]
        for path, parts in by_field[key]:
            stem = Path(path).stem if len(parts) == 2 else parts[1]
            if not field.get("primary") and stem not in groups:
                continue
            if field["type"] not in FOLDER_TYPES:
                raise ValueError(f"Provide {key} in metadata.csv, metadata.json or metadata.jsonl.")
            if not accepts(field, Path(path)):
                if config.media_type(path) or Path(path).suffix.lower() == ".txt":
                    raise ValueError(f"Expected {field['type']} for {key}: {path}")
                continue
            if len(parts) > 2 and not (len(parts) == 3 and field.get("multiple")):
                raise ValueError(f"Unexpected subfolder in {path}. Use {key}/001.ext or provide metadata.")
            row = groups.setdefault(stem, {})
            if field.get("multiple"):
                values = row.setdefault(key, [])
                if values and (len(parts) == 2 or Path(values[0]).parent != Path(path).parent):
                    raise ValueError(f"Choose either a file or a subfolder for {key} in sample {stem}.")
                values.append(path)
            elif key in row:
                raise ValueError(f"Multiple files for {key} in sample {stem}. Keep only one.")
            elif field["type"] == "text":
                used.add(path)
                row[key] = checked_file(root, path).read_text(encoding="utf-8-sig").strip()
            else:
                row[key] = path
    return [groups[stem] for stem in sorted(groups)]


def _read_rows(root, index, layout, fields, used):
    files = index["files"]
    wrapper = index["wrapper"]
    kind = layout["kind"]
    meta = index["metadata"]
    deferred_fields = []
    folder_hint = ""
    if meta:
        mode = "Metadata"
        rows = parse_metadata(checked_file(root, meta), kind)
    elif index["example"]:
        raise ValueError("The Studio example needs one metadata file.")
    else:
        relative = [p.removeprefix(wrapper) for p in files]
        folders = {p.split("/", 1)[0] for p in relative if "/" in p}
        if all(Path(p).suffix.lower() == ".txt" for p in files):
            raise ValueError("To fill empty prompts, use Files → Import as → prompt.")
        if ds.FIELDS_DIR in folders:
            raise ValueError("Include metadata.jsonl when importing a WebUI dataset with _fields.")
        if kind in folders:
            mode = "Field folders"
            rows = parse_field_folders(root, files, fields, wrapper, used)
            names = {f["name"] for f in fields}
            if any(
                ("/" not in p or p.split("/", 1)[0] not in names)
                and (config.media_type(p) or Path(p).suffix.lower() == ".txt")
                for p in relative
            ):
                folder_hint = "Files outside the field folders will be skipped."
        elif any(f["name"] in folders for f in layout["fields"]):
            raise ValueError(f"Missing {kind}/ folder. Add the target files under {kind}/ and try again.")
        else:
            mode = "Media files"
            deferred_fields = [f["name"] for f in fields if f.get("required") and not f.get("primary")]
            rows = parse_media_folder(root, files, fields[0])
            if folders:
                folder_hint = f"Each {kind} in this folder and its subfolders will be imported as a separate target."
    if not rows:
        raise ValueError(f"No {kind} samples found. Check the folder structure and file extensions.")
    return mode, rows, deferred_fields, folder_hint


def _field_value(field, val, i):
    key, typ = field["name"], field["type"]
    if isinstance(val, str) and val.strip() and (
        typ in {"json", "number"} or typ in MEDIA and val.lstrip().startswith(("[", "{"))
    ):
        try:
            val = json.loads(val)
        except ValueError as e:
            raise ValueError(f"Invalid {key} on row {i}") from e
    validate_value(field, val, i)
    return val


def _map_files(value, fn):
    if isinstance(value, list):
        return [_map_files(v, fn) for v in value]
    if isinstance(value, dict):
        return {k: fn(v) if k in ("video", "audio", "image") else v for k, v in value.items()}
    return fn(value)


class _ImportFiles:
    """Map paths in a single upload to their destinations in the dataset."""

    def __init__(self, index, kind):
        self.kind = kind
        self.wrapper = index["wrapper"]
        self.available = set(index["files"])
        self.used = set()
        self.sources = {}

    def register(self, path, key, primary=None):
        dest = Path(path.removeprefix(self.wrapper))
        if primary:
            first = primary[0] if isinstance(primary, list) else primary
            dest = ds.field_directory(first, key) / dest.name
        if key == self.kind and ds.FIELDS_DIR in dest.parts:
            raise ValueError("Reserved folder in target path")
        target = dest.as_posix()
        if target in self.sources and self.sources[target] != path:
            raise ValueError(f"Multiple files map to {dest}")
        self.sources[target] = path
        self.used.add(path)
        return target

    def resolve(self, row, key, i, mode):
        prefix = Path(self.wrapper) if mode == "Metadata" else Path()
        primary = row[self.kind] if mode == "Field folders" and key != self.kind else None

        def normalize(value):
            path = (prefix / ds.relative_media_path(value)).as_posix()
            if path not in self.available:
                raise ValueError(f"File not found for {key} on row {i}: {value}")
            return self.register(path, key, primary)

        return _map_files(row[key], normalize)


def _normalize_rows(rows, layout, fields, mode, files):
    kind = layout["kind"]
    unresolved = []
    keys = {f["name"] for f in layout["fields"]} | {"prompt"}

    for i, row in enumerate(rows, 1):
        if row.get("prompt") is None:
            row["prompt"] = ""
        if not row.get(kind):
            raise ValueError(f"Missing {kind} on row {i}. Use the exact field names in Dataset format.")
        for key in sorted(row.keys() - keys):
            for rel in ds.sample_files(row[key]):
                path = (Path(files.wrapper) / rel).as_posix()
                if path in files.available:
                    files.register(path, key)
                else:
                    unresolved.append(f"#{i} · {key} · {rel}")
        for field in fields:
            key = field["name"]
            val = row.get(key)
            if key in row:
                val = row[key] = _field_value(field, val, i)
            if missing(field, val):
                if key == kind:
                    raise ValueError(f"Missing {kind} on row {i}.")
                if field["type"] in MEDIA:
                    row.pop(key, None)
                continue
            if field["type"] not in MEDIA:
                continue

            row[key] = files.resolve(row, key, i, mode)
        if mode == "Metadata":
            try:
                json.dumps(row, allow_nan=False)
            except ValueError as exc:
                raise ValueError(f"Invalid JSON number on row {i}") from exc
    return unresolved


def _validate_sample_targets(rows, items, kind, *, unique_stems, example=False):
    targets = ds.validate_unique_targets(rows, kind)
    existing = {path for item in items for path in ds.primary_files(item, kind)}
    stems = {Path(path).with_suffix("") for path in existing} if unique_stems else set()
    for path in targets:
        if path in existing:
            if example:
                raise ValueError("This Studio example already has samples in the dataset. No files were changed.")
            raise ValueError(f"Sample already exists: {path}. Use the editor to replace inputs.")
        if not unique_stems:
            continue
        stem = Path(path).with_suffix("")
        if stem in stems:
            raise ValueError(f"Target files in the same folder share a filename stem: {stem}")
        stems.add(stem)


def plan(name, token):
    data, _, copies = _plan(name, token, None)
    ds.validate_destination_paths(copies, ds.dataset_path(name))
    return data


def _plan(name, token, items):
    root, index = source(name, token)
    info = ds.info(name)
    if index.get("configuration") != _configuration(info):
        raise ImportConfigurationChanged("Dataset settings changed. Reload the dataset and preview the import again.")
    layout = saved_layout(info)
    kind = layout["kind"]
    fields = input_fields(layout)
    files = _ImportFiles(index, kind)
    mode, rows, deferred_fields, folder_hint = _read_rows(root, index, layout, fields, files.used)
    unresolved = _normalize_rows(rows, layout, fields, mode, files)
    previewing = items is None
    if previewing:
        items = ds.read_metadata(name)
    _validate_sample_targets(rows, items, kind, unique_stems=mode != "Metadata", example=index["example"])
    directory = ds.dataset_path(name)
    copies = {Path(dest): src for dest, src in files.sources.items()}
    if index["example"]:
        targets = {path for row in rows for path in ds.sample_files(row[kind])}
        for dest, src in list(copies.items()):
            target = directory / dest
            if (
                dest in targets
                and target.is_file()
                and target.resolve().is_relative_to(directory.resolve())
                and filecmp.cmp(checked_file(root, src), target, shallow=False)
            ):
                del copies[dest]
    if not previewing:
        return {"rows": rows, "deferred_fields": deferred_fields}, root, copies

    existing = required_fields(fields, items)
    required = existing | required_fields(fields, rows)
    if items and required - existing:
        keys = ", ".join(sorted(required - existing))
        folder_hint = f"{folder_hint} Existing samples will also need {keys} after import.".strip()
    issues = [row_issues(row, fields, required) for row in rows]
    return {
        "format": mode,
        "folder_hint": folder_hint,
        "rows": rows,
        "issues": issues,
        "deferred_fields": deferred_fields,
        "unmatched": sorted(
            p for p in files.available - files.used
            if config.media_type(p) or (mode == "Field folders" and Path(p).suffix.lower() == ".txt")
        ),
        "unresolved": unresolved,
        "sources": files.sources,
    }, root, copies


def _preview_pages(data):
    rows, issues, sources = (data[key] for key in ("rows", "issues", "sources"))
    for start in range(0, len(rows), PREVIEW_SIZE):
        batch = rows[start : start + PREVIEW_SIZE]
        paths = {p.as_posix() for p in ds.sample_files(batch)}
        yield {
            "rows": batch,
            "issues": issues[start : start + PREVIEW_SIZE],
            "sources": {path: sources[path] for path in paths if path in sources},
        }


@config.dataset_scope()
def preview(name, token, page):
    """Cache only the display data in the upload directory. Commit always rebuilds the plan."""
    if page < 1:
        raise ValueError("Invalid preview page")
    cache = folder(token) / "preview.jsonl"
    key = [name, ds.revision(name), _configuration(ds.info(name)), REPORT_LIMIT]
    if cache.is_file():
        with cache.open(encoding="utf-8") as stream:
            saved_key, summary = json.loads(next(stream))
            if saved_key == key:
                if (page - 1) * PREVIEW_SIZE >= summary["total"]:
                    raise ValueError("Invalid preview page")
                line = next(islice(stream, page - 1, page))
                return {**summary, **json.loads(line)}

    data = plan(name, token)
    total = len(data["rows"])
    if (page - 1) * PREVIEW_SIZE >= total:
        raise ValueError("Invalid preview page")
    summary = {k: v for k, v in data.items() if k not in ("rows", "issues", "sources")}
    summary.update(total=total, page_size=PREVIEW_SIZE, has_issues=any(data["issues"]))
    for field in ("unmatched", "unresolved"):
        entries = data[field]
        summary[field + "_count"] = len(entries)
        if len(entries) > REPORT_LIMIT:
            summary[field] = entries[:REPORT_LIMIT]
            with tempfile.TemporaryDirectory(dir=cache.parent) as tmp:
                report = Path(tmp) / (field + ".txt")
                report.write_text("\n".join(entries) + "\n", encoding="utf-8")
                report.replace(cache.parent / report.name)
    if total <= PREVIEW_SIZE:
        return {**data, **summary}
    with tempfile.TemporaryDirectory(dir=cache.parent) as tmp:
        path = Path(tmp) / cache.name
        with path.open("w", encoding="utf-8") as stream:
            stream.write(json.dumps([key, summary], ensure_ascii=False) + "\n")
            for number, batch in enumerate(_preview_pages(data), 1):
                if number == page:
                    result = batch
                stream.write(json.dumps(batch, ensure_ascii=False) + "\n")
        path.replace(cache)
    return {**summary, **result}


@ds.serialized
def commit(name, token, confirm_targets=False):
    items = ds.read_metadata(name)
    data, root, copies = _plan(name, token, items)
    if data["deferred_fields"] and confirm_targets is not True:
        raise ValueError("Confirm that each media file should be imported as a separate target.")
    rows = data["rows"]
    copies = [(dest, checked_file(root, src)) for dest, src in copies.items()]
    ds.save_media_and_metadata(name, items + rows, copies)
    shutil.rmtree(folder(token), ignore_errors=True)
    return {"imported": len(rows)}
