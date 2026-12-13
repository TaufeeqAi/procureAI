/**
 * Server-side HTTP client for the FastAPI backend.
 *
 * Transport concerns live in one place. Route components and
 * domain query functions should only think in procurement concepts; they do
 * not build URLs, parse error envelopes, or manage request timeouts.
 *
 * Every request carries the visitor's credentials (lib/auth/session.ts).
 * When the API refuses them, the visitor is sent where they can fix it:
 * the login page, company setup, or a reset of a company they've left.
 */

import { redirect, unstable_rethrow } from "next/navigation";
import { getApiHeaders } from "@/lib/auth/session";

export interface ApiErrorBody {
  code: string;
  message: string;
}

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly url: string;

  constructor(status: number, body: ApiErrorBody, url: string) {
    super(body.message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = body.code;
    this.url = url;
  }
}

const DEFAULT_BASE_URL = "http://localhost:8000/api/v1";
const DEFAULT_TIMEOUT_MS = 10_000;

function normalizeBaseUrl(raw: string | undefined): string {
  const value = (raw?.trim() || DEFAULT_BASE_URL).replace(/\/+$/, "");

  if (!/^https?:\/\//i.test(value)) {
    throw new Error("NEXT_PUBLIC_API_BASE_URL must be an absolute http(s) URL");
  }

  return value;
}

export function getApiBaseUrl(): string {
  return normalizeBaseUrl(process.env.NEXT_PUBLIC_API_BASE_URL);
}

function createTimeoutSignal(timeoutMs: number): {
  signal: AbortSignal;
  cleanup: () => void;
} {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  return {
    signal: controller.signal,
    cleanup: () => clearTimeout(timer),
  };
}

async function parseErrorBody(response: Response): Promise<ApiErrorBody> {
  try {
    const payload: unknown = await response.json();

    if (
      typeof payload === "object" &&
      payload !== null &&
      "code" in payload &&
      "message" in payload &&
      typeof payload.code === "string" &&
      typeof payload.message === "string"
    ) {
      return {
        code: payload.code,
        message: payload.message,
      };
    }
  } catch {
    // The backend contract is the preferred path; the fallback keeps the
    // client predictable if a proxy/load-balancer returns non-JSON content.
  }

  return {
    code: `http_${response.status}`,
    message: response.statusText || "The procurement API request failed.",
  };
}

/**
 * GET JSON from the API.
 *
 * Reads deliberately use `no-store`: this prototype is a procurement
 * workspace and stale server-rendered values are more dangerous than a
 * slightly slower read. Explicit cache/revalidation semantics can follow
 * once the mutation model grows beyond approvals.
 */
/** Send the visitor somewhere that resolves a refused sign-in. Never returns. */
function redirectForAuthFailure(status: number, body: ApiErrorBody): void {
  if (status === 401) redirect("/api/session/end?reason=expired");
  if (status === 403 && body.code === "no_organization") redirect("/onboarding");
  if (status === 403 && body.code === "not_a_member") redirect("/api/session/organization?next=/dashboard");
}

export async function apiGet<T>(path: string, init?: RequestInit & { anonymous?: boolean }): Promise<T> {
  const normalizedPath = path.replace(/^\/+/, "");
  const url = `${getApiBaseUrl()}/${normalizedPath}`;
  const timeout = createTimeoutSignal(DEFAULT_TIMEOUT_MS);
  const credentials = init?.anonymous ? {} : await getApiHeaders();

  try {
    const response = await fetch(url, {
      ...init,
      method: "GET",
      cache: "no-store",
      headers: {
        Accept: "application/json",
        ...credentials,
        ...(init?.headers ?? {}),
      },
      signal: init?.signal ?? timeout.signal,
    });

    if (!response.ok) {
      const body = await parseErrorBody(response);
      if (!init?.anonymous) redirectForAuthFailure(response.status, body);
      throw new ApiClientError(response.status, body, url);
    }

    return (await response.json()) as T;
  } catch (error) {
    unstable_rethrow(error);
    if (error instanceof ApiClientError) {
      throw error;
    }

    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiClientError(
        504,
        {
          code: "api_timeout",
          message: "The procurement API did not respond in time. Please retry.",
        },
        url,
      );
    }

    if (error instanceof TypeError) {
      throw new ApiClientError(
        503,
        {
          code: "api_unreachable",
          message: "The procurement API is unavailable. Check the backend service and retry.",
        },
        url,
      );
    }

    throw error;
  } finally {
    timeout.cleanup();
  }
}

export function isApiNotFound(error: unknown): error is ApiClientError {
  return error instanceof ApiClientError && error.status === 404;
}
