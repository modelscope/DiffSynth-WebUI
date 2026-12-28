from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from functools import lru_cache, wraps
from pathlib import Path
from typing import Any

from filelock import FileLock

from ..core import config
from ..training.tasks import check_dataset_not_in_use, check_output_paths
from . import schema

METADATA_FILENAME = "metadata.jsonl"
INFO_FILENAME = "_dataset_info.json"
FIELDS_DIR = "_fields"

DATASET_KINDS = list(config.MEDIA_EXTENSIONS)


@contextmanager
def lock(name):
    with config.dataset_scope():
        path = _dataset_dir(name).parent / f".{name}.lock"
        with FileLock(str(path), timeout=30):
            yield


def serialized(fn):
    @wraps(fn)
    def wrapped(name, *args, **kwargs):
        with lock(name):
            return fn(name, *args, **kwargs)
    return wrapped


def revision(name):
    path = metadata_path(name)
    if not path.is_file():
        return "missing"
    stat = path.stat()
    return f"{stat.st_ino}-{stat.st_mtime_ns}-{stat.st_size}"


def info(name):
    return _read_info(dataset_path(name))


def _validate_field_key(key: str) -> str:
    key = str(key or "").strip()
    if not key or key in {"image", "video", "audio", "prompt"} or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", key):
        raise ValueError("Invalid metadata field name")
    return key


@dataclass
class DatasetInfo:
    name: str
    path: str
    kind: str
    num_items: int
    template: str = "general"


def _dataset_dir(name: str) -> Path:
    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise ValueError(f"Invalid dataset name: {name!r}")
    return config.dataset_root() / name


def _read_info(dir_: Path) -> dict[str, Any]:
    p = dir_ / INFO_FILENAME
    if p.is_file():
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Invalid dataset info: {p}")
        return data
    return {}


def write_info(dir_: Path, info: dict[str, Any]) -> None:
    with tempfile.TemporaryDirectory(dir=dir_) as tmp:
        path = Path(tmp) / INFO_FILENAME
        path.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
        path.replace(dir_ / INFO_FILENAME)


@lru_cache(maxsize=2048)
def _line_count(path: Path, mtime: int, size: int):
    with path.open("rb") as stream:
        return sum(bool(line.strip()) for line in stream)


def dataset_directories():
    config.ensure_dirs()
    return (p for p in config.dataset_root().iterdir() if not p.name.startswith(".") and p.is_dir())


def list_datasets(*, page: int | None = None, page_size: int = 20) -> list[DatasetInfo] | tuple[list[DatasetInfo], int]:
    directories = sorted(dataset_directories())
    total = len(directories)
    if page is not None:
        start = (page - 1) * page_size
        directories = directories[start:start + page_size]
    result: list[DatasetInfo] = []
    for p in directories:
        info = _read_info(p)
        metadata = p / METADATA_FILENAME
        stat = metadata.stat() if metadata.is_file() else None
        count = _line_count(metadata, stat.st_mtime_ns, stat.st_size) if stat else 0
        result.append(
            DatasetInfo(
                name=p.name,
                path=str(p),
                kind=info.get("kind", "image"),
                num_items=count,
                template=info.get("template", "general"),
            )
        )
    return (result, total) if page is not None else result


def create_dataset(
    name: str, kind: str = "image", *, template: str = "general", model: str = ""
) -> DatasetInfo:
    if kind not in DATASET_KINDS:
        raise ValueError(f"kind must be one of {DATASET_KINDS}")
    d = _dataset_dir(name)
    if d.exists():
        raise FileExistsError(f"Dataset already exists: {name}")
    d.mkdir(parents=True, exist_ok=False)
    (d / METADATA_FILENAME).write_text("", encoding="utf-8")
    write_info(d, {"kind": kind, "template": template, "model": model})
    return DatasetInfo(name=name, path=str(d), kind=kind, num_items=0, template=template)


@serialized
def delete_dataset(name: str) -> None:
    d = _dataset_dir(name)
    if not d.exists():
        return
    check_dataset_not_in_use(name)
    check_output_paths(d.resolve())
    cache = thumbnail_cache(name)
    index = index_cache(name)
    shutil.rmtree(d)
    shutil.rmtree(cache, ignore_errors=True)
    index.unlink(missing_ok=True)


