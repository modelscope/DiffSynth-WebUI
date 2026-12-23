from __future__ import annotations

import json
import re
import shutil
import tarfile
import tempfile
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List

from . import config

METADATA_FILENAME = "metadata.jsonl"
INFO_FILENAME = "_dataset_info.json"
FIELDS_DIR = "_fields"

DATASET_KINDS = ["image", "video", "audio"]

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


def _dataset_dir(name: str) -> Path:
    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise ValueError(f"Invalid dataset name: {name!r}")
    return config.DATASETS_ROOT / name


def _read_info(dir_: Path) -> Dict[str, Any]:
    p = dir_ / INFO_FILENAME
    if p.is_file():
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Invalid dataset info: {p}")
        return data
    return {}


def _write_info(dir_: Path, info: Dict[str, Any]) -> None:
    (dir_ / INFO_FILENAME).write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def list_datasets(*, page: int | None = None, page_size: int = 20) -> List[DatasetInfo] | tuple[List[DatasetInfo], int]:
    config.ensure_dirs()
    directories = [p for p in sorted(config.DATASETS_ROOT.iterdir()) if p.is_dir() and not p.name.startswith(".import-")]
    total = len(directories)
    if page is not None:
        start = (page - 1) * page_size
        directories = directories[start:start + page_size]
    result: List[DatasetInfo] = []
    for p in directories:
        info = _read_info(p)
        items = read_metadata(p.name)
        result.append(
            DatasetInfo(
                name=p.name,
                path=str(p),
                kind=info.get("kind", "image"),
                num_items=len(items),
            )
        )
    return (result, total) if page is not None else result


def create_dataset(name: str, kind: str = "image") -> DatasetInfo:
    if kind not in DATASET_KINDS:
        raise ValueError(f"kind must be one of {DATASET_KINDS}")
    d = _dataset_dir(name)
    if d.exists():
        raise FileExistsError(f"Dataset already exists: {name}")
    d.mkdir(parents=True, exist_ok=False)
    (d / METADATA_FILENAME).write_text("", encoding="utf-8")
    _write_info(d, {"kind": kind})
    return DatasetInfo(name=name, path=str(d), kind=kind, num_items=0)


def delete_dataset(name: str) -> None:
    d = _dataset_dir(name)
    if not d.exists():
        return
    shutil.rmtree(d)


def dataset_path(name: str) -> Path:
    d = _dataset_dir(name)
    if not d.exists():
        raise FileNotFoundError(f"Dataset does not exist: {name}")
    return d


def dataset_kind(name: str) -> str:
    return str(_read_info(dataset_path(name)).get("kind", "image"))


def image_path(name: str, media_path: str) -> Path:
    path = media_path_path(name, media_path)
    if path.suffix.lower() not in config.IMAGE_EXTS:
        raise FileNotFoundError(f"Image does not exist or has an unsupported format: {media_path}")
    return path


def media_path_path(name: str, media_path: str) -> Path:
    dataset_dir = dataset_path(name).resolve()
    relative = relative_media_path(media_path)
    path = (dataset_dir / relative).resolve()
    try:
        path.relative_to(dataset_dir)
    except ValueError as exc:
        raise ValueError(f"Image path is outside the dataset directory: {media_path!r}") from exc
    if not path.is_file() or not _is_media(path):
        raise FileNotFoundError(f"Media does not exist or has an unsupported format: {media_path}")
    return path


def relative_media_path(value: str) -> Path:
    relative = Path(str(value).replace("\\", "/"))
    if not relative.parts or relative.anchor or ".." in relative.parts or re.match(r"^[A-Za-z]:", str(relative)) or "\x00" in value:
        raise ValueError(f"Invalid media path: {value!r}")
    return relative


def _primary_media_path(value: str) -> Path:
    relative = relative_media_path(value)
    if not _is_media(relative) or FIELDS_DIR in relative.parts:
        raise ValueError(f"Not a primary media file: {value!r}")
    return relative


