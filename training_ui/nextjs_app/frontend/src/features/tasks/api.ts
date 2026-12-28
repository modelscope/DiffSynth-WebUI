import { req, resolve } from "@/lib/api";

type InputUpload = { index: number; field: string; files: File[] };
type TaskConfig = Record<string, any>;
type TaskSummary = {
  id: string;
  name: string;
  status: string;
  model_type: string;
  dataset: string;
  created_at: string;
};

export type Task = TaskSummary & {
  config: TaskConfig;
  updated_at: string;
  started_at: string | null;
  finished_at: string | null;
  output_path: string;
  command: string[];
  latest_run: {
    id: string;
    config: TaskConfig;
    sampling_status: string;
    sampling_message: string;
    sampling_checkpoint: string;
    sampling_current: number;
    sampling_total: number;
  } | null;
};

type Artifact = { name: string; rel_path: string; mtime: number };
export type TaskFile = Artifact & {
  size: number;
  checkpoint: boolean;
  preview: "download" | "text" | "image" | "audio" | "video" | "pdf" | "other";
};
export type TaskSample = Artifact & { kind: "image" | "video" | "audio"; prompt: string | null };
export type LossPoint = { step: number; loss: number };

export type TaskOverview = { task: Task; files: TaskFile[]; samples: TaskSample[]; series: LossPoint[] };

export function isActiveTask(status: string) {
  return ["preparing", "running", "sampling"].includes(status);
}

export type Dashboard = {
  active: number;
  waiting: number;
  finished: number;
  datasets: number;
  recent: TaskSummary[];
};

export const taskApi = {
  dashboard: () => req<Dashboard>("/api/dashboard"),
  listTasks: (page = 1, pageSize = 20, status = "all") =>
    req<{ tasks: (TaskSummary & { gpu_index: number })[]; page: number; page_size: number; total: number; pages: number; counts: { all: number; running: number; history: number } }>(
      `/api/tasks?page=${page}&page_size=${pageSize}&status=${encodeURIComponent(status)}`,
    ),
  saveTask: (id: string, name: string, config: Record<string, unknown>, uploads: InputUpload[], expected_updated_at?: string) => {
    const payload = { name, config, expected_updated_at };
    if (uploads.length === 0) {
      return req<Task>(id ? `/api/tasks/${id}` : "/api/tasks", {
        method: id ? "PUT" : "POST",
        body: JSON.stringify(id ? payload : { ...payload, start_now: false }),
      });
    }
    const body = new FormData();
    const groups = uploads.map(({ index, field, files }) => ({ index, field, count: files.length }));
    body.append("payload", JSON.stringify({ ...payload, task_id: id || null, uploads: groups }));
    for (const group of uploads) {
      for (const file of group.files) body.append("files", file);
    }
    return req<Task>("/api/tasks/with-inputs", { method: "POST", body });
  },
  getTask: (id: string) => req<Task>(`/api/tasks/${id}`),
  startTask: (id: string) => req<Task>(`/api/tasks/${id}/start`, { method: "POST" }),
  stopTask: (id: string) => req<Task>(`/api/tasks/${id}/stop`, { method: "POST" }),
  deleteTask: (id: string, keepFiles = false) =>
    req<{ message: string }>(`/api/tasks/${id}${keepFiles ? "?keep_files=true" : ""}`, { method: "DELETE" }),
  taskLog: (id: string) => req<string>(`/api/tasks/${id}/log`),
  overview: (id: string) => req<TaskOverview>(`/api/tasks/${id}/overview`),
  previewCommand: (config: any) =>
    req<any>("/api/preview_command", { method: "POST", body: JSON.stringify({ config }) }),
  artifactURL: (taskId: string, path: string, download = false) =>
    resolve(`/api/tasks/${taskId}/artifact?path=${encodeURIComponent(path)}` + (download ? "&download=true" : "")),
};
