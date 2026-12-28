"use client";
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui";
export function Media({
  kind,
  path,
  src,
  compact = false,
}: {
  kind?: string;
  path: string;
  src: string;
  compact?: boolean;
}) {
  const style = (compact ? "h-32" : "max-h-64") + " w-full rounded bg-black/20 object-contain";
  if (kind === "video") return <video className={style} controls preload="metadata" src={src} />;
  if (kind === "audio") return <audio className="w-full" controls preload="none" src={src} />;
  return <img className={style} loading="lazy" alt={path} src={src} />;
}
export function Mask({ target, mask, save }: { target: string; mask?: string; save: (f: File) => void }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [size, brush] = useState(30);
  const [opacity, setOpacity] = useState(50);
  const [erase, toggle] = useState(false);
  useEffect(() => {
    const canvas = ref.current!,
      img = new Image();
    img.onload = () => {
      canvas.width = img.naturalWidth;
      canvas.height = img.naturalHeight;
      const ctx = canvas.getContext("2d")!;
      ctx.fillStyle = "black";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      if (mask) {
        const m = new Image();
        m.onload = () => ctx.drawImage(m, 0, 0, canvas.width, canvas.height);
        m.src = mask;
      }
    };
    img.src = target;
    return () => {
      img.onload = null;
    };
  }, [target, mask]);
  return (
    <div className="space-y-2">
      <div className="relative">
        <img alt="Mask background" className="w-full" src={target} />
        <canvas
          ref={ref}
          className="absolute inset-0 h-full w-full touch-none"
          style={{ opacity: opacity / 100 }}
          onPointerDown={(e) => {
            e.currentTarget.setPointerCapture(e.pointerId);
            paint(e);
          }}
          onPointerMove={(e) => {
            if (e.currentTarget.hasPointerCapture(e.pointerId)) paint(e);
          }}
        />
      </div>
      <label>
        Brush <input type="range" min={1} max={120} value={size} onChange={(e) => brush(+e.target.value)} />
      </label>
      <label>
        Overlay <input type="range" value={opacity} onChange={(e) => setOpacity(+e.target.value)} />
      </label>
      <Button variant="outline" onClick={() => toggle(!erase)}>
        {erase ? "Switch to paint" : "Switch to eraser"}
      </Button>{" "}
      <Button
        onClick={() =>
          ref.current?.toBlob((b) => {
            if (b) save(new File([b], "mask.png", { type: "image/png" }));
          })
        }
      >
        Apply mask
      </Button>
    </div>
  );
  function paint(e: React.PointerEvent<HTMLCanvasElement>) {
    const c = e.currentTarget,
      ctx = c.getContext("2d")!,
      rect = c.getBoundingClientRect(),
      scale = c.width / rect.width;
    ctx.fillStyle = erase ? "black" : "white";
    ctx.beginPath();
    ctx.arc((e.clientX - rect.left) * scale, (e.clientY - rect.top) * scale, (size * scale) / 2, 0, 2 * Math.PI);
    ctx.fill();
  }
}

export function VideoTools({
  src,
  onClip,
  onAudio,
}: {
  src: string;
  onClip: (f: File) => void;
  onAudio?: (f: File) => void;
}) {
  const [start, set] = useState("0");
  const [duration, length] = useState("5");
  const [error, fail] = useState("");
  const [busy, wait] = useState(false);
  const url =
    src.replace("/media/", "/transform/") +
    "?start=" +
    encodeURIComponent(start) +
    "&duration=" +
    encodeURIComponent(duration);
  async function create(audio: boolean) {
    wait(true);
    fail("");
    try {
      const r = await fetch(url + "&action=" + (audio ? "audio" : "clip"));
      if (!r.ok) throw Error((await r.json()).detail);
      const blob = await r.blob();
      const file = new File([blob], audio ? "segment.wav" : "clip.mp4", { type: blob.type });
      if (audio) onAudio?.(file);
      else onClip(file);
    } catch (e: any) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  return (
    <details className="space-y-2 text-xs">
      <summary className="cursor-pointer text-blue-300">Clip, frame & audio tools</summary>
      <div className="grid grid-cols-2 gap-2">
        <label>
          Start (s)
          <input
            className="w-full"
            type="number"
            min="0"
            step=".1"
            value={start}
            onChange={(e) => set(e.target.value)}
          />
        </label>
        <label>
          Length (s)
          <input
            className="w-full"
            type="number"
            min=".1"
            max="600"
            step=".1"
            value={duration}
            onChange={(e) => length(e.target.value)}
          />
        </label>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" disabled={busy} onClick={() => create(false)}>
          Use clip
        </Button>
        {onAudio && (
          <Button size="sm" disabled={busy} onClick={() => create(true)}>
            Use audio
          </Button>
        )}
        <a download="frame.png" href={url + "&action=frame"}>
          Extract frame
        </a>
        <a download="audio.wav" href={url + "&action=audio"}>
          Extract audio
        </a>
      </div>
      <p>Requires FFmpeg. The original file is kept. Check the audio alignment before saving.</p>
      {error && <p className="text-red-300">{error}</p>}
    </details>
  );
}
