import { useMemo, useState } from "react";
import { Button } from "@/components/ui";
import { datasetApi } from "./api";
import type { Row } from "./schema";

function isJsonObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function parseMetadataText(text: string): any[] {
  const content = text.trim();
  if (!content) return [];
  try {
    const value = JSON.parse(content);
    const items = Array.isArray(value) ? value : [value];
    if (!items.every(isJsonObject)) throw new Error("Every metadata record must be a JSON object");
    return items;
  } catch (error) {
    if (content.startsWith("[")) throw error;
  }
  return content.split(/\r?\n/).flatMap((line, index) => {
    if (!line.trim()) return [];
    try {
      const item = JSON.parse(line);
      if (!isJsonObject(item)) throw new Error("Must be a JSON object");
      return [item];
    } catch (error: any) {
      throw new Error(`Line ${index + 1} is not valid JSON: ${error.message}`);
    }
  });
}

type Props = {
  name: string;
  revision: string;
  items: Row[];
  close: (message?: string) => void;
  onDirty?: (dirty: boolean) => void;
};

export function MetadataEditor({ items, name, revision, close, onDirty }: Props) {
  const original = useMemo(() => items.map((item) => JSON.stringify(item)).join("\n"), [items]);
  const [text, edit] = useState(original);
  const [saving, wait] = useState(false);
  const [error, fail] = useState("");
  async function save() {
    try {
      const rows = parseMetadataText(text);
      if (!confirm(`Save all ${rows.length} metadata records? This also deletes media files that are no longer referenced.`)) return;
      wait(true);
      await datasetApi.saveMetadata(name, rows, revision);
      close("Saved metadata.jsonl");
    } catch (e: any) {
      fail(e.message);
      wait(false);
    }
  }
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-sm">
        <span className="font-medium">
          metadata.jsonl
          <span className="ml-2 text-slate-400">All samples · One JSON object per line</span>
        </span>
        <a className="text-blue-300 hover:underline" href={datasetApi.exportURL(name)} download>
          Export metadata.jsonl
        </a>
      </div>
      <textarea
        aria-label="metadata.jsonl"
        spellCheck={false}
        className="h-[52vh] min-h-64 w-full resize-y font-mono text-sm leading-6"
        value={text}
        disabled={saving}
        onChange={(e) => {
          edit(e.target.value);
          onDirty?.(e.target.value !== original);
          fail("");
        }}
      />
      {error && (
        <p role="alert" className="text-red-300">
          {error}
        </p>
      )}
      <div className="mt-4 flex flex-wrap justify-end gap-2">
        {text !== original && (
          <Button
            variant="ghost"
            disabled={saving}
            onClick={() => {
              if (confirm("Discard unsaved metadata edits?")) {
                edit(original);
                onDirty?.(false);
                fail("");
              }
            }}
          >
            Discard changes
          </Button>
        )}
        <Button disabled={saving || text === original} onClick={save}>
          Save changes
        </Button>
      </div>
    </div>
  );
}
