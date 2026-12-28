import { req, resolve } from "@/lib/api";
import type { Catalog, DatasetOption, ImportIndex, ImportPlan, Report, Sample } from "./schema";

const endpoint = (name: string) => "/api/datasets/" + encodeURIComponent(name);
export const mediaURL = (name: string, file: string, thumbnail = false) =>
  resolve(endpoint(name) + (thumbnail ? "/thumbnail/" : "/media/") + file.split("/").map(encodeURIComponent).join("/"));
const formPost = <T>(url: string, body: FormData) => req<T>(url, { method: "POST", body });

export const datasetApi = {
  listDatasets: (page = 1, pageSize = 20) =>
    req<{ datasets: any[]; page: number; page_size: number; total: number; pages: number }>(
      `/api/datasets?page=${page}&page_size=${pageSize}`,
    ),
  createDataset: (name: string, kind: string, template = "general", model = "") =>
    req<any>("/api/datasets", { method: "POST", body: JSON.stringify({ name, kind, template, model }) }),
  deleteDataset: (name: string) =>
    req<any>(endpoint(name), { method: "DELETE" }),
  saveMetadata: (name: string, items: any[], revision: string) =>
    req<any>(endpoint(name) + "/metadata", {
      method: "PUT",
      body: JSON.stringify({ items, revision }),
    }),
  generateDatasetPrompt: (
    name: string,
    mediaPath: string,
    captionModelId: string,
    instruction: string,
    currentPrompt: string,
  ) =>
    req<{ prompt: string }>(
      endpoint(name) + "/generate_prompt",
      {
        method: "POST",
        body: JSON.stringify({
          media_path: mediaPath,
          caption_model_id: captionModelId,
          instruction,
          current_prompt: currentPrompt,
        }),
      },
    ),
  catalog: () => req<Catalog>("/api/dataset-templates"),
  options: () => req<DatasetOption[]>("/api/dataset-options"),
  randomPrompt: (name: string) => req<{ prompt: string }>(endpoint(name) + "/random-prompt"),
  saveInputs: (name: string, model: string, template: string) =>
    req(endpoint(name) + "/training-inputs", { method: "PUT", body: JSON.stringify({ model, template }) }),
  selectedIndices: (name: string, params: URLSearchParams) =>
    req<{ revision: string; indices: number[] }>(endpoint(name) + "/samples?" + params),
  samples: (name: string, options: Record<string, string>) =>
    req<Report>(endpoint(name) + "/samples?" + new URLSearchParams(options)),
  patchSamples: (
    name: string,
    revision: string,
    updates: { changes: { index: number; item: Sample["item"] }[] } | { remove: number[] },
  ) => req(endpoint(name) + "/samples", { method: "PATCH", body: JSON.stringify({ revision, ...updates }) }),
  saveSample: (name: string, body: FormData) => formPost(endpoint(name) + "/sample", body),
  metadata: (name: string, revision: string, indices?: number[]) => {
    const url = endpoint(name) + "/metadata";
    return req<{ revision: string; items: Sample["item"][] }>(
      indices ? url + "/selection" : url,
      indices ? { method: "POST", body: JSON.stringify({ revision, indices }) } : undefined,
    );
  },
  exportURL: (name: string) => resolve(endpoint(name) + "/export"),
  upload: (name: string, body: FormData) => formPost(endpoint(name) + "/upload", body),
  repair: (name: string, body: FormData) => formPost<{ matched: number; skipped: number }>(endpoint(name) + "/repair", body),
  scan: (name: string, body: FormData) => formPost<ImportIndex>(endpoint(name) + "/imports", body),
  preview: (name: string, token: string | undefined, page: number) =>
    req<ImportPlan>(endpoint(name) + "/preview-import?page=" + page, { method: "POST", body: JSON.stringify({ token }) }),
  commit: (name: string, token: string | undefined, confirm_targets: boolean) =>
    req(endpoint(name) + "/commit-import", { method: "POST", body: JSON.stringify({ token, confirm_targets }) }),
  cancel: (name: string, token: string) => req(importPath(name, token), { method: "DELETE" }),
};

const importPath = (name: string, token: string) => endpoint(name) + "/imports/" + token;
export const importURL = (name: string, token: string) => resolve(importPath(name, token));
