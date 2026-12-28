"use client";

import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { datasetApi } from "@/features/datasets/api";
import { taskApi } from "@/features/tasks/api";
import { DatasetOption } from "@/features/datasets/schema";
import { ModelPaths, ModelPath } from "@/features/tasks/ModelPaths";
import { TrainingParameters, StageParameters } from "@/features/tasks/TrainingParameters";
import { SamplingSettings, SamplingInputValue, SamplingRow, samplingValue } from "@/features/tasks/SamplingSettings";
import { api } from "@/lib/api";
import { formatShellCommand } from "@/lib/format";
import { BackToList, Button, Card, Field, PageHeader } from "@/components/ui";

function newSamplingId(): string {
  return typeof crypto !== "undefined" && crypto.randomUUID
    ? crypto.randomUUID().replaceAll("-", "")
    : `${Date.now()}${Math.random().toString(16).slice(2)}`;
}

function samplingInputsFor(recipe: any): Record<string, SamplingInputValue> {
  return Object.fromEntries(
    (recipe?.sampling?.input_schema || [])
      .filter((field: any) => field.default !== undefined)
      .map((field: any) => [field.name, { files: [], paths: [], value: field.default }]),
  );
}

// Recover dimensions without changing the pixel budget.
function resolutionForPixels(pixels: number) {
  const budget = Number.isSafeInteger(pixels) && pixels > 0 ? pixels : 1048576;
  let height = Math.min(65536, Math.floor(Math.sqrt(budget)));
  while (budget % height !== 0) height--;
  return { height, width: budget / height };
}

function createSamplingRow(recipe: any, prompt = ""): SamplingRow {
  return { id: newSamplingId(), prompt, inputs: samplingInputsFor(recipe) };
}

const OPTIMIZERS = ["torch.optim.AdamW", "bitsandbytes.optim.Adam8bit"];

const MODEL_FAMILY_LABELS: Record<string, string> = {
  ace_step: "ACE-Step",
  anima: "Anima",
  boogu_image: "Boogu-Image",
  diffsynth_music: "DiffSynth-Music",
  ernie_image: "ERNIE-Image",
  flux: "FLUX.1",
  flux2: "FLUX.2",
  flux3: "FLUX.3",
  fibo: "Fibo",
  hidream_o1_image: "HiDream-O1-Image",
  hiuni: "HiUni",
  ideogram4: "Ideogram 4",
  ideogram4_6: "Ideogram 4.6",
  joyai_image: "JoyAI-Image",
  krea2: "Krea-2",
  lingbot_video: "LingBot-Video",
  ltx2: "LTX-2",
  ming_image: "Ming-Image",
  minimax_h3: "MiniMax-H3",
  minimax_h3_image: "MiniMax-H3-Image",
  minimax_music3: "MiniMax-Music3",
  moss_image: "MOSS-Image",
  mova: "MOVA",
  qwen_image: "Qwen-Image",
  qwen_image_21: "Qwen-Image 2.1",
  qwen_video_edit: "Qwen-Video-Edit",
  sensenova_u1: "SenseNova-U1",
  stable_diffusion: "Stable Diffusion",
  stable_diffusion_xl: "Stable Diffusion XL",
  wanvideo: "Wan",
  yue2: "YuE2",
  z_image: "Z-Image",
};

function modelFamilyLabel(family: string): string {
  return MODEL_FAMILY_LABELS[family] || family;
}

function resolvedStageParameters(recipe: any, configured?: any[]): StageParameters[] {
  return (recipe?.editable_stage_parameters || []).map((stage: any, index: number) => {
    const saved = configured?.[index] || {};
    const result: StageParameters = {};
    if (stage.max_timestep_boundary !== undefined) {
      result.max_timestep_boundary = Number(
        saved.max_timestep_boundary ?? stage.max_timestep_boundary,
      );
    }
    if (stage.min_timestep_boundary !== undefined) {
      result.min_timestep_boundary = Number(
        saved.min_timestep_boundary ?? stage.min_timestep_boundary,
      );
    }
    return result;
  });
}

