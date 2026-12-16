import type {
  CorridorForecast,
  CorridorRequest,
  ErrorBody,
  GeocodeResponse,
  PlanRequest,
  PlanResponse,
  Rules,
} from "./types";

/** Same-origin by default (Django serves the SPA; Vite proxies /api in dev). */
const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

/** A failed API call, carrying the server's stable error code when available. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: unknown;
  readonly retryAfterS: number | null;

  constructor(
    message: string,
    options: { status: number; code: string; details?: unknown; retryAfterS?: number | null },
  ) {
    super(message);
    this.name = "ApiError";
    this.status = options.status;
    this.code = options.code;
    this.details = options.details;
    this.retryAfterS = options.retryAfterS ?? null;
  }
}

function isErrorBody(value: unknown): value is ErrorBody {
  if (typeof value !== "object" || value === null || !("error" in value)) return false;
  const { error } = value;
  return typeof error === "object" && error !== null && "code" in error && "message" in error;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  // `HeadersInit` may be an object, an array of pairs or a `Headers` instance;
  // the Headers API normalizes all three before adding ours.
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError") throw cause;
    throw new ApiError("Cannot reach the server. Check your connection and try again.", {
      status: 0,
      code: "network_error",
    });
  }

  const body: unknown = await response.json().catch(() => null);
  if (response.ok) return body as T;

  const retryAfter = Number(response.headers.get("Retry-After"));
  const retryAfterS = Number.isFinite(retryAfter) && retryAfter > 0 ? retryAfter : null;
  if (isErrorBody(body)) {
    throw new ApiError(body.error.message, {
      status: response.status,
      code: body.error.code,
      details: body.error.details,
      retryAfterS,
    });
  }
  throw new ApiError(`Unexpected server response (HTTP ${response.status}).`, {
    status: response.status,
    code: "http_error",
    retryAfterS,
  });
}

function postJson<T>(path: string, payload: unknown, signal?: AbortSignal): Promise<T> {
  return request<T>(path, {
    method: "POST",
    body: JSON.stringify(payload),
    headers: { "Content-Type": "application/json" },
    ...(signal ? { signal } : {}),
  });
}

export const api = {
  rules: (signal?: AbortSignal) => request<Rules>("/api/v1/rules", signal ? { signal } : {}),

  geocode: (query: string, signal?: AbortSignal) =>
    request<GeocodeResponse>(
      `/api/v1/geocode?${new URLSearchParams({ q: query, limit: "6" }).toString()}`,
      signal ? { signal } : {},
    ),

  plan: (payload: PlanRequest, signal?: AbortSignal) =>
    postJson<PlanResponse>("/api/v1/plan", payload, signal),

  corridorForecast: (payload: CorridorRequest, signal?: AbortSignal) =>
    postJson<CorridorForecast>("/api/v1/corridor-forecast", payload, signal),
};
