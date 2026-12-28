from __future__ import annotations

import json
import logging
import re
import shutil
import sqlite3
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple

from ..core import config, db, settings
from ..sampling import inputs

_OWNER_FILE = ".diffsynth-task"
RUN_MARKER = ".diffsynth-run"
ACTIVE_RUN_STATUSES = db.ACTIVE_RUN_STATUSES


@dataclass
class TaskRunRecord:
    id: str
    task_id: str
    task_name: str
    status: str
    config_json: str
    command_json: str = ""
    output_path: str = ""
    log_path: str = ""
    os_pid: int | None = None
    returncode: int | None = None
    created_at: str = ""
    started_at: str | None = None
    finished_at: str | None = None
    sampling_status: str = "not_started"
    sampling_current: int = 0
    sampling_total: int = 0
    sampling_checkpoint: str = ""
    sampling_script: str = ""
    sampling_message: str = ""
    sampling_started_at: str | None = None
    sampling_finished_at: str | None = None
    dataset_root: Path | None = None

    @property
    def config(self) -> dict[str, Any]:
        return json.loads(self.config_json) if self.config_json else {}

    @property
    def command(self) -> list[str]:
        return json.loads(self.command_json) if self.command_json else []

    def to_dict(self) -> dict[str, Any]:
        result = vars(self).copy()
        result.pop("dataset_root")
        result["config"] = self.config
        result.pop("config_json")
        result.pop("command_json")
        return result


@dataclass
class TaskRecord:
    id: str
    name: str
    model_type: str
    dataset: str
    config_json: str
    task_dir: str
    created_at: str
    updated_at: str
    latest_run: TaskRunRecord | None = None

    @property
    def config(self) -> dict[str, Any]:
        return json.loads(self.config_json) if self.config_json else {}

    @property
    def status(self) -> str:
        return self.latest_run.status if self.latest_run else "created"

    @property
    def command(self) -> list[str]:
        return self.latest_run.command if self.latest_run else []

    @property
    def output_path(self) -> str:
        return self.latest_run.output_path if self.latest_run else ""

    @property
    def log_path(self) -> str:
        return self.latest_run.log_path if self.latest_run else ""

    @property
    def pid(self) -> int | None:
        return self.latest_run.os_pid if self.latest_run else None

    @property
    def returncode(self) -> int | None:
        return self.latest_run.returncode if self.latest_run else None

    @property
    def started_at(self) -> str | None:
        return self.latest_run.started_at if self.latest_run else None

    @property
    def finished_at(self) -> str | None:
        return self.latest_run.finished_at if self.latest_run else None

    def to_dict(self) -> dict[str, Any]:
        result = {
            "id": self.id,
            "name": self.name,
            "status": self.status,
            "model_type": self.model_type,
            "dataset": self.dataset,
            "config": self.config,
            "command": self.command,
            "output_path": self.output_path,
            "log_path": self.log_path,
            "pid": self.pid,
            "returncode": self.returncode,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "task_dir": self.task_dir,
            "latest_run_id": self.latest_run.id if self.latest_run else None,
            "latest_run": self.latest_run.to_dict() if self.latest_run else None,
        }
        return result


def timestamp_now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _safe_task_name(name: str) -> str:
    normalized = "".join(
        char if (char.isalnum() or char in "-_") else "_" for char in name.strip()
    ).strip("_")
    return (normalized or "task")[:80]


def _create_unique_dir(parent: Path, name: str, reserved=()) -> Path:
    parent.mkdir(parents=True, exist_ok=True)
    path = parent / name
    suffix = 2
    while True:
        if path not in reserved:
            try:
                path.mkdir()
                return path
            except FileExistsError:
                pass
        path = parent / f"{name}_{suffix}"
        suffix += 1


