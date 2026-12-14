import createClient, { type Middleware } from "openapi-fetch";
import type { paths } from "./api-types";

export class ApiErr extends Error {
  constructor(public status: number, public code: string, message: string, public requestId?: string, public details?: Record<string, unknown>) {
    super(message);
  }
}

function csrf(): string {
  if (typeof document === "undefined") return "";
  return document.cookie.split("; ").find((c) => c.startsWith("csrf="))?.slice(5) ?? "";
}

const withCsrf: Middleware = {
  onRequest({ request }) {
    if (!["GET", "HEAD"].includes(request.method)) request.headers.set("x-csrf-token", decodeURIComponent(csrf()));
    return request;
  },
};

export const api = createClient<paths>({ baseUrl: "", credentials: "same-origin" });
api.use(withCsrf);

type Res<T> = { data?: T; error?: unknown; response: Response };

/** Throw a structured ApiErr for any non-2xx answer, otherwise return the data. */
export async function unwrap<T>(p: Promise<Res<T>>): Promise<T> {
  let res: Res<T>;
  try {
    res = await p;
  } catch {
    throw new ApiErr(0, "network", "Cannot reach the server. Check your connection and retry.");
  }
  if (res.response.ok) return res.data as T;
  const e = (res.error as { error?: { code: string; message: string; request_id?: string; details?: Record<string, unknown> } } | undefined)?.error;
  throw new ApiErr(res.response.status, e?.code ?? "error", e?.message ?? res.response.statusText, e?.request_id, e?.details);
}

/** Untyped escape hatch for endpoints whose shape is free-form JSON (still same origin + CSRF). */
export async function call<T = unknown>(method: string, path: string, body?: unknown): Promise<T> {
  let r: Response;
  try {
    r = await fetch(path, {
      method,
      credentials: "same-origin",
      headers: { "content-type": "application/json", ...(method === "GET" ? {} : { "x-csrf-token": decodeURIComponent(csrf()) }) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiErr(0, "network", "Cannot reach the server. Check your connection and retry.");
  }
  if (r.status === 204) return undefined as T;
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiErr(r.status, j?.error?.code ?? "error", j?.error?.message ?? r.statusText, j?.error?.request_id, j?.error?.details);
  return j as T;
}

/** Multipart upload with the CSRF header. */
export async function upload<T = unknown>(path: string, form: FormData): Promise<T> {
  let r: Response;
  try {
    r = await fetch(path, { method: "POST", body: form, credentials: "same-origin", headers: { "x-csrf-token": decodeURIComponent(csrf()) } });
  } catch {
    throw new ApiErr(0, "network", "Cannot reach the server. Check your connection and retry.");
  }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiErr(r.status, j?.error?.code ?? "error", j?.error?.message ?? r.statusText, j?.error?.request_id, j?.error?.details);
  return j as T;
}
