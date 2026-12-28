"use client";
import { useState, useEffect, useRef } from "react";
import { datasetApi, mediaURL } from "./api";
import { useBeforeUnload } from "@/lib/useBeforeUnload";
import { Formats, extensionsFor, mediaType, FieldDef, Layout, Sample, isMedia, inputMediaFields, displayMediaFields } from "./schema";
import { Button, Field } from "@/components/ui";
import { Media, Mask, VideoTools } from "./SampleMedia";

function MediaPicker({
  field,
  formats,
  hasValue,
  onPick,
}: {
  field: FieldDef;
  formats: Formats;
  hasValue: boolean;
  onPick: (files: File[]) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const action = field.multiple || !hasValue ? "Add" : "Replace";
  const unit = field.type === "audio" || field.type === "media" ? field.type + " file" : field.type;
  return (
    <>
      <Button variant="outline" onClick={() => input.current?.click()}>
        {action} {unit}
        {field.multiple ? "s" : ""}
      </Button>
      <input
        ref={input}
        hidden
        type="file"
        accept={extensionsFor(formats, field.type, field.primary).join(",")}
        multiple={field.multiple}
        onChange={(e) => {
          onPick(Array.from(e.target.files || []));
          e.target.value = "";
        }}
      />
    </>
  );
}

export function SampleEditor({
  name,
  layout,
  formats,
  sample,
  revision,
  position,
  total,
  exit,
  move,
}: {
  name: string;
  layout: Layout;
  formats: Formats;
  sample: Sample;
  revision: string;
  position: number;
  total: number;
  exit: () => void;
  move: (delta: number, saved?: boolean) => void;
}) {
  const [row, set] = useState({ ...sample.item });
  const [dirty, mark] = useState(false);
  useBeforeUnload(dirty);
  const [busy, wait] = useState(false);
  const [error, fail] = useState("");
  const files = useRef<File[]>([]);
  const urls = useRef<string[]>([]);
  const [mask, draw] = useState("");
  const [advanced, more] = useState(false);
  const [raw, edit] = useState("");
  const [json, changeJSON] = useState<Record<string, string>>({});
  useEffect(() => () => urls.current.forEach((x) => URL.revokeObjectURL(x)), []);
  function path(x: string) {
    return x.startsWith("upload:") ? urls.current[+x.slice(7)] : mediaURL(name, x);
  }
  function filename(x: string) {
    return x.startsWith("upload:") ? files.current[+x.slice(7)].name : x;
  }
  const primary = [row[layout.kind]].flat().find((v) => typeof v === "string");
  function update(k: string, v: any) {
    mark(true);
    set({ ...row, [k]: v });
  }
  function attach(f: FieldDef, added: File[]) {
    if (!added.length) return;
    const keys = added.map((file) => {
      urls.current.push(URL.createObjectURL(file));
      return "upload:" + (files.current.push(file) - 1);
    });
    const old = [row[f.name]].flat().filter(Boolean);
    const audio = [row.input_audio].flat();
    if (f.primary && layout.kind === "video" && primary && audio.length === 1 && audio[0] === primary) {
      mark(true);
      set({ ...row, video: keys[0], input_audio: keys[0] });
    } else {
      update(f.name, f.multiple ? [...old, ...keys] : keys[0]);
    }
  }
  function close() {
    if (!busy && (!dirty || confirm("Discard your unsaved changes?"))) exit();
  }
  async function save(delta: number) {
    if (busy) return;
    if (!dirty) {
      move(delta);
      return;
    }
    wait(true);
    fail("");
    try {
      const item = advanced ? JSON.parse(raw) : { ...row };
      if (!advanced) for (const k in json) item[k] = json[k].trim() ? JSON.parse(json[k]) : null;
      const body = new FormData();
      // Only send attachments still used by the edited sample.
      const attachments: File[] = [];
      const keys = new Map<string, string>();
      function attachment(value: unknown) {
        if (typeof value !== "string" || !/^upload:\d+$/.test(value)) return value;
        if (!keys.has(value))
          keys.set(value, "upload:" + (attachments.push(files.current[Number(value.slice(7))]) - 1));
        return keys.get(value);
      }
      for (const field of mediaFields) {
        const value = item[field.name];
        if (value) item[field.name] = Array.isArray(value) ? value.map(attachment) : attachment(value);
      }
      body.append("item", JSON.stringify(item));
      body.append("index", String(sample.index));
      body.append("revision", revision);
      attachments.forEach((file) => body.append("files", file));
      await datasetApi.saveSample(name, body);
      mark(false);
      move(delta, true);
    } catch (e: any) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (e.key === "Escape") close();
      if ((e.ctrlKey || e.metaKey) && ["Enter", "s"].includes(e.key)) {
        e.preventDefault();
        void save(e.key === "Enter" && position + 1 < total ? 1 : 0);
      }
      if ((e.target as HTMLElement).closest("input,textarea,select,video,audio,[contenteditable]")) return;
      if (e.key === "ArrowRight" && position + 1 < total) void save(1);
      if (e.key === "ArrowLeft" && position) void save(-1);
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  });
  const fields = layout.fields;
  const audioField = fields.find((f) => f.name === "input_audio");
  const mediaFields = displayMediaFields(inputMediaFields(layout));
  function media(f: FieldDef) {
    const sources = f.name === "edit_image" && f.multiple;
    const entries = [row[f.name]].flat().filter(Boolean);
    const values = entries.map((x) => (typeof x === "string" ? x : x.image || x.video || x.audio || ""));
    function remove(index: number) {
      const remaining = entries.filter((_, i) => i !== index);
      update(f.name, remaining.length > 1 || (f.multiple && remaining.length) ? remaining : remaining[0]);
    }
    function reorder(from: number, to: number) {
      if (from === to || from < 0 || from >= entries.length) return;
      const next = [...entries];
      next.splice(to, 0, next.splice(from, 1)[0]);
      update(f.name, next);
    }
    return (
      <div key={f.name} className="min-w-0 rounded-lg border border-slate-700 bg-slate-950/40 p-4">
        <Field
          label={f.name}
          required={f.required}
          hint={sources || (f.primary && f.name === "image" && !f.multiple) ? undefined : f.description}
        >
          {sources && entries.length > 1 && <p className="text-sm text-slate-400">Drag images to reorder them.</p>}
          <div className={values.length > 1 ? "grid gap-3 sm:grid-cols-2" : ""}>
            {values.map((v, i) => (
              <div
                key={i}
                className="min-w-0 space-y-2 py-2"
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  const from = e.dataTransfer.getData("application/x-sample-" + f.name);
                  if (!busy && from) reorder(Number(from), i);
                }}
              >
                <div
                  className={sources && entries.length > 1 ? "cursor-grab active:cursor-grabbing" : undefined}
                  draggable={!!f.multiple && !busy}
                  onDragStart={(e) => e.dataTransfer.setData("application/x-sample-" + f.name, String(i))}
                >
                  <Media kind={mediaType(formats, filename(v))} path={filename(v)} src={path(v)} />
                </div>
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="min-w-16 flex-1 truncate" title={v}>
                    {filename(v)}
                  </span>
                  {!sources && f.multiple && i > 0 && (
                    <Button size="sm" variant="outline" onClick={() => reorder(i, i - 1)}>
                      Move up
                    </Button>
                  )}
                  {(!f.primary || entries.length > 1) && (
                    <button
                      type="button"
                      className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-red-400 hover:bg-red-400/10 hover:text-red-300 focus-visible:ring-2 focus-visible:ring-red-400 disabled:opacity-50"
                      aria-label={`Remove ${filename(v)} from this sample`}
                      title={`Remove ${filename(v)} from this sample`}
                      onClick={() => remove(i)}
                    >
                      <svg
                        aria-hidden="true"
                        width="16"
                        height="16"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="2"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      >
                        <path d="M3 6h18M9 6V3h6v3M5 6l1 14a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1l1-14M10 10v7m4-7v7" />
                      </svg>
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
          <MediaPicker
            formats={formats}
            field={f}
            hasValue={entries.length > 0}
            onPick={(added) => attach(f, added)}
          />
        </Field>
        {f.primary && layout.kind === "video" && primary && !primary.startsWith("upload:") && (
          <VideoTools
            src={path(primary)}
            onClip={(file) => attach(f, [file])}
            onAudio={audioField ? (file) => attach(audioField, [file]) : undefined}
          />
        )}
        {f.name === "input_audio" && primary && (
          <Button size="sm" variant="outline" onClick={() => update(f.name, primary)}>
            Use video audio
          </Button>
        )}
        {f.name.includes("mask") && primary && layout.kind === "image" && (
          <>
            <Button size="sm" variant="outline" onClick={() => draw(mask ? "" : f.name)}>
              Draw / preview mask
            </Button>
            {mask === f.name && (
              <Mask
                target={path(primary)}
                mask={values[0] ? path(values[0]) : undefined}
                save={(file) => {
                  attach(f, [file]);
                  draw("");
                }}
              />
            )}
          </>
        )}
      </div>
    );
  }
  return (
    <div role="dialog" aria-label="Sample editor" className="fixed inset-0 z-50 grid grid-cols-1 place-items-center bg-black/70 p-3">
      <fieldset
        disabled={busy}
        className="min-w-0 max-h-[94dvh] w-full max-w-5xl overflow-auto rounded-xl border border-slate-700 bg-slate-900 px-3 shadow-xl sm:px-5 [&_.text-xs]:text-sm [&_.leading-relaxed]:text-[13px]"
      >
        <div className="sticky top-0 z-10 mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-slate-700 bg-slate-900 py-3">
          <b className="text-lg font-semibold">
            Sample {position + 1} / {total}
          </b>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" disabled={!position} onClick={() => save(-1)}>
              ← Previous
            </Button>
            <Button onClick={() => save(0)}>
              Save
            </Button>
            <Button variant="outline" disabled={position + 1 >= total} onClick={() => save(1)}>
              Save & next →
            </Button>
            <Button variant="ghost" onClick={close}>
              Close
            </Button>
          </div>
        </div>
        {error && <p className="text-red-300">{error}</p>}
        {sample.errors.length > 0 && <p className="mb-3 text-sm text-red-300">{sample.errors.join(" · ")}</p>}
        {!advanced ? (
          <>
            <div inert={busy} className={mediaFields.length > 1 ? "grid gap-4 md:grid-cols-2" : ""}>
              {mediaFields.map(media)}
            </div>
            <div className="my-4">
              {fields
                .filter((f) => !isMedia(f) || f.source)
                .map((f) => (
                  <Field
                    key={f.name}
                    label={f.name}
                    hint={f.name === "prompt" ? undefined : f.description}
                    required={f.required}
                  >
                    {f.source ? (
                      <span className="text-xs text-emerald-300">Auto</span>
                    ) : f.type === "number" ? (
                      <input
                        type="number"
                        value={row[f.name] ?? ""}
                        onChange={(e) => update(f.name, e.target.value === "" ? undefined : Number(e.target.value))}
                      />
                    ) : f.type === "json" ? (
                      <textarea
                        className="w-full"
                        value={json[f.name] ?? JSON.stringify(row[f.name] ?? null)}
                        onChange={(e) => {
                          mark(true);
                          changeJSON({ ...json, [f.name]: e.target.value });
                        }}
                      />
                    ) : (
                      <textarea
                        aria-label={f.name}
                        className="w-full"
                        rows={3}
                        value={row[f.name] ?? ""}
                        onChange={(e) => update(f.name, e.target.value)}
                      />
                    )}
                  </Field>
                ))}
            </div>
          </>
        ) : (
          <textarea
            className="w-full font-mono text-sm"
            rows={14}
            value={raw}
            onChange={(e) => {
              mark(true);
              edit(e.target.value);
            }}
          />
        )}
        <div className="flex flex-wrap items-center gap-3 border-t border-slate-700 py-4 text-[13px] text-slate-400">
          <Button
            size="sm"
            variant="outline"
            disabled={dirty}
            onClick={() => {
              edit(JSON.stringify(row, null, 2));
              more(!advanced);
            }}
          >
            {advanced ? "Form" : "Advanced · JSON"}
          </Button>
          {dirty ? "Unsaved changes" : "← → navigate · Ctrl+S save · Ctrl+Enter save & next · Esc close"}
        </div>
      </fieldset>
    </div>
  );
}
