"use client";

import { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { TaskActions } from "@/features/tasks/TaskActions";
import { ApiError } from "@/lib/api";
import { usePolling } from "@/lib/usePolling";
import { isActiveTask, taskApi, type TaskFile, type TaskSample } from "@/features/tasks/api";
import { formatDateTime, formatShellCommand } from "@/lib/format";
import {
  BackToList,
  Button,
  Card,
  EmptyState,
  PageHeader,
  StatusBadge,
  Tabs,
} from "@/components/ui";
import { LossChart } from "@/components/LossChart";

function formatFileSize(bytes: number) {
  if (!Number.isFinite(bytes) || bytes < 0) return "-";
  if (bytes < 1024) return `${bytes} B`;
  const kilobytes = bytes / 1024;
  if (kilobytes < 1024) return `${kilobytes.toFixed(1)} KB`;
  const megabytes = kilobytes / 1024;
  if (megabytes < 1024) return `${megabytes.toFixed(1)} MB`;
  return `${(megabytes / 1024).toFixed(2)} GB`;
}

export default function TaskDetailPage() {
  const params = useParams<{ id: string }>();
  const taskId = params.id;

  const [tab, setTab] = useState<"overview" | "log" | "files" | "config">("overview");
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [actionError, setActionError] = useState("");
  const [log, setLog] = useState("");
  const [logRefresh, setLogRefresh] = useState(0);
  const load = useCallback(async () => {
    try {
      return await taskApi.overview(taskId);
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return null;
      throw error;
    }
  }, [taskId]);
  const { data: overview, error, reload } = usePolling(load, (data) =>
    autoRefresh && data !== null && (!data || isActiveTask(data.task.status)) ? 2500 : 0,
  );
  const task = overview?.task.id === taskId ? overview.task : undefined;
  const msg = actionError || error;
  const [previewFile, setPreviewFile] = useState<TaskFile | null>(null);

  const logFile = overview?.files.find((file) => file.rel_path === "train.log");
  useEffect(() => {
    if (tab !== "log" || !task) return;
    let current = true;
    taskApi.taskLog(taskId)
      .then((text) => { if (current) setLog(text); })
      .catch((error) => { if (current) setLog(String(error)); });
    return () => { current = false; };
  }, [tab, taskId, task?.id, task?.latest_run?.id, logFile?.mtime, logFile?.size, logRefresh]);

  if (!task || !overview) {
    return (
      <div className="p-3 text-slate-400 sm:p-4 lg:p-6">
        <BackToList href="/tasks" />
        {overview === null ? "Task not found." : msg || "Loading..."}
      </div>
    );
  }

  const { files, samples, series: loss } = overview;
  const checkpoints = files.filter((file) => file.checkpoint);
  const cmd = task.command;
  const run = task.latest_run;
  const runConfig = run?.config || task.config;
  const samplingStatus = run?.sampling_status || "not_started";
  const samplingActive = samplingStatus === "running" || samplingStatus === "queued";
  const shellCmd = formatShellCommand(cmd);
  const latestLoss = loss.length > 0 ? loss[loss.length - 1] : null;

  return (
    <div className="mx-auto w-full max-w-screen-2xl p-3 sm:p-4 lg:p-6">
      <BackToList href="/tasks" />
      <PageHeader
        title={task.name}
        subtitle={
          <>
            <span className="mr-2">
              <StatusBadge status={task.status} />
            </span>
          </>
        }
        actions={
          <>
            <label className="flex items-center gap-1 text-xs text-slate-400 mr-2">
              <input
                type="checkbox"
                checked={autoRefresh}
                onChange={(e) => setAutoRefresh(e.target.checked)}
              />
              Auto Refresh
            </label>
            {(tab === "log" || !autoRefresh || !isActiveTask(task.status)) && (
              <Button
                variant="outline"
                onClick={() => {
                  if (tab === "log") setLogRefresh((value) => value + 1);
                  void reload();
                }}
              >
                Refresh
              </Button>
            )}
            <TaskActions task={task} reload={reload} onError={setActionError} />
          </>
        }
      />

      {msg && <div role="alert" className="mb-3 text-sm text-red-400">{msg}</div>}
      <Tabs
        tabs={[
          { key: "overview", label: "Overview" },
          { key: "log", label: "Logs" },
          { key: "files", label: "Files", count: files.length },
          { key: "config", label: "Config & Command" },
        ]}
        active={tab}
        onChange={(k) => setTab(k as typeof tab)}
      />

      {task.status === "unknown" && (
        <div className="mb-4 rounded border border-violet-500/40 bg-violet-500/10 px-4 py-3 text-sm text-violet-200">
          The training process has exited, but the backend could not recover its exit code. Check the full logs and outputs before restarting.
        </div>
      )}

      {tab === "overview" && (
        <div className="space-y-4">
          <div className="grid min-w-0 grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
            <Card
              title="Loss Curve"
              subtitle={
                latestLoss
                  ? `Latest step ${latestLoss.step} · loss ${Number(latestLoss.loss).toFixed(6)}`
                  : undefined
              }
            >
              <LossChart data={loss} />
            </Card>
            <Card title="Output Summary">
              <MetricRow label="Checkpoints" value={checkpoints.length} />
              <MetricRow label="Final Samples" value={samples.length} />
              <MetricRow label="Output Files" value={files.length} />
              <div className="mt-3 text-[11px] text-slate-400 space-y-1">
                <div>
                  <span className="text-slate-400">output_path:</span>{" "}
                  <code className="text-slate-300">{task.output_path || "-"}</code>
                </div>
                <div>
                  <span className="text-slate-400">GPU:</span>{" "}
                  <code className="text-slate-300">GPU {runConfig?.gpu_index ?? 0}</code>
                </div>
                <div className="text-slate-400">
                  Created {formatDateTime(task.created_at)} · Started {formatDateTime(task.started_at)} · Ended{" "}
                  {formatDateTime(task.finished_at)}
                </div>
              </div>
            </Card>
          </div>

          <Card
            title="Checkpoints"
            actions={
              <Button
                variant="ghost"
                size="sm"
                onClick={reload}
              >
                Refresh
              </Button>
            }
            padded={false}
          >
            {checkpoints.length === 0 ? (
              <div className="py-6">
                <EmptyState title="No checkpoints"/>
              </div>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>File</th>
                    <th className="w-32">Size</th>
                    <th className="w-40">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {checkpoints.map((c) => (
                    <tr key={c.rel_path}>
                      <td className="text-slate-200 mono text-xs">{c.rel_path}</td>
                      <td className="text-slate-400 mono text-xs">
                        {formatFileSize(c.size)}
                      </td>
                      <td>
                        <a
                          href={taskApi.artifactURL(taskId, c.rel_path, true)}
                          download={c.rel_path.split("/").pop()}
                        >
                          <Button variant="outline" size="sm">
                            Download
                          </Button>
                        </a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>

          <Card
            title={`Final Sampling`}
            subtitle={
              run?.sampling_checkpoint
                ? `Using ${String(run?.sampling_checkpoint).split("/").pop()}`
                : "Samples with the final .safetensors file and test prompts after training"
            }
            actions={<SamplingState status={samplingStatus} />}
          >
            {samplingStatus === "failed" && (
              <div className="mb-3 rounded-md border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-300">
                {run?.sampling_message || "Final sampling failed. Check the logs under final_samples."}
              </div>
            )}
            {samples.length === 0 ? (
              <EmptyState
                title={
                  samplingActive
                    ? "Generating final samples"
                    : "No final samples"
                }
                hint={
                  samplingActive
                    ? run?.sampling_current
                      ? `Generating prompt ${run?.sampling_current} / ${run?.sampling_total || 0}`
                      : `Sampling queued for ${run?.sampling_total || 0} prompts`
                    : undefined
                }
              />
            ) : (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4">
                {samples.map((sample) => (
                  <SamplePreview key={sample.rel_path} taskId={taskId} sample={sample} />
                ))}
              </div>
            )}
          </Card>
        </div>
      )}

      {tab === "log" && (
        <Card title="Training Logs">
          <pre
            className="text-xs whitespace-pre-wrap mono bg-black/60 rounded-lg p-3 max-h-[560px] overflow-y-auto text-slate-200"
          >
            {log || "No logs"}
          </pre>
        </Card>
      )}

      {tab === "files" && (
        <Card title={`Output Files (${files.length})`} padded={false}>
          {files.length === 0 ? (
            <div className="py-6">
              <EmptyState title="No outputs"/>
            </div>
          ) : (
            <table>
              <thead>
                <tr>
                  <th>Path</th>
                  <th className="w-32">Size</th>
                  <th className="w-40">Actions</th>
                </tr>
              </thead>
              <tbody>
                {files.map((f) => {
                  const weightFile = f.preview === "download";
                  return (
                    <tr key={f.rel_path}>
                      <td className="text-slate-200 mono text-xs">{f.rel_path}</td>
                      <td className="text-slate-400 mono text-xs">
                        {formatFileSize(f.size)}
                      </td>
                      <td>
                        <div className="flex items-center gap-2">
                          {!weightFile && (
                            <Button variant="outline" size="sm" onClick={() => setPreviewFile(f)}>
                              Preview
                            </Button>
                          )}
                          <a
                            href={taskApi.artifactURL(taskId, f.rel_path, true)}
                          >
                            <Button variant="outline" size="sm">
                              Download
                            </Button>
                          </a>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
        </Card>
      )}

      {tab === "config" && (
        <div className="space-y-4">
          <Card title="Launch Command">
            <pre className="text-xs whitespace-pre-wrap break-words mono text-slate-300 overflow-x-auto">
              {shellCmd || "(Not started)"}
            </pre>
          </Card>
          <Card title="Task Configuration">
            <pre className="text-xs whitespace-pre-wrap mono text-slate-300 max-h-[400px] overflow-y-auto">
              {JSON.stringify(runConfig, null, 2)}
            </pre>
          </Card>
        </div>
      )}

      {previewFile && (
        <ArtifactPreviewModal
          taskId={taskId}
          file={previewFile}
          onClose={() => setPreviewFile(null)}
        />
      )}
    </div>
  );
}

function TextPreview({ src }: { src: string }) {
  const [text, setText] = useState<string>();
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    fetch(src, { cache: "no-store", signal: controller.signal })
      .then(async (response) => {
        const body = await response.text();
        if (!response.ok) throw new Error(`${response.status} ${body}`);
        setText(body);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) setError(reason.message || "Failed to load preview");
      });
    return () => controller.abort();
  }, [src]);

  if (error) return <div className="text-sm text-red-400">{error}</div>;
  if (text === undefined) return <div className="text-sm text-slate-400">Loading preview...</div>;
  return (
    <pre className="h-full w-full overflow-auto whitespace-pre-wrap break-words rounded bg-black/50 p-4 text-xs text-slate-200 mono">
      {text}
    </pre>
  );
}

function ArtifactPreviewModal({
  taskId,
  file,
  onClose,
}: {
  taskId: string;
  file: TaskFile;
  onClose: () => void;
}) {
  const src = taskApi.artifactURL(taskId, file.rel_path);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-6" onClick={onClose}>
      <div
        className="flex h-[82vh] w-full max-w-6xl flex-col overflow-hidden rounded-lg border border-slate-700 bg-slate-950 shadow-2xl"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-4 border-b border-slate-800 px-4 py-3">
          <div className="min-w-0 truncate text-sm font-medium text-slate-100">{file.rel_path}</div>
          <Button variant="ghost" size="sm" onClick={onClose}>Close</Button>
        </div>
        <div className="flex min-h-0 flex-1 items-center justify-center overflow-auto bg-black/35 p-4">
          {file.preview === "text" ? (
            <TextPreview key={src} src={src} />
          ) : file.preview === "image" ? (
            <>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={src} alt={file.rel_path} className="max-h-full max-w-full object-contain" />
            </>
          ) : file.preview === "video" ? (
            <video src={src} className="max-h-full max-w-full" controls preload="metadata" />
          ) : file.preview === "audio" ? (
            <audio src={src} className="w-full max-w-2xl" controls preload="metadata" />
          ) : file.preview === "pdf" ? (
            <iframe src={src} title={file.rel_path} className="h-full w-full bg-white" />
          ) : (
            <iframe src={src} title={file.rel_path} className="h-full w-full bg-white" sandbox="" />
          )}
        </div>
      </div>
    </div>
  );
}

function MetricRow({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between py-2 border-b border-slate-800 last:border-b-0">
      <span className="text-xs text-slate-400">{label}</span>
      <span className="text-sm text-slate-100 mono">{value}</span>
    </div>
  );
}

function SamplingState({ status }: { status: string }) {
  const labels: Record<string, string> = {
    not_started: "Waiting for training",
    queued: "Waiting to sample",
    running: "Sampling",
    finished: "Sampling completed",
    failed: "Sampling failed",
    skipped: "Skipped",
    stopped: "Stopped",
  };
  const classes: Record<string, string> = {
    queued: "border-blue-500/30 bg-blue-500/10 text-blue-300",
    running: "border-blue-500/30 bg-blue-500/10 text-blue-300",
    finished: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
    failed: "border-red-500/30 bg-red-500/10 text-red-300",
    skipped: "border-slate-700 bg-slate-800 text-slate-300",
    stopped: "border-amber-500/30 bg-amber-500/10 text-amber-300",
    not_started: "border-slate-700 bg-slate-800 text-slate-300",
  };
  return (
    <span className={`rounded-md border px-2 py-1 text-[11px] ${classes[status] || classes.not_started}`}>
      {labels[status] || status}
    </span>
  );
}

function SamplePreview({ taskId, sample }: { taskId: string; sample: TaskSample }) {
  const src = taskApi.artifactURL(taskId, sample.rel_path);
  return (
    <div className="overflow-hidden rounded-lg border border-slate-800 bg-slate-900/40">
      {sample.kind === "video" ? (
        <video className="aspect-video w-full bg-black object-contain" src={src} controls preload="metadata" />
      ) : sample.kind === "audio" ? (
        <div className="flex min-h-28 items-center bg-slate-950/70 px-3">
          <audio className="w-full" src={src} controls preload="metadata" />
        </div>
      ) : (
        <a href={src} target="_blank" rel="noreferrer">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={src} alt={sample.prompt || sample.name} className="aspect-[1/1] w-full object-cover" />
        </a>
      )}
      <div className="space-y-1 border-t border-slate-800 px-2.5 py-2">
        {sample.prompt && <div className="line-clamp-2 text-xs text-slate-400">{sample.prompt}</div>}
      </div>
    </div>
  );
}
