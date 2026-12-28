"use client";

import { useEffect, useMemo, useState } from "react";
import { datasetApi } from "./api";
import { AutoCaption, CaptionModal } from "./AutoCaption";
import { MetadataEditor } from "./MetadataEditor";

import type { Row } from "./schema";

type ActionProps = {
  kind: string;
  name: string;
  revision: string;
  selection?: Set<number>;
  onDirty?: (dirty: boolean) => void;
  close: (message?: string) => void;
};

export function DatasetAction({ action, ...props }: ActionProps & { action: "caption" | "metadata" }) {
  const [items, setItems] = useState<Row[]>();
  const [error, fail] = useState("");
  const { name, revision, close, selection } = props;
  const indices = useMemo(() => selection && [...selection].sort((a, b) => a - b), [selection]);
  useEffect(() => {
    let active = true;
    datasetApi.metadata(name, revision, indices)
      .then((data) => {
        if (!active) return;
        if (data.revision !== revision) fail("Dataset changed. Refresh before continuing.");
        else setItems(data.items);
      })
      .catch((e) => active && fail(e.message));
    return () => {
      active = false;
    };
  }, [name, revision, indices]);
  if (!items && action === "metadata")
    return <p className="text-sm text-slate-300">{error || "Loading metadata.jsonl…"}</p>;
  if (!items)
    return (
      <CaptionModal title="Auto-Caption" onClose={() => close()}>
        <p>{error || "Loading samples…"}</p>
      </CaptionModal>
    );
  return action === "caption" ? <AutoCaption {...props} items={items} indices={indices} /> : <MetadataEditor {...props} items={items} />;
}
