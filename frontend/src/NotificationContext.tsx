import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { useAuth } from "./AuthContext";
import { alertsApi } from "./api/services";
import { getWebSocketBaseUrl } from "./config/env";
import { useToast } from "./context/ToastContext";
import { AlertItem } from "./types";
import { formatRelativeTime } from "./utils/date";
import { extractErrorMessage } from "./utils/errors";

export interface AppNotification {
  id: string;
  type: "alert" | "task" | "activity" | "message";
  rawType: string;
  title: string;
  text: string;
  time: string;
  createdAt: string;
  read: boolean;
  taskId?: string | number | null;
  color: string;
  bgColor: string;
}

interface NotificationContextType {
  notifications: AppNotification[];
  unreadCount: number;
  loading: boolean;
  wsConnected: boolean;
  fetchNotifications: () => Promise<void>;
  markAsRead: (id: string) => Promise<void>;
  deleteNotif: (id: string) => Promise<void>;
  clearAll: () => Promise<void>;
}

export const NotificationContext = createContext<NotificationContextType>({
  notifications: [],
  unreadCount: 0,
  loading: false,
  wsConnected: false,
  fetchNotifications: async () => {},
  markAsRead: async () => {},
  deleteNotif: async () => {},
  clearAll: async () => {},
});

export function useNotifications(): NotificationContextType {
  return useContext(NotificationContext);
}

function mapAlertTypeToCategory(rawType?: string): {
  category: AppNotification["type"];
  color: string;
  bgColor: string;
} {
  if (rawType === "warning" || rawType === "overdue") {
    return { category: "alert", color: "text-red-500", bgColor: "bg-red-50" };
  }
  if (rawType === "task_update") {
    return { category: "task", color: "text-emerald-600", bgColor: "bg-emerald-50" };
  }
  if (rawType === "approaching" || rawType === "info") {
    return { category: "alert", color: "text-amber-600", bgColor: "bg-amber-50" };
  }
  return { category: "activity", color: "text-indigo-500", bgColor: "bg-indigo-50" };
}

function alertToNotification(item: AlertItem): AppNotification {
  const style = mapAlertTypeToCategory(item.type);
  return {
    id: item.id,
    type: style.category,
    rawType: item.type,
    title: item.title || "Notification",
    text: item.message || "",
    time: formatRelativeTime(item.created_at),
    createdAt: item.created_at || "",
    read: Boolean(item.is_read),
    taskId: item.task_id ?? null,
    color: style.color,
    bgColor: style.bgColor,
  };
}

