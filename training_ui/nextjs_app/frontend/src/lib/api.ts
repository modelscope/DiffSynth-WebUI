import { apiUrl } from "@/lib/basePath";

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE || "").replace(/\/+$/, "");

export function resolve(url: string): string {
  if (API_BASE && url.startsWith("/api/")) {
    return API_BASE + url;
  }
  return apiUrl(url);
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function req<T = any>(url: string, init?: RequestInit): Promise<T> {
  let resolvedUrl = resolve(url);
  if (!init?.method || init.method.toUpperCase() === "GET") {
    resolvedUrl += `${resolvedUrl.includes("?") ? "&" : "?"}_ts=${Date.now()}`;
  }
  const resp = await fetch(resolvedUrl, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });
  if (!resp.ok) {
    if (resp.status === 413) throw new Error("Upload exceeds the server limit. Try a smaller batch.");
    const text = await resp.text();
    let message = text;
    try {
      const payload = JSON.parse(text);
      if (typeof payload?.detail === "string") message = payload.detail;
      else if (typeof payload?.message === "string") message = payload.message;
    } catch {
    }
    throw new ApiError(resp.status, message || `${resp.status} ${resp.statusText}`);
  }
  const ct = resp.headers.get("content-type") || "";
  if (ct.includes("application/json")) {
    return (await resp.json()) as T;
  }
  return (await resp.text()) as unknown as T;
}

export type CaptionModel = {
  id: string;
  name: string;
  base_url: string;
  model_id: string;
  supports_image: boolean;
  supports_video: boolean;
  supports_audio: boolean;
  api_key_configured: boolean;
};

export const api = {
  gpu: () => req<any>("/api/gpu"),
  recipes: () => req<{ recipes: any[] }>("/api/recipes"),

  getSettings: () => req<any>("/api/settings"),
  setSettings: (settings: Record<string, string>) =>
    req<any>("/api/settings", { method: "PUT", body: JSON.stringify({ settings }) }),
  listCaptionModels: () => req<{ models: CaptionModel[] }>("/api/caption-models"),
  createCaptionModel: (model: any) =>
    req<any>("/api/caption-models", { method: "POST", body: JSON.stringify(model) }),
  updateCaptionModel: (id: string, model: any) =>
    req<any>(`/api/caption-models/${encodeURIComponent(id)}`, {
      method: "PUT",
      body: JSON.stringify(model),
    }),
  deleteCaptionModel: (id: string) =>
    req<any>(`/api/caption-models/${encodeURIComponent(id)}`, { method: "DELETE" }),
};
