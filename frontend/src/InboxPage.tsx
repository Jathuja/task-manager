import React, { useState } from "react";
import { Activity, AlertTriangle, Check, CheckCircle2, ClipboardList, MessageSquare, Trash2 } from "lucide-react";
import { useNotifications } from "./NotificationContext";
import Sidebar from "./Sidebar";
import ConfirmDialog from "./components/ConfirmDialog";
import PageHeader from "./components/PageHeader";

export default function InboxPage() {
  const { notifications, unreadCount, markAsRead, deleteNotif, clearAll } = useNotifications();

  const [filter, setFilter] = useState<"all" | "unread" | "alert">("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [confirmClearOpen, setConfirmClearOpen] = useState(false);

  const filtered = notifications.filter((n) => {
    if (filter === "unread" && n.read) return false;
    if (filter === "alert" && n.type !== "alert") return false;
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      return (
        n.title.toLowerCase().includes(q) ||
        n.text.toLowerCase().includes(q) ||
        n.rawType.toLowerCase().includes(q)
      );
    }
    return true;
  });

  const getIcon = (type: string) => {
    switch (type) {
      case "message":
        return <MessageSquare size={18} aria-hidden="true" />;
      case "task":
        return <ClipboardList size={18} aria-hidden="true" />;
      case "alert":
        return <AlertTriangle size={18} aria-hidden="true" />;
      default:
        return <Activity size={18} aria-hidden="true" />;
    }
  };

  return (
    <div className="flex h-screen bg-gray-50 overflow-hidden relative">
      <Sidebar />

      <main className="flex-1 flex flex-col p-4 sm:p-6 lg:p-8 overflow-y-auto">
        <PageHeader
          title={
            <div className="flex items-center gap-3">
              <h1 className="text-2xl sm:text-3xl font-bold text-gray-900 tracking-tight">
                Inbox &amp; Alerts
              </h1>
              {unreadCount > 0 && (
                <span className="bg-red-100 text-red-700 text-xs font-extrabold px-3 py-1 rounded-full">
                  {unreadCount} Unread
                </span>
              )}
            </div>
          }
          searchValue={searchQuery}
          onSearchChange={setSearchQuery}
          searchPlaceholder="Search notifications..."
        />

        {/* Filter Bar */}
        <div className="flex flex-wrap justify-between items-center gap-3 mb-6">
          <div className="flex gap-2 bg-white p-1.5 rounded-2xl border border-gray-200 shadow-xs">
            {(
              [
                { key: "all", label: "All" },
                { key: "unread", label: "Unread" },
                { key: "alert", label: "Alerts" },
              ] as const
            ).map((tab) => (
              <button
                key={tab.key}
                type="button"
                onClick={() => setFilter(tab.key)}
                className={`px-4 py-1.5 rounded-xl text-sm font-bold transition-colors ${
                  filter === tab.key
                    ? "bg-indigo-600 text-white"
                    : "text-gray-600 hover:bg-gray-100"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {notifications.length > 0 && (
            <button
              type="button"
              onClick={() => setConfirmClearOpen(true)}
              className="flex items-center gap-1.5 px-4 py-2 text-sm font-bold text-red-600 bg-red-50 hover:bg-red-100 rounded-xl transition-colors"
            >
              <Trash2 size={16} aria-hidden="true" />
              Clear All
            </button>
          )}
        </div>

        {/* Notifications List */}
        <div className="bg-white rounded-3xl border border-gray-100 shadow-xs flex-1 overflow-y-auto p-4 sm:p-6">
          {filtered.length === 0 ? (
            <div className="py-16 text-center text-gray-500 font-medium">
              <CheckCircle2 size={42} className="mx-auto text-emerald-300 mb-3" aria-hidden="true" />
              {searchQuery ? "No notifications match your search." : "You're all caught up!"}
            </div>
          ) : (
            <ul className="divide-y divide-gray-100">
              {filtered.map((notif) => (
                <li
                  key={notif.id}
                  className={`p-4 rounded-2xl flex items-start justify-between gap-4 transition-colors ${
                    notif.read ? "opacity-75 hover:bg-gray-50" : "bg-indigo-50/30 hover:bg-indigo-50/50"
                  }`}
                >
                  <div className="flex items-start gap-4 min-w-0">
                    <div
                      className={`w-10 h-10 rounded-full flex items-center justify-center shrink-0 ${notif.bgColor} ${notif.color}`}
                    >
                      {getIcon(notif.type)}
                    </div>
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <h3 className="text-sm font-bold text-gray-900">{notif.title}</h3>
                        {!notif.read && (
                          <span className="w-2 h-2 rounded-full bg-indigo-600" aria-label="Unread" />
                        )}
                      </div>
                      <p className="text-sm text-gray-600 mt-0.5">{notif.text}</p>
                      <span className="text-xs font-semibold text-gray-400 mt-1 block">
                        {notif.time}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-1 shrink-0">
                    {!notif.read && (
                      <button
                        type="button"
                        onClick={() => void markAsRead(notif.id)}
                        aria-label={`Mark "${notif.title}" as read`}
                        className="p-2 text-gray-500 hover:text-emerald-600 hover:bg-emerald-50 rounded-full"
                        title="Mark as read"
                      >
                        <Check size={16} />
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => void deleteNotif(notif.id)}
                      aria-label={`Dismiss "${notif.title}"`}
                      className="p-2 text-gray-500 hover:text-red-600 hover:bg-red-50 rounded-full"
                      title="Dismiss"
                    >
                      <Trash2 size={16} />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </main>

      <ConfirmDialog
        open={confirmClearOpen}
        title="Clear All Notifications"
        description="Dismiss all current alerts and notifications?"
        confirmLabel="Clear All"
        onConfirm={() => {
          setConfirmClearOpen(false);
          void clearAll();
        }}
        onCancel={() => setConfirmClearOpen(false)}
      />
    </div>
  );
}
