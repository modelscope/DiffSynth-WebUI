import type { Dispatch, SetStateAction } from "react";
import { Button, Card, Field } from "@/components/ui";

type InputField = {
  name: string;
  label?: string;
  type: "string" | "string_list" | "number" | "image" | "audio" | "video";
  required?: boolean;
  default?: string | string[] | number;
  options?: string[];
  multiple?: boolean;
  count?: number;
};

export type SamplingInputValue = { files: File[]; paths: string[]; value?: InputField["default"] };
export type SamplingRow = {
  id: string;
  prompt: string;
  inputs: Record<string, SamplingInputValue>;
};

type Props = {
  currentRecipe: { sampling: { input_schema?: InputField[] } };
  samplingRows: SamplingRow[];
  setSamplingRows: Dispatch<SetStateAction<SamplingRow[]>>;
  addSamplingRow: () => void;
};

const music = ["duration", "vocal_language"];
const camera = ["camera_control_direction", "camera_control_speed"];
const dimensions = ["height", "width", "num_frames", "num_inference_steps", "cfg_scale"];
const grouped = new Set([...music, ...camera, ...dimensions]);

// Keep partially typed lines in the editor. Only trim them when saving or previewing.
export function samplingValue(type: string, input?: SamplingInputValue) {
  if (input?.paths.length) return input.paths;
  const value = input?.value;
  if (type === "string_list" && typeof value === "string") {
    return value.split(/\r?\n/).map((line) => line.trim()).filter(Boolean);
  }
  return value;
}

function SamplingField({ field, sample, change }: {
  field: InputField;
  sample: SamplingRow;
  change: (value: SamplingInputValue) => void;
}) {
  const { type, name } = field;
  const input = sample.inputs[name] ?? { files: [], paths: [] };
  const value = input.value ?? field.default ?? "";
  const fileId = `sampling-${sample.id}-${name}`;
  const names = input.files.length ? input.files.map((file) => file.name) : input.paths.map((p) => p.split("/").pop());
  const update = (raw: string) => change({ ...input, value: type === "number" && raw !== "" ? Number(raw) : raw });

  return (
    <Field label={field.label || name} required={field.required}>
      {type === "string" && field.options ? (
        <select className="w-full" value={value} onChange={(e) => update(e.target.value)}>
          {field.options.map((option) => <option key={option} value={option}>{option}</option>)}
        </select>
      ) : type === "number" || name === "vocal_language" ? (
        <input
          className="w-full"
          type={type === "number" ? "number" : "text"}
          step={type === "number" ? "any" : undefined}
          value={value}
          onChange={(e) => update(e.target.value)}
        />
      ) : type === "string" || type === "string_list" ? (
        <textarea
          className="min-h-16 w-full resize-y"
          value={Array.isArray(value) ? value.join("\n") : value}
          onChange={(e) => update(e.target.value)}
        />
      ) : (
        <>
          <input
            id={fileId}
            type="file"
            className="hidden"
            accept={`${type}/*`}
            multiple={field.multiple}
            onChange={(e) => change({ files: Array.from(e.target.files || []), paths: [] })}
          />
          <div className="flex items-start gap-3">
            <label
              htmlFor={fileId}
              className="inline-flex cursor-pointer items-center rounded border border-slate-700 px-3 py-2 text-xs text-slate-200 hover:border-slate-500"
            >
              Choose File{field.multiple ? "s" : ""}
            </label>
            {names.length ? (
              <>
                <Button variant="ghost" size="sm" onClick={() => {
                  change({ files: [], paths: [] });
                  const element = document.getElementById(fileId) as HTMLInputElement | null;
                  if (element) element.value = "";
                }}>
                  Clear
                </Button>
                <ol className="min-w-0 flex-1 space-y-1 text-xs text-slate-400">
                  {names.map((filename, index) => (
                    <li key={index} className="flex min-w-0 gap-2">
                      <span className="shrink-0 text-slate-500">{index + 1}.</span>
                      <span className="min-w-0 break-all text-slate-300">{filename}</span>
                    </li>
                  ))}
                </ol>
              </>
            ) : <span className="text-xs text-slate-400">No files selected</span>}
          </div>
          {Number(field.count) > 1 && (
            <div className="mt-1 text-xs text-slate-400">Select exactly {field.count} files in the displayed order.</div>
          )}
        </>
      )}
    </Field>
  );
}

export function SamplingSettings({ currentRecipe, samplingRows, setSamplingRows, addSamplingRow }: Props) {
  const schema = currentRecipe.sampling.input_schema || [];
  const groups = [music, camera].map((keys) => schema.filter((field) => keys.includes(field.name)));
  const other = schema.filter((field) => !grouped.has(field.name));
  const numeric = schema.filter((field) => dimensions.includes(field.name));

  return (
    <Card
      title={`Sampling (${samplingRows.length})`}
      actions={<Button variant="outline" size="sm" onClick={addSamplingRow}>+ Add Sample</Button>}
    >
      {samplingRows.length === 0 && (
        <div className="py-5 text-center text-sm text-slate-400">
          No samples configured. Sampling will be skipped after training.
        </div>
      )}
      <div className="space-y-3">
        {samplingRows.map((sample, index) => {
          const update = (edit: (row: SamplingRow) => SamplingRow) =>
            setSamplingRows((rows) => rows.map((row) => row.id === sample.id ? edit(row) : row));
          const renderField = (field: InputField) => (
            <SamplingField
              key={field.name}
              field={field}
              sample={sample}
              change={(value) => update((row) => ({ ...row, inputs: { ...row.inputs, [field.name]: value } }))}
            />
          );
          return (
            <div key={sample.id} className="border border-slate-800 bg-slate-950/30 p-3">
              <div className="mb-3 flex items-center justify-between gap-3">
                <div className="text-sm font-medium text-slate-200">Sample {index + 1}</div>
                <Button variant="ghost" size="sm" onClick={() => setSamplingRows((rows) => rows.filter((r) => r.id !== sample.id))}>
                  Remove
                </Button>
              </div>
              <Field label="Prompt" required>
                <textarea
                  className="min-h-16 w-full resize-y"
                  value={sample.prompt}
                  onChange={(event) => {
                    const prompt = event.target.value;
                    update((row) => ({ ...row, prompt }));
                  }}
                />
              </Field>
              {groups.map((group, i) => group.length > 0 && (
                <div key={i} className="grid grid-cols-1 gap-3 sm:grid-cols-2">{group.map(renderField)}</div>
              ))}
              {other.map(renderField)}
              {numeric.length > 0 && (
                <div className="grid gap-3" style={{ gridTemplateColumns: `repeat(${numeric.length}, minmax(0, 1fr))` }}>
                  {numeric.map(renderField)}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </Card>
  );
}
