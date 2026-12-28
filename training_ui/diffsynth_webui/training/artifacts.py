from __future__ import annotations

import csv
import math
import re
from functools import lru_cache
from pathlib import Path

from ..core import config
from ..sampling.schema import sample_stem, sampling_requests
from . import tasks as task_core

_CKPT_EXTS = {".safetensors", ".pt", ".pth", ".bin"}
_WEIGHT_EXTS = _CKPT_EXTS | {".ckpt", ".onnx", ".gguf", ".pkl", ".pickle"}
_TEXT_EXTS = {
    ".txt", ".log", ".json", ".jsonl", ".csv", ".tsv", ".yaml", ".yml", ".md",
    ".py", ".sh", ".toml", ".ini", ".cfg", ".xml", ".html", ".htm",
}


def preview_kind(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in _WEIGHT_EXTS:
        return "download"
    if ext in _TEXT_EXTS:
        return "text"
    return {".gif": "image", ".aac": "audio", ".pdf": "pdf"}.get(ext) or config.media_type(path) or "other"


def _output_dir(task: task_core.TaskRecord) -> Path:
    if not task.output_path:
        raise FileNotFoundError("task has no output_path yet")
    p = Path(task.output_path)
    if not p.exists():
        raise FileNotFoundError(f"output dir not exist: {p}")
    return p


def _samples(task, files):
    if not task.latest_run:
        return []
    requests = sampling_requests(task.latest_run.config)
    prompts = {sample_stem(i): sample["prompt"] for i, sample in enumerate(requests, 1)}
    samples = []
    for file in files:
        path = Path(file["rel_path"])
        if path.parts[0] != "final_samples":
            continue
        kind = file["preview"]
        if kind in {"image", "video", "audio"}:
            prompt = prompts.get(path.stem)
            if prompt is None and not re.fullmatch(r"sample_[0-9]+", path.stem):
                prompt = prompts.get(sample_stem(len(samples) + 1))
            samples.append({
                "name": file["name"], "rel_path": file["rel_path"], "mtime": file["mtime"],
                "kind": kind, "prompt": prompt,
            })
    return samples


def _files(task):
    if not task.output_path:
        return []
    root = Path(task.output_path)
    results = []
    for path in sorted(root.rglob("*")):
        if path.name == task_core.RUN_MARKER:
            continue
        try:
            if not path.is_file():
                continue
            stat = path.stat()
        except FileNotFoundError:
            continue  # A temporary output disappeared while the worker was writing.
        results.append({
            "name": path.name, "rel_path": str(path.relative_to(root)),
            "size": stat.st_size, "mtime": stat.st_mtime,
        })
    return results


def overview(task: task_core.TaskRecord):
    """One run snapshot and one directory traversal for the entire detail view."""
    files = _files(task)
    for file in files:
        path = Path(file["name"])
        file["preview"] = preview_kind(path)
        file["checkpoint"] = path.suffix.lower() in _CKPT_EXTS
    return {"task": task.to_dict(), "files": files, "samples": _samples(task, files), "series": _loss(task)}


def read_artifact(task_id: str, rel_path: str) -> Path:
    d = _output_dir(task_core.get_task(task_id))
    p = (d / rel_path).resolve()
    try:
        p.relative_to(d.resolve())
    except ValueError:
        raise PermissionError("path escapes task output dir")
    if not p.is_file():
        raise FileNotFoundError(str(p))
    return p


def _loss(task):
    if not task.output_path:
        return []
    path = Path(task.output_path) / "loss.csv"
    try:
        stat = path.stat()
        return _read_series(path, stat.st_mtime_ns, stat.st_size)
    except (OSError, csv.Error, UnicodeError):
        return []


@lru_cache(maxsize=8)
def _read_series(path: Path, mtime_ns: int, size: int):
    # The stat fields invalidate the cache when the trainer appends more points.
    series = []
    with path.open("r", encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            if row.get("key") != "loss":
                continue
            try:
                step = int(float(row["step"]))
                loss = float(row["value"])
                if math.isfinite(loss):
                    series.append({"step": step, "loss": loss})
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
    return series


def read_log(task_id: str) -> str:
    task = task_core.get_task(task_id)
    run = task.latest_run
    if not run or not run.log_path or not Path(run.log_path).is_file():
        return "No logs"
    return Path(run.log_path).read_text(encoding="utf-8", errors="replace")