def _row_to_run(row) -> TaskRunRecord:
    return TaskRunRecord(
        id=row["id"], task_id=row["task_id"], task_name=row["task_name"],
        status=row["status"], config_json=row["config_json"],
        command_json=row["command_json"] or "", output_path=row["output_path"] or "",
        log_path=row["log_path"] or "", os_pid=row["os_pid"],
        returncode=row["returncode"], created_at=row["created_at"],
        started_at=row["started_at"], finished_at=row["finished_at"],
        sampling_status=row["sampling_status"] or "not_started",
        sampling_current=row["sampling_current"] or 0,
        sampling_total=row["sampling_total"] or 0,
        sampling_checkpoint=row["sampling_checkpoint"] or "",
        sampling_script=row["sampling_script"] or "",
        sampling_message=row["sampling_message"] or "",
        sampling_started_at=row["sampling_started_at"],
        sampling_finished_at=row["sampling_finished_at"],
        dataset_root=Path(row["dataset_root"]) if row["dataset_root"] else None,
    )


def _latest_run_with_conn(conn, task_id: str) -> TaskRunRecord | None:
    row = conn.execute(
        "SELECT * FROM task_runs WHERE task_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (task_id,),
    ).fetchone()
    return _row_to_run(row) if row else None


def _row_to_task(conn, row) -> TaskRecord:
    return TaskRecord(
        id=row["id"], name=row["name"], model_type=row["model_type"],
        dataset=row["dataset"] or "", config_json=row["config_json"],
        task_dir=row["task_dir"], created_at=row["created_at"],
        updated_at=row["updated_at"] or row["created_at"],
        latest_run=_latest_run_with_conn(conn, row["id"]),
    )


def _owns_directory(root: Path, task_id: str) -> bool:
    marker = root / _OWNER_FILE
    return marker.is_file() and not marker.is_symlink() and marker.read_bytes() == task_id.encode()


