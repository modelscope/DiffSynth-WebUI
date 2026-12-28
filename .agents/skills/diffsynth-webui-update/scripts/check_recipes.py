"""Check WebUI recipe discovery, dataset projection and command generation offline."""

import argparse
import json
import os
import shlex
import subprocess
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path


LORA_SCRIPTS = "examples/*/model_training/lora/*.sh"
# Deferred until the separate training workflows have dedicated WebUI support.
DEFERRED_SCRIPTS = {"examples/minimax_h3/model_training/lora/MiniMax-H3-Diffutoon-2.sh"}


def coverage(studio, recipes, base):
    sources = {}
    for recipe in recipes:
        sources.setdefault(recipe.source_script, []).append(recipe.name)
    if base:
        diff = subprocess.check_output([
            "git", "-C", str(studio), "diff", "--name-status", "-z", "--no-renames",
            "--end-of-options", base, "HEAD", "--", f":(glob){LORA_SCRIPTS}",
        ]).decode().split("\0")
        for status, path in zip(diff[::2], diff[1::2]):
            if path not in DEFERRED_SCRIPTS:
                print("CHANGE", status, path, "->", ", ".join(sources.get(path, [])) or "review")
    for path in sorted(studio.glob(LORA_SCRIPTS)):
        if path.is_file():
            relative = path.relative_to(studio).as_posix()
            if relative not in sources and relative not in DEFERRED_SCRIPTS:
                print("No direct source_script match (review):", relative)


def check_frontend(root, layouts):
    from diffsynth_webui.datasets import schema, validation
    from diffsynth_webui.training import recipes

    result = subprocess.run(
        ["node", str(Path(__file__).with_name("check_frontend.cjs")), str(root / "frontend")],
        input=json.dumps(layouts), text=True, stdout=subprocess.PIPE, check=True,
    )
    data = json.loads(result.stdout)
    families = set()
    errors = 0
    for layout, examples in zip(layouts, data["examples"], strict=True):
        model = layout["model"]
        families.add(recipes.get_recipe(model).family)
        fields = schema.input_fields(layout)
        for mode, row in zip(("JSONL", "Folder"), examples, strict=True):
            try:
                if set(row) != {field["name"] for field in fields}:
                    raise ValueError("example fields differ from user inputs")
                for field in fields:
                    validation.validate_value(field, row[field["name"]], 1)
                issues = validation.row_issues(row, fields, validation.required_fields(fields, [row]))
                if issues:
                    raise ValueError(", ".join(issues))
            except ValueError as error:
                print(f"ERROR {model} / {layout['template']} / {mode}: {error}")
                errors += 1
    for family in sorted(families):
        label = data["families"].get(family)
        print("Family:", family, "->", label or "review MODEL_FAMILY_LABELS")
    return errors


def sample(fields, directory):
    row = {}
    for field in fields:
        name, kind = field["name"], field["type"]
        if kind in ("text", "number", "json"):
            row[name] = {"text": "test", "number": 1, "json": {}}[kind]
            continue
        suffix = {"image": "png", "media": "png", "video": "mp4", "audio": "wav"}[kind]
        count = min(2, field.get("max_count") or 2) if field.get("multiple") else 1
        files = []
        for i in range(count):
            path = directory / f"sample_{len(row)}_{i}.{suffix}"
            path.touch()
            files.append(path.name)
        row[name] = files if field.get("multiple") else files[0]
    row["_unrelated"] = "must be filtered"
    return row


def check_layout(recipe, layout, root, dataset):
    from diffsynth_webui.datasets import schema, storage, training
    from diffsynth_webui.training import commands

    template = layout["template"]
    for field in layout["fields"]:
        if not (field.get("description") or "").strip():
            raise ValueError(f"missing Dataset format description for {field['name']}")
    fields = schema.input_fields(layout)
    file_keys = set(recipe.default_data_file_keys.split(","))
    missing = {f["name"] for f in fields if f["type"] in schema.MEDIA} - file_keys
    if missing:
        raise ValueError(f"media missing from data_file_keys: {sorted(missing)}")
    info = storage.create_dataset(dataset, recipe.dataset_kind, template=template, model=recipe.name)
    row = sample(fields, Path(info.path))
    cfg = {
        "model_type": recipe.name,
        "dataset": dataset,
        "model_paths": [asdict(m) for m in recipe.default_model_paths],
    }
    run = root / dataset
    run.mkdir()
    minimal = {f["name"]: row[f["name"]] for f in fields if f.get("required")}
    cases = {"full": row}
    if set(row) - set(minimal) - {"prompt", "_unrelated"}:
        cases["required"] = minimal
    for case, item in cases.items():
        storage.write_metadata(dataset, [item])
        preview, preview_dir, _ = commands.preview_command(cfg)
        snapshot = training.snapshot(cfg, run)
        actual, _, _ = commands.build_command(cfg, run, snapshot=snapshot)
        projected = snapshot[1][0]
        if case == "full" and set(projected) != {f["name"] for f in fields}:
            raise ValueError("unexpected fields in training snapshot")
        if [v.replace(preview_dir, str(run)) for v in preview] != actual:
            raise ValueError("preview differs from run command")
        yield case, projected, actual


