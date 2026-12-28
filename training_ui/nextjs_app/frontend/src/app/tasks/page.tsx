"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { TaskActions } from "@/features/tasks/TaskActions";
import { usePolling } from "@/lib/usePolling";
import { taskApi } from "@/features/tasks/api";
import { formatDateTime } from "@/lib/format";
import { Button, Card, EmptyState, Pagination, PageHeader, StatusBadge, Tabs } from "@/components/ui";

export default function TasksPage() {
  const [filter, setFilter] = useState<"all" | "running" | "history">("all");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [actionError, setActionError] = useState("");
  const load = useCallback(() => taskApi.listTasks(page, pageSize, filter), [page, pageSize, filter]);
  const { data, error, reload } = usePolling(load, 3000);
  const { tasks = [], total = 0, pages = 0, counts = { all: 0, running: 0, history: 0 } } = data ?? {};
  const msg = actionError || error;

  useEffect(() => {
    if (data && data.page === page && page > Math.max(1, pages)) setPage(Math.max(1, pages));
  }, [data, page, pages]);

  return (
    <div className="mx-auto w-full max-w-screen-2xl p-3 sm:p-4 lg:p-6">
      <PageHeader
        title="Tasks"
        actions={
          <>
            <Link href="/tasks/new">
              <Button>+ New Task</Button>
            </Link>
          </>
        }
      />

      <Tabs
        tabs={[
          { key: "all", label: "All", count: counts.all },
          { key: "running", label: "Running", count: counts.running },
          { key: "history", label: "History", count: counts.history },
        ]}
        active={filter}
        onChange={(key) => {
          setFilter(key as "all" | "running" | "history");
          setPage(1);
        }}
      />

      {msg && <div className="text-xs text-red-400 mb-2">{msg}</div>}

      <Card padded={false}>
        {!data && !error ? <div className="p-4">Loading…</div> : tasks.length === 0 ? (
          <div className="py-8">
            <EmptyState
              title="No tasks"
              hint="Click New Task in the top-right corner to begin"
              action={
                <Link href="/tasks/new">
                  <Button>+ Create Now</Button>
                </Link>
              }
            />
          </div>
        ) : (
          <table className="min-w-[860px]">
            <thead>
              <tr>
                <th>Name</th>
                <th>Model</th>
                <th>Dataset</th>
                <th>GPU</th>
                <th>Status</th>
                <th>Created At</th>
                <th className="w-52">Actions</th>
              </tr>
            </thead>
            <tbody>
              {tasks.map((j) => (
                <tr key={j.id}>
                  <td>
                    <Link href={`/tasks/${j.id}`} className="text-blue-300 hover:underline font-medium">
                      {j.name}
                    </Link>
                  </td>
                  <td className="text-slate-300">{j.model_type}</td>
                  <td className="text-slate-400">{j.dataset}</td>
                  <td className="text-slate-300 mono">{j.gpu_index}</td>
                  <td>
                    <StatusBadge status={j.status} />
                  </td>
                  <td className="text-slate-400 mono text-xs">
                    {formatDateTime(j.created_at)}
                  </td>
                  <td>
                    <div className="flex gap-2">
                      <TaskActions task={j} reload={reload} onError={setActionError} compact />
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <Pagination
          unit="tasks" page={page} pages={pages} total={total}
          pageSize={pageSize} setPage={setPage} setPageSize={setPageSize}
        />
      </Card>
    </div>
  );
}