def create_task(name: str, model_type: str, dataset: str, config_data: dict[str, Any],
                *, staged_inputs: Path | None = None) -> TaskRecord:
    settings.apply_path_settings()
    task_id = uuid.uuid4().hex[:12]
    task_dir = None
    now = timestamp_now()
    try:
        with db.tasks_conn(write=True) as conn:
            reserved = {Path(row["task_dir"]) for row in conn.execute("SELECT task_dir FROM tasks")}
            task_dir = _create_unique_dir(config.OUTPUTS_ROOT, _safe_task_name(name), reserved)
            (task_dir / _OWNER_FILE).write_text(task_id, encoding="ascii")
            if staged_inputs:
                inputs.publish_batch(staged_inputs, task_dir, task_id)
            inputs.validate_files(task_dir, inputs.referenced_files(config_data))
            conn.execute(
                """
                INSERT INTO tasks (
                    id, name, model_type, dataset, config_json,
                    created_at, updated_at, task_dir, output_root
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (task_id, name, model_type, dataset, json.dumps(config_data, ensure_ascii=False),
                 now, now, str(task_dir), str(task_dir.parent)),
            )
    except Exception:
        if task_dir is not None:
            shutil.rmtree(task_dir, ignore_errors=True)
        raise
    return get_task(task_id)


def active_dataset_runs(dataset: str):
    with db.tasks_conn() as conn:
        rows = conn.execute(
            "SELECT t.id, t.name, t.dataset, r.os_pid, r.config_json, r.dataset_root FROM task_runs r "
            f"JOIN tasks t ON t.id=r.task_id WHERE r.{db.ACTIVE_RUN_SQL}"
        )
        return [
            row for row in rows
            if (not row["dataset_root"] or Path(row["dataset_root"]) == config.dataset_root())
            and json.loads(row["config_json"]).get("dataset", row["dataset"]) == dataset
        ]


def check_output_paths(directory: Path) -> None:
    """A dataset may contain outputs created before the save root was changed."""
    with db.tasks_conn() as conn:
        rows = conn.execute("SELECT name, task_dir FROM tasks")
        for row in rows:
            if Path(row["task_dir"]).resolve().is_relative_to(directory):
                raise ValueError(f"Dataset contains outputs of task '{row['name']}'. Move them before deleting.")
        for row in conn.execute("SELECT output_path FROM task_runs"):
            if Path(row["output_path"]).resolve().is_relative_to(directory):
                raise ValueError("Dataset contains a saved training run.")
    if any(p.resolve().is_relative_to(directory) for p in (config.OUTPUTS_ROOT, config.UI_DATA_ROOT)):
        raise ValueError("Dataset contains a WebUI data or output directory.")


def check_dataset_not_in_use(dataset: str) -> None:
    from .status import refresh_status

    for task in active_dataset_runs(dataset):
        if task["os_pid"] and refresh_status(task["id"]).status not in ACTIVE_RUN_STATUSES:
            continue
        raise ValueError(f"Task '{task['name']}' is using this dataset. Stop it before deleting or replacing files.")


class RunState(NamedTuple):
    id: str
    status: str
    os_pid: int | None


def active_runs() -> list[RunState]:
    with db.tasks_conn() as conn:
        rows = conn.execute(f"SELECT id, status, os_pid FROM task_runs WHERE {db.ACTIVE_RUN_SQL}")
        return [RunState(*row) for row in rows]


_LATEST_ID = """(SELECT r.rowid FROM task_runs r WHERE r.task_id=t.id
                  ORDER BY r.created_at DESC, r.rowid DESC LIMIT 1)"""


_TASK_FIELDS = "t.id, t.name, t.model_type, t.dataset, t.created_at, coalesce(r.status,'created') AS status"


def dashboard():
    """Fetch ten display rows and aggregate the whole history without loading configs."""
    source = f"FROM tasks t LEFT JOIN task_runs r ON r.rowid = {_LATEST_ID}"
    with db.tasks_conn() as conn:
        conn.execute("BEGIN")
        totals = dict(conn.execute("SELECT coalesce(r.status,'created'), count(*) " + source + " GROUP BY 1"))
        rows = conn.execute(
            f"SELECT {_TASK_FIELDS} {source} ORDER BY t.created_at DESC, t.rowid DESC LIMIT 10"
        )
        return {
            "active": sum(totals.get(status, 0) for status in ACTIVE_RUN_STATUSES),
            "waiting": totals.get("created", 0), "finished": totals.get("finished", 0),
            "recent": [dict(row) for row in rows],
        }


def task_page(status="all", page=1, page_size=-1):
    """Read counts and display fields in the same snapshot."""
    filters = {"all": "", "running": "WHERE a.id IS NOT NULL", "history": "WHERE a.id IS NULL"}
    # Use the one-active-run index for counts and filtering, even with long history.
    source = f"""FROM tasks t LEFT JOIN task_runs a
                ON a.task_id=t.id AND a.{db.ACTIVE_RUN_SQL}"""
    with db.tasks_conn() as conn:
        conn.execute("BEGIN")
        total, running = conn.execute("SELECT count(*), count(a.id) " + source).fetchone()
        counts = {"all": total, "running": running, "history": total - running}
        rows = conn.execute(
            f"SELECT {_TASK_FIELDS}, coalesce(json_extract(t.config_json, '$.gpu_index'), 0) AS gpu_index "
            f"{source} LEFT JOIN task_runs r ON r.rowid = {_LATEST_ID} {filters[status]} "
            "ORDER BY t.created_at DESC, t.rowid DESC LIMIT ? OFFSET ?",
            (page_size, (page - 1) * page_size),
        )
        return [dict(row) for row in rows], counts


class TaskNotFoundError(KeyError):
    pass


def _task_row(conn, task_id: str):
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if not row:
        raise TaskNotFoundError(f"task not found: {task_id}")
    return row


def get_task(task_id: str) -> TaskRecord:
    with db.tasks_conn() as conn:
        return _row_to_task(conn, _task_row(conn, task_id))


@contextmanager
def editable_task(task_id: str):
    """Serialize edits with run creation and deletion."""
    with db.tasks_conn(write=True) as conn:
        task = _row_to_task(conn, _task_row(conn, task_id))
        if task.status in ACTIVE_RUN_STATUSES:
            raise ActiveTaskError("A running task cannot be edited. Stop it first.")
        yield conn, task


def sampling_references(conn, task_id: str, cfg: dict) -> set[Path]:
    paths = inputs.referenced_files(cfg)
    for row in conn.execute("SELECT config_json FROM task_runs WHERE task_id = ?", (task_id,)):
        paths.update(inputs.referenced_files(json.loads(row["config_json"])))
    return paths


def _cleanup_inputs(old: TaskRecord, removed: set[Path]) -> None:
    # Recheck ownership and live references after commit under a fresh write lock.
    root = Path(old.task_dir)
    try:
        with db.tasks_conn(write=True) as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (old.id,)).fetchone()
            if not row or Path(row["task_dir"]) != root or root.parent != Path(row["output_root"]):
                return
            if _owns_directory(root, old.id):
                keep = sampling_references(conn, old.id, json.loads(row["config_json"]))
                inputs.remove_unused(root, old.id, removed - keep)
    except (OSError, sqlite3.Error, ValueError):
        logging.getLogger(__name__).warning("Could not clean sampling inputs for %s", old.id, exc_info=True)


def edit_task(task_id: str, name: str, model_type: str, dataset: str, config_data: dict[str, Any],
              *, staged_inputs: Path | None = None, expected_updated_at: str | None = None) -> TaskRecord:
    published = None
    try:
        with editable_task(task_id) as (conn, task):
            if expected_updated_at is not None and expected_updated_at != task.updated_at:
                raise ValueError("This task has changed. Reload the task before saving.")
            if name != task.name:
                raise ValueError("The task name cannot be changed after creation")
            if staged_inputs:
                published = inputs.publish_batch(staged_inputs, Path(task.task_dir), task_id)
            references = inputs.referenced_files(config_data)
            inputs.validate_files(Path(task.task_dir), references)
            removed = inputs.referenced_files(task.config) - references
            conn.execute(
                "UPDATE tasks SET model_type=?, dataset=?, config_json=?, updated_at=? WHERE id=?",
                (model_type, dataset, json.dumps(config_data, ensure_ascii=False),
                 datetime.now().isoformat(timespec="microseconds"), task_id),
            )
            saved = _row_to_task(conn, _task_row(conn, task_id))
    except Exception:
        if published:
            shutil.rmtree(published, ignore_errors=True)
        raise
    if removed:
        _cleanup_inputs(task, removed)
    return saved


def create_run(task_id: str) -> TaskRunRecord:
    run_id = uuid.uuid4().hex[:16]
    output_path = None
    try:
        with db.tasks_conn(write=True) as conn:
            task = _row_to_task(conn, _task_row(conn, task_id))
            if task.status in ACTIVE_RUN_STATUSES:
                raise ValueError("The task already has a preparing or running process")
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_path = _create_unique_dir(Path(task.task_dir), timestamp)
            (output_path / RUN_MARKER).write_text(run_id, encoding="ascii")
            now = timestamp_now()
            conn.execute(
                """
                INSERT INTO task_runs (
                    id, task_id, task_name, status, config_json, output_path, dataset_root, created_at
                ) VALUES (?, ?, ?, 'preparing', ?, ?, ?, ?)
                """,
                (run_id, task.id, task.name, task.config_json, str(output_path), str(config.dataset_root()), now),
            )
    except Exception:
        if output_path is not None:
            shutil.rmtree(output_path, ignore_errors=True)
        raise
    return get_run(run_id)


def launch_run(run_id: str, launch: Callable[[], int]) -> None:
    """Serialize cancellation with worker creation and publishing its PID."""
    with db.tasks_conn(write=True) as conn:
        row = conn.execute("SELECT status FROM task_runs WHERE id = ?", (run_id,)).fetchone()
        if row and row["status"] == "preparing":
            pid = launch()
            conn.execute(
                "UPDATE task_runs SET status='running', os_pid=?, started_at=? WHERE id=?",
                (pid, timestamp_now(), run_id),
            )


def stop_run(task_id: str, terminate: Callable[[TaskRunRecord], None]) -> TaskRecord:
    # A concurrent refresh must not turn an intentional stop into a worker failure.
    with db.tasks_conn(write=True) as conn:
        row = _task_row(conn, task_id)
        run = _latest_run_with_conn(conn, task_id)
        if run and run.status in ACTIVE_RUN_STATUSES:
            if run.os_pid:
                terminate(run)
            now = timestamp_now()
            conn.execute(
                "UPDATE task_runs SET status='stopped', finished_at=? WHERE id=?", (now, run.id),
            )
            if run.status == "sampling":
                conn.execute(
                    "UPDATE task_runs SET sampling_status='stopped', sampling_message=?, "
                    "sampling_finished_at=? WHERE id=?",
                    ("Sampling was stopped by the user.", now, run.id),
                )
        return _row_to_task(conn, row)


def get_run(run_id: str) -> TaskRunRecord:
    with db.tasks_conn() as conn:
        row = conn.execute("SELECT * FROM task_runs WHERE id = ?", (run_id,)).fetchone()
    if not row:
        raise KeyError(f"run not found: {run_id}")
    return _row_to_run(row)


def update_run(run_id: str, *, expected: str | None = None, **fields: Any) -> bool:
    allowed = {
        "status", "command_json", "log_path", "os_pid", "returncode",
        "started_at", "finished_at",
        "sampling_status",
        "sampling_current", "sampling_total", "sampling_checkpoint",
        "sampling_script", "sampling_message", "sampling_started_at",
        "sampling_finished_at",
    }
    invalid = set(fields) - allowed
    if invalid:
        raise ValueError(f"invalid run fields: {sorted(invalid)}")
    if not fields:
        return False
    columns = ", ".join(f"{key} = ?" for key in fields)
    with db.tasks_conn() as conn:
        sql = f"UPDATE task_runs SET {columns} WHERE id = ?"
        params = [*fields.values(), run_id]
        if expected is not None:
            sql += " AND status = ?"
            params.append(expected)
        return conn.execute(sql, params).rowcount == 1


class ActiveTaskError(ValueError):
    pass


class UnverifiedTaskDirectory(ValueError):
    pass


def _check_contents(root: Path, task_id: str, runs: dict[Path, str]) -> None:
    for child in root.iterdir():
        if child.name == _OWNER_FILE:
            continue
        if child.name == "sampling_inputs":
            inputs.check_directory(child, task_id)
            continue
        if child in runs and child.is_dir() and not child.is_symlink():
            marker = child / RUN_MARKER
            if marker.is_file() and not marker.is_symlink() and marker.read_bytes() == runs[child].encode():
                continue
        raise ValueError(f"Cannot verify ownership of {child}. Move it before deleting this task.")


def delete_task(task_id: str) -> None:
    with db.tasks_conn(write=True) as conn:
        row = _task_row(conn, task_id)
        path = Path(row["task_dir"])
        root = path.resolve()
        name = _safe_task_name(row["name"])
        valid_name = re.fullmatch(rf"{re.escape(name)}(?:_(?:[2-9]|[1-9][0-9]+))?", root.name)
        runs = {}
        for run in conn.execute("SELECT id, status, output_path FROM task_runs WHERE task_id = ?", (task_id,)):
            if run["status"] in ACTIVE_RUN_STATUSES:
                raise ActiveTaskError("A running task cannot be deleted. Stop it first.")
            target = Path(run["output_path"]).resolve()
            runs[target] = run["id"]
            if target.parent != root:
                raise ValueError(f"run output is outside the task directory: {target}")

        output_root = Path(row["output_root"])
        model_path = settings.get_all()["DIFFSYNTH_MODEL_BASE_PATH"] or "DiffSynth-Studio/models"
        protected = (config.OUTPUTS_ROOT, config.DATASETS_ROOT, config.UI_DATA_ROOT,
                     config.resolve_webui_path(model_path), config.DIFFSYNTH_STUDIO_ROOT)
        if (
            path.is_symlink() or root.parent != output_root
            or any(p.resolve().is_relative_to(root) for p in protected)
        ):
            raise ValueError(f"invalid task output directory: {root}")
        others = conn.execute("SELECT task_dir FROM tasks WHERE id != ?", (task_id,))
        if any(Path(other["task_dir"]).resolve().is_relative_to(root) for other in others):
            raise ValueError(f"task output directory is shared: {root}")
        if root.exists():
            if not valid_name or not _owns_directory(root, task_id):
                raise UnverifiedTaskDirectory(f"Cannot verify ownership of {root}.")
            _check_contents(root, task_id, runs)
            shutil.rmtree(root)
        _delete_records(conn, task_id)


def _delete_records(conn, task_id: str) -> None:
    conn.execute("DELETE FROM task_runs WHERE task_id = ?", (task_id,))
    conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))


def delete_task_records(task_id: str) -> None:
    """Remove only the database history, leaving the task directory intact."""
    with editable_task(task_id) as (conn, _):
        _delete_records(conn, task_id)
