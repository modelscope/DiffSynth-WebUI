from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


def sampling_requests(config_data: dict[str, Any]) -> list[dict[str, Any]]:
    requests = []
    for value in config_data.get("samples") or []:
        if isinstance(value, dict) and (prompt := str(value.get("prompt") or "").strip()):
            requests.append({**value, "prompt": prompt})
    return requests


def sample_stem(index: int) -> str:
    return f"sample_{index:03d}"


@dataclass(frozen=True)
class SampleRequest:
    prompt: str
    inputs: dict[str, Any]
    output: str

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SampleRequest:
        prompt = str(data.get("prompt") or "").strip()
        output = str(data.get("output") or "").strip()
        inputs = data.get("inputs") or {}
        if not prompt:
            raise ValueError("sampling prompt cannot be empty")
        if not output:
            raise ValueError("sampling output cannot be empty")
        if not isinstance(inputs, dict):
            raise ValueError("sampling inputs must be a JSON object")
        return cls(prompt=prompt, inputs=dict(inputs), output=output)


@dataclass(frozen=True)
class SamplingConfig:
    run_id: str
    model_type: str
    pipeline: dict[str, Any]
    input_schema: list[dict[str, Any]]
    checkpoint: str
    output_dir: str
    samples: list[SampleRequest]
    extra_model_config_file: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SamplingConfig:
        required = ("run_id", "model_type", "checkpoint", "output_dir")
        values = {key: str(data.get(key) or "").strip() for key in required}
        missing = [key for key, value in values.items() if not value]
        if missing:
            raise ValueError(f"sampling config missing fields: {', '.join(missing)}")
        raw_samples = data.get("samples")
        if not isinstance(raw_samples, list) or not raw_samples:
            raise ValueError("sampling config must contain at least one sample")
        if not all(isinstance(item, dict) for item in raw_samples):
            raise ValueError("each sampling sample must be a JSON object")
        pipeline = data.get("pipeline")
        if not isinstance(pipeline, dict) or not pipeline.get("module") or not pipeline.get("class"):
            raise ValueError("sampling config is missing a direct pipeline specification")
        input_schema = data.get("input_schema") or []
        if not isinstance(input_schema, list):
            raise ValueError("sampling input_schema must be a JSON array")
        return cls(
            **values, pipeline=dict(pipeline), input_schema=list(input_schema),
            samples=[SampleRequest.from_dict(item) for item in raw_samples],
            extra_model_config_file=data.get("extra_model_config_file"),
        )

    @classmethod
    def load(cls, path: Path) -> SamplingConfig:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("sampling config root must be a JSON object")
        return cls.from_dict(data)

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f"{path.name}.tmp.{os.getpid()}")
        payload = asdict(self)
        if self.extra_model_config_file is None:
            payload.pop("extra_model_config_file")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary, path)
