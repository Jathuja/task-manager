import React, { useEffect, useRef, useState } from "react";
import { Activity, AlertTriangle, Bell, CheckCircle, ClipboardList, MessageSquare, X } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { useNotifications } from "./NotificationContext";

export default function NotificationBell() {
  const [isOpen, setIsOpen] = useState(false);
  const dropdownRef = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();
  const { notifications, unreadCount, markAsRead, deleteNotif, clearAll } = useNotifications();

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setIsOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  const getIconForType = (type: string) => {
    switch (type) {
      case "message":
        return <MessageSquare size={16} aria-hidden="true" />;
      case "task":
        return <ClipboardList size={16} aria-hidden="true" />;
      case "alert":
        return <AlertTriangle size={16} aria-hidden="true" />;
      default:
        return <Activity size={16} aria-hidden="true" />;
    }
  };

  return (
    <div className="relative" ref={dropdownRef}>
      <button
        type="button"
        onClick={() => setIsOpen((prev) => !prev)}
        aria-label={unreadCount > 0 ? `Notifications (${unreadCount} unread)` : "Notifications"}
        aria-expanded={isOpen}
        aria-haspopup="menu"
        className="text-gray-600 hover:text-gray-800 relative p-2 transition-colors rounded-full hover:bg-gray-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
      >
        <Bell size={20} aria-hidden="true" />
        {unreadCount > 0 && (
          <span className="absolute -top-0.5 -right-0.5 min-w-[18px] h-[18px] px-1 bg-red-600 rounded-full border-2 border-white text-[10px] text-white flex items-center justify-center font-bold">
            {unreadCount > 99 ? "99+" : unreadCount}
          </span>
        )}
      </button>

      {isOpen && (
        <div
          role="dialog"
          aria-label="Recent notifications"
          className="absolute right-0 mt-2 w-80 max-w-[calc(100vw-2rem)] bg-white rounded-xl shadow-xl border border-gray-100 z-50 overflow-hidden flex flex-col"
        >
          <div className="p-4 border-b border-gray-100 flex justify-between items-center bg-gray-50/50">
            <h3 className="font-bold text-gray-900">Notifications</h3>
            {notifications.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  void clearAll();
                  setIsOpen(false);
                }}
                className="text-xs font-semibold text-gray-600 hover:text-red-600 transition-colors focus:outline-none focus-visible:underline"
              >
                Clear All
              </button>
            )}
          </div>

          <div className="max-h-80 overflow-y-auto">
            {notifications.length === 0 ? (
              <div className="p-6 text-center text-sm text-gray-500 font-medium">
                No notifications right now.
              </div>
            ) : (
              <ul className="divide-y divide-gray-50">
                {notifications.slice(0, 5).map((notif) => (
                  <li
                    key={notif.id}
                    className={`p-4 hover:bg-gray-50 transition-colors flex items-start gap-3 relative ${
                      notif.read ? "opacity-75" : "bg-blue-50/20"
                    }`}
                  >
                    {!notif.read && (
                      <div className="absolute left-0 top-0 bottom-0 w-1 bg-indigo-500" />
                    )}
                    <div
                      className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 ${notif.bgColor} ${notif.color}`}
                    >
                      {getIconForType(notif.type)}
                    </div>
                    <div className="flex-1 min-w-0">
                      <h4
                        className={`text-sm text-gray-900 truncate ${
                          notif.read ? "font-medium" : "font-bold"
                        }`}
                      >
                        {notif.title}
                      </h4>
                      <p className="text-xs text-gray-600 line-clamp-2 mt-0.5">{notif.text}</p>
                      <span className="text-[11px] font-semibold text-gray-500 mt-1 block">
                        {notif.time}
                      </span>
                    </div>
                    <div className="flex flex-col gap-1 shrink-0">
                      {!notif.read && (
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            void markAsRead(notif.id);
                          }}
                          className="p-1 text-gray-500 hover:text-emerald-600 hover:bg-emerald-50 rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500"
                          aria-label={`Mark "${notif.title}" as read`}
                          title="Mark as read"
                        >
                          <CheckCircle size={14} />
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          void deleteNotif(notif.id);
                        }}
                        className="p-1 text-gray-500 hover:text-red-600 hover:bg-red-50 rounded focus:outline-none focus-visible:ring-2 focus-visible:ring-red-500"
                        aria-label={`Dismiss "${notif.title}"`}
                        title="Dismiss"
                      >
                        <X size={14} />
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="p-3 border-t border-gray-100 text-center bg-gray-50">
            <button
              type="button"
              onClick={() => {
                navigate("/inbox");
                setIsOpen(false);
              }}
              className="text-xs font-bold text-indigo-600 hover:text-indigo-700 focus:outline-none focus-visible:underline"
            >
              View all in Messages
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
