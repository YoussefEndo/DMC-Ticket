import { apiBaseUrl } from "@/lib/config";

export class ApiError extends Error {
  status: number;
  detail: string;
  details: unknown;

  constructor(status: number, detail: string, details?: unknown) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.details = details;
  }
}

export function getApiBaseUrl(): string {
  return apiBaseUrl.replace(/\/$/, "");
}

function detailToMessage(detail: unknown): string {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (item && typeof item === "object" && "msg" in item) {
          const msg = (item as { msg?: unknown }).msg;
          return typeof msg === "string" ? msg : null;
        }
        return null;
      })
      .filter((m): m is string => Boolean(m));
    if (messages.length > 0) return messages.join(" ");
  }
  if (detail && typeof detail === "object" && "message" in detail) {
    const msg = (detail as { message?: unknown }).message;
    if (typeof msg === "string" && msg.trim()) return msg;
  }
  return "";
}

export async function parseApiError(response: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await response.clone().json();
  } catch {
    // ignore
  }
  const detail =
    body && typeof body === "object" && "detail" in body
      ? (body as { detail?: unknown }).detail
      : null;
  const message =
    detailToMessage(detail) ||
    (response.status === 401
      ? "Votre session a expiré. Veuillez vous reconnecter."
      : response.status === 403
        ? "Action non autorisée."
        : response.status === 404
          ? "Ressource introuvable."
          : response.status === 422
            ? "Données invalides."
            : "Une erreur est survenue.");

  return new ApiError(response.status, message, detail ?? body);
}

export async function parseJson<T>(response: Response): Promise<T> {
  if (response.status === 204) return undefined as T;
  const text = await response.text();
  if (!text) return undefined as T;
  return JSON.parse(text) as T;
}

export function buildQuery(params: Record<string, string | number | undefined | null>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    search.set(key, String(value));
  }
  const q = search.toString();
  return q ? `?${q}` : "";
}