export default function NewTaskPage() {
  return <Suspense><TaskRoute /></Suspense>;
}

function TaskRoute() {
  const query = useSearchParams();
  return <TaskForm key={query.toString()} query={query} />;
}

function TaskForm({ query }: { query: URLSearchParams }) {
  const editTaskId = query.get("edit") || "";
  const initialModel = query.get("model");
  const router = useRouter();
  const [recipes, setRecipes] = useState<any[]>([]);
  const [optionsVersion, refreshOptions] = useState(0);
  const [datasets, setDatasets] = useState<DatasetOption[]>();
  const [gpus, setGpus] = useState<any[]>([]);
  const [updatedAt, setUpdatedAt] = useState<string>();

  const [name, setName] = useState("");
  const [gpuIndex, setGpuIndex] = useState<string>("");
  const [modelFamily, setModelFamily] = useState<string>("");
  const [modelType, setModelType] = useState<string>("");
  const [modelPaths, setModelPaths] = useState<ModelPath[]>([]);
  const [extraModelConfigFile, setExtraModelConfigFile] = useState("");
  const [enableCustomLoraTarget, setEnableCustomLoraTarget] = useState(false);
  const [loraTargetModules, setLoraTargetModules] = useState("");
  const [loraRank, setLoraRank] = useState<number | "">(32);
  const [dataset, setDataset] = useState(editTaskId ? "" : query.get("dataset") || "");
  const [datasetRepeat, setDatasetRepeat] = useState<number | "">(1);
  const [resolutionMode, setResolutionMode] = useState<"max_pixels" | "hw">("max_pixels");
  const [maxPixels, setMaxPixels] = useState(16777216);
  const [maxPixelHeight, setMaxPixelHeight] = useState<number | "">(1024);
  const [maxPixelWidth, setMaxPixelWidth] = useState<number | "">(1024);
  const [height, setHeight] = useState<number | "">(1024);
  const [width, setWidth] = useState<number | "">(1024);
  const [numFrames, setNumFrames] = useState<number | "">("");
  const [numEpochs, setNumEpochs] = useState<number | "">(5);
  const [learningRate, setLearningRate] = useState<number | "">(1e-4);
  const [optimizer, setOptimizer] = useState(OPTIMIZERS[0]);
  const [resumeFromCheckpoint, setResumeFromCheckpoint] = useState("");
  const promptVersion = useRef(0);
  const [samplingRows, setSamplingRows] = useState<SamplingRow[]>([]);
  const [saving, setSaving] = useState(false);
  const [startNow, setStartNow] = useState(true);

  const [stageParameters, setStageParameters] = useState<StageParameters[]>([]);

  const [previewCmd, setPreviewCmd] = useState<string[]>([]);
  const [msg, setMsg] = useState("");

  useEffect(() => {
    api.recipes().then((r) => setRecipes(r.recipes || []));
    api.gpu().then((r) => setGpus(r.gpus || []));
  }, []);

  useEffect(() => {
    if (!editTaskId || updatedAt || recipes.length === 0) return;
    taskApi.getTask(editTaskId)
      .then((task) => {
        const cfg = task.config || {};
        const recipe = recipes.find((item) => item.name === cfg.model_type);
        setName(task.name || "");
        setGpuIndex(String(cfg.gpu_index ?? 0));
        setModelFamily(recipe?.family || "");
        setModelType(cfg.model_type || "");
        setModelPaths(cfg.model_paths || []);
        setExtraModelConfigFile(cfg.extra_model_config_file ?? recipe?.extra_defaults?.extra_model_config_file ?? "");
        setEnableCustomLoraTarget(!!cfg.enable_custom_lora_target);
        setLoraTargetModules(cfg.lora_target_modules || "");
        setLoraRank(cfg.lora_rank ?? 32);
        setDataset(cfg.dataset || "");
        setDatasetRepeat(cfg.dataset_repeat ?? 50);
        setResolutionMode(cfg.resolution_mode || "max_pixels");
        const loadedMaxPixels = cfg.max_pixels ?? 1048576;
        setMaxPixels(loadedMaxPixels);
        const loadedMaxResolution = resolutionForPixels(loadedMaxPixels);
        setMaxPixelHeight(loadedMaxResolution.height);
        setMaxPixelWidth(loadedMaxResolution.width);
        setHeight(cfg.height ?? "");
        setWidth(cfg.width ?? "");
        setNumFrames(cfg.num_frames ?? "");
        setNumEpochs(cfg.num_epochs ?? 5);
        setLearningRate(cfg.learning_rate ?? 1e-4);
        setOptimizer(cfg.optimizer || OPTIMIZERS[0]);
        setResumeFromCheckpoint(cfg.resume_from_checkpoint || "");
        setSamplingRows((cfg.samples || []).map((sample: any) => ({
          id: String(sample.id || newSamplingId()),
          prompt: String(sample.prompt || ""),
          inputs: { ...samplingInputsFor(recipe), ...Object.fromEntries(
            Object.entries(sample.inputs || {}).map(([key, value]) => [
              key,
              ["image", "video", "audio"].includes(
                recipe?.sampling?.input_schema?.find((field: any) => field.name === key)?.type,
              )
                ? { files: [], paths: Array.isArray(value) ? value.map(String) : value ? [String(value)] : [] }
                : { files: [], paths: [], value },
            ]),
          ) },
        })));
        setStageParameters(
          resolvedStageParameters(
            recipe,
            Array.isArray(cfg.stage_parameters) ? cfg.stage_parameters : undefined,
          ),
        );
        setStartNow(false);
        setUpdatedAt(task.updated_at);
      })
      .catch((error) => setMsg("Failed to load task: " + error.message));
  }, [editTaskId, updatedAt, recipes]);

  useEffect(() => {
    const refresh = () => refreshOptions(n => n + 1);
    window.addEventListener("focus", refresh);
    return () => window.removeEventListener("focus", refresh);
  }, []);

  useEffect(() => {
    let active = true;
    datasetApi.options().then((items) => {
      if (active) setDatasets(items);
    }).catch(e => setMsg(e.message));
    return () => { active = false; };
  }, [optionsVersion]);

  useEffect(() => {
    if (datasets && dataset && !datasets.some((item) => item.name === dataset)) {
      promptVersion.current++;
      setDataset("");
    }
  }, [datasets, dataset]);

  useEffect(() => {
    const recipe = recipes.find(r => r.name === initialModel);
    if (!editTaskId && recipe) {
      setModelFamily(recipe.family);
      void applyRecipe(recipe.name);
    }
  }, [editTaskId, initialModel, recipes]);

  const currentRecipe = useMemo(
    () => recipes.find((r) => r.name === modelType),
    [recipes, modelType],
  );
  const computedMaxPixels = maxPixelHeight === "" || maxPixelWidth === ""
    ? null
    : Number(maxPixelHeight) * Number(maxPixelWidth);
  const modelFamilies = useMemo(
    () => Array.from(new Set(recipes.map((recipe) => recipe.family))).filter(Boolean).sort((a, b) => String(a).localeCompare(String(b), undefined, { sensitivity: "base" })),
    [recipes],
  );
  const familyRecipes = useMemo(
    () => recipes
      .filter((recipe) => recipe.family === modelFamily)
      .sort((a, b) => String(a.name).localeCompare(String(b.name), undefined, { sensitivity: "base" })),
    [recipes, modelFamily],
  );

  function selectFamily(family: string) {
    promptVersion.current++;
    setModelFamily(family);
    setModelType("");
    setModelPaths([]);
    setExtraModelConfigFile("");
    setStageParameters([]);
    setSamplingRows([]);
  }

  async function randomDatasetPrompt(datasetName = dataset): Promise<string> {
    if (!datasetName) return "";
    try {
      return (await datasetApi.randomPrompt(datasetName)).prompt;
    } catch {
      return "";
    }
  }

  function supportsPromptOnly(recipe: any) {
    return recipe?.sampling?.pipeline && !(recipe.sampling.input_schema || [])
      .some((field: any) => ["image", "video", "audio"].includes(field.type));
  }

  async function fillPrompt(row: SamplingRow, datasetName: string) {
    const version = promptVersion.current;
    const prompt = await randomDatasetPrompt(datasetName);
    if (!prompt || version !== promptVersion.current) return;
    setSamplingRows((rows) => rows.map((item) =>
      item.id === row.id && !item.prompt.trim() ? { ...item, prompt } : item,
    ));
  }

  function applyRecipe(name: string) {
    promptVersion.current++;
    setModelType(name);
    const r = recipes.find((x) => x.name === name);
    if (!r) {
      setStageParameters([]);
      setSamplingRows([]);
      return;
    }
    setModelPaths(
      (r.default_model_paths || []).map((mp: any) => ({
        model_id: mp.model_id || "",
        file_pattern: mp.file_pattern || "",
        local_path: mp.local_path || "",
        fp8: !!mp.fp8,
        nf4: !!mp.nf4,
        exclude_modules: mp.exclude_modules || "",
      })),
    );
    setExtraModelConfigFile(r.extra_defaults?.extra_model_config_file ?? "");
    setLoraTargetModules(r.default_lora_target || "");
    setEnableCustomLoraTarget(!!r.default_enable_custom_lora_target);
    setLoraRank(r.default_lora_rank || 32);
    setResolutionMode(r.default_resolution_mode || "max_pixels");
    const defaultMaxPixels = r.default_max_pixels || 1048576;
    setMaxPixels(defaultMaxPixels);
    const defaultMaxResolution = resolutionForPixels(defaultMaxPixels);
    setMaxPixelHeight(defaultMaxResolution.height);
    setMaxPixelWidth(defaultMaxResolution.width);
    setHeight(r.default_height ?? "");
    setWidth(r.default_width ?? "");
    setNumFrames(r.default_num_frames ?? "");
    setNumEpochs(r.default_epochs || 5);
    setLearningRate(r.default_lr || 1e-4);
    setDatasetRepeat(r.default_dataset_repeat || 1);
    setOptimizer(r.default_optimizer || OPTIMIZERS[0]);
    setResumeFromCheckpoint("");
    setStageParameters(resolvedStageParameters(r));
    const initial = supportsPromptOnly(r) ? createSamplingRow(r) : undefined;
    setSamplingRows(initial ? [initial] : []);
    if (initial && dataset) void fillPrompt(initial, dataset);
  }

  const inputSchema = currentRecipe?.sampling?.input_schema || [];

  function serializedSamples() {
    return samplingRows.map((sample) => {
      const inputs: Record<string, unknown> = {};
      for (const field of inputSchema) {
        const value = samplingValue(field.type, sample.inputs[field.name]);
        if (value !== undefined) inputs[field.name] = value;
      }
      return { id: sample.id, prompt: sample.prompt.trim(), inputs };
    });
  }

  function addSamplingRow() {
    const row = createSamplingRow(currentRecipe);
    setSamplingRows((current) => [...current, row]);
    if (dataset) void fillPrompt(row, dataset);
  }

  function selectDataset(name: string) {
    promptVersion.current++;
    setDataset(name);
    if (!name || !supportsPromptOnly(currentRecipe) || samplingRows.length > 1) return;
    const initial = samplingRows[0] ?? createSamplingRow(currentRecipe);
    if (!samplingRows.length) setSamplingRows([initial]);
    if (!initial.prompt.trim()) void fillPrompt(initial, name);
  }

  function validateTrainingNumbers(): string {
    const positiveIntegers: Array<[string, number | ""]> = [
      ["LoRA rank", loraRank],
      ["Dataset repeats", datasetRepeat],
      ["Epochs", numEpochs],
    ];
    if (!currentRecipe?.disable_sections?.includes("resolution")) {
      if (resolutionMode === "max_pixels") {
        positiveIntegers.push(["Pixel height", maxPixelHeight], ["Pixel width", maxPixelWidth]);
      } else {
        positiveIntegers.push(["Height", height], ["Width", width]);
      }
    }
    if (currentRecipe?.dataset_kind === "video" && numFrames !== "") {
      positiveIntegers.push(["Frames", numFrames]);
    }
    for (const [index, stage] of stageParameters.entries()) {
      const { min_timestep_boundary: min = 0, max_timestep_boundary: max = 1 } = stage;
      if (!(0 <= min && min < max && max <= 1)) {
        return `Stage ${index + 1} requires 0 ≤ minimum < maximum ≤ 1`;
      }
    }
    for (const [label, value] of positiveIntegers) {
      if (value === "") return `Enter ${label}`;
      if (!Number.isInteger(value) || value <= 0) return `${label} must be a positive integer`;
    }
    if (learningRate === "") return "Enter Learning rate";
    if (!Number.isFinite(learningRate) || learningRate <= 0) {
      return "Learning rate must be a positive number";
    }
    return "";
  }

  function currentConfig() {
    const config: Record<string, any> = {
      model_type: modelType,
      gpu_index: Number(gpuIndex),
      model_paths: modelPaths.filter((mp) => mp.model_id || mp.local_path),
      enable_custom_lora_target: enableCustomLoraTarget,
      lora_target_modules: loraTargetModules,
      lora_rank: loraRank === "" ? null : Number(loraRank),
      dataset,
      dataset_repeat: datasetRepeat === "" ? null : Number(datasetRepeat),
      num_epochs: numEpochs === "" ? null : Number(numEpochs),
      learning_rate: learningRate === "" ? null : Number(learningRate),
      optimizer,
      resume_from_checkpoint: resumeFromCheckpoint.trim(),
      samples: serializedSamples(),
    };
    const extraModelConfig = extraModelConfigFile.trim();
    if (extraModelConfig || currentRecipe?.extra_defaults?.extra_model_config_file) {
      config.extra_model_config_file = extraModelConfig;
    }
    if (!currentRecipe?.disable_sections?.includes("resolution")) {
      config.resolution_mode = resolutionMode;
      config.max_pixels = resolutionMode === "max_pixels"
        ? computedMaxPixels
        : maxPixels;
      config.height = height === "" ? null : Number(height);
      config.width = width === "" ? null : Number(width);
    }
    if (currentRecipe?.dataset_kind === "video") {
      config.num_frames = numFrames === "" ? null : Number(numFrames);
    }
    if (stageParameters.some((stage) => Object.keys(stage).length > 0)) {
      config.stage_parameters = stageParameters;
    }
    return config;
  }

  async function onPreview() {
    setMsg("");
    setPreviewCmd([]);
    const numericError = validateTrainingNumbers();
    if (numericError) {
      setMsg(numericError);
      return;
    }
    try {
      const r = await taskApi.previewCommand(currentConfig());
      setPreviewCmd(r.argv || []);
    } catch (e: any) {
      setMsg("Preview failed: " + e.message);
    }
  }

  async function onSubmit() {
    setMsg("");
    if (!name.trim()) {
      setMsg("Enter a task name");
      return;
    }
    if (!modelType) {
      setMsg("Select a model type");
      return;
    }
    if (gpuIndex === "") {
      setMsg("Select a GPU");
      return;
    }
    if (!dataset) {
      setMsg("Select a dataset");
      return;
    }
    const numericError = validateTrainingNumbers();
    if (numericError) {
      setMsg(numericError);
      return;
    }
    for (const [index, sample] of samplingRows.entries()) {
      if (!sample.prompt.trim()) {
        setMsg(`Enter a prompt for sample ${index + 1}`);
        return;
      }
      for (const field of inputSchema) {
        const value = sample.inputs[field.name];
        const fieldValue = samplingValue(field.type, value);
        if (["number", "string", "string_list"].includes(field.type)) {
          if (field.required && (fieldValue === undefined || fieldValue === "" || (Array.isArray(fieldValue) && fieldValue.length === 0))) {
            setMsg(`${field.label || field.name} is required for sample ${index + 1}`);
            return;
          }
          continue;
        }
        if (field.required && !(value?.files.length || value?.paths.length)) {
          setMsg(`${field.label || field.name} is required for sample ${index + 1}`);
          return;
        }
        const requiredCount = Number(field.count || 0);
        const selectedCount = value?.files.length || value?.paths.length || 0;
        if (requiredCount > 0 && selectedCount !== requiredCount) {
          setMsg(`${field.label || field.name} requires ${requiredCount} file(s) for sample ${index + 1}`);
          return;
        }
      }
    }
    setSaving(true);
    try {
      const uploads = samplingRows.flatMap((sample, index) =>
        Object.entries(sample.inputs)
          .filter(([, input]) => input.files.length)
          .map(([field, input]) => ({ index, field, files: input.files })),
      );
      const r = await taskApi.saveTask(editTaskId, name.trim(), currentConfig(), uploads, updatedAt);
      if (!editTaskId && startNow) {
        try {
          await taskApi.startTask(r.id);
        } catch (e: any) {
          setMsg(`Task ${r.name} was saved, but training could not start. ${e.message} Retry from Tasks.`);
          return;
        }
      }
      setMsg(editTaskId ? `Task ${r.name} updated` : `Task ${r.name} created`);
      router.push(`/tasks/${r.id}`);
    } catch (e: any) {
      setMsg((editTaskId ? "Save failed: " : "Creation failed: ") + e.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="mx-auto w-full max-w-screen-2xl p-3 sm:p-4 lg:p-6">
      <BackToList href="/tasks" />
      <PageHeader title={editTaskId ? "Edit Training Task" : "New Training Task"} />

      <div className="grid min-w-0 grid-cols-1 gap-4 2xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="min-w-0 space-y-4">
          <Card title="Task Information">
            <Field
              label="Task Name"
              required
            >
              <input
                className="w-full"
                value={name}
                onChange={(e) => setName(e.target.value)}
                disabled={!!editTaskId}
              />
            </Field>
            <Field label="GPU" required>
              <select
                className="w-full"
                value={gpuIndex}
                onChange={(e) => setGpuIndex(e.target.value)}
              >
                <option value="">-- Select --</option>
                {gpus.map((gpu) => (
                  <option key={gpu.index} value={gpu.index}>
                    GPU {gpu.index} · {gpu.name} · Free {gpu.memory_free_mb} MB / {gpu.memory_total_mb} MB
                  </option>
                ))}
              </select>
              {gpus.length === 0 && (
                <div className="mt-2 text-xs text-amber-300">No available GPU detected</div>
              )}
            </Field>
          </Card>

          <Card title="Model">
            <Field label="Model Architecture" required>
              <select
                className="w-full"
                value={modelFamily}
                onChange={(e) => selectFamily(e.target.value)}
              >
                <option value="">-- Select --</option>
                {modelFamilies.map((family) => (
                  <option key={family} value={family}>
                    {modelFamilyLabel(family)}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Target Model" required>
              <select
                className="w-full"
                value={modelType}
                onChange={(e) => applyRecipe(e.target.value)}
                disabled={!modelFamily}
              >
                <option value="">-- Select --</option>
                {familyRecipes.map((r) => (
                  <option key={r.name} value={r.name}>
                    {r.label}
                  </option>
                ))}
              </select>
            </Field>

            <ModelPaths modelPaths={modelPaths} setModelPaths={setModelPaths} />

            <Field
              label="Extra Model Config"
              hint={
                <>
                  Register additional model architectures using a local JSON file path or{" "}
                  <code>{"<model_id>:<origin_file_pattern>"}</code>. Separate multiple
                  entries with commas.
                </>
              }
            >
              <input
                className="w-full"
                aria-label="Extra Model Config"
                value={extraModelConfigFile}
                onChange={(e) => setExtraModelConfigFile(e.target.value)}
              />
            </Field>

            <Field label="LoRA Settings">
              <div className="mb-2 flex flex-col items-start gap-3 sm:flex-row sm:items-center sm:gap-6">
                <label className="flex items-center gap-2 text-sm text-slate-300">
                  <input
                    type="checkbox"
                    checked={enableCustomLoraTarget}
                    onChange={(e) => setEnableCustomLoraTarget(e.target.checked)}
                  />
                  Customize LoRA Target Module
                </label>
                <div className="flex w-full items-center justify-between gap-2 text-sm text-slate-300 sm:w-auto sm:justify-start">
                  lora_rank
                  <input
                    type="number"
                    min={1}
                    step={1}
                    className="w-24"
                    value={loraRank}
                    onChange={(e) => setLoraRank(e.target.value === "" ? "" : Number(e.target.value))}
                  />
                </div>
              </div>
              <input
                className="w-full"
                value={loraTargetModules}
                onChange={(e) => setLoraTargetModules(e.target.value)}
                disabled={!enableCustomLoraTarget}
              />
            </Field>
          </Card>

          <Card title="Dataset">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Field label="Select Dataset" required>
                <select
                  className="w-full"
                  value={dataset}
                  onChange={(e) => void selectDataset(e.target.value)}
                >
                  <option value="">-- Select --</option>
                  {datasets?.map((d) => (
                    <option key={d.name} value={d.name}>
                      {d.name} · {d.kind} · {d.template_title} · {d.num_items} {d.num_items === 1 ? "sample" : "samples"}
                    </option>
                  ))}
                </select>
              </Field>
              <Field
                label={"Dataset Repeats"}
              >
                <input
                  type="number"
                  min={1}
                  step={1}
                  className="w-full"
                  value={datasetRepeat}
                  onChange={(e) => setDatasetRepeat(e.target.value === "" ? "" : Number(e.target.value))}
                />
              </Field>
            </div>

            {!currentRecipe?.disable_sections?.includes("resolution") && (
              <Field label="Resolution">
                <div className="grid grid-cols-1 gap-3 text-sm text-slate-300 xl:grid-cols-2">
                <label className="flex flex-wrap items-center gap-2">
                  <input
                    type="radio"
                    checked={resolutionMode === "max_pixels"}
                    onChange={() => setResolutionMode("max_pixels")}
                  />
                  max_pixels
                  <span className="min-w-48 font-mono text-xs text-slate-300">
                    {computedMaxPixels === null
                      ? `- px `
                      : `${computedMaxPixels} px`}
                  </span>
                  <input
                    type="number"
                    min={1}
                    className="ml-auto w-20"
                    value={maxPixelHeight}
                    onChange={(e) => setMaxPixelHeight(e.target.value === "" ? "" : Number(e.target.value))}
                    disabled={resolutionMode !== "max_pixels"}
                  />
                  <span>×</span>
                  <input
                    type="number"
                    min={1}
                    className="w-20"
                    value={maxPixelWidth}
                    onChange={(e) => setMaxPixelWidth(e.target.value === "" ? "" : Number(e.target.value))}
                    disabled={resolutionMode !== "max_pixels"}
                  />
                </label>
                <label className="flex flex-wrap items-center gap-2">
                  <input
                    type="radio"
                    checked={resolutionMode === "hw"}
                    onChange={() => setResolutionMode("hw")}
                  />
                  height × width
                  <input
                    type="number"
                    className="ml-auto w-20"
                    value={height}
                    onChange={(e) => setHeight(e.target.value === "" ? "" : Number(e.target.value))}
                    disabled={resolutionMode !== "hw"}
                  />
                  <span>×</span>
                  <input
                    type="number"
                    className="w-20"
                    value={width}
                    onChange={(e) => setWidth(e.target.value === "" ? "" : Number(e.target.value))}
                    disabled={resolutionMode !== "hw"}
                  />
                </label>
                </div>
              </Field>
            )}

            {currentRecipe?.dataset_kind === "video" && (
              <Field label="num_frames">
                <input
                  type="number"
                  className="w-32"
                  value={numFrames}
                  onChange={(e) => setNumFrames(e.target.value === "" ? "" : Number(e.target.value))}
                />
              </Field>
            )}

          </Card>

          <TrainingParameters stageParameters={stageParameters} setStageParameters={setStageParameters} />

          <Card title="Training">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <Field label="Epochs">
                <input
                  type="number"
                  min={1}
                  step={1}
                  className="w-full"
                  value={numEpochs}
                  onChange={(e) => setNumEpochs(e.target.value === "" ? "" : Number(e.target.value))}
                />
              </Field>
              <Field label="Learning Rate">
                <input
                  type="number"
                  min={Number.MIN_VALUE}
                  step="any"
                  className="w-full"
                  value={learningRate}
                  onChange={(e) => setLearningRate(e.target.value === "" ? "" : Number(e.target.value))}
                />
              </Field>
              <Field label="Optimizer">
                <select
                  className="w-full"
                  value={optimizer}
                  onChange={(e) => setOptimizer(e.target.value)}
                >
                  {OPTIMIZERS.map((o) => (
                    <option key={o} value={o}>
                      {o}
                    </option>
                  ))}
                </select>
              </Field>
            </div>
            <div className="mt-4">
              <Field
                label="Resume from checkpoint"
                hint="Enter a local LoRA checkpoint path to continue training from those weights."
              >
                <input
                  className="w-full"
                  value={resumeFromCheckpoint}
                  onChange={(e) => setResumeFromCheckpoint(e.target.value)}
                />
              </Field>
            </div>
          </Card>

          {currentRecipe?.sampling?.pipeline && (
            <SamplingSettings
              currentRecipe={currentRecipe}
              samplingRows={samplingRows}
              setSamplingRows={setSamplingRows}
              addSamplingRow={addSamplingRow}
            />
          )}

        </div>

        <div className="min-w-0 space-y-4">
          <Card title={editTaskId ? "Save" : "Create"} className="sticky top-4">
            {!editTaskId && <label className="flex items-center gap-2 text-sm text-slate-300 mb-3">
              <input
                type="checkbox"
                checked={startNow}
                onChange={(e) => setStartNow(e.target.checked)}
              />
              Start immediately after creation
            </label>}
            <div className="flex flex-col gap-2">
              <Button disabled={saving || (!!editTaskId && !updatedAt)} onClick={onSubmit}>{editTaskId ? "Save Changes" : "Create Task"}</Button>
              <Button variant="outline" onClick={onPreview}>
                Preview Launch Command
              </Button>
            </div>
            {msg && <div className="text-xs text-slate-400 mt-3">{msg}</div>}
          </Card>

          {previewCmd.length > 0 && (
            <Card title="Launch Command">
              <p className="mb-2 text-sm text-slate-400">Preview only. WebUI creates the metadata file in the run directory when training starts.</p>
              <pre className="whitespace-pre mono text-[11px] text-slate-300 max-h-80 overflow-auto">
                {formatShellCommand(previewCmd)}
              </pre>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
