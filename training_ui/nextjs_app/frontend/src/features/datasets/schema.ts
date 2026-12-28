export type FieldDef = {
  name: string;
  type: string;
  description?: string;
  primary?: boolean;
  required?: boolean;
  source?: string;
  multiple?: boolean;
  max_count?: number;
};
export type Layout = { kind: string; title: string; template: string; model: string; fields: FieldDef[] };
export type Formats = {
  media: Record<string, string[]>;
  archives: string[];
  folder_types: string[];
};
export function mediaType(formats: Formats, path: string) {
  const ext = path.slice(path.lastIndexOf(".")).toLowerCase();
  return Object.keys(formats.media).find((kind) => formats.media[kind].includes(ext));
}
export function extensionsFor(formats: Formats, type: string, primary = false) {
  if (type === "text") return [".txt"];
  if (type === "audio" && !primary) return [...formats.media.audio, ...formats.media.video];
  return formats.media[type] ?? Object.values(formats.media).flat();
}
export type Catalog = {
  formats: Formats;
  templates: Layout[];
  models: Record<string, Layout[]>;
};
export type Sample = {
  index: number;
  media: string;
  item: Record<string, any>;
  errors: string[];
};
export type Row = Sample["item"];
export type Report = {
  layout: Layout;
  revision: string;
  total: number;
  counts: { total: number; errors: number; ready: number; empty: number };
  records: Sample[];
};
export const isMedia = (f: FieldDef) => ["image", "video", "audio", "media"].includes(f.type);
export const inputMediaFields = (layout: Layout) => layout.fields.filter((f) => isMedia(f) && !f.source);
export const displayMediaFields = (fields: FieldDef[]) =>
  [...fields].sort((a, b) => Number(!!a.primary) - Number(!!b.primary));

export type DatasetOption = { name: string; kind: string; template_title: string; num_items: number };

export type ImportIndex = { ignored_json: string[]; token: string };
export type ImportPlan = {
  format: string;
  total: number;
  page_size: number;
  has_issues: boolean;
  folder_hint: string;
  rows: Record<string, any>[];
  issues: string[][];
  deferred_fields: string[];
  unmatched: string[];
  unmatched_count: number;
  unresolved: string[];
  unresolved_count: number;
  sources: Record<string, string>;
};

const exampleValues: Record<string, unknown> = {
  eligen_entity_prompts: ["blue cup"],
  template_inputs: { scale: 0.1 },
  value_controller_inputs: 0.1,
  controlnet_processor_id: "canny",
  camera_control_direction: "Left",
  rand_device: "cpu",
  frame_rate: 24,
  wantodance_fps: 7.5,
  animate2_prompt_ref: "A dancer turns slowly and raises both arms.",
  wantodance_keyframes_mask: [1, 0, 0, 0, 0],
  framewise_decoding: true,
  bpm: 100,
  keyscale: "B minor",
  timesignature: "4",
  vocal_language: "en",
  lyrics: "",
  duration: 60,
  layer_num: 0,
};

const examplePrompts: Record<string, string> = {
  image_edit: "Change the white cup to blue.",
  multi_edit: "Place the cup from the first image on the table in the second image.",
  image_to_video: "The camera slowly moves toward the cup.",
  video_edit: "Change the color of the cup to blue throughout the video.",
  video_control: "A dancer turns slowly and raises both arms.",
  audio_video: "A person plays an acoustic guitar and sings.",
};

export function exampleRecord(layout: Layout, folderExample = false) {
  const defaultPrompt = {
    image: "A blue ceramic cup on a wooden table.",
    video: "A blue cup slowly rotates on a wooden table.",
    audio: "A slow piano melody.",
  }[layout.kind];
  return Object.fromEntries(
    layout.fields
      .filter((f) => !f.source)
      .map((f) => {
        if (f.name === "prompt") return [f.name, examplePrompts[layout.template] ?? defaultPrompt];
        if (f.name === "edit_image" && f.multiple) {
          const paths = folderExample
            ? ["assets/cup.png", "assets/table.png"]
            : ["edit_image/001/01.png", "edit_image/001/02.png"];
          return [f.name, paths];
        }
        let value = exampleValues[f.name] ?? (f.type === "number" ? 1 : f.type === "json" ? [] : "...");
        if (isMedia(f)) {
          const ext = f.type === "video" || f.name === "wantodance_keyframes" ? "mp4" : f.type === "audio" ? "wav" : "png";
          const filename = f.name === "edit_image" ? "original" : f.name;
          const base = folderExample ? (f.primary ? "results/final" : `assets/${filename}`) : `${f.name}/001`;
          const path = `${base}.${ext}`;
          value = f.name === "references" ? { type: "image", image: path } : path;
        }
        return [f.name, f.multiple ? [value] : value];
      }),
  );
}
