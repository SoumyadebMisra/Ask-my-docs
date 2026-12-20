export type Actor = { member: boolean; name: string; picture: string };
export type Session = { actor: Actor | null; auth_enabled: boolean; storage_enabled: boolean };
export type Project = { id: string; name: string; expires_at: string; revision: number };
export type Version = { id: string; number: number; label: string; published_at: string; note?: string };
export type Catalog = { project: Project; versions: Version[] };
export type FileRef = { id: string; path: string };
export type Document = FileRef & { text: string; version: Version };

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch("/api" + path, init);
  if (!response.ok) {
    const result = await response.json().catch(() => null);
    throw new ApiError(typeof result?.detail === "string" ? result.detail : "The workspace request failed.", response.status);
  }
  return response.json() as Promise<T>;
}

export const post = (payload?: object): RequestInit => ({
  method: "POST", headers: { "Content-Type": "application/json" },
  body: payload ? JSON.stringify(payload) : undefined,
});

export const projectPath = (id: string) => "/projects/" + encodeURIComponent(id);
export const versionPath = (id: string, version: string) => (
  projectPath(id) + "/versions/" + encodeURIComponent(version)
);
