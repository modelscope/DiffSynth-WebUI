from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import psutil

from ..core import config, gpu_info, settings
from ..datasets import training as dataset_training
from . import recipes, status, tasks
from .commands import build_command

_TRAINING_CONFIG_FILE = "training_config.json"


def _subprocess_env() -> dict[str, str]:
    env = settings.build_env()
    project_root = str(config.DIFFSYNTH_STUDIO_ROOT.resolve())
    training_ui_root = str(config.TRAINING_UI_ROOT.resolve())
    existing = env.get("PYTHONPATH", "")
    entries = [item for item in existing.split(os.pathsep) if item]
    preferred = {project_root, training_ui_root}
    entries = [item for item in entries if str(Path(item).resolve()) not in preferred]
    env["PYTHONPATH"] = os.pathsep.join([project_root, training_ui_root, *entries])
    env.setdefault("PYTHONUNBUFFERED", "1")
    return env


def prepare_run(run_id: str) -> tasks.TaskRunRecord:
    run = tasks.get_run(run_id)
    cfg = dict(run.config)
    cfg.setdefault("task_name", run.task_name)
    recipe = recipes.get_recipe(cfg["model_type"])
    output_path = Path(run.output_path)
    with config.dataset_scope(run.dataset_root):
        snapshot = dataset_training.snapshot(cfg, output_path)
        argv, resolved_output, log_path = build_command(cfg, output_path, snapshot=snapshot)
    default_config_path = recipes.get_default_config_path(recipe.name)
    payload = {
        "task_id": run.task_id,
        "run_id": run.id,
        "task_name": run.task_name,
        "model_type": recipe.name,
        "model_default_config": str(default_config_path.relative_to(config.TRAINING_UI_ROOT)),
        "model_default_snapshot": json.loads(default_config_path.read_text(encoding="utf-8")),
        "user_config": cfg,
        "resolved": {
            "output_path": resolved_output,
            "log_path": log_path,
            "command": argv,
        },
        "prepared_at": tasks.timestamp_now(),
    }
    config_path = output_path / _TRAINING_CONFIG_FILE
    temp_path = output_path / f".{_TRAINING_CONFIG_FILE}.tmp"
    temp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(temp_path, config_path)
    tasks.update_run(
        run.id,
        expected="preparing",
        command_json=json.dumps(argv, ensure_ascii=False),
        log_path=log_path,
    )
    return tasks.get_run(run.id)


def start_task(task_id: str) -> tasks.TaskRecord:
    task = tasks.get_task(task_id)
    if task.latest_run and task.latest_run.status in tasks.ACTIVE_RUN_STATUSES:
        return task
    run = tasks.create_run(task_id)
    try:
        run = prepare_run(run.id)
        if run.status != "preparing":
            return tasks.get_task(task_id)
        env = _subprocess_env()
        if run.dataset_root:
            env["DIFFSYNTH_DATASETS_ROOT"] = str(run.dataset_root)
        env["CUDA_VISIBLE_DEVICES"] = gpu_info.resolve_gpu_device(run.config.get("gpu_index", 0))

        def launch() -> int:
            with open(run.log_path, "a", buffering=1, encoding="utf-8") as logf:
                logf.write(f"\n===== [{tasks.timestamp_now()}] Training Started =====\n")
                proc = subprocess.Popen(
                    [sys.executable, "-m", "diffsynth_webui.training.worker", "--run-id", run.id],
                    cwd=str(config.DIFFSYNTH_STUDIO_ROOT),
                    env=env,
                    stdout=logf,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            status.watch(run.id, proc)
            return proc.pid

        tasks.launch_run(run.id, launch)
    except Exception:
        tasks.update_run(run.id, expected="preparing", status="failed", finished_at=tasks.timestamp_now())
        raise
    return tasks.get_task(task_id)


def is_alive(pid: int | None, run_id: str | None = None) -> bool:
    if not pid:
        return False
    try:
        if run_id is not None:
            return worker_process(pid, run_id) is not None
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def worker_process(pid: int | None, run_id: str) -> psutil.Process | None:
    if not pid:
        return None
    try:
        process = psutil.Process(pid)
        args = process.cmdline()
        if args[-4:] == ["-m", "diffsynth_webui.training.worker", "--run-id", run_id]:
            return process
    except psutil.NoSuchProcess:
        pass
    return None


def _terminate_worker(run: tasks.TaskRunRecord) -> None:
    try:
        worker = worker_process(run.os_pid, run.id)
        if worker is None:
            return
        children = worker.children(recursive=True)
        if os.name == "posix":
            # Each worker starts a new session. Never signal a group borrowed from another PID.
            if os.getpgid(worker.pid) != worker.pid or not worker.is_running():
                raise ValueError("Cannot verify the training process group")
            os.killpg(worker.pid, signal.SIGTERM)
        else:
            worker.terminate()
            for child in children:
                try:
                    child.terminate()
                except psutil.NoSuchProcess:
                    pass
    except (psutil.NoSuchProcess, ProcessLookupError):
        return
    # Process handles check creation time before killing, including after PID reuse.
    _, remaining = psutil.wait_procs([worker, *children], timeout=5)
    for process in remaining:
        try:
            process.kill()
        except psutil.NoSuchProcess:
            pass


def stop_task(task_id: str) -> tasks.TaskRecord:
    try:
        return tasks.stop_run(task_id, _terminate_worker)
    except psutil.AccessDenied as exc:
        raise ValueError("Cannot verify or stop the training worker. Check process permissions.") from exc