def _cache_path(name: str, category: str) -> Path:
    directory = dataset_path(name).resolve()
    root = hashlib.sha256(str(directory.parent).encode()).hexdigest()[:16]
    return config.UI_DATA_ROOT / "cache" / category / root / directory.name


def thumbnail_cache(name: str) -> Path:
    return _cache_path(name, "thumbnails")


def index_cache(name: str) -> Path:
    path = _cache_path(name, "dataset_indexes")
    return path.with_name(path.name + ".sqlite")


def dataset_path(name: str) -> Path:
    d = _dataset_dir(name)
    if not d.is_dir():
        raise FileNotFoundError(f"Dataset does not exist: {name}")
    return d


def dataset_kind(name: str) -> str:
    return str(_read_info(dataset_path(name)).get("kind", "image"))


def image_path(name: str, media_path: str) -> Path:
    path = resolve_media_path(name, media_path)
    if config.media_type(path) != "image":
        raise FileNotFoundError(f"Image does not exist or has an unsupported format: {media_path}")
    return path


def resolve_media_path(name: str, media_path: str) -> Path:
    dataset_dir = dataset_path(name).resolve()
    relative = relative_media_path(media_path)
    path = (dataset_dir / relative).resolve()
    try:
        path.relative_to(dataset_dir)
    except ValueError as exc:
        raise ValueError(f"Image path is outside the dataset directory: {media_path!r}") from exc
    if not path.is_file() or not config.media_type(path):
        raise FileNotFoundError(f"Media does not exist or has an unsupported format: {media_path}")
    return path


def relative_media_path(value: str) -> Path:
    relative = Path(str(value).replace("\\", "/"))
    if not relative.parts or relative.anchor or ".." in relative.parts or re.match(r"^[A-Za-z]:", str(relative)) or "\x00" in value:
        raise ValueError(f"Invalid media path: {value!r}")
    return relative


def _primary_media_path(value: str) -> Path:
    relative = relative_media_path(value)
    if not config.media_type(relative) or FIELDS_DIR in relative.parts:
        raise ValueError(f"Not a primary media file: {value!r}")
    return relative


def field_directory(media_path: str, field: str, *, row=None, other_targets=()) -> Path:
    primary = _primary_media_path(media_path)
    if primary.stem in {"", ".", ".."}:
        raise ValueError("Invalid target filename")
    stem = primary.with_suffix("")
    # Keep using the sample's existing directory when a sibling is added or removed.
    if row:
        for path in sample_files(row):
            if path.parent.parent in (Path(FIELDS_DIR) / stem, Path(FIELDS_DIR) / primary):
                return path.parent.parent / _validate_field_key(field)
    # A stem such as a.png (from a.png.jpg) can itself be another target's full name.
    if config.media_type(stem) or any(
        path != media_path and Path(path).with_suffix("") == stem for path in other_targets
    ):
        stem = primary
    return Path(FIELDS_DIR) / stem / _validate_field_key(field)


def save_media_and_metadata(name, items, copies, *, removed=None, replace=()):
    """Stage obsolete files and restore them if a copy or the metadata write fails."""
    root = dataset_path(name).resolve()
    retire = (removed - set(sample_files(items))) if removed else set()
    retire.update(replace)
    if retire:
        check_dataset_not_in_use(name)
    created, backups = [], {}
    with tempfile.TemporaryDirectory(prefix=".edit-", dir=root) as tmp:
        try:
            for relative in retire:
                target = root / relative
                if target.resolve() != target or not target.is_file():
                    continue
                backup = Path(tmp) / str(len(backups))
                target.rename(backup)
                backups[target] = backup
            validate_destination_paths([dest for dest, _ in copies], root)
            for dest, src in copies:
                path = root / dest
                path.parent.mkdir(parents=True, exist_ok=True)
                source = backups.get(src, src).open("rb") if isinstance(src, Path) else nullcontext(src)
                with source as inp, path.open("xb") as out:
                    created.append(path)
                    shutil.copyfileobj(inp, out)
            write_metadata(name, items)
        except Exception:
            for path in created:
                path.unlink(missing_ok=True)
            for target, backup in reversed(backups.items()):
                backup.rename(target)
            raise


