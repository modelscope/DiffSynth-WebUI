from __future__ import annotations

import argparse
import os
import subprocess
import traceback

from ..core import config
from ..sampling.schema import sampling_requests
from ..sampling.worker import run_sampling
from . import recipes, tasks


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    run = tasks.get_run(args.run_id)

    # The parent publishes status and PID in one transaction before DB initialization here.
    if run.status != "running" or run.os_pid != os.getpid():
        return 1
    try:
        returncode = subprocess.call(run.command, cwd=str(config.DIFFSYNTH_STUDIO_ROOT))
    except OSError:
        traceback.print_exc()
        returncode = 1
    if returncode != 0:
        tasks.update_run(
            run.id,
            expected="running",
            status="failed",
            returncode=returncode,
            finished_at=tasks.timestamp_now(),
        )
        return returncode

    cfg = run.config
    recipe = recipes.get_recipe(cfg["model_type"])
    sampling_available = bool(recipe.sampling.get("pipeline"))
    sample_total = len(sampling_requests(cfg)) if sampling_available else 0
    if not sample_total:
        tasks.update_run(
            run.id,
            expected="running",
            status="finished",
            returncode=0,
            sampling_status="skipped",
            sampling_current=0,
            sampling_total=0,
            sampling_message=(
                "No sampling requests configured."
                if sampling_available
                else "Sampling is not available for this model."
            ),
            finished_at=tasks.timestamp_now(),
        )
        return 0
    if not tasks.update_run(
        run.id,
        expected="running",
        status="sampling",
        returncode=0,
        sampling_status="queued",
        sampling_current=0,
        sampling_total=sample_total,
    ):
        return 0
    try:
        run_sampling(run.id)
    except Exception as exc:
        print("\n===== Sampling worker error =====", flush=True)
        traceback.print_exc()
        tasks.update_run(
            run.id,
            expected="sampling",
            sampling_status="failed",
            sampling_message=f"Sampling process error: {exc}",
            sampling_finished_at=tasks.timestamp_now(),
        )
    tasks.update_run(run.id, expected="sampling", status="finished", returncode=0, finished_at=tasks.timestamp_now())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
