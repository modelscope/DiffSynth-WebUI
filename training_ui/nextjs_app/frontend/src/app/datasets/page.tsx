"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { DatasetField, TemplatePicker, useCatalog } from "@/features/datasets/DatasetFormat";
import Link from "next/link";
import { datasetApi } from "@/features/datasets/api";
import { Button, Card, EmptyState, Pagination, PageHeader } from "@/components/ui";

const KINDS = ["image", "video", "audio"];

const typeColors: Record<string, string> = {
  image: "bg-blue-400/10 text-blue-300",
  video: "bg-indigo-400/10 text-indigo-300",
  audio: "bg-emerald-400/10 text-emerald-300",
};

export default function DatasetsPage() {
  const [datasets, setDatasets] = useState<any[]>([]);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [total, setTotal] = useState(0);
  const [pages, setPages] = useState(0);
  const [newName, setNewName] = useState("");
  const { data, error } = useCatalog();
  const templateTitles = new Map(data?.templates.map((t) => [t.template, t.title]));
  const router = useRouter();
  const [template, setTemplate] = useState("general");
  const [model, setModel] = useState("");
  const [newKind, setNewKind] = useState("image");
  const [listError, setListError] = useState("");
  const [createError, setCreateError] = useState("");

  async function reload() {
    try {
      const r = await datasetApi.listDatasets(page, pageSize);
      const lastPage = Math.max(1, r.pages);
      if (page > lastPage) return setPage(lastPage);
      setListError("");
      setDatasets(r.datasets || []);
      setTotal(r.total || 0);
      setPages(r.pages || 0);
    } catch (e: any) {
      setListError("Failed to load: " + e.message);
    }
  }
  useEffect(() => {
    reload();
  }, [page, pageSize]);

  async function onCreate() {
    if (!newName.trim()) {
      setCreateError("Enter a dataset name");
      return;
    }
    setCreateError("");
    try {
      await datasetApi.createDataset(newName.trim(), newKind, template, model);
      router.push("/datasets/" + encodeURIComponent(newName.trim()));
    } catch (e: any) {
      const msg = String(e?.message || "");
      if (msg.includes("already exists")) {
        setCreateError("The dataset already exists. Choose another name.");
      } else {
        setCreateError("Failed to create the dataset. Try again later.");
      }
    }
  }

  async function onDelete(name: string) {
    if (!confirm(`Delete dataset [${name}]?`)) return;
    try {
      await datasetApi.deleteDataset(name);
      reload();
    } catch (e: any) {
      setListError("Failed to delete: " + e.message);
    }
  }

  return (
    <div className="mx-auto w-full max-w-screen-2xl p-3 sm:p-4 lg:p-6">
      <PageHeader title={<span className="text-[22px]">Training Datasets</span>} />

      <div className="grid min-w-0 grid-cols-1 items-start gap-5 xl:grid-cols-[380px_minmax(0,1fr)]">
        <Card title={<span className="text-base">Create Dataset</span>} className="[&_input]:h-10 [&_select]:h-10">
          <DatasetField label="Dataset Name" required>
            <input
              className="w-full"
              id="Dataset-Name"
              placeholder="Enter dataset name"
              required
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
            />
          </DatasetField>
          <DatasetField label="Dataset Type">
            <select id="Dataset-Type" className="w-full" value={newKind} onChange={(e) => { setNewKind(e.target.value); setModel(""); setTemplate("general"); }}>
              {KINDS.map((k) => (
                <option key={k} value={k}>
                  {k[0].toUpperCase() + k.slice(1)}
                </option>
              ))}
            </select>
          </DatasetField>
          {error && <div className="text-sm text-red-400">{error}</div>}
          {data && <TemplatePicker data={data} kind={newKind} model={model} template={template}
            onChange={(m, t) => { setModel(m); setTemplate(t); }} />}
          <div className="mt-5 space-y-3">
            {createError && <div className="text-sm text-red-400">{createError}</div>}
            <Button className="h-10 w-full justify-center" onClick={onCreate}>+ Create Dataset</Button>
          </div>
        </Card>

        <Card title={<span className="text-base">Dataset List</span>} padded={false}
          actions={<span className="rounded-full bg-slate-800 px-2.5 py-0.5 text-sm text-slate-300">{total}</span>}>
          {listError && <p role="alert" className="p-4 text-sm text-red-400">{listError}</p>}
          {!listError && datasets.length === 0 && (
            <div className="py-6">
              <EmptyState
                title="No datasets yet"
                hint="Enter a name and select a type to create your first dataset"
              />
            </div>
          )}
          {datasets.length > 0 && (
            <table className="min-w-0 max-sm:[&_th]:px-1 max-sm:[&_td]:px-1">
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Type</th>
                  <th className="hidden sm:table-cell">Training Template</th>
                  <th>Samples</th>
                  <th className="w-36 max-sm:w-12">Actions</th>
                </tr>
              </thead>
              <tbody>
                {datasets.map((d) => (
                  <tr key={d.name}>
                    <td>
                      <Link
                        href={`/datasets/${encodeURIComponent(d.name)}`}
                        className="break-all font-medium text-blue-300 hover:underline"
                      >
                        {d.name}
                      </Link>
                      <div className="mt-1 text-xs text-slate-400 sm:hidden">
                        <span className="sr-only">Training Template </span>
                        {templateTitles.get(d.template) ?? "—"}
                      </div>
                    </td>
                    <td>
                      <span className={`rounded-full px-2 py-1 text-[13px] font-medium capitalize ${typeColors[d.kind] || ""}`}>
                        {d.kind}
                      </span>
                    </td>
                    <td className="hidden sm:table-cell">{templateTitles.get(d.template) ?? "—"}</td>
                    <td className="text-slate-300 mono">{d.num_items}</td>
                    <td>
                      <div className="flex items-center gap-2">
                        <Link href={`/datasets/${encodeURIComponent(d.name)}`}
                          className="hidden rounded-md border border-slate-700 px-3 py-1.5 text-sm font-medium text-slate-100 hover:bg-slate-800 sm:inline-flex">
                          Open
                        </Link>
                        <button type="button" aria-label={`Delete dataset ${d.name}`} title="Delete dataset"
                          className="rounded-md p-2 text-slate-400 transition-colors hover:bg-red-500/10 hover:text-red-400 focus-visible:text-red-400"
                          onClick={() => onDelete(d.name)}>
                          <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                            strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                            <path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7" />
                          </svg>
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <Pagination
            unit="datasets" page={page} pages={pages} total={total}
            pageSize={pageSize} setPage={setPage} setPageSize={setPageSize}
          />
        </Card>
      </div>
    </div>
  );
}