def metadata_path(name: str) -> Path:
    return dataset_path(name) / METADATA_FILENAME


def read_metadata(name: str) -> list[dict[str, Any]]:
    p = _dataset_dir(name) / METADATA_FILENAME
    if not p.is_file():
        return []
    items: list[dict[str, Any]] = []
    kind = dataset_kind(name)
    # Text mode normalizes physical newlines. Unicode separators inside JSON strings are data.
    for line_no, line in enumerate(p.read_text(encoding="utf-8-sig").split("\n"), 1):
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid metadata.jsonl at line {line_no}: {exc.msg}") from exc
        if not isinstance(item, dict):
            raise ValueError(f"Expected an object at metadata.jsonl line {line_no}")
        media_path = primary_media(item, kind)
        if media_path and is_system_file(Path(media_path)):
            continue
        items.append(item)
    return items


def write_metadata(name: str, items: list[dict[str, Any]]) -> None:
    path = _dataset_dir(name) / METADATA_FILENAME
    with tempfile.TemporaryDirectory(dir=path.parent) as tempdir:
        target = Path(tempdir) / path.name
        with target.open("w", encoding="utf-8") as f:
            for item in items:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
        target.replace(path)


def primary_files(item, kind):
    """A sample can have multiple targets, but only the dataset kind identifies them."""
    values = item.get(kind)
    for value in values if isinstance(values, list) else [values]:
        if isinstance(value, str):
            try:
                yield _primary_media_path(value).as_posix()
            except ValueError:
                continue


def primary_media(item, kind):
    return next(primary_files(item, kind), None)


def validate_unique_targets(rows, kind):
    seen = {}
    for i, row in enumerate(rows, 1):
        for path in primary_files(row, kind):
            if path in seen:
                raise ValueError(f"Target {path} is already used by sample {seen[path]} (duplicate in sample {i}).")
            seen[path] = i
    return seen.keys()


def sample_files(value):
    """Collect relative media paths, including lists and nested reference blocks."""
    if isinstance(value, dict):
        for key, item in value.items():
            if key != "prompt":
                yield from sample_files(item)
    elif isinstance(value, list):
        for item in value:
            yield from sample_files(item)
    elif isinstance(value, str):
        if value.lstrip().startswith(("[", "{")):
            try:
                nested = json.loads(value)
            except ValueError:
                pass
            else:
                yield from sample_files(nested)
                return
        if "://" in value or not config.media_type(value):
            return
        try:
            path = relative_media_path(value)
        except ValueError:
            return
        if path.parts[0] != ".thumbs":
            yield path


def managed_files(rows, kind):
    media = schema.media_fields(kind)
    return {
        path
        for row in rows
        for key, value in row.items() if key != "prompt"
        for path in sample_files(value)
        if key in media or (path.parts[0] == FIELDS_DIR and path.parent.name == key)
    }


def delete_samples(name, rows, selected):
    """Caller holds the dataset lock. Only remove files owned by the selected rows."""
    remaining = [row for i, row in enumerate(rows) if i not in selected]
    removed = managed_files((rows[i] for i in selected), dataset_kind(name))
    save_media_and_metadata(name, remaining, [], removed=removed)


def is_system_file(path: Path) -> bool:
    lowered_parts = {part.lower() for part in path.parts}
    name = path.name.lower()
    return (
        "__macosx" in lowered_parts
        or ".thumbs" in lowered_parts
        or name.startswith("._")
        or name in {".ds_store", "thumbs.db", "desktop.ini"}
    )


def validate_destination_paths(paths: list[Path], target_dir: Path) -> None:
    # Validate the entire batch before writing files to avoid partial imports.
    seen: set[Path] = set()
    resolved_root = target_dir.resolve()
    for path in paths:
        if path in seen:
            raise ValueError(f"Duplicate upload path: {path}")
        seen.add(path)
        target = target_dir / path
        if resolved_root not in target.resolve().parents:
            raise ValueError(f"Destination is outside the dataset: {path}")
        if target.exists():
            raise FileExistsError(f"File already exists: {path}")


def list_media(name: str, rows: list[dict[str, Any]] | None = None) -> list[str]:
    kind = dataset_kind(name)
    if rows is None:
        rows = read_metadata(name)
    return sorted({path for row in rows for path in primary_files(row, kind)})
