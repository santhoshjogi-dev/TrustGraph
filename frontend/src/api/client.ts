/**
 * Central API client: one place that knows the backend envelope
 *   {"success": true, "message": ..., "data": ...}
 *   {"success": false, "error": {"code", "message", "details"}}
 * and the base URL rules (dev proxy, env override for deployments).
 */

import type { ApiEnvelope, ApiErrorBody } from "../types/api";

const BASE_URL: string = import.meta.env.VITE_API_BASE_URL ?? "";

export class ApiError extends Error {
  code: string;
  details: Record<string, unknown>;
  status: number;

  constructor(status: number, code: string, message: string, details: Record<string, unknown>) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function parseErrorBody(response: Response): Promise<ApiError> {
  let code = `HTTP_${response.status}`;
  let message = response.statusText || "Request failed";
  let details: Record<string, unknown> = {};
  try {
    const body = (await response.json()) as ApiErrorBody;
    if (body?.error) {
      code = body.error.code;
      message = body.error.message;
      details = body.error.details ?? {};
    }
  } catch {
    /* keep defaults for non-JSON error bodies */
  }
  return new ApiError(response.status, code, message, details);
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE_URL}${path}`, init);
  } catch {
    throw new ApiError(0, "NETWORK_ERROR", "Cannot reach the TrustGraph API. Is the backend running on port 8000?", {});
  }

  if (!response.ok) {
    throw await parseErrorBody(response);
  }

  const body = (await response.json()) as ApiEnvelope<T>;
  if (body && typeof body === "object" && "success" in body && "data" in body) {
    if (!body.success) {
      throw new ApiError(response.status, "REQUEST_FAILED", body.message ?? "Request failed", {});
    }
    return body.data;
  }
  // /api/health returns a plain object without the envelope
  return body as unknown as T;
}

export function get<T>(path: string): Promise<T> {
  return apiRequest<T>(path);
}

export function post<T>(path: string, body?: unknown): Promise<T> {
  return apiRequest<T>(path, {
    method: "POST",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export function postForm<T>(path: string, form: FormData): Promise<T> {
  return apiRequest<T>(path, { method: "POST", body: form });
}

export function toQuery(
  params: Record<string, string | number | boolean | null | undefined>,
): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") {
      search.set(key, String(value));
    }
  }
  const encoded = search.toString();
  return encoded ? `?${encoded}` : "";
}
