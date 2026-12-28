import { Button } from "@/components/ui";
import { mediaURL } from "./api";
import { Formats, mediaType, Report, Sample } from "./schema";
import { Media } from "./SampleMedia";

type Props = {
  name: string;
  report: Report;
  formats?: Formats;
  view: string;
  busy: boolean;
  selection?: Set<number>;
  activate: (sample: Sample) => void;
  drafts: Record<number, string>;
  write: (drafts: Record<number, string>) => void;
  saveTable: () => void;
};

export function SampleBrowser({ name, report, formats, view, busy, selection, activate, drafts, write, saveTable }: Props) {
  const { layout } = report;
  const draftCount = Object.keys(drafts).length;
  function preview(s: Sample) {
    if (!s.media) return <p className="text-xs text-red-300">Missing target</p>;
    const thumb = layout.kind === "image";
    return <Media kind={layout.kind} path={s.media} src={mediaURL(name, s.media, thumb)} compact />;
  }

  return view === "Grid" ? (
    <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,195px),1fr))] gap-4">
      {report.records.map((s) => (
        <div
          key={s.index}
          className={`group relative min-w-0 cursor-pointer rounded-lg border p-2.5 transition-colors hover:border-blue-500 focus-within:border-blue-400 ${selection?.has(s.index) ? "border-blue-400 bg-blue-500/10" : "border-slate-700 bg-slate-950/40"}`}
          onClick={(e) => {
            if (!busy && !(e.target as HTMLElement).closest("audio,video")) activate(s);
          }}
        >
          <div className="[&_img]:h-44 [&_video]:h-44">{preview(s)}</div>
          <button
            type="button"
            disabled={busy}
            aria-label={`${selection ? "Select" : "Edit"} sample ${s.index + 1} ${s.media || ""}`}
            aria-pressed={selection ? selection.has(s.index) : undefined}
            className="mt-2.5 block w-full space-y-1 text-left text-sm focus:outline-none"
          >
            {selection ? (
              <span
                aria-hidden
                className={`absolute right-4 top-4 grid h-6 w-6 place-items-center rounded-md border border-white shadow ${selection.has(s.index) ? "bg-blue-600" : "bg-black/50"}`}
              >
                {selection.has(s.index) ? "✓" : ""}
              </span>
            ) : (
              <span className="absolute right-4 top-4 rounded-md bg-slate-950/80 p-1.5 text-white opacity-0 transition-opacity group-hover:opacity-100 group-focus-within:opacity-100">
                <svg
                  aria-hidden
                  width="16"
                  height="16"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinejoin="round"
                >
                  <path d="m4 16-1 5 5-1L21 7l-4-4zM14 6l4 4" />
                </svg>
              </span>
            )}
            <span className="block truncate font-medium text-slate-100" title={s.media}>
              {s.media?.split("/").pop() || "Missing target"}
            </span>
            <span className="block truncate text-[13px] text-slate-400" title={s.item.prompt || ""}>
              {String(s.item.prompt || "No prompt")}
            </span>
            {!!s.errors.length && (
              <span title={s.errors.join(" · ")} className="block truncate text-[13px] text-red-300">
                {s.errors[0]}
              </span>
            )}
          </button>
        </div>
      ))}
    </div>
  ) : (
    <>
      <div className="overflow-auto">
        <table className="w-full text-left text-sm">
          <thead>
            <tr>
              {selection && <th>Select</th>}
              <th>{layout.kind}</th>
              <th>Inputs</th>
              <th>prompt</th>
              <th>Checks</th>
            </tr>
          </thead>
          <tbody>
            {report.records.map((s) => (
              <tr className="border-t border-slate-700" key={s.index}>
                {selection && (
                  <td>
                    <input
                      type="checkbox"
                      aria-label={`Select sample ${s.index + 1}`}
                      checked={selection.has(s.index)}
                      disabled={busy}
                      onChange={() => activate(s)}
                    />
                  </td>
                )}
                <td className="w-28 py-2">{preview(s)}</td>
                <td className="max-w-40 break-all px-2">
                  {Object.keys(s.item)
                    .filter((k) => k !== layout.kind && k !== "prompt")
                    .map((k) => (
                      <div key={k}>
                        {k}
                        {[s.item[k]]
                          .flat()
                          .map((v, i) =>
                            formats && typeof v === "string" && mediaType(formats, v) === "image" ? (
                              <Media key={i} compact path={v} src={mediaURL(name, v, true)} />
                            ) : (
                              <span key={i}> · {typeof v === "object" ? JSON.stringify(v) : String(v)}</span>
                            ),
                          )}
                      </div>
                    ))}
                </td>
                <td>
                  <textarea
                    aria-label={`Prompt for sample ${s.index + 1}`}
                    className="min-w-40 w-full"
                    disabled={!!selection || busy}
                    rows={4}
                    value={drafts[s.index] ?? s.item.prompt ?? ""}
                    onChange={(e) => {
                      const next = { ...drafts };
                      if (e.target.value === (s.item.prompt ?? "")) delete next[s.index];
                      else next[s.index] = e.target.value;
                      write(next);
                    }}
                  />
                </td>
                <td className="px-2">
                  <p className="text-red-300">{s.errors.join(", ")}</p>
                  {!selection && (
                    <Button variant="outline" disabled={busy} onClick={() => activate(s)}>
                      Edit #{s.index + 1}
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!selection && (
        <Button className="mt-4" onClick={saveTable} disabled={busy || !draftCount}>
          Save changes ({draftCount})
        </Button>
      )}
    </>
  );
}