def add_field_media(name: str, media_path: str, field: str, files: List[Path]) -> List[str]:
    primary = _primary_media_path(media_path)
    media_path = primary.as_posix()
    media_path_path(name, media_path)
    field = _validate_field_key(field)
    if any(not _is_media(path) for path in files):
        raise ValueError("Related files must be supported media")
    items = read_metadata(name)
    item = next((it for it in items if _primary_media(it) == media_path), None)
    if item is None:
        item = {_media_field(media_path): media_path, "prompt": ""}
        items.append(item)
    current = item.get(field)
    current_values = current if isinstance(current, list) else [current] if isinstance(current, str) and current else []
    def media_kind(value: str | Path) -> str:
        suffix = Path(value).suffix.lower()
        return "image" if suffix in config.IMAGE_EXTS else "video" if suffix in config.VIDEO_EXTS else "audio"
    if len({media_kind(value) for value in [*current_values, *files]}) > 1:
        raise ValueError("A file field cannot mix images, videos, and audio")
    directory = dataset_path(name)
    target_dir = directory / FIELDS_DIR / primary.stem / field
    _validate_archive_targets([(target_dir / path.name).relative_to(directory) for path in files], directory)
    target_dir.mkdir(parents=True, exist_ok=True)
    saved = []
    for src in files:
        target = target_dir / src.name
        shutil.copyfile(src, target)
        saved.append(target.relative_to(dataset_path(name)).as_posix())
    all_values = [*current_values, *saved]
    item[field] = all_values[0] if len(all_values) == 1 else all_values
    write_metadata(name, items)
    return saved


def delete_field_media(name: str, media_path: str, field: str, files: List[str]) -> List[str]:
    primary = _primary_media_path(media_path)
    media_path = primary.as_posix()
    media_path_path(name, media_path)
    field = _validate_field_key(field)
    items = read_metadata(name)
    item = next((it for it in items if _primary_media(it) == media_path), None)
    if item is None:
        return []
    value = item.get(field)
    values = value if isinstance(value, list) else [value] if value else []
    directory = dataset_path(name).resolve()
    field_dir = directory / FIELDS_DIR / primary.stem / field
    targets = []
    for value in values:
        if value not in files:
            continue
        path = (directory / relative_media_path(value)).resolve()
        if not path.is_relative_to(field_dir):
            raise ValueError(f"Field media does not belong to this metadata field: {value!r}")
        targets.append((value, path))

    deleted = []
    for value, path in targets:
        if path.is_file():
            path.unlink()
            deleted.append(value)
    remaining = [value for value in values if value not in files]
    if remaining:
        item[field] = remaining[0] if len(remaining) == 1 else remaining
    else:
        item.pop(field, None)
    write_metadata(name, items)
    return deleted


def metadata_path(name: str) -> Path:
    return dataset_path(name) / METADATA_FILENAME


