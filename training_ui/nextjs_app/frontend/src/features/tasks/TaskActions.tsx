import Link from "next/link";
import { useState } from "react";
import { ApiError } from "@/lib/api";
import { Button } from "@/components/ui";
import { isActiveTask, taskApi } from "./api";

type Props = {
  task: { id: string; name: string; status: string };
  reload: () => Promise<void>;
  onError: (message: string) => void;
  compact?: boolean;
};

export function TaskActions({ task, reload, onError, compact = false }: Props) {
  const [busy, setBusy] = useState(false);
  const size = compact ? "sm" : undefined;
  const active = isActiveTask(task.status);

  async function deleteTask(id: string) {
    try {
      await taskApi.deleteTask(id);
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 412)) throw error;
      if (confirm(`WebUI could not verify ownership of the task directory. Nothing was deleted.\n\nRemove "${task.name}" and its run history from WebUI only? All files will stay on disk.`)) {
        await taskApi.deleteTask(id, true);
      }
    }
  }

  async function run(action: (id: string) => Promise<unknown>) {
    setBusy(true);
    onError("");
    try {
      await action(task.id);
      await reload();
    } catch (error) {
      onError(error instanceof Error ? error.message : String(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      {active ? (
        <Button variant="danger" size={size} disabled={busy} onClick={() => run(taskApi.stopTask)}>
          Stop
        </Button>
      ) : (
        <>
          <Link href={`/tasks/new?edit=${encodeURIComponent(task.id)}`}>
            <Button variant="outline" size={size} disabled={busy}>Edit</Button>
          </Link>
          <Button size={size} disabled={busy} onClick={() => run(taskApi.startTask)}>Start</Button>
        </>
      )}
      {compact && (
        <Button
          variant="ghost"
          size={size}
          disabled={active || busy}
          onClick={() => {
            if (confirm(`Delete task "${task.name}" and all of its process history and outputs?`)) {
              void run(deleteTask);
            }
          }}
        >
          Delete
        </Button>
      )}
    </>
  );
}
