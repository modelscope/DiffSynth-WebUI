"use client";
import { useRef, useState } from "react";
import { datasetApi, importURL } from "./api";
import { Formats, extensionsFor, mediaType, Layout, inputMediaFields, displayMediaFields, exampleRecord, ImportIndex, ImportPlan } from "./schema";
import { Button } from "@/components/ui";
import { Media } from "./SampleMedia";

const labels = ["Files", "Folder", "Studio example"];

function FileReport({ title, entries, count, url }: { title: string; entries: string[]; count: number; url: string }) {
  if (!entries.length) return null;
  return (
    <details className="text-amber-300">
      <summary>{title}</summary>
      {count > entries.length && (
        <p className="my-1 text-sm">
          Showing the first {entries.length} of {count}.{" "}
          <a className="text-blue-300 hover:underline" href={url}>
            Download full list
          </a>
        </p>
      )}
      <pre className="max-h-36 overflow-auto">{entries.join("\n")}</pre>
    </details>
  );
}

function FolderGuide({ layout, formats }: { layout: Layout; formats: Formats }) {
  const mediaExtensions = formats.media;
  const fields = layout.fields.filter((f) => !f.source);
  const supported = (type: string) => formats.folder_types.includes(type);
  const examples: [string, string, string][] = [];
  const required = fields.filter((f) => f.required && !f.primary);
  const metadataOnly = required.filter((f) => !supported(f.type)).map((f) => f.name);
  const recommended = metadataOnly.length ? "Metadata" : required.length ? "Field folders" : "Media files";
  const metadata = exampleRecord(layout, true);
  const maskHint = fields.find((f) => f.name === "wantodance_keyframes_mask")?.description;
  const paths = fields
    .filter((f) => supported(f.type))
    .map((f) => {
      const ext = f.type === "text" ? ".txt" : mediaExtensions[f.type][0];
      return f.multiple ? `${f.name}/001/01${ext}\n${f.name}/001/02${ext}` : `${f.name}/001${ext}`;
    });
  examples.push([
    "Media files",
    `001${mediaExtensions[layout.kind][0]}\n001.txt`,
    "Each media file creates one sample. Use unique base names within each folder. A matching TXT prompt is optional. You can fill in other fields later.",
  ]);
  examples.push([
    "Field folders",
    paths.join("\n"),
    "Put all files for each field in a folder named after that field. Match filenames across folders, ignoring extensions. Only the target folder is required.",
  ]);
  examples.push([
    "Metadata",
    JSON.stringify(metadata, null, 2),
    "Place metadata.json, metadata.csv or metadata.jsonl at the folder root. Use relative paths to group files into samples. Each target path can appear in only one sample. Folder names and filenames can differ.",
  ]);
  return (
    <section className="space-y-3">
      <h3 className="font-medium">Supported folder formats</h3>
      <div className="grid gap-3 md:grid-cols-[repeat(auto-fit,minmax(230px,1fr))]">
        {examples.map(([title, example, hint]) => (
          <div
            key={title}
            className={`min-w-0 space-y-2 rounded-lg border p-3 ${title === recommended ? "border-blue-500 bg-blue-500/5" : "border-slate-700"}`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="font-medium text-blue-300">{title}</h4>
              {title === recommended && (
                <span className="rounded bg-blue-500/15 px-2 py-0.5 text-xs font-medium text-blue-200">Recommended</span>
              )}
            </div>
            <pre className="max-h-52 overflow-auto whitespace-pre-wrap break-all rounded bg-slate-950 p-3 text-xs leading-5">
              {example}
            </pre>
            <p className="text-sm leading-5 text-slate-300">{hint}</p>
            {title === "Metadata" && maskHint && <p className="text-sm text-slate-300">{maskHint}</p>}
            {title === "Field folders" && metadataOnly.length > 0 && (
              <p className="break-words text-sm text-amber-300">
                Use Metadata to include <code>{metadataOnly.join(", ")}</code> during import.
              </p>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}

export function DatasetImport({
  name,
  layout,
  formats,
  revision,
  close,
}: {
  name: string;
  layout: Layout;
  formats: Formats;
  revision?: string;
  close: (changed: boolean) => void;
}) {
  const [mode, tab] = useState(0);
  const studio = mode === 2;
  const [files, pick] = useState<File[]>([]);
  const [index, setIndex] = useState<ImportIndex>();
  const [plan, setPlan] = useState<ImportPlan>();
  const picker = useRef<HTMLInputElement>(null);
  const [error, fail] = useState("");
  const [busy, wait] = useState(false);
  const [paging, setPaging] = useState(false);
  const [metadata, showMetadata] = useState(false);
  const [page, setPage] = useState(0);
  const media = inputMediaFields(layout);
  const [field, setField] = useState(layout.kind);
  const options = [...media, ...layout.fields.filter((f) => f.name === "prompt" && !f.source)];
  const input = options.find((f) => !f.primary && f.name === field);
  const type = input?.type || layout.kind;
  const extensions = extensionsFor(formats, type, !input);
  const unit = field === "prompt" ? "TXT file" : type === "audio" || type === "media" ? type + " file" : type;
  const url = index ? importURL(name, index.token) : "";
  async function act(fn: () => Promise<void>) {
    wait(true);
    fail("");
    try {
      await fn();
    } catch (e: any) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  function reset() {
    if (index) void datasetApi.cancel(name, index.token).catch(() => {});
    setIndex(undefined);
    setPlan(undefined);
    setPage(0);
    showMetadata(false);
    pick([]);
    fail("");
  }
  function selectFiles(selected: File[]) {
    const invalid = selected.find((f) => !extensions.some((ext) => f.name.toLowerCase().endsWith(ext)));
    fail(invalid ? `Choose only ${unit}s. Unsupported file: ${invalid.name}` : "");
    pick(invalid ? [] : selected);
  }
  async function fillMissing(useVideo = false) {
    if (!revision) return;
    const fd = new FormData();
    fd.set("field", field);
    fd.set("revision", revision);
    fd.set("use_video", String(useVideo));
    if (!useVideo) files.forEach((f) => fd.append("filenames", f.name));
    const { matched, skipped } = await datasetApi.repair(name, fd);
    const skipNote = skipped ? ` ${skipped} selected ${skipped === 1 ? "file" : "files"} will be skipped.` : "";
    if (!matched) throw Error("No empty inputs matched." + skipNote + " Check filenames and existing inputs.");
    const question = useVideo
      ? `Use video audio for ${matched} ${matched === 1 ? "sample" : "samples"}?`
      : field === "prompt"
        ? `${matched} TXT ${matched === 1 ? "filename matches" : "filenames match"}. Fill empty prompts? Empty TXT files are ignored.`
        : `Fill ${matched} missing ${field} ${matched === 1 ? "input" : "inputs"}?`;
    if (!confirm(question + skipNote + " Existing inputs will be kept.")) return;
    fd.delete("filenames");
    fd.set("apply", "true");
    if (!useVideo) files.forEach((f) => fd.append("files", f));
    const result = await datasetApi.repair(name, fd);
    if (field === "prompt" && !result.matched) throw Error("No non-empty TXT files matched.");
    if (field === "prompt" && result.matched < matched)
      alert(`Filled ${result.matched} of ${matched} matched prompts. Empty TXT files were skipped.`);
    close(true);
  }
  async function scan() {
    if (mode === 0 && input) return fillMissing();
    const fd = new FormData();
    if (!studio) {
      files.forEach((f) => fd.append("files", f));
      if (mode === 0) {
        await datasetApi.upload(name, fd);
        close(true);
        return;
      }
      fd.append("paths", JSON.stringify(files.map((f) => f.webkitRelativePath)));
    } else {
      fd.append("example", "true");
    }
    const data = await datasetApi.scan(name, fd);
    pick([]);
    setIndex(data);
    await preview(0, data.token);
  }
  async function preview(next: number, token = index?.token) {
    const result = await datasetApi.preview(name, token, next + 1);
    setPlan(result);
    setPage(next);
  }
  async function turnPage(next: number) {
    setPaging(true);
    await act(() => preview(next));
    setPaging(false);
  }
  const targetsOnly = !!plan?.deferred_fields.length;
  const previewMedia = targetsOnly ? media.filter((f) => f.primary) : displayMediaFields(media);
  async function commit() {
    await datasetApi.commit(name, index?.token, targetsOnly);
    close(true);
  }
  const disabled = busy || (studio ? !layout.model : !files.length);
  return (
    <div className="fixed inset-0 z-50 grid grid-cols-1 place-items-center bg-black/70 p-3">
      <div
        role="dialog"
        aria-label="Import data"
        className="max-h-[92dvh] w-full max-w-5xl space-y-4 overflow-y-auto rounded-xl border border-slate-700 bg-slate-900 p-3 text-sm leading-6 shadow-xl sm:p-5 [&_input]:max-w-full [&_select]:max-w-full [&_.leading-relaxed]:text-[13px]"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-700 pb-3">
          <h2 className="text-lg font-semibold">
            Import data · {layout.title}
            {layout.model && ` · ${layout.model}`}
          </h2>
          <Button
            variant="ghost"
            disabled={busy}
            onClick={() => {
              reset();
              close(false);
            }}
          >
            Cancel
          </Button>
        </div>
        {!index ? (
          <>
            <div className="flex flex-wrap gap-2">
              {labels.map((l, i) => (
                <Button
                  key={l}
                  variant={mode === i ? "primary" : "outline"}
                  disabled={busy}
                  onClick={() => {
                    tab(i);
                    setField(layout.kind);
                    pick([]);
                    fail("");
                  }}
                >
                  {l}
                </Button>
              ))}
            </div>
            {mode === 1 && <FolderGuide layout={layout} formats={formats} />}
            {!studio ? (
              <div
                key={mode}
                className="space-y-4 rounded-lg border border-dashed border-slate-600 bg-slate-950/40 p-4 sm:p-6"
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  if (mode === 0 && !busy) selectFiles(Array.from(e.dataTransfer.files));
                }}
              >
                {mode === 0 && (
                  <>
                    {revision && (
                      <label className="block max-w-sm space-y-1">
                        <span className="font-medium">Import as</span>
                        <select
                          className="w-full"
                          value={field}
                          disabled={busy}
                          onChange={(e) => {
                            setField(e.target.value);
                            pick([]);
                            fail("");
                          }}
                        >
                          {options.map((f) => (
                            <option key={f.name} value={f.name}>
                              {f.name} · {f.primary ? "Add new samples" : f.name === "prompt" ? "Fill missing prompts" : "Fill missing inputs"}
                            </option>
                          ))}
                        </select>
                      </label>
                    )}
                    <p>
                      {field === "prompt"
                        ? "Choose UTF-8 TXT files named after the targets. Only empty prompts are filled."
                        : input
                          ? "Match one file per sample by filename, ignoring extensions. Existing inputs are kept."
                          : `Drop ${unit}s here or choose files below. Each file becomes a target ${layout.kind}.`}
                    </p>
                    {input?.multiple && (
                      <p className="text-sm text-slate-300">
                        To add multiple {field === "edit_image" ? "reference images" : "files per sample"}, use Folder or the sample editor.
                      </p>
                    )}
                  </>
                )}
                <Button variant="outline" disabled={busy} onClick={() => picker.current?.click()}>
                  {mode === 0 ? "Choose files" : "Choose folder"}
                </Button>
                <input
                  ref={picker}
                  hidden
                  type="file"
                  multiple
                  disabled={busy}
                  {...(mode === 0 ? { accept: extensions.join(",") } : { webkitdirectory: "" })}
                  onChange={(e) => {
                    const selected = Array.from(e.target.files || []);
                    e.target.value = "";
                    if (mode === 0) return selectFiles(selected);
                    const archive = selected.find((f) =>
                      formats.archives.some((ext) => f.name.toLowerCase().endsWith(ext)),
                    );
                    fail(archive ? `Extract ${archive.name} locally and choose the uncompressed folder.` : "");
                    pick(archive ? [] : selected);
                  }}
                />
                <p className="text-slate-400">
                  {mode === 1 && files.length > 0 && files[0].webkitRelativePath.split("/")[0] + " · "}
                  {files.length} {files.length === 1 ? "file" : "files"} selected{" "}
                  {files.length > 0 && (
                    <button className="text-blue-300" disabled={busy} onClick={() => pick([])}>
                      Clear
                    </button>
                  )}
                </p>
              </div>
            ) : (
              <p>
                {layout.model
                  ? "Download the example training dataset from DiffSynth-Studio."
                  : "Choose a target model in the dataset panel first."}
              </p>
            )}
            <Button disabled={disabled} onClick={() => act(scan)}>
              {mode === 0
                ? input
                  ? "Preview matches"
                  : busy
                    ? "Uploading…"
                    : files.length
                      ? `Upload ${files.length} ${unit}${files.length === 1 ? "" : "s"}`
                      : "Upload files"
                : busy
                  ? "Reading files…"
                  : studio
                    ? "Load example"
                    : "Preview"}
            </Button>
            {mode === 0 && field === "input_audio" && layout.kind === "video" && (
              <Button className="ml-2" variant="outline" disabled={busy} onClick={() => act(() => fillMissing(true))}>
                Use video audio
              </Button>
            )}
          </>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>
                {plan
                  ? `${plan.total} ${plan.total === 1 ? "sample" : "samples"}${studio ? "" : " · " + plan.format}`
                  : busy
                    ? "Reading samples…"
                    : ""}
              </span>
              {studio ? (
                <a className="text-blue-300 hover:underline" href={url + "/download"}>
                  Download example ZIP
                </a>
              ) : (
                <Button variant="outline" disabled={busy} onClick={reset}>
                  Choose another folder
                </Button>
              )}
            </div>
            {index.ignored_json.length > 0 && (
              <p className="break-words text-amber-300">
                Ignoring {index.ignored_json.join(", ")}. To use a JSON file as metadata, rename it to metadata.json,
                place it at the folder root and upload the folder again.
              </p>
            )}
            {plan && (
              <>
                {plan.folder_hint && !targetsOnly && <p className="text-amber-300">{plan.folder_hint}</p>}
                {targetsOnly && (
                  <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-amber-200">
                    <p>{plan.folder_hint || `Each ${unit} below will create a separate sample in ${layout.kind}.`}</p>
                    <p>
                      You can add <code>{plan.deferred_fields.join(", ")}</code> later.
                    </p>
                  </div>
                )}
                <FileReport
                  title={`Missing files in extra fields (${plan.unresolved_count}). Their paths will be kept.`}
                  entries={plan.unresolved}
                  count={plan.unresolved_count}
                  url={url + "/reports/unresolved"}
                />
                {!studio && (
                  <FileReport
                    title={`${plan.format === "Field folders" ? "Unmatched files" : "Unused media"} (${plan.unmatched_count}) will be skipped`}
                    entries={plan.unmatched}
                    count={plan.unmatched_count}
                    url={url + "/reports/unmatched"}
                  />
                )}
                {!studio && (
                  <div className="flex gap-2">
                    {["Samples", "Metadata"].map((label, i) => (
                      <Button
                        key={label}
                        variant={metadata === !!i ? "primary" : "outline"}
                        aria-pressed={metadata === !!i}
                        onClick={() => showMetadata(!!i)}
                      >
                        {label}
                      </Button>
                    ))}
                  </div>
                )}
                {metadata ? (
                  <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-slate-950 p-3">
                    {plan.rows.map((row) => JSON.stringify(row)).join("\n")}
                  </pre>
                ) : (
                  plan.rows.map((item, offset) => {
                    const i = page * plan.page_size + offset;
                    return (
                      <div key={i} className="flex flex-wrap items-center gap-3 border-b border-slate-700 py-2">
                        <span>#{i + 1}</span>
                        {previewMedia.map((f) => (
                          <div key={f.name} className="w-32 break-words text-sm">
                            {(!studio || media.length > 1) && f.name}
                            {!item[f.name] && <div className="text-slate-400">—</div>}
                            {[item[f.name]]
                              .flat()
                              .flatMap((x) => (typeof x === "object" && x ? [x.image, x.audio, x.video] : [x]))
                              .map((x) => plan.sources[x])
                              .filter((x) => typeof x === "string")
                              .map((x, j) => (
                                <Media
                                  key={j}
                                  kind={mediaType(formats, x)}
                                  path={x}
                                  src={url + "/media/" + x.split("/").map(encodeURIComponent).join("/")}
                                />
                              ))}
                          </div>
                        ))}
                        <div className="min-w-36 flex-1 break-all">
                          {String(item.prompt || "No prompt")}
                          {!targetsOnly && !studio && plan.issues[offset].length > 0 && (
                            <div className="text-amber-300">{plan.issues[offset].join(" · ")}</div>
                          )}
                        </div>
                      </div>
                    );
                  })
                )}
                <div className="flex flex-wrap items-center gap-2">
                  {plan.total > plan.page_size && (
                    <>
                      <Button variant="outline" disabled={busy || !page} onClick={() => turnPage(page - 1)}>
                        Previous
                      </Button>
                      <span>
                        {page + 1} / {Math.ceil(plan.total / plan.page_size)}
                      </span>
                      <Button
                        variant="outline"
                        disabled={busy || (page + 1) * plan.page_size >= plan.total}
                        onClick={() => turnPage(page + 1)}
                      >
                        Next
                      </Button>
                    </>
                  )}
                  <Button disabled={busy} onClick={() => act(commit)}>
                    {busy
                      ? paging
                        ? "Loading…"
                        : "Importing…"
                      : targetsOnly
                        ? `Import ${plan.total} ${unit}${plan.total === 1 ? " as a target" : "s as targets"}`
                        : `Import ${plan.total} ${plan.total === 1 ? "sample" : "samples"}`}
                  </Button>
                </div>
                {!targetsOnly && !studio && plan.has_issues && (
                  <p className="text-sm text-slate-300">You can correct these samples after import.</p>
                )}
              </>
            )}
          </>
        )}
        {error && (
          <p role="alert" className="sticky bottom-0 whitespace-pre-wrap rounded bg-slate-900 p-2 text-red-300">
            {error}
          </p>
        )}
      </div>
    </div>
  );
}