export const NotificationProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user } = useAuth();
  const { showError } = useToast();

  const [notifications, setNotifications] = useState<AppNotification[]>([]);
  const [loading, setLoading] = useState(false);
  const [wsConnected, setWsConnected] = useState(false);

  const username = user?.username || null;
  const activeUsernameRef = useRef<string | null>(null);

  const fetchNotifications = useCallback(async () => {
    if (!activeUsernameRef.current) {
      setNotifications([]);
      return;
    }
    setLoading(true);
    try {
      const items = await alertsApi.list();
      if (!activeUsernameRef.current) return;
      const mapped = items.map(alertToNotification);
      // Deduplicate defensively by id while preserving server newest-first order
      const seen = new Set<string>();
      const unique: AppNotification[] = [];
      for (const n of mapped) {
        if (!seen.has(n.id)) {
          seen.add(n.id);
          unique.push(n);
        }
      }
      setNotifications(unique);
    } catch {
      // Quietly handle initial/background fetch failures
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    activeUsernameRef.current = username;
    if (!username) {
      setNotifications([]);
      setWsConnected(false);
      return;
    }

    let disposed = false;
    let ws: WebSocket | null = null;
    let reconnectTimer: number | null = null;
    let retryAttempt = 0;

    void fetchNotifications();

    const connectWebSocket = async () => {
      if (disposed || activeUsernameRef.current !== username) return;

      try {
        const { ticket } = await alertsApi.createWsTicket();
        if (disposed || activeUsernameRef.current !== username) return;

        const wsUrl = `${getWebSocketBaseUrl()}/ws/notifications/${encodeURIComponent(
          username
        )}?ticket=${encodeURIComponent(ticket)}`;

        ws = new WebSocket(wsUrl);

        ws.onopen = () => {
          if (disposed) return;
          const wasReconnect = retryAttempt > 0;
          retryAttempt = 0;
          setWsConnected(true);
          if (wasReconnect) {
            void fetchNotifications();
          }
        };

        ws.onmessage = (event) => {
          if (disposed || event.data === "pong") return;
          try {
            const parsed = JSON.parse(event.data) as {
              id?: string | null;
              type?: string;
              title?: string;
              message?: string;
              task_id?: string | number | null;
              created_at?: string;
            };
            const incomingId =
              parsed.id || `ws_${parsed.task_id ?? "item"}_${parsed.created_at ?? Date.now()}`;
            const style = mapAlertTypeToCategory(parsed.type);
            const nextItem: AppNotification = {
              id: String(incomingId),
              type: style.category,
              rawType: parsed.type || "task_update",
              title: parsed.title || "Task Updated",
              text: parsed.message || "A task was updated.",
              time: formatRelativeTime(parsed.created_at),
              createdAt: parsed.created_at || new Date().toISOString(),
              read: false,
              taskId: parsed.task_id ?? null,
              color: style.color,
              bgColor: style.bgColor,
            };

            setNotifications((prev) => {
              if (prev.some((existing) => existing.id === nextItem.id)) {
                return prev;
              }
              return [nextItem, ...prev];
            });
          } catch {
            // Ignore non-JSON control messages
          }
        };

        ws.onclose = (closeEvent) => {
          setWsConnected(false);
          if (disposed || activeUsernameRef.current !== username) return;
          // 4001/1008 indicate revoked/rejected auth; do not tight-loop reconnect
          if (closeEvent.code === 4001 || closeEvent.code === 1008) {
            return;
          }
          const delayMs = Math.min(30000, 1000 * Math.pow(2, retryAttempt)) + Math.floor(Math.random() * 400);
          retryAttempt += 1;
          reconnectTimer = window.setTimeout(() => {
            void connectWebSocket();
          }, delayMs);
        };

        ws.onerror = () => {
          ws?.close();
        };
      } catch {
        if (disposed || activeUsernameRef.current !== username) return;
        const delayMs = Math.min(30000, 1500 * Math.pow(2, retryAttempt));
        retryAttempt += 1;
        reconnectTimer = window.setTimeout(() => {
          void connectWebSocket();
        }, delayMs);
      }
    };

    void connectWebSocket();

    return () => {
      disposed = true;
      setWsConnected(false);
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
      }
      if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
        ws.close(1000, "Component cleanup");
      }
    };
  }, [username, fetchNotifications]);

  const markAsRead = useCallback(
    async (id: string) => {
      const prevSnapshot = notifications;
      setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, read: true } : n)));
      if (id.startsWith("ws_") || id.startsWith("transient_")) {
        return;
      }
      try {
        await alertsApi.markRead(id);
      } catch (err) {
        setNotifications(prevSnapshot);
        showError(extractErrorMessage(err, "Failed to mark notification as read."));
      }
    },
    [notifications, showError]
  );

  const deleteNotif = useCallback(
    async (id: string) => {
      const prevSnapshot = notifications;
      setNotifications((prev) => prev.filter((n) => n.id !== id));
      if (id.startsWith("ws_") || id.startsWith("transient_")) {
        return;
      }
      try {
        await alertsApi.dismiss(id);
      } catch (err) {
        setNotifications(prevSnapshot);
        showError(extractErrorMessage(err, "Failed to dismiss notification."));
      }
    },
    [notifications, showError]
  );

  const clearAll = useCallback(async () => {
    const prevSnapshot = notifications;
    setNotifications([]);
    try {
      await alertsApi.clearAll();
    } catch (err) {
      setNotifications(prevSnapshot);
      showError(extractErrorMessage(err, "Failed to clear notifications."));
    }
  }, [notifications, showError]);

  const unreadCount = notifications.filter((n) => !n.read).length;

  return (
    <NotificationContext.Provider
      value={{
        notifications,
        unreadCount,
        loading,
        wsConnected,
        fetchNotifications,
        markAsRead,
        deleteNotif,
        clearAll,
      }}
    >
      {children}
    </NotificationContext.Provider>
  );
};
