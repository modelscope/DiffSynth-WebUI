"""Reap local workers once and reconcile detached workers after a server restart."""

from subprocess import Popen
from threading import Thread

import psutil

from . import tasks

_watched: set[str] = set()


def _record_exit(run_id: str, code: int | None) -> None:
    # Normal workers commit their own final status. Only repair an unfinished run.
    now = tasks.timestamp_now()
    state = "unknown" if code is None else ("finished" if code == 0 else "failed")
    if tasks.update_run(run_id, expected="running", status=state, returncode=code, finished_at=now):
        return
    # The training return code has already been recorded before the sampling stage.
    tasks.update_run(
        run_id, expected="sampling", status="finished", finished_at=now,
        sampling_status="failed", sampling_finished_at=now,
        sampling_message="The sampling supervisor exited unexpectedly.",
    )


def watch(run_id: str, process: Popen) -> None:
    def wait():
        try:
            code = process.wait()
            _record_exit(run_id, 128 - code if code < 0 else code)
        finally:
            _watched.discard(run_id)

    _watched.add(run_id)
    Thread(target=wait, daemon=True, name=f"worker-{run_id}").start()


def is_alive(run: tasks.TaskRunRecord | tasks.RunState) -> bool:
    from . import runner

    try:
        return runner.is_alive(run.os_pid, run.id)
    except psutil.AccessDenied:
        # An inaccessible worker may still be using its dataset.
        return True


def reconcile(run: tasks.TaskRunRecord | tasks.RunState) -> bool:
    if run.status not in ("running", "sampling") or run.id in _watched or is_alive(run):
        return False
    _record_exit(run.id, None)
    return True


def refresh_status(task_id: str) -> tasks.TaskRecord:
    task = tasks.get_task(task_id)
    if task.latest_run and reconcile(task.latest_run):
        return tasks.get_task(task_id)
    return task
