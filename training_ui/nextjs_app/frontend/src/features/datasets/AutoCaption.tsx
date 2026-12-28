import { useState, useMemo, useRef, useEffect } from "react";
import Link from "next/link";
import { api, type CaptionModel } from "@/lib/api";
import { Button, Field } from "@/components/ui";
import { datasetApi } from "./api";
import type { Row } from "./schema";

const DEFAULT_INSTRUCTION =
  "Describe the content of this sample accurately and naturally. Return only the description.";

type BatchResult = {
  running: boolean;
  current: number;
  total: number;
  success: number;
  failed: number;
  errors: string[];
};

function modelSupports(model: CaptionModel, kind: string) {
  if (kind === "video") return model.supports_video;
  if (kind === "audio") return model.supports_audio;
  return model.supports_image;
}

export function CaptionModal({ title, children, onClose }: { title: string; children: React.ReactNode; onClose: () => void }) {
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={title}
      className="fixed inset-0 z-50 grid place-items-center bg-black/70 p-6"
      onMouseDown={onClose}
    >
      <div
        className={`max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-md border border-slate-700 bg-slate-900 p-5 shadow-2xl`}
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="mb-4 flex items-center justify-between gap-4">
          <h2 className="text-base font-semibold text-slate-100">{title}</h2>
          <button
            type="button"
            aria-label="Close"
            className="text-xl text-slate-400 hover:text-white"
            onClick={onClose}
          >
            ×
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

type Props = {
  name: string;
  revision: string;
  items: Row[];
  close: (message?: string) => void;
  kind: string;
  indices?: number[];
};

export function AutoCaption({ kind, items, name, indices, revision, close }: Props) {
  const [models, setModels] = useState<CaptionModel[]>([]);
  const [chosen, choose] = useState("");
  const [instruction, setInstruction] = useState(DEFAULT_INSTRUCTION);
  const [overwrite, rewrite] = useState(false);
  const [batchResult, setBatchResult] = useState<BatchResult | null>(null);
  const [drafts, setDrafts] = useState<{ index: number; prompt: string }[]>([]);
  const [error, fail] = useState("");
  const [saving, wait] = useState(false);
  const stop = useRef(false);
  useEffect(() => {
    api
      .listCaptionModels()
      .then((r) => setModels(r.models))
      .catch((e) => fail(e.message));
    return () => {
      stop.current = true;
    };
  }, []);
  const targets = useMemo(
    () =>
      items.flatMap((item, index) => {
        const media = [item[kind]].flat().find((v) => typeof v === "string" && v);
        return media ? [{ index, media, prompt: String(item.prompt ?? "") }] : [];
      }),
    [items, kind],
  );
  const eligible = targets.filter((t) => overwrite || !t.prompt.trim());
  const compatible = models.filter((m) => modelSupports(m, kind));
  const model = compatible.find((m) => m.id === chosen) || compatible[0];
  const busy = !!batchResult?.running || saving;
  async function generate() {
    if (!model) return;
    stop.current = false;
    const results: typeof drafts = [];
    const errors: string[] = [];
    const progress = (running: boolean) =>
      setBatchResult({
        running,
        current: results.length + errors.length,
        total: eligible.length,
        success: results.length,
        failed: errors.length,
        errors: [...errors],
      });
    progress(true);
    for (const { index, media, prompt } of eligible) {
      if (stop.current) break;
      try {
        const result = await datasetApi.generateDatasetPrompt(name, media, model.id, instruction, prompt);
        results.push({ index, prompt: result.prompt });
      } catch (e: any) {
        errors.push(`${media}: ${e.message}`);
      }
      progress(true);
    }
    setDrafts(results);
    progress(false);
  }
  async function save() {
    wait(true);
    try {
      const changes = drafts.map(({ index, prompt }) => ({ index: indices?.[index] ?? index, item: { ...items[index], prompt } }));
      await datasetApi.patchSamples(name, revision, { changes });
      close(`Saved ${changes.length} prompts.`);
    } catch (e: any) {
      fail(e.message);
      wait(false);
    }
  }
  return (
    <CaptionModal
      title="Auto-Caption"
      onClose={() => {
        if (!busy && (!drafts.length || confirm("Discard generated prompts?"))) close();
      }}
    >
      <p className="mb-4 text-sm text-slate-300">
        {indices ? `Selected samples (${indices.length})` : `Entire dataset (${items.length})`} · {eligible.length}{" "}
        eligible
      </p>
      {!drafts.length && (
        <>
          <Field label="Captioning Model" required>
            {model ? (
              <select className="w-full" value={model.id} disabled={busy} onChange={(e) => choose(e.target.value)}>
                {compatible.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name} · {m.model_id}
                  </option>
                ))}
              </select>
            ) : (
              <p className="text-sm text-amber-200">
                No compatible captioning model.{" "}
                <Link href="/settings" className="text-blue-300">
                  Configure Models
                </Link>
              </p>
            )}
          </Field>
          <label className="mb-4 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={overwrite} disabled={busy} onChange={(e) => rewrite(e.target.checked)} />
            Overwrite existing prompts
          </label>
          <Field label="Instructions">
            <textarea
              className="min-h-24 w-full"
              value={instruction}
              disabled={busy}
              onChange={(e) => setInstruction(e.target.value)}
            />
          </Field>
        </>
      )}
      {batchResult && (
        <div className="mb-4 text-sm" aria-live="polite">
          {batchResult.running ? "Processing" : "Completed"} {batchResult.current} of {batchResult.total} ·{" "}
          {batchResult.success} succeeded, {batchResult.failed} failed
          <div className="max-h-28 overflow-auto text-red-300">
            {batchResult.errors.map((e, i) => (
              <p key={i}>{e}</p>
            ))}
          </div>
        </div>
      )}
      {drafts.length > 0 && (
        <div className="mb-4 max-h-64 space-y-2 overflow-auto text-sm">
          {drafts.map((d) => (
            <p key={d.index}>
              <b>#{(indices?.[d.index] ?? d.index) + 1}</b> {d.prompt}
            </p>
          ))}
        </div>
      )}
      {error && (
        <p role="alert" className="text-red-300">
          {error}
        </p>
      )}
      <div className="mt-4 flex justify-end gap-2">
        {batchResult?.running ? (
          <Button
            variant="danger"
            onClick={() => {
              stop.current = true;
            }}
          >
            Stop
          </Button>
        ) : drafts.length ? (
          <>
            <Button variant="ghost" disabled={saving} onClick={() => close()}>
              Discard Results
            </Button>
            <Button disabled={saving} onClick={save}>
              Save Results
            </Button>
          </>
        ) : (
          <>
            <Button variant="ghost" onClick={() => close()}>
              Cancel
            </Button>
            <Button disabled={!model || !eligible.length} onClick={generate}>
              Generate
            </Button>
          </>
        )}
      </div>
    </CaptionModal>
  );
}
