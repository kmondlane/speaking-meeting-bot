/**
 * HTTP and WebSocket plumbing for the Diadi backend.
 *
 * The backend identifies each browser by an anonymous session cookie, so every
 * request is sent with credentials. In production NEXT_PUBLIC_API_URL is the
 * relative path "/api", which the web app forwards to the backend (see
 * next.config.mjs), so the cookie is first-party even on iPhone Safari. The
 * MeetingBaas key lives on the server; the browser never sends one.
 */

import { SIGNED_OUT_EVENT, SIGNED_OUT_HEADER } from "@/lib/signed-out";

const DEFAULT_API_URL = "http://localhost:7014";

/** Base URL of the backend, without a trailing slash. */
export function getApiBaseUrl(): string {
  return (process.env.NEXT_PUBLIC_API_URL || DEFAULT_API_URL).replace(/\/+$/, "");
}

function currentOrigin(): string {
  return typeof window !== "undefined" ? window.location.origin : "http://localhost:3000";
}

/** Absolute backend URL for a path, resolving a relative base like "/api". */
function absoluteApiUrl(path: string): URL {
  return new URL(`${getApiBaseUrl()}${path}`, currentOrigin());
}

/** Absolute backend URL for a path, for requests apiRequest can't make (files). */
export function apiUrl(path: string): string {
  return absoluteApiUrl(path).toString();
}

/** Full WebSocket URL for a backend path such as `/talks/{id}/events`. */
export function getWebSocketUrl(path: string): string {
  const suffix = path.startsWith("/") ? path : `/${path}`;
  const configured = process.env.NEXT_PUBLIC_WS_URL;
  if (configured) return `${configured.replace(/\/+$/, "")}${suffix}`;
  return absoluteApiUrl(suffix).toString().replace(/^http/, "ws");
}

/** An error response from the backend, or a request that never reached it. */
export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(message: string, status: number, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }

  /** Status 0 means the network request itself failed. */
  get isNetworkError(): boolean {
    return this.status === 0;
  }
}

function messageFromBody(body: unknown, status: number): string {
  if (body && typeof body === "object") {
    const { detail, message } = body as { detail?: unknown; message?: unknown };
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      // FastAPI validation errors: [{ loc, msg, type }, ...]
      const messages = detail
        .map((item) => (item && typeof item === "object" ? (item as { msg?: unknown }).msg : null))
        .filter((msg): msg is string => typeof msg === "string");
      if (messages.length > 0) return messages.join("; ");
    }
    if (typeof message === "string") return message;
  }
  return `Request failed with status ${status}`;
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  query?: Record<string, string | number | boolean | undefined>;
  signal?: AbortSignal;
}

function readerTimeZone(): string | null {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || null;
  } catch {
    return null;
  }
}

/** Call the backend and return its JSON, or throw an ApiError. */
export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const url = absoluteApiUrl(path);
  for (const [key, value] of Object.entries(options.query ?? {})) {
    if (value !== undefined) url.searchParams.set(key, String(value));
  }

  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  // Your days, not the server's: a suggested message for "tonight" is over
  // when your night is (core/moments.py).
  const zone = readerTimeZone();
  if (zone) headers["X-Diadi-Time-Zone"] = zone;

  let response: Response;
  try {
    response = await fetch(url.toString(), {
      method: options.method ?? "GET",
      headers,
      body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
      credentials: "include",
      signal: options.signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError("Can't reach the Diadi server. Check your connection and try again.", 0, err);
  }

  if (response.headers.has(SIGNED_OUT_HEADER)) window.dispatchEvent(new Event(SIGNED_OUT_EVENT));

  const text = await response.text();
  let body: unknown = undefined;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }

  if (!response.ok) {
    throw new ApiError(messageFromBody(body, response.status), response.status, body);
  }
  return body as T;
}
