import { useCredentials } from "../state/credentials";

export const API_KEY_HEADER = "X-API-Key";
/** Investigation routes name the session that owns the investigation (openapi: X-Session-ID). */
export const SESSION_HEADER = "X-Session-ID";

/** A failed call. `status` is 0 when the network failed before any response. */
export class ApiError extends Error {
  readonly status: number;
  readonly retryAfterSeconds: number | null;
  /** Environment names of provider keys a refused resume needs (decision 422 only). */
  readonly missingKeys: readonly string[];

  constructor(
    status: number,
    message: string,
    retryAfterSeconds: number | null = null,
    missingKeys: readonly string[] = [],
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.retryAfterSeconds = retryAfterSeconds;
    this.missingKeys = missingKeys;
  }
}

interface RequestOptions {
  method?: "GET" | "POST" | "DELETE";
  body?: unknown;
  /** Health checks run before a key is entered. */
  anonymous?: boolean;
  /** Required for investigation-scoped routes. */
  sessionId?: string;
  /** A key to check before it is stored (the access gate). Overrides the stored key. */
  accessKey?: string;
}

/** FastAPI returns a string detail, a list of field errors for 422, or for a refused
 * resume an object with `message` and the `missing` key names. */
function serverMessage(payload: unknown): string | null {
  if (typeof payload !== "object" || payload === null || !("detail" in payload)) {
    return null;
  }
  const detail = (payload as { detail: unknown }).detail;
  if (typeof detail === "string") {
    return detail;
  }
  if (typeof detail === "object" && detail !== null && "message" in detail) {
    const message = (detail as { message: unknown }).message;
    return typeof message === "string" ? message : null;
  }
  if (Array.isArray(detail) && typeof detail[0]?.msg === "string") {
    return detail[0].msg as string;
  }
  return null;
}

/**
 * The one path to the API. Same origin, so no CORS. The access key is read from the
 * credentials store (sessionStorage) and sent only in the header, never in the URL.
 */
export async function apiFetch<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const key = options.accessKey ?? useCredentials.getState().accessKey;
  if (key && !options.anonymous) {
    headers[API_KEY_HEADER] = key;
  }
  if (options.sessionId) {
    headers[SESSION_HEADER] = options.sessionId;
  }
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }

  let response: Response;
  try {
    response = await fetch(path, {
      method: options.method ?? "GET",
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
  } catch {
    throw new ApiError(0, "The server could not be reached.");
  }

  if (response.status === 401) {
    // A refused key is removed at once, so it is never kept (frontend plan 6.5).
    useCredentials.getState().setAccessKey(null);
  }

  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    throw failure(response, payload);
  }
  return payload as T;
}

/** Binary reads (page images). The key is sent in the header, never in the URL. */
export async function apiFetchBlob(path: string, sessionId?: string): Promise<Blob> {
  const headers: Record<string, string> = {};
  const key = useCredentials.getState().accessKey;
  if (key) headers[API_KEY_HEADER] = key;
  if (sessionId) headers[SESSION_HEADER] = sessionId;
  let response: Response;
  try {
    response = await fetch(path, { headers });
  } catch {
    throw new ApiError(0, "The server could not be reached.");
  }
  if (!response.ok) {
    if (response.status === 401) useCredentials.getState().setAccessKey(null);
    throw failure(response, null);
  }
  return response.blob();
}

/** The environment names listed in a refused resume's `detail.missing`, else none. */
function missingKeyNames(payload: unknown): string[] {
  if (typeof payload !== "object" || payload === null || !("detail" in payload)) return [];
  const detail = (payload as { detail: unknown }).detail;
  if (typeof detail !== "object" || detail === null || !("missing" in detail)) return [];
  const missing = (detail as { missing: unknown }).missing;
  return Array.isArray(missing) ? missing.filter((name) => typeof name === "string") : [];
}

export function failure(response: Response, payload: unknown): ApiError {
  const retry = Number(response.headers.get("Retry-After"));
  return new ApiError(
    response.status,
    serverMessage(payload) ?? `Request failed with status ${response.status}.`,
    Number.isFinite(retry) && retry > 0 ? retry : null,
    missingKeyNames(payload),
  );
}
