from __future__ import annotations

import json
import shutil
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config, db, settings


ACTIVE_RUN_STATUSES = ("preparing", "running", "sampling")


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
    os_pid: Optional[int] = None
    returncode: Optional[int] = None
    created_at: str = ""
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    sampling_status: str = "not_started"
    sampling_current: int = 0
    sampling_total: int = 0
    sampling_checkpoint: str = ""
    sampling_script: str = ""
    sampling_message: str = ""
    sampling_started_at: Optional[str] = None
    sampling_finished_at: Optional[str] = None

    @property
    def config(self) -> Dict[str, Any]:
        return json.loads(self.config_json) if self.config_json else {}

    @property
    def command(self) -> List[str]:
        return json.loads(self.command_json) if self.command_json else []

    def to_dict(self) -> Dict[str, Any]:
        result = asdict(self)
        result["config"] = self.config
        result["command"] = self.command
        result["pid"] = self.os_pid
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
    latest_run: Optional[TaskRunRecord] = None

    @property
    def config(self) -> Dict[str, Any]:
        return json.loads(self.config_json) if self.config_json else {}

    @property
    def status(self) -> str:
        return self.latest_run.status if self.latest_run else "created"

    @property
    def command(self) -> List[str]:
        return self.latest_run.command if self.latest_run else []

    @property
    def output_path(self) -> str:
        return self.latest_run.output_path if self.latest_run else ""

    @property
    def log_path(self) -> str:
        return self.latest_run.log_path if self.latest_run else ""

    @property
    def pid(self) -> Optional[int]:
        return self.latest_run.os_pid if self.latest_run else None

    @property
    def returncode(self) -> Optional[int]:
        return self.latest_run.returncode if self.latest_run else None

    @property
    def started_at(self) -> Optional[str]:
        return self.latest_run.started_at if self.latest_run else None

    @property
    def finished_at(self) -> Optional[str]:
        return self.latest_run.finished_at if self.latest_run else None

    def to_dict(self) -> Dict[str, Any]:
        result = {
            "id": self.id,
            "name": self.name,
            "status": self.status,
            "model_type": self.model_type,
            "dataset": self.dataset,
            "config_json": self.config_json,
            "config": self.config,
            "command_json": self.latest_run.command_json if self.latest_run else "",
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


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _safe_task_name(name: str) -> str:
    normalized = "".join(
        char if (char.isalnum() or char in "-_") else "_" for char in name.strip()
    ).strip("_")
    return (normalized or "task")[:80]


def _create_unique_dir(parent: Path, name: str) -> Path:
    parent.mkdir(parents=True, exist_ok=True)
    path = parent / name
    suffix = 2
    while True:
        try:
            path.mkdir()
            return path
        except FileExistsError:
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
    )


def _latest_run_with_conn(conn, task_id: str) -> Optional[TaskRunRecord]:
    row = conn.execute(
        "SELECT * FROM task_runs WHERE task_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (task_id,),
    ).fetchone()
    return _row_to_run(row) if row else None


def _row_to_task(conn, row) -> TaskRecord:
    task_dir = row["task_dir"] or str(
        config.OUTPUTS_ROOT / f"{row['id']}_{_safe_task_name(row['name'])}"
    )
    return TaskRecord(
        id=row["id"], name=row["name"], model_type=row["model_type"],
        dataset=row["dataset"] or "", config_json=row["config_json"],
        task_dir=task_dir, created_at=row["created_at"],
        updated_at=row["updated_at"] or row["created_at"],
        latest_run=_latest_run_with_conn(conn, row["id"]),
    )


