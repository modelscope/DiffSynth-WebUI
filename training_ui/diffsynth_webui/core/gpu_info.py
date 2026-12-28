from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any


def _run(cmd: list[str], timeout: float = 3.0) -> str:
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""
    return result.stdout if result.returncode == 0 else ""


def _optional_int(value: str) -> int | None:
    try:
        return int(value)
    except ValueError:
        return None


def _nvidia_gpus() -> list[dict[str, Any]]:
    if not shutil.which("nvidia-smi"):
        return []
    query = "index,uuid,name,memory.total,memory.used,memory.free,utilization.gpu,temperature.gpu"
    output = _run(["nvidia-smi", f"--query-gpu={query}", "--format=csv,noheader,nounits"])
    gpus: list[dict[str, Any]] = []
    for line in output.strip().splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 8:
            continue
        try:
            gpus.append({
                "index": int(parts[0]),
                "uuid": parts[1],
                "name": parts[2],
                "memory_total_mb": int(parts[3]),
                "memory_used_mb": int(parts[4]),
                "memory_free_mb": int(parts[5]),
                "utilization": _optional_int(parts[6]),
                "temperature": _optional_int(parts[7]),
            })
        except ValueError:
            continue
    return gpus


def _visible_devices() -> list[str] | None:
    value = os.environ.get("CUDA_VISIBLE_DEVICES")
    if value is None:
        return None
    devices = []
    for item in value.split(","):
        token = item.strip()
        if not token or token == "-1":
            break
        devices.append(token)
    return devices


def resolve_gpu_device(index: int) -> str:
    devices = _visible_devices()
    if index < 0 or (devices is not None and index >= len(devices)):
        raise ValueError(f"GPU {index} is outside CUDA_VISIBLE_DEVICES")
    return str(index) if devices is None else devices[index]


def _nvidia_gpu_by_token(token: str, nvidia_gpus: list[dict[str, Any]]) -> dict[str, Any] | None:
    for gpu in nvidia_gpus:
        if token.isdigit() and gpu["index"] == int(token):
            return gpu
        if token.startswith("GPU-") and gpu["uuid"].startswith(token):
            return gpu
    return None


def get_gpus() -> list[dict[str, Any]]:
    nvidia_gpus = _nvidia_gpus()
    devices = _visible_devices()
    if devices is not None:
        visible = []
        for index, token in enumerate(devices):
            gpu = _nvidia_gpu_by_token(token, nvidia_gpus)
            if gpu is not None:
                visible.append({**gpu, "index": index})
        nvidia_gpus = visible
    # ROCm exposes AMD devices through PyTorch's CUDA-compatible API.
    try:
        import torch
        if torch.cuda.is_available():
            result: list[dict[str, Any]] = []
            for index in range(torch.cuda.device_count()):
                props = torch.cuda.get_device_properties(index)
                telemetry = next((gpu for gpu in nvidia_gpus if gpu["index"] == index), None)
                try:
                    free, total = torch.cuda.mem_get_info(index)
                    total_mb = int(total / (1024 ** 2))
                    free_mb = int(free / (1024 ** 2))
                    used_mb = max(0, total_mb - free_mb)
                except (RuntimeError, NotImplementedError):
                    total_mb = int(props.total_memory / (1024 ** 2))
                    free_mb = used_mb = 0
                result.append({
                    "index": index,
                    "name": str(props.name),
                    "memory_total_mb": total_mb,
                    "memory_used_mb": used_mb,
                    "memory_free_mb": free_mb,
                    "utilization": telemetry["utilization"] if telemetry else None,
                    "temperature": telemetry["temperature"] if telemetry else None,
                })
            return result
    except (ImportError, RuntimeError):
        pass

    # Keep detailed NVIDIA telemetry as a fallback when PyTorch is unavailable.
    return [{key: value for key, value in gpu.items() if key != "uuid"} for gpu in nvidia_gpus]
