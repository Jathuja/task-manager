import axios, { AxiosError, InternalAxiosRequestConfig } from "axios";
import { API_BASE_URL } from "../config/env";
import { TokenResponse } from "../types";

export type AuthBroadcastType = "LOGOUT" | "SESSION_UPDATED" | "SESSION_EXPIRED";

interface RetryableConfig extends InternalAxiosRequestConfig {
  _retry?: boolean;
}

const TAB_ID = `${Date.now()}_${Math.random().toString(36).slice(2, 9)}`;
const CHANNEL_NAME = "plannex_auth_sync";
const STORAGE_SYNC_KEY = "plannex_auth_sync_event";

let inMemoryAccessToken: string | null = null;
let activeRefreshPromise: Promise<string | null> | null = null;
const sessionExpiredListeners = new Set<(reason?: string) => void>();
const syncListeners = new Set<(type: AuthBroadcastType) => void>();

export function getAccessToken(): string | null {
  return inMemoryAccessToken;
}

export function setAccessToken(token: string | null): void {
  inMemoryAccessToken = token;
}

export function clearAccessToken(): void {
  inMemoryAccessToken = null;
}

export function onSessionExpired(listener: (reason?: string) => void): () => void {
  sessionExpiredListeners.add(listener);
  return () => {
    sessionExpiredListeners.delete(listener);
  };
}

function notifySessionExpired(reason?: string): void {
  sessionExpiredListeners.forEach((cb) => cb(reason));
}

export function broadcastAuthEvent(type: AuthBroadcastType): void {
  const payload = { type, tabId: TAB_ID, ts: Date.now() };
  try {
    if (typeof BroadcastChannel !== "undefined") {
      const ch = new BroadcastChannel(CHANNEL_NAME);
      ch.postMessage(payload);
      ch.close();
    }
  } catch {
    // Ignore channel errors in constrained environments
  }
  try {
    if (typeof window !== "undefined" && window.localStorage) {
      window.localStorage.setItem(STORAGE_SYNC_KEY, JSON.stringify(payload));
    }
  } catch {
    // Ignore storage quota / privacy mode errors
  }
}

export function subscribeAuthBroadcast(listener: (type: AuthBroadcastType) => void): () => void {
  syncListeners.add(listener);
  let ch: BroadcastChannel | null = null;

  const handleMessage = (raw: unknown) => {
    if (!raw || typeof raw !== "object") return;
    const msg = raw as { type?: AuthBroadcastType; tabId?: string };
    if (!msg.type || msg.tabId === TAB_ID) return;
    syncListeners.forEach((cb) => cb(msg.type as AuthBroadcastType));
  };

  try {
    if (typeof BroadcastChannel !== "undefined") {
      ch = new BroadcastChannel(CHANNEL_NAME);
      ch.onmessage = (event) => handleMessage(event.data);
    }
  } catch {
    ch = null;
  }

  const handleStorage = (event: StorageEvent) => {
    if (event.key !== STORAGE_SYNC_KEY || !event.newValue) return;
    try {
      handleMessage(JSON.parse(event.newValue));
    } catch {
      // Ignore malformed storage payload
    }
  };

  if (typeof window !== "undefined") {
    window.addEventListener("storage", handleStorage);
  }

  return () => {
    syncListeners.delete(listener);
    if (ch) {
      ch.close();
    }
    if (typeof window !== "undefined") {
      window.removeEventListener("storage", handleStorage);
    }
  };
}

async function runWithCrossTabRefreshLock<T>(fn: () => Promise<T>): Promise<T> {
  try {
    const locks = typeof navigator !== "undefined" ? (navigator as Navigator & { locks?: { request: <R>(name: string, cb: () => Promise<R>) => Promise<R> } }).locks : undefined;
    if (locks && typeof locks.request === "function") {
      return await locks.request("plannex_refresh_lock", fn);
    }
  } catch {
    // Fall back when Web Locks API is unavailable
  }
  return fn();
}

export const refreshClient = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
  headers: {
    "X-Auth-Transport": "cookie",
  },
});

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  withCredentials: true,
  headers: {
    "X-Auth-Transport": "cookie",
  },
});

export async function refreshAccessTokenSingleFlight(options?: {
  silentOnUnauthorized?: boolean;
}): Promise<string | null> {
  if (activeRefreshPromise) {
    return activeRefreshPromise;
  }

  const silent = Boolean(options?.silentOnUnauthorized);
  activeRefreshPromise = runWithCrossTabRefreshLock(async () => {
    try {
      const response = await refreshClient.post<TokenResponse>("/auth/refresh", {});
      const token = response.data?.access_token ?? null;
      setAccessToken(token);
      if (token && !silent) {
        broadcastAuthEvent("SESSION_UPDATED");
      }
      return token;
    } catch (err) {
      if (
        axios.isAxiosError(err) &&
        (err.response?.status === 401 || err.response?.status === 403)
      ) {
        clearAccessToken();
        if (!silent) {
          broadcastAuthEvent("SESSION_EXPIRED");
          notifySessionExpired("Your session expired. Please sign in again.");
        }
      }
      return null;
    }
  }).finally(() => {
    activeRefreshPromise = null;
  });

  return activeRefreshPromise;
}

const SKIP_REFRESH_PATHS = [
  "/login",
  "/register",
  "/auth/refresh",
  "/auth/logout",
  "/forgot-password",
  "/reset-password",
  "/auth/verify-email",
  "/auth/resend-verification",
  "/auth/google/exchange",
];

function shouldAttemptRefresh(url?: string): boolean {
  if (!url) return false;
  return !SKIP_REFRESH_PATHS.some((path) => url.includes(path));
}

apiClient.interceptors.request.use((config) => {
  if (inMemoryAccessToken && !config.headers.Authorization) {
    config.headers.Authorization = `Bearer ${inMemoryAccessToken}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const originalRequest = error.config as RetryableConfig | undefined;
    if (
      error.response?.status === 401 &&
      originalRequest &&
      !originalRequest._retry &&
      shouldAttemptRefresh(originalRequest.url) &&
      Boolean(inMemoryAccessToken)
    ) {
      originalRequest._retry = true;
      const newToken = await refreshAccessTokenSingleFlight({ silentOnUnauthorized: false });
      if (newToken) {
        originalRequest.headers.Authorization = `Bearer ${newToken}`;
        return apiClient(originalRequest);
      }
    }
    return Promise.reject(error);
  }
);