def create_task(name: str, model_type: str, dataset: str, config_data: Dict[str, Any]) -> TaskRecord:
    settings.apply_path_settings()
    task_id = uuid.uuid4().hex[:12]
    task_dir = _create_unique_dir(config.OUTPUTS_ROOT, _safe_task_name(name))
    now = _now()
    try:
        with db.tasks_conn() as conn:
            conn.execute(
                """
                INSERT INTO tasks (
                    id, name, model_type, dataset, config_json,
                    created_at, updated_at, task_dir
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (task_id, name, model_type, dataset, json.dumps(config_data, ensure_ascii=False), now, now, str(task_dir)),
            )
    except Exception:
        shutil.rmtree(task_dir, ignore_errors=True)
        raise
    return get_task(task_id)


def list_tasks() -> List[TaskRecord]:
    with db.tasks_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM tasks ORDER BY created_at DESC, rowid DESC"
        ).fetchall()
        return [_row_to_task(conn, row) for row in rows]


def get_task(task_id: str) -> TaskRecord:
    with db.tasks_conn() as conn:
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if not row:
            raise KeyError(f"task not found: {task_id}")
        return _row_to_task(conn, row)


def update_task(task_id: str, **fields: Any) -> None:
    allowed = {"model_type", "dataset", "config_json", "updated_at", "task_dir"}
    if not fields or not set(fields).issubset(allowed):
        invalid = set(fields) - allowed
        if invalid:
            raise ValueError(f"run fields cannot be stored on tasks: {sorted(invalid)}")
        return
    columns = ", ".join(f"{key} = ?" for key in fields)
    with db.tasks_conn() as conn:
        conn.execute(f"UPDATE tasks SET {columns} WHERE id = ?", [*fields.values(), task_id])


def edit_task(task_id: str, name: str, model_type: str, dataset: str, config_data: Dict[str, Any]) -> TaskRecord:
    task = get_task(task_id)
    if name != task.name:
        raise ValueError("The task name cannot be changed after creation")
    if task.latest_run and task.latest_run.status in ACTIVE_RUN_STATUSES:
        raise ValueError("A running task cannot be edited. Stop it first.")
    update_task(
        task_id, model_type=model_type, dataset=dataset,
        config_json=json.dumps(config_data, ensure_ascii=False), updated_at=_now(),
    )
    return get_task(task_id)


def create_run(task_id: str) -> TaskRunRecord:
    task = get_task(task_id)
    if task.latest_run and task.latest_run.status in ACTIVE_RUN_STATUSES:
        raise ValueError("The task already has a preparing or running process")
    run_id = uuid.uuid4().hex[:16]
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output_path = _create_unique_dir(Path(task.task_dir), timestamp)
    now = _now()
    try:
        with db.tasks_conn() as conn:
            conn.execute(
                """
                INSERT INTO task_runs (
                    id, task_id, task_name, status, config_json, output_path, created_at
                ) VALUES (?, ?, ?, 'preparing', ?, ?, ?)
                """,
                (run_id, task.id, task.name, task.config_json, str(output_path), now),
            )
    except Exception:
        shutil.rmtree(output_path, ignore_errors=True)
        raise
    return get_run(run_id)


def get_run(run_id: str) -> TaskRunRecord:
    with db.tasks_conn() as conn:
        row = conn.execute("SELECT * FROM task_runs WHERE id = ?", (run_id,)).fetchone()
    if not row:
        raise KeyError(f"run not found: {run_id}")
    return _row_to_run(row)


def latest_run(task_id: str) -> Optional[TaskRunRecord]:
    with db.tasks_conn() as conn:
        return _latest_run_with_conn(conn, task_id)


def list_runs(task_id: str) -> List[TaskRunRecord]:
    with db.tasks_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM task_runs WHERE task_id = ? ORDER BY created_at DESC, rowid DESC",
            (task_id,),
        ).fetchall()
    return [_row_to_run(row) for row in rows]


def update_run(run_id: str, **fields: Any) -> None:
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
        return
    columns = ", ".join(f"{key} = ?" for key in fields)
    with db.tasks_conn() as conn:
        conn.execute(f"UPDATE task_runs SET {columns} WHERE id = ?", [*fields.values(), run_id])


def delete_task_records(task_id: str) -> None:
    with db.tasks_conn() as conn:
        conn.execute("DELETE FROM task_runs WHERE task_id = ?", (task_id,))
        conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
