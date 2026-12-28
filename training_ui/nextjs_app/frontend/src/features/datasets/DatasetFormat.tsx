"use client";
import { useEffect, useState } from "react";
import { Catalog, Layout, exampleRecord } from "./schema";
import { datasetApi } from "./api";

export function useCatalog() {
  const [data, set] = useState<Catalog>();
  const [error, fail] = useState("");
  useEffect(() => {
    datasetApi.catalog()
      .then(set)
      .catch((e) => fail(e.message));
  }, []);
  return { data, error };
}
function Guide({ layout }: { layout: Layout }) {
  const example = exampleRecord(layout);
  const fields = layout.fields.map((f) => (
    <div key={f.name}>
      <dt className="flex flex-wrap items-baseline gap-x-2">
        <code className="break-all font-semibold text-slate-100">{f.name}</code>
        <span className="text-xs text-slate-400">
          {f.source ? "Automatic" : f.required ? "Required" : "Optional"}
          {f.multiple && " · Multi"}
          {f.multiple && f.max_count && ` (max ${f.max_count})`}
        </span>
      </dt>
      <dd className="text-slate-300">{f.description}</dd>
    </div>
  ));
  return (
    <div className="text-sm text-slate-300">
      <details open>
        <summary className="cursor-pointer text-blue-300 hover:text-blue-200">
          Dataset format
        </summary>
        <dl className="my-3 space-y-3 text-[13px] leading-5">{fields}</dl>
        <pre className="my-2 overflow-auto whitespace-pre-wrap break-all rounded bg-slate-950 p-3 text-xs">
          {JSON.stringify(example, null, 2)}
        </pre>
        <a
          className="text-blue-300 hover:underline"
          download="metadata.jsonl"
          href={"data:application/json;charset=utf-8," + encodeURIComponent(JSON.stringify(example) + "\n")}
        >
          Download JSONL template
        </a>
      </details>
    </div>
  );
}

export function DatasetField({
  label,
  required,
  optional,
  children,
}: {
  label: string;
  required?: boolean;
  optional?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className="mb-5">
      <div className="mb-2 flex items-center gap-1 text-sm font-medium text-slate-100">
        <label htmlFor={label.replaceAll(" ", "-")}>{label}</label>
        {required && <span className="text-red-400">*</span>}
        {optional && (
          <span className="ml-auto flex items-center gap-2 text-[13px] font-normal text-slate-400">
            Optional
            <button
              type="button"
              aria-label="About Target Model"
              aria-describedby="model-help"
              className="group relative rounded-full hover:text-slate-100"
            >
              <svg
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                aria-hidden="true"
              >
                <circle cx="12" cy="12" r="9" />
                <path d="M12 11v6M12 7v2" />
              </svg>
              <span
                role="tooltip"
                id="model-help"
                className="invisible absolute bottom-full right-0 z-10 mb-2 w-60 max-w-[58vw] rounded-md border border-slate-700 bg-slate-950 p-3 text-left leading-5 text-slate-200 shadow-lg group-hover:visible group-focus:visible"
              >
                Select a model to use its input requirements, or keep Any model to use the default template.
              </span>
            </button>
          </span>
        )}
      </div>
      {children}
    </div>
  );
}

export function TemplatePicker({
  data,
  kind,
  model,
  template,
  onChange,
  activeLayout,
}: {
  activeLayout?: Layout;
  data: Catalog;
  kind: string;
  model: string;
  template: string;
  onChange: (model: string, template: string) => void;
}) {
  const templates = data.templates.filter((t) => t.kind === kind);
  function matchingLayout(name: string) {
    const layouts = data.models[name];
    return layouts?.find((v) => v.template === template) ?? layouts?.[0];
  }
  const layout = activeLayout || matchingLayout(model) || templates.find((t) => t.template === template);
  return (
    <>
      <DatasetField label="Training Template">
        <select
          id="Training-Template"
          className="w-full"
          value={layout?.template}
          onChange={(e) => onChange("", e.target.value)}
        >
          {templates.map((t) => (
            <option value={t.template} key={t.template}>
              {t.title}
            </option>
          ))}
        </select>
      </DatasetField>
      <DatasetField optional label="Target Model">
        <select
          className="w-full"
          id="Target-Model"
          value={model}
          onChange={(e) => onChange(e.target.value, matchingLayout(e.target.value)?.template || template)}
        >
          <option value="">Any model</option>
          {Object.keys(data.models)
            .map(matchingLayout)
            .filter((t) => t.kind === kind && (template === "general" || t.template === template))
            .map((t) => (
              <option key={t.model}>{t.model}</option>
            ))}
        </select>
      </DatasetField>
      {layout && <Guide layout={layout} />}
    </>
  );
}
