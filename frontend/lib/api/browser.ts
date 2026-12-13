/**
 * Browser-side transport for client components (AI stream and Q&A, the
 * global assistant, mutations). Server components use `lib/api/client.ts`.
 * Requests carry the visitor's credentials (lib/api/session-token.ts).
 */

import { authorizedFetch } from "@/lib/api/session-token";

export const BROWSER_API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1";

/**
 * Human-readable message from an error response body.
 *
 * The backend's envelope is `{ code, message }` at the top level
 * (backend/app/core/exceptions.py); FastAPI request-validation errors
 * arrive as `{ detail: [...] }`.
 */
export function apiErrorMessage(payload: unknown, fallback: string): string {
  if (payload && typeof payload === "object") {
    const body = payload as Record<string, unknown>;
    if (typeof body.message === "string" && body.message) return body.message;
    if (typeof body.detail === "string" && body.detail) return body.detail;
    if (Array.isArray(body.detail) && body.detail.length > 0) {
      const first = body.detail[0] as { msg?: unknown };
      if (typeof first?.msg === "string") return first.msg;
    }
  }
  return fallback;
}

export function apiErrorCode(payload: unknown): string | undefined {
  if (payload && typeof payload === "object") {
    const code = (payload as Record<string, unknown>).code;
    if (typeof code === "string") return code;
  }
  return undefined;
}

export class BrowserApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code?: string,
  ) {
    super(message);
    this.name = "BrowserApiError";
  }
}

export async function browserRequest<T>(
  path: string,
  init?: Omit<RequestInit, "headers"> & { headers?: Record<string, string> },
): Promise<T> {
  const response = await authorizedFetch(`${BROWSER_API_BASE_URL}${path}`, {
    ...init,
    headers: { Accept: "application/json", "Content-Type": "application/json", ...(init?.headers ?? {}) },
    cache: "no-store",
  });
  if (response.status === 204) return undefined as T;
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    throw new BrowserApiError(
      apiErrorMessage(payload, `Request failed with HTTP ${response.status}`),
      response.status,
      apiErrorCode(payload),
    );
  }
  return payload as T;
}

/** Like `browserRequest`, for a multipart upload (the browser sets the
 *  Content-Type with its boundary). */
export async function browserUpload<T>(path: string, form: FormData): Promise<T> {
  const response = await authorizedFetch(`${BROWSER_API_BASE_URL}${path}`, {
    method: "POST",
    headers: { Accept: "application/json" },
    body: form,
    cache: "no-store",
  });
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    throw new BrowserApiError(
      apiErrorMessage(payload, `Upload failed with HTTP ${response.status}`),
      response.status,
      apiErrorCode(payload),
    );
  }
  return payload as T;
}

/** Download a file the API makes (an Excel export, say) with the visitor's
 *  credentials, and save it under `filename`. */
export async function browserDownload(path: string, filename: string): Promise<void> {
  const response = await authorizedFetch(`${BROWSER_API_BASE_URL}${path}`, { cache: "no-store" });
  if (!response.ok) {
    const payload: unknown = await response.json().catch(() => null);
    throw new BrowserApiError(
      apiErrorMessage(payload, `Download failed with HTTP ${response.status}`),
      response.status,
      apiErrorCode(payload),
    );
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
