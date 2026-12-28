"use client";

import { useEffect, useRef, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { datasetApi } from "@/features/datasets/api";
import { Report, Sample } from "@/features/datasets/schema";
import { SampleBrowser } from "@/features/datasets/SampleBrowser";
import { useBeforeUnload } from "@/lib/useBeforeUnload";
import { BackToList, Button, Card, PageHeader } from "@/components/ui";
import { TemplatePicker, useCatalog } from "@/features/datasets/DatasetFormat";
import { DatasetImport } from "@/features/datasets/DatasetImport";
import { SampleEditor } from "@/features/datasets/SampleEditor";
import { DatasetAction } from "@/features/datasets/DatasetActions";

const PAGE_SIZE = 24;

export default function DatasetDetailPage() {
  const params = useParams<{ name: string }>();
  const name = decodeURIComponent(params.name);
  return <DatasetWorkspace key={name} name={name} />;
}

function DatasetWorkspace({ name }: { name: string }) {
  const [caption, setCaption] = useState(false);
  const [metadataDirty, setMetadataDirty] = useState(false);
  const [selection, setSelection] = useState<Set<number>>();
  const [batchBusy, setBatchBusy] = useState(false);

  const router = useRouter();
  const { data, error } = useCatalog();
  const [report, setReport] = useState<Report>();
  const [page, goto] = useState(1);
  const [filter, status] = useState("");
  const [search, find] = useState("");
  const [view, show] = useState("Grid");
  const metadata = view === "Metadata";
  const [savingInputs, setSavingInputs] = useState(false);
  const [inputError, setInputError] = useState("");
  const [message, notify] = useState("");
  const [waiting, wait] = useState(true);
  const [refresh, setRefresh] = useState(0);
  const [force, setForce] = useState(false);
  const pendingMove = useRef<{ index: number; delta: number } | null>(null);
  const [upload, open] = useState(false);
  const [editing, select] = useState<Sample>();
  const editingOffset = report?.records.findIndex((s) => s.index === editing?.index) ?? -1;
  const [drafts, write] = useState<Record<number, string>>({});
  const [issue, fail] = useState("");
  const draftCount = Object.keys(drafts).length;
  const dirty = metadataDirty || draftCount > 0;
  const busy = waiting || batchBusy || savingInputs;
  useBeforeUnload(dirty);
  useEffect(() => {
    if (!dirty) return;
    function beforeNavigate(e: MouseEvent) {
      if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
      const link = e.target instanceof Element && e.target.closest("a[href]:not([download]):not([target])");
      if (link && !clean()) e.preventDefault();
    }
    document.addEventListener("click", beforeNavigate, true);
    return () => document.removeEventListener("click", beforeNavigate, true);
  }, [dirty, metadataDirty, batchBusy]);
  function clean() {
    if (batchBusy) return false;
    if (metadataDirty) {
      if (!confirm("Discard unsaved metadata edits?")) return false;
      setMetadataDirty(false);
      show("Grid");
    }
    if (draftCount && !confirm("Discard unsaved table edits?")) return false;
    write({});
    return true;
  }
  useEffect(() => {
    let active = true;
    wait(true);
    fail("");
    const id = setTimeout(
      () =>
        datasetApi.samples(name, {
          page: String(page),
          size: String(PAGE_SIZE),
          status: filter,
          search,
          refresh: String(force),
        })
          .then((r) => {
            if (active) {
              setReport(r);
              const move = pendingMove.current;
              if (move) {
                const next = move.delta > 0
                  ? r.records.find((s) => s.index > move.index)
                  : [...r.records].reverse().find((s) => s.index < move.index);
                if (!next && move.delta > 0 && page * PAGE_SIZE < r.total) {
                  goto(page + 1);
                  return;
                }
                pendingMove.current = null;
                select(next);
              }
              const lastPage = Math.max(1, Math.ceil(r.total / PAGE_SIZE));
              if (page > lastPage) goto(lastPage);
            }
          })
          .catch((e) => {
            if (active) {
              pendingMove.current = null;
              setReport(undefined);
              fail(e.message);
            }
          })
          .finally(() => {
            if (active) {
              wait(false);
              setForce(false);
            }
          }),
      search && !pendingMove.current ? 300 : 0,
    );
    return () => {
      active = false;
      clearTimeout(id);
    };
  }, [name, page, filter, search, refresh]);
  useEffect(() => {
    setSelection(undefined);
  }, [report?.revision, filter, search, report?.layout.template, report?.layout.model]);
  const layout = report?.layout;
  const count = report?.counts;
  function reload() {
    wait(true);
    setRefresh((x) => x + 1);
  }
  async function saveInputs(model: string, template: string) {
    if (savingInputs || !clean()) return;
    setSavingInputs(true);
    setInputError("");
    try {
      await datasetApi.saveInputs(name, model, template);
      reload();
      goto(1);
      status("");
    } catch (e: any) {
      setInputError("Could not save training inputs. " + e.message);
    } finally {
      setSavingInputs(false);
    }
  }
  function pick(sample: Sample) {
    if (clean()) select(sample);
  }
  function move(delta: number, saved = false) {
    if (!editing || !report) return;
    const adjacent = report.records[editingOffset + delta];
    if (delta && adjacent && !saved) {
      select(adjacent);
      return;
    }
    select(undefined);
    if (delta) {
      pendingMove.current = { index: editing.index, delta };
      // Saving may remove the current row from the filtered results.
      if (!adjacent && !(saved && delta > 0 && (filter || search))) {
        goto(page + delta);
        return;
      }
    }
    if (saved) reload();
  }
  async function saveTable() {
    if (!report || busy || !draftCount) return;
    setBatchBusy(true);
    try {
      const changes = report.records
        .filter((x) => x.index in drafts)
        .map((x) => ({ index: x.index, item: { ...x.item, prompt: drafts[x.index] } }));
      await datasetApi.patchSamples(name, report.revision, { changes });
      write({});
      reload();
    } catch (e: any) {
      fail(e.message);
    } finally {
      setBatchBusy(false);
    }
  }
  function startImport() {
    if (clean()) open(true);
  }
  function activate(s: Sample) {
    if (!selection) return void pick(s);
    const next = new Set(selection);
    if (!next.delete(s.index)) next.add(s.index);
    setSelection(next);
  }
  async function selectAll() {
    if (!report) return;
    setBatchBusy(true);
    try {
      const params = new URLSearchParams({
        status: filter,
        search,
        indices_only: "true",
      });
      const data = await datasetApi.selectedIndices(name, params);
      if (data.revision !== report.revision) throw Error("Dataset changed. Refresh before selecting samples.");
      setSelection(new Set(data.indices));
    } catch (e: any) {
      fail(e.message);
    } finally {
      setBatchBusy(false);
    }
  }
  async function removeSelected() {
    if (
      !selection?.size ||
      !report ||
      !confirm(`Permanently delete ${selection.size} selected samples and their local files? Shared files will be kept.`)
    )
      return;
    setBatchBusy(true);
    try {
      await datasetApi.patchSamples(name, report.revision, { remove: [...selection] });
      notify(`Deleted ${selection.size} samples.`);
      setSelection(undefined);
      reload();
    } catch (e: any) {
      fail(e.message);
    } finally {
      setBatchBusy(false);
    }
  }
  const formats = data?.formats;
  return (
    <div className="mx-auto w-full max-w-screen-2xl space-y-4 p-3 sm:p-4 lg:p-6">
      <BackToList href="/datasets" />
      <PageHeader
        title={<span className="break-all text-[22px]">{name}</span>}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {!selection && (
              <Button variant="outline" disabled={busy || !count?.total} onClick={() => clean() && setCaption(true)}>
                Auto-Caption
              </Button>
            )}
            <Button disabled={!layout || busy || !!selection} onClick={startImport}>
              Import data
            </Button>
          </div>
        }
      />
      {(issue || error) && (
        <p role="alert" className="rounded border border-red-500/30 p-3 text-sm text-red-300">
          {issue || error}{" "}
          <Button variant="outline" disabled={busy} onClick={() => clean() && reload()}>
            Retry
          </Button>
        </p>
      )}
      {message && <p className="text-sm text-emerald-300">{message}</p>}
      {waiting && <div className="text-sm text-blue-300">Checking samples…</div>}
      {report && layout && count && (
        <div className="grid min-w-0 grid-cols-1 items-start gap-5 xl:grid-cols-[330px_minmax(0,1fr)]">
          <div className="order-last min-w-0 space-y-5 xl:order-first">
            <Card
              title={<span className="text-base">Training Inputs</span>}
              actions={
                <span className="rounded-full bg-slate-800 px-3 py-1 text-[13px] capitalize text-slate-200">
                  {layout.kind}
                </span>
              }
            >
              {data && (
                <fieldset disabled={busy} className="min-w-0">
                  <TemplatePicker
                    data={data}
                    activeLayout={layout}
                    kind={layout.kind}
                    model={layout.model}
                    template={layout.template}
                    onChange={saveInputs}
                  />
                </fieldset>
              )}
              {savingInputs && <p className="mt-2 text-sm text-slate-400">Saving…</p>}
              {inputError && <p role="alert" className="mt-2 text-sm text-red-300">{inputError}</p>}
            </Card>
            <Card title={<span className="text-base">Training Readiness</span>}>
              <div className="flex justify-between text-sm">
                <span>Valid samples</span>
                <b>
                  {count.ready} / {count.total}
                </b>
              </div>
              <div className="my-3 h-2 overflow-hidden rounded bg-slate-700">
                <div
                  className="h-full bg-emerald-400"
                  style={{ width: (100 * count.ready) / (count.total || 1) + "%" }}
                />
              </div>
              <div className="mb-3 space-y-1 text-sm">
                {[
                  ["errors", "Invalid samples", count.errors],
                  ["empty", "Empty prompts", count.empty],
                ].map(([k, t, v]) => (
                  <button
                    aria-pressed={filter === k}
                    className={`flex w-full items-center justify-between rounded-md px-2 py-1.5 hover:bg-slate-800 ${filter === k ? "bg-slate-800 text-blue-300" : "text-slate-200"}`}
                    key={k}
                    onClick={() => {
                      if (clean()) {
                        if (metadata) show("Grid");
                        status(filter === k ? "" : String(k));
                        goto(1);
                        find("");
                      }
                    }}
                  >
                    <span>{t}</span>
                    <span
                      className={`tabular-nums ${v ? (k === "errors" ? "text-red-300" : "text-amber-300") : "text-slate-400"}`}
                    >
                      {v}
                    </span>
                  </button>
                ))}
              </div>
              <Button
                className="h-10 w-full justify-center"
                disabled={!count.total || busy || dirty}
                onClick={() => router.push("/tasks/new?" + new URLSearchParams({ dataset: name, model: layout.model }))}
              >
                Create training task →
              </Button>
            </Card>
          </div>
          <Card
            title={
              <span className="flex items-center gap-2 text-base">
                Samples
                <span className="rounded-full bg-slate-800 px-2.5 py-0.5 text-sm font-normal text-slate-300">
                  {metadata || report.total === count.total ? count.total : `${report.total} of ${count.total}`}
                </span>
              </span>
            }
            actions={
              <div className="flex max-w-full gap-1 rounded-lg border border-slate-700 bg-slate-950/50 p-1">
                {["Grid", "Table", "Editor", "Metadata"].map((v) => (
                  <Button
                    key={v}
                    variant={view === v ? "secondary" : "ghost"}
                    className="justify-center max-sm:px-1.5 max-sm:text-xs"
                    disabled={busy || !!selection || (v === "Editor" && !report.records.length)}
                    onClick={() => {
                      if (v === view) return;
                      if (v === "Editor") void pick(report.records[0]);
                      else if (clean()) show(v);
                    }}
                  >
                    {v}
                  </Button>
                ))}
              </div>
            }
          >
            {metadata && formats ? (
              <DatasetAction
                kind={report.layout.kind}
                key={report.revision}
                action="metadata"
                name={name}
                revision={report.revision}
                onDirty={setMetadataDirty}
                close={(msg) => {
                  setMetadataDirty(false);
                  notify(msg || "");
                  reload();
                }}
              />
            ) : selection ? (
              <div className="mb-4 flex flex-wrap items-center gap-2">
                <span className="mr-auto text-sm text-slate-300">{selection.size} selected</span>
                <Button
                  variant="outline"
                  disabled={busy}
                  onClick={() => (selection.size === report.total ? setSelection(new Set()) : selectAll())}
                >
                  {selection.size === report.total ? "Clear selection" : `Select all (${report.total})`}
                </Button>
                <Button disabled={busy || !selection.size} onClick={() => setCaption(true)}>
                  Auto-Caption
                </Button>
                <Button variant="danger" disabled={busy || !selection.size} onClick={removeSelected}>
                  Delete
                </Button>
                <Button variant="ghost" disabled={batchBusy} onClick={() => setSelection(undefined)}>
                  Cancel
                </Button>
              </div>
            ) : (
              <div className="mb-4 flex flex-wrap gap-2">
                <input
                  className="min-w-0 flex-[1_1_200px]"
                  aria-label="Search samples"
                  disabled={batchBusy}
                  placeholder="Search files or prompts"
                  value={search}
                  onChange={(e) => {
                    if (clean()) {
                      find(e.target.value);
                      goto(1);
                    }
                  }}
                />
                <select
                  aria-label="Filter samples"
                  disabled={batchBusy}
                  value={filter}
                  onChange={(e) => {
                    if (clean()) {
                      status(e.target.value);
                      goto(1);
                    }
                  }}
                >
                  <option value="">All samples</option>
                  <option value="ready">Valid samples</option>
                  <option value="errors">Invalid samples</option>
                  <option value="empty">Empty prompts</option>
                </select>
                <Button
                  variant="outline"
                  disabled={busy || !report.total}
                  onClick={() => {
                    if (clean()) setSelection(new Set());
                  }}
                >
                  Select
                </Button>
                <Button
                  variant="outline"
                  onClick={() => {
                    if (clean()) {
                      setForce(true);
                      reload();
                    }
                  }}
                >
                  Refresh
                </Button>
              </div>
            )}
            {metadata ? null : !report.total ? (
              <div className="rounded-lg border border-dashed border-slate-700 bg-slate-950/30 px-4 py-12 text-center sm:py-16">
                <p className="mb-2 text-base font-semibold">
                  {count.total ? "No matching samples" : "Add your first samples"}
                </p>
                <p className="mx-auto mb-5 max-w-sm text-sm leading-6 text-slate-300">
                  {count.total
                    ? "Try another search or clear the filters."
                    : "Import files, paired folders or an existing dataset with metadata."}
                </p>
                {count.total ? (
                  <Button
                    variant="outline"
                    onClick={() => {
                      find("");
                      status("");
                      goto(1);
                    }}
                  >
                    Clear filters
                  </Button>
                ) : (
                  <Button disabled={busy} onClick={startImport}>
                    Import samples
                  </Button>
                )}
              </div>
            ) : (
              <SampleBrowser
                name={name}
                report={report}
                formats={formats}
                view={view}
                busy={busy}
                selection={selection}
                activate={activate}
                drafts={drafts}
                write={write}
                saveTable={saveTable}
              />
            )}
            {!metadata && report.total > PAGE_SIZE && (
              <div className="mt-4 flex flex-wrap items-center justify-end gap-3 text-sm">
                <Button variant="outline" disabled={page === 1 || busy} onClick={() => clean() && goto(page - 1)}>
                  Previous
                </Button>
                {page} / {Math.max(1, Math.ceil(report.total / PAGE_SIZE))}
                <Button
                  variant="outline"
                  disabled={page * PAGE_SIZE >= report.total || busy}
                  onClick={() => clean() && goto(page + 1)}
                >
                  Next
                </Button>
              </div>
            )}
          </Card>
        </div>
      )}
      {caption && report && formats && (
        <DatasetAction
          kind={report.layout.kind}
          name={name}
          action="caption"
          selection={selection}
          revision={report.revision}
          close={(msg) => {
            setCaption(false);
            if (msg) {
              notify(msg);
              setSelection(undefined);
              reload();
            }
          }}
        />
      )}
      {editing && report && layout && formats && (
        <SampleEditor
          formats={formats}
          key={editing.index}
          name={name}
          layout={layout}
          sample={editing}
          revision={report.revision}
          position={(page - 1) * PAGE_SIZE + editingOffset}
          total={report.total}
          exit={() => select(undefined)}
          move={move}
        />
      )}
      {upload && layout && report && formats && (
        <DatasetImport
          formats={formats}
          revision={report.counts.total ? report.revision : undefined}
          name={name}
          layout={layout}
          close={(changed) => {
            open(false);
            if (changed) {
              notify("Import complete. Review your samples below.");
              goto(1);
              find("");
              status("");
              reload();
            }
          }}
        />
      )}
    </div>
  );
}