def read_metadata(name: str) -> List[Dict[str, Any]]:
    p = _dataset_dir(name) / METADATA_FILENAME
    if not p.is_file():
        return []
    items: List[Dict[str, Any]] = []
    # Unicode line separators can occur inside JSON strings written by write_metadata.
    with p.open("r", encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(item, dict):
                continue
            media_path = _primary_media(item)
            if media_path and _is_archive_junk(Path(media_path)):
                continue
            items.append(item)
    return items


def write_metadata(name: str, items: List[Dict[str, Any]]) -> None:
    path = _dataset_dir(name) / METADATA_FILENAME
    with tempfile.TemporaryDirectory(dir=path.parent) as tempdir:
        target = Path(tempdir) / path.name
        with target.open("w", encoding="utf-8") as f:
            for item in items:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
        target.replace(path)


def upsert_item(name: str, media_path: str, prompt: str, **extras: Any) -> None:
    items = read_metadata(name)
    field = _media_field(media_path)
    for it in items:
        if it.get(field) == media_path:
            it["prompt"] = prompt
            for k, v in extras.items():
                it[k] = v
            write_metadata(name, items)
            return
    row = {field: media_path, "prompt": prompt}
    row.update(extras)
    items.append(row)
    write_metadata(name, items)


def remove_item(name: str, media_path: str) -> None:
    items = [
        it for it in read_metadata(name)
        if all(it.get(field) != media_path for field in ("image", "video", "audio"))
    ]
    write_metadata(name, items)


def _primary_media(item: Dict[str, Any]) -> str | None:
    for field in ("image", "video", "audio"):
        values = item.get(field)
        for value in values if isinstance(values, list) else [values]:
            if isinstance(value, str):
                path = Path(value.replace("\\", "/"))
                if _is_media(path) and FIELDS_DIR not in path.parts:
                    return path.as_posix()
    return None


def delete_media(name: str, file_names: List[str]) -> List[str]:
    d = dataset_path(name).resolve()
    targets: List[tuple[str, Path]] = []
    for file_name in dict.fromkeys(file_names):
        relative = _primary_media_path(file_name)
        target = (d / relative).resolve()
        if not target.is_relative_to(d):
            raise ValueError(f"Media path is outside the dataset directory: {file_name!r}")
        if target.exists() and (not target.is_file() or not _is_media(target)):
            raise ValueError(f"Not a deletable media file: {file_name!r}")
        targets.append((relative.as_posix(), target))

    items = read_metadata(name)
    primary_paths = {_primary_media(item) for item in items}
    selected = {file_name for file_name, _ in targets}
    deleted: List[str] = []
    for file_name, target in targets:
        if target.is_file():
            target.unlink()
            deleted.append(file_name)
        elif file_name not in primary_paths:
            continue
        caption = target.with_suffix(".txt")
        if caption.is_file():
            caption.unlink()
        fields_dir = d / FIELDS_DIR / Path(file_name).stem
        if fields_dir.is_dir() and fields_dir.resolve().is_relative_to(d):
            shutil.rmtree(fields_dir)
    write_metadata(name, [item for item in items if _primary_media(item) not in selected])
    return deleted


def get_extra_input_keys(name: str) -> List[str]:
    excluded = {"image", "video", "audio", "prompt"}
    keys: set = set()
    for it in read_metadata(name):
        keys.update(it.keys())
    return sorted(k for k in keys if k not in excluded)


def _media_field(file_name: str) -> str:
    suffix = Path(file_name).suffix.lower()
    if suffix in config.VIDEO_EXTS:
        return "video"
    if suffix in config.AUDIO_EXTS:
        return "audio"
    return "image"


def _safe_relative_path(name: str) -> Path:
    try:
        return relative_media_path(name)
    except ValueError as exc:
        raise ValueError(f"Archive contains an invalid path: {name!r}") from exc


def _is_archive_junk(path: Path) -> bool:
    lowered_parts = {part.lower() for part in path.parts}
    name = path.name.lower()
    return (
        "__macosx" in lowered_parts
        or name.startswith("._")
        or name in {".ds_store", "thumbs.db", "desktop.ini"}
    )


def _copy_archive_member(stream, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as out:
        shutil.copyfileobj(stream, out)


def _validate_archive_targets(paths: List[Path], target_dir: Path) -> None:
    # Validate the whole archive before writing any member to avoid partial imports.
    seen: set[Path] = set()
    resolved_root = target_dir.resolve()
    for path in paths:
        if path in seen:
            raise ValueError(f"Archive contains duplicate paths: {path}")
        seen.add(path)
        target = target_dir / path
        if resolved_root not in target.resolve().parents:
            raise ValueError(f"Destination is outside the dataset: {path}")
        if target.exists():
            raise FileExistsError(f"File already exists: {path}")


def _index_primary_stems(
    incoming: Iterable[Path], existing: Iterable[Path] = (),
) -> dict[str, Path]:
    by_stem = {path.stem: path for path in existing}
    for path in incoming:
        if other := by_stem.get(path.stem):
            raise ValueError(
                f"Primary media {other.as_posix()!r} and {path.as_posix()!r} share the same "
                f"filename stem {path.stem!r}. Rename one of the files."
            )
        by_stem[path.stem] = path
    return by_stem


def _extract_archive_entries(entries, open_member, target_dir: Path):
    # Compressing a dataset folder adds one shared directory above the samples.
    if entries:
        root = entries[0][1].parts[0]
        if root != FIELDS_DIR and all(len(path.parts) > 1 and path.parts[0] == root for _, path in entries):
            entries = [
                (member, _safe_relative_path(path.relative_to(root).as_posix()))
                for member, path in entries
            ]

    samples = {
        path: {_media_field(path.name): path.name, "prompt": ""}
        for _, path in entries if len(path.parts) == 1 and _is_media(path)
    }
    owners_by_stem = _index_primary_stems(samples)
    captions = {path.with_suffix(".txt") for path in samples}
    fields: dict[tuple[Path, str], list[str]] = {}
    selected = []
    for member, path in entries:
        if path not in samples and path not in captions:
            if len(path.parts) != 4 or path.parts[0] != FIELDS_DIR or not _is_media(path):
                continue
            stem, field = path.parts[1:3]
            owner = owners_by_stem.get(stem)
            if owner is None or path.parent.suffix:
                continue
            try:
                field = _validate_field_key(field)
            except ValueError:
                continue
            fields.setdefault((owner, field), []).append(path.as_posix())
        selected.append((member, path))

    paths = [path for _, path in selected]
    _validate_archive_targets(paths, target_dir)
    for member, path in selected:
        with open_member(member) as stream:
            _copy_archive_member(stream, target_dir / path)

    for (owner, field), values in fields.items():
        samples[owner][field] = values[0] if len(values) == 1 else sorted(values)
    return paths, list(samples.values())


def _extract_zip(src: Path, target_dir: Path):
    with zipfile.ZipFile(src) as archive:
        entries = []
        for info in archive.infolist():
            if info.is_dir():
                continue
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError(f"Archive contains an unsupported link: {info.filename!r}")
            relative = _safe_relative_path(info.filename)
            if _is_archive_junk(relative):
                continue
            entries.append((info, relative))
        return _extract_archive_entries(entries, archive.open, target_dir)


def _extract_tar(src: Path, target_dir: Path):
    with tarfile.open(src) as archive:
        entries = []
        for member in archive.getmembers():
            if member.isdir():
                continue
            if not member.isfile():
                raise ValueError(f"Archive contains an unsupported special file: {member.name!r}")
            relative = _safe_relative_path(member.name)
            if _is_archive_junk(relative):
                continue
            entries.append((member, relative))
        return _extract_archive_entries(entries, archive.extractfile, target_dir)


def add_files(name: str, files: List[Path]) -> List[str]:
    d = dataset_path(name).resolve()
    saved: List[str] = []
    items = read_metadata(name)
    with tempfile.TemporaryDirectory(prefix=".import-", dir=d.parent) as directory:
        staging = Path(directory)
        paths, imported = [], []
        for src in map(Path, files):
            lower = src.name.lower()
            if lower.endswith((".zip", ".tar", ".tar.gz", ".tgz")):
                try:
                    extract = _extract_zip if lower.endswith(".zip") else _extract_tar
                    extracted, samples = extract(src, staging)
                except (zipfile.BadZipFile, tarfile.TarError, EOFError, NotImplementedError, RuntimeError, zlib.error) as exc:
                    raise ValueError(f"Cannot read archive {src.name!r}: {exc}") from exc
                if extracted:
                    paths.extend(extracted)
                    imported.extend(samples)
                    saved.append(f"[Extracted] {src.name}")
                continue
            relative = Path(src.name)
            if not _is_media(relative) and relative.suffix.lower() != ".txt":
                raise ValueError(f"Unsupported upload: {src.name}")
            _validate_archive_targets([relative], staging)
            shutil.copyfile(src, staging / relative)
            paths.append(relative)
            if _is_media(relative):
                imported.append({_media_field(relative.name): relative.name, "prompt": ""})
            saved.append(src.name)

        if not paths:
            return saved
        _validate_archive_targets(paths, d)
        primary_paths = (path for path in paths if len(path.parts) == 1 and _is_media(path))
        _index_primary_stems(primary_paths, map(Path, list_media(name)))
        existing = {_primary_media(item): item for item in items}
        for item in imported:
            previous = existing.get(_primary_media(item))
            if previous is None:
                items.append(item)
            else:
                for field, value in item.items():
                    previous.setdefault(field, value)

        staged_paths = set(paths)
        for item in items:
            primary = _primary_media(item)
            if primary is None or item.get("prompt"):
                continue
            media = Path(primary)
            caption = media.with_suffix(".txt")
            if caption in staged_paths:
                prompt_path = staging / caption
            elif media in staged_paths:
                prompt_path = d / caption
            else:
                continue
            if prompt_path.is_file():
                item["prompt"] = prompt_path.read_text(encoding="utf-8-sig", errors="replace").strip()
        moved = []
        try:
            for path in paths:
                target = d / path
                target.parent.mkdir(parents=True, exist_ok=True)
                (staging / path).rename(target)
                moved.append(target)
            write_metadata(name, items)
        except Exception:
            for target in reversed(moved):
                target.unlink()
            raise
    return saved


def _is_media(p: Path) -> bool:
    s = p.suffix.lower()
    return s in config.IMAGE_EXTS or s in config.VIDEO_EXTS or s in config.AUDIO_EXTS


def list_media(name: str) -> List[str]:
    d = dataset_path(name)
    files = []
    for p in sorted(d.rglob("*")):
        relative = p.relative_to(d)
        if (
            p.is_file()
            and _is_media(p)
            and FIELDS_DIR not in relative.parts
            and not _is_archive_junk(relative)
        ):
            files.append(relative.as_posix())
    return files
