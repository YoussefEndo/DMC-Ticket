"use client";

import { getCsrfToken } from "@/lib/csrf";
import { ApiError, getApiBaseUrl, parseApiError, parseJson } from "@/lib/api/http";

type ClientFetchOptions = Omit<RequestInit, "body"> & {
  body?: BodyInit | object | null;
  csrf?: boolean;
};

function isBodyInit(value: unknown): value is BodyInit {
  return (
    typeof value === "string" ||
    value instanceof Blob ||
    value instanceof FormData ||
    value instanceof URLSearchParams ||
    value instanceof ArrayBuffer ||
    ArrayBuffer.isView(value)
  );
}

export async function apiClientFetch<T>(
  path: string,
  options: ClientFetchOptions = {},
): Promise<T> {
  const { body, csrf, headers, ...rest } = options;
  const method = (rest.method ?? "GET").toUpperCase();
  const needsCsrf = csrf ?? !["GET", "HEAD", "OPTIONS"].includes(method);

  const finalHeaders = new Headers(headers);
  let finalBody: BodyInit | undefined;

  if (body instanceof FormData) {
    finalBody = body;
  } else if (isBodyInit(body)) {
    finalBody = body;
  } else if (body !== undefined && body !== null) {
    finalHeaders.set("Content-Type", "application/json");
    finalBody = JSON.stringify(body);
  }

  if (needsCsrf) {
    const token = getCsrfToken();
    if (token) finalHeaders.set("X-CSRF-Token", token);
  }

  const response = await fetch(`${getApiBaseUrl()}${path}`, {
    ...rest,
    method,
    headers: finalHeaders,
    body: finalBody,
    credentials: "include",
  });

  if (response.status === 401) {
    // Let callers handle, but provide consistent error.
    throw await parseApiError(response);
  }
  if (!response.ok) {
    throw await parseApiError(response);
  }
  return parseJson<T>(response);
}

export async function apiClientFetchBlob(
  path: string,
  options: ClientFetchOptions = {},
): Promise<{ blob: Blob; filename: string | null; contentType: string | null }> {
  const { body, csrf, headers, ...rest } = options;
  const method = (rest.method ?? "GET").toUpperCase();
  const needsCsrf = csrf ?? !["GET", "HEAD", "OPTIONS"].includes(method);
  const finalHeaders = new Headers(headers);
  let finalBody: BodyInit | undefined;
  if (body instanceof FormData) finalBody = body;
  else if (isBodyInit(body)) finalBody = body;
  else if (body !== undefined && body !== null) {
    finalHeaders.set("Content-Type", "application/json");
    finalBody = JSON.stringify(body);
  }
  if (needsCsrf) {
    const token = getCsrfToken();
    if (token) finalHeaders.set("X-CSRF-Token", token);
  }

  const response = await fetch(`${getApiBaseUrl()}${path}`, {
    ...rest,
    method,
    headers: finalHeaders,
    body: finalBody,
    credentials: "include",
  });
  if (!response.ok) throw await parseApiError(response);

  const disposition = response.headers.get("content-disposition");
  let filename: string | null = null;
  if (disposition) {
    const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
    const basicMatch = disposition.match(/filename=\"?([^\";]+)\"?/i);
    const raw = utf8Match?.[1] ?? basicMatch?.[1];
    if (raw) {
      try {
        filename = decodeURIComponent(raw);
      } catch {
        filename = raw;
      }
    }
  }
  return {
    blob: await response.blob(),
    filename,
    contentType: response.headers.get("content-type"),
  };
}

export { ApiError };