def check(root, args):
    from diffsynth_webui.core import config
    from diffsynth_webui.datasets import schema
    from diffsynth_webui.training import recipes

    studio = config.DIFFSYNTH_STUDIO_ROOT
    print("Studio:", studio)
    if not args.names or args.base:
        coverage(studio, recipes.MODEL_RECIPES.values(), args.base)

    layouts = []
    names = args.names or list(recipes.MODEL_RECIPES)
    count = failures = 0
    for name in names:
        recipe = recipes.get_recipe(name)
        raw = json.loads(recipes.get_default_config_path(name).read_text(encoding="utf-8"))
        for script in (recipe.source_script, recipe.train_script):
            if not (studio / script).is_file():
                print(f"ERROR {name}: missing {script}")
                failures += 1
        pipeline = recipe.sampling.get("pipeline", {})
        if raw.get("sampling") and not pipeline:
            print(f"ERROR {name}: sampling pipeline not resolved")
            failures += 1
        for module in pipeline.get("lora_modules", []):
            stage = module.get("stage")
            if "stage" in module and (type(stage) is not int or not 1 <= stage <= len(recipe.training_stages)):
                print(f"ERROR {name}: invalid LoRA stage {stage}")
                failures += 1
        if args.names or args.report:
            print(name, recipe.source_script, pipeline.get("class"), pipeline.get("lora_modules"))
        seen = set()
        for spec in recipe.dataset_schemas:
            count += 1
            template = spec.get("template")
            label = f"{name} / {template}"
            dataset = f"fixture_{count}"
            try:
                if not template or template in seen:
                    raise ValueError("missing or duplicate template")
                seen.add(template)
                if not spec.get("dataset") or not spec.get("include", "").endswith("/*"):
                    raise ValueError("missing Studio example dataset or include pattern")
                keys = [field["name"] for field in spec["fields"]]
                if len(keys) != len(set(keys)):
                    raise ValueError("duplicate field names")
                layout = schema.schema(recipe.dataset_kind, template, name)
                if args.names or args.report:
                    print(label, spec["dataset"], spec["include"], json.dumps(layout["fields"], ensure_ascii=False))
                for case, row, argv in check_layout(recipe, layout, root, dataset):
                    if args.names or args.report:
                        command = shlex.join(argv).replace(str(root / dataset), "<run>")
                        command = command.replace(str(root / "datasets" / dataset), "<dataset>")
                        print(label, case, json.dumps(row, ensure_ascii=False), command, sep="\n")
                layouts.append(layout)
            except (KeyError, ValueError, TypeError, OSError) as error:
                print(f"ERROR {label}: {error}")
                failures += 1
    if args.frontend:
        failures += check_frontend(root, layouts)
    print(f"Checked {len(names)} recipes, {count} layouts, {failures} errors")
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*", help="Recipe names (default: all)")
    parser.add_argument("--base", help="Compare Studio LoRA scripts from this commit to Studio HEAD")
    parser.add_argument("--frontend", action="store_true", help="Verify UI family labels and generated examples")
    parser.add_argument("--report", action="store_true", help="Show rows and commands for all recipes")
    ui = Path.cwd() / "training_ui"
    if not (ui / "diffsynth_webui").is_dir():
        parser.error("Run from the DiffSynth-WebUI repository root")
    sys.path.insert(0, str(ui))
    with tempfile.TemporaryDirectory(prefix="webui-recipes-") as tmp:
        tempfile.tempdir = tmp
        os.environ.update(
            DIFFSYNTH_WEBUI_HOME=tmp,
            DIFFSYNTH_DATASETS_ROOT=f"{tmp}/datasets",
            DIFFSYNTH_OUTPUTS_ROOT=f"{tmp}/outputs",
        )
        check(Path(tmp), parser.parse_args())
