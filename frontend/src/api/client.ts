import { apiMessages } from "../i18n/apiMessages";

let csrfToken = "";
let workspaceId: string | null = null;
let workspaceGeneration = 0;
const pending = new Set<AbortController>();
type WorkspaceContextListener = () => void;
const workspaceListeners = new Set<WorkspaceContextListener>();

export function onWorkspaceContextChange(
  listener: WorkspaceContextListener,
): () => void {
  workspaceListeners.add(listener);
  return () => {
    workspaceListeners.delete(listener);
  };
}

export function getWorkspaceGeneration(): number {
  return workspaceGeneration;
}

function contextChanged() {
  const error = new Error(clientMessage("workspaceChanged"));
  error.name = "WorkspaceContextChangedError";
  return error;
}

export function isWorkspaceContextChangedError(error: unknown): boolean {
  return (
    typeof error === "object" &&
    error !== null &&
    "name" in error &&
    error.name === "WorkspaceContextChangedError"
  );
}

export function setWorkspaceContext(id: string | null) {
  if (id === workspaceId) return;
  workspaceId = id;
  workspaceGeneration += 1;
  for (const controller of pending) controller.abort();
  pending.clear();
  for (const listener of workspaceListeners) listener();
}

type ApiClientMessageKey = keyof typeof apiMessages.en.apiClient;

function preferredLanguage() {
  return (
    globalThis.localStorage?.getItem("finanzr-language") ??
    globalThis.document?.documentElement.lang
  );
}

function clientMessage(key: ApiClientMessageKey): string {
  const locale = preferredLanguage()?.toLowerCase().startsWith("es")
    ? "es-ES"
    : "en";
  return apiMessages[locale].apiClient[key];
}

function errorText(value: unknown): string {
  if (typeof value === "string") return value.trim();
  if (value === null || typeof value !== "object") return "";
  return Object.values(value).map(errorText).filter(Boolean).join(" ");
}

async function csrf(): Promise<string> {
  if (csrfToken) return csrfToken;
  const response = await fetch("/api/auth/csrf", {
    credentials: "same-origin",
  });
  if (!response.ok) throw new Error(clientMessage("secureSessionError"));
  csrfToken = (await response.json()).csrfToken;
  return csrfToken;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const generation = workspaceGeneration;
  const context = workspaceId;
  const scoped = ![
    "/auth/csrf",
    "/auth/login",
    "/auth/logout",
    "/auth/setup",
  ].includes(path);
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  if (scoped && context && path !== "/auth/me")
    headers.set("X-Workspace-ID", context);
  const language = preferredLanguage();
  if (language) headers.set("Accept-Language", language);
  if (init.body && !(init.body instanceof FormData))
    headers.set("Content-Type", "application/json");
  if (!["GET", "HEAD", "OPTIONS"].includes(method))
    headers.set("X-CSRFToken", await csrf());
  const isContextChanged = () => scoped && generation !== workspaceGeneration;
  if (isContextChanged()) throw contextChanged();
  const controller = new AbortController();
  if (scoped) pending.add(controller);
  try {
    const response = await fetch(`/api${path}`, {
      ...init,
      headers,
      credentials: "same-origin",
      signal: init.signal ?? controller.signal,
    });
    if (isContextChanged()) throw contextChanged();
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      if (isContextChanged()) throw contextChanged();
      throw new Error(
        errorText(body?.message) ||
          errorText(body?.error) ||
          errorText(body?.detail) ||
          errorText(body) ||
          `HTTP error ${response.status}`,
      );
    }
    if (response.status === 204) return undefined as T;
    const data = await response.json();
    if (isContextChanged()) throw contextChanged();
    if (typeof data.csrfToken === "string") csrfToken = data.csrfToken;
    return data;
  } catch (error) {
    if (isWorkspaceContextChangedError(error)) throw error;
    if (isContextChanged()) throw contextChanged();
    throw error;
  } finally {
    pending.delete(controller);
  }
}

export const json = (method: string, body: unknown): RequestInit => ({
  method,
  body: JSON.stringify(body),
});
