"""Stage sampling uploads and track files referenced by saved tasks and runs."""

import json
import uuid
from collections import defaultdict
from pathlib import Path

from ..core import config

_RECEIPT = ".diffsynth-inputs"


def _sample_paths(cfg: dict):
    # A blank prompt does not release an attachment.
    samples = cfg.get("samples")
    if not isinstance(samples, list):
        return
    for sample in samples:
        inputs = sample.get("inputs") if isinstance(sample, dict) else None
        if isinstance(inputs, dict):
            for field, value in inputs.items():
                for item in value if isinstance(value, list) else [value]:
                    if isinstance(item, str) and item:
                        yield field, Path(item.replace("\\", "/"))


def _upload_path(path: Path) -> bool:
    return (len(path.parts) == 5 and path.parts[0] == "sampling_inputs"
            and ".." not in path.parts and config.media_type(path) is not None)


def referenced_files(cfg: dict) -> set[Path]:
    return {path for _, path in _sample_paths(cfg) if _upload_path(path)}


def custom_files(cfg: dict, schema: list[dict]) -> set[Path]:
    media = {f["name"] for f in schema if f["type"] in config.MEDIA_EXTENSIONS}
    return {path for key, path in _sample_paths(cfg) if key in media and not _upload_path(path)}


def resolve_file(root: Path, relative: Path) -> Path:
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"Invalid sampling input path: {relative}")
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError(f"Sampling input is outside the task directory: {relative}")
    if not path.is_file():
        raise FileNotFoundError(f"Sampling input does not exist: {relative}")
    return path


def validate_files(root: Path, paths: set[Path]) -> None:
    for relative in paths:
        try:
            path = resolve_file(root, relative)
        except FileNotFoundError as exc:
            raise ValueError(f"Sampling input {relative.name} is missing. Reload the task and try again.") from exc
        if _upload_path(relative) and path != root / relative:
            raise ValueError(f"Invalid sampling input path: {relative}")


def _record_upload(directory: Path, task_id: str) -> None:
    names = sorted(p.name for p in directory.iterdir())
    (directory / _RECEIPT).write_text(json.dumps([task_id, names]), encoding="utf-8")


def _owned_names(directory: Path, task_id: str) -> set[str] | None:
    marker = directory / _RECEIPT
    if marker.is_symlink() or not marker.is_file():
        return None
    try:
        owner, names = json.loads(marker.read_text(encoding="utf-8"))
    except (TypeError, ValueError):
        return None
    if owner != task_id or not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        return None
    allowed = set(names)
    present = set()
    for child in directory.iterdir():
        if child == marker:
            continue
        if child.name not in allowed or child.is_symlink() or not child.is_file():
            return None
        present.add(child.name)
    return present


def check_directory(directory: Path, task_id: str) -> None:
    def check(path):
        if path.is_dir() and not path.is_symlink():
            if _owned_names(path, task_id) is not None:
                return
            for child in path.iterdir():
                check(child)
            return
        raise ValueError(f"Cannot verify ownership of {path}. Move it before deleting this task.")

    check(directory)


def remove_unused(root: Path, task_id: str, paths: set[Path]) -> None:
    groups = defaultdict(set)
    for relative in paths:
        groups[root / relative.parent].add(relative.name)
    for directory, names in groups.items():
        if directory.resolve() != directory or not directory.is_dir():
            continue
        present = _owned_names(directory, task_id)
        if present is None:
            continue
        for name in present & names:
            (directory / name).unlink()
        if present - names:
            continue
        (directory / _RECEIPT).unlink(missing_ok=True)
        directory.rmdir()
        parent = directory.parent
        while parent != root and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent


def publish_batch(staged: Path, directory: Path, task_id: str) -> Path:
    target = directory / "sampling_inputs" / staged.name
    if not directory.is_dir() or target.resolve() != target:
        raise ValueError("Invalid sampling input directory")
    for field in staged.glob("*/*"):
        _record_upload(field, task_id)
    target.parent.mkdir(exist_ok=True)
    return staged.rename(target)


def _upload_filename(value: str | None) -> str:
    raw = (value or "").replace("\\", "/")
    filename = Path(raw).name
    if not filename or filename in {".", ".."} or "\x00" in filename:
        raise ValueError("Invalid upload filename")
    return filename


async def stage_field(recipe, field_name: str, files, directory: Path) -> list[str]:
    schema = recipe.sampling.get("input_schema") or []
    definition = next(
        (item for item in schema if isinstance(item, dict) and item.get("name") == field_name),
        None,
    )
    if definition is None:
        raise ValueError(f"sampling input is not supported by this model: {field_name}")
    if not definition.get("multiple") and len(files) != 1:
        raise ValueError(f"sampling input {field_name} accepts exactly one file")
    required_count = int(definition.get("count") or 0)
    if required_count and len(files) != required_count:
        raise ValueError(f"sampling input {field_name} requires exactly {required_count} files")
    input_type = str(definition.get("type") or "")
    allowed = config.MEDIA_EXTENSIONS.get(input_type)
    if not allowed:
        raise ValueError(f"unsupported sampling input type: {input_type}")
    directory.mkdir(parents=True, exist_ok=True)
    names = []
    for upload in files:
        filename = _upload_filename(upload.filename)
        if Path(filename).suffix.lower() not in allowed:
            raise ValueError(f"invalid {input_type} file: {filename}")
        target = directory / filename
        if target.exists():
            raise ValueError(f"duplicate upload filename: {filename}")
        with target.open("xb") as output:
            while chunk := await upload.read(1024 * 1024):
                output.write(chunk)
        names.append(filename)
    return names


async def stage_batch(parent: Path, recipe, samples, groups, files) -> Path:
    """Build one immutable version for all new files, leaving older run references valid."""
    batch = parent / uuid.uuid4().hex
    if not isinstance(samples, list) or not groups:
        raise ValueError("Missing sampling inputs")
    seen = set()
    offset = 0
    for group in groups:
        index, field = group.index, group.field
        if index >= len(samples) or not isinstance(samples[index], dict) or (index, field) in seen:
            raise ValueError("Invalid or duplicate sampling input")
        seen.add((index, field))
        sample = samples[index]
        inputs = sample.setdefault("inputs", {})
        if not isinstance(inputs, dict):
            raise ValueError("Invalid sampling inputs")
        end = offset + group.count
        if end > len(files):
            raise ValueError("Missing sampling files")
        directory = batch / str(index) / field
        names = await stage_field(recipe, field, files[offset:end], directory)
        relative = Path("sampling_inputs") / directory.relative_to(parent)
        inputs[field] = [(relative / name).as_posix() for name in names]
        offset = end
    if offset != len(files):
        raise ValueError("Unexpected sampling files")
    return batch
