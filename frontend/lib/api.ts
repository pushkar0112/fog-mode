import type { ApiErrorBody } from "@/types/api";

/**
 * Browser requests go through the Next.js rewrite at /api/*. The FastAPI
 * version prefix lives in NEXT_PUBLIC_API_BASE_URL (default /api/v1).
 */
const rawBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api/v1";
export const API_BASE = rawBase.replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;

  constructor(
    message: string,
    options: {
      status?: number;
      code?: string;
      details?: Record<string, unknown>;
    } = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.status = options.status ?? 0;
    this.code = options.code ?? "request_failed";
    this.details = options.details ?? {};
  }
}

function messageFromBody(body: unknown, fallback: string): ApiErrorBody | null {
  if (!body || typeof body !== "object") return null;
  const maybe = body as Partial<ApiErrorBody>;
  if (maybe.error && typeof maybe.error.message === "string") {
    return maybe as ApiErrorBody;
  }
  // FastAPI validation envelopes use {detail: ...}.
  const detail = (body as { detail?: unknown }).detail;
  if (typeof detail === "string") {
    return { error: { code: "validation_error", message: detail, details: {} } };
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { msg?: string; loc?: unknown[] };
    const where = Array.isArray(first.loc) ? first.loc.slice(1).join(".") : "";
    return {
      error: {
        code: "validation_error",
        message: where ? `${where}: ${first.msg ?? fallback}` : (first.msg ?? fallback),
        details: {},
      },
    };
  }
  return null;
}

function readCsrfCookie(): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie
    .split(";")
    .map((part) => part.trim())
    .find((part) => part.startsWith("fogmode_csrf_token="));
  return match ? decodeURIComponent(match.slice("fogmode_csrf_token=".length)) : null;
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const url = `${API_BASE}${path.startsWith("/") ? path : `/${path}`}`;
  const method = (init.method ?? "GET").toUpperCase();
  const csrf =
    method === "POST" || method === "PUT" || method === "PATCH" || method === "DELETE"
      ? readCsrfCookie()
      : null;
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...(csrf ? { "X-CSRF-Token": csrf } : {}),
        ...init.headers,
      },
      cache: "no-store",
    });
  } catch {
    throw new ApiError(
      "Could not reach the Fog Mode API. Check that the backend is running on port 8000.",
      { code: "network_error" },
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }

  if (!response.ok) {
    const error = messageFromBody(body, response.statusText);
    throw new ApiError(error?.error.message ?? `Request failed (${response.status}).`, {
      status: response.status,
      code: error?.error.code ?? `http_${response.status}`,
      details: error?.error.details ?? {},
    });
  }

  return body as T;
}

export function buildQuery(params: Record<string, string | number | boolean | undefined | null>) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    search.set(key, String(value));
  }
  const query = search.toString();
  return query ? `?${query}` : "";
}
