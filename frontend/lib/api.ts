const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "";

export type ApiError = { detail?: string };

export async function api<T>(path: string, token: string | null, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers, cache: "no-store" });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error((body as ApiError).detail || `Request failed (${response.status})`);
  return body as T;
}

export const apiBase = API_BASE;
