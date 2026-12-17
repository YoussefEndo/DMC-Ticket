import "server-only";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { ApiError, getApiBaseUrl, parseApiError, parseJson } from "@/lib/api/http";

export async function serverApiFetch<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const cookieStore = await cookies();
  const cookieHeader = cookieStore.toString();
  const headers = new Headers(options.headers);
  if (cookieHeader) headers.set("cookie", cookieHeader);

  const response = await fetch(`${getApiBaseUrl()}${path}`, {
    ...options,
    headers,
    cache: "no-store",
  });

  if (response.status === 401) {
    redirect("/login");
  }
  if (!response.ok) {
    throw await parseApiError(response);
  }
  return parseJson<T>(response);
}

export async function serverApiFetchSafe<T>(
  path: string,
  options: RequestInit = {},
): Promise<{ data: T | null; error: string | null }> {
  try {
    const data = await serverApiFetch<T>(path, options);
    return { data, error: null };
  } catch (error) {
    if (error instanceof ApiError) return { data: null, error: error.detail };
    return { data: null, error: "Une erreur est survenue." };
  }
}
