import React from "react";
import { Menu, Search } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../AuthContext";
import NotificationBell from "../NotificationBell";
import { useMobileNav } from "../Sidebar";
import { resolveBackendAssetUrl } from "../config/env";

interface PageHeaderProps {
  title: React.ReactNode;
  subtitle?: string;
  leftSlot?: React.ReactNode;
  rightSlot?: React.ReactNode;
  searchValue?: string;
  onSearchChange?: (value: string) => void;
  searchPlaceholder?: string;
}

export default function PageHeader({
  title,
  subtitle,
  leftSlot,
  rightSlot,
  searchValue,
  onSearchChange,
  searchPlaceholder = "Search...",
}: PageHeaderProps) {
  const { user } = useAuth();
  const navigate = useNavigate();
  const { openMobileNav } = useMobileNav();

  const avatarUrl = resolveBackendAssetUrl(user?.profile_picture_url);
  const userInitial = (user?.full_name || user?.username || "U").charAt(0).toUpperCase();

  return (
    <header className="flex flex-wrap justify-between items-center gap-4 mb-6 sm:mb-8 shrink-0">
      <div className="flex flex-wrap items-center gap-3 sm:gap-4 min-w-0">
        <button
          type="button"
          onClick={openMobileNav}
          aria-label="Open navigation menu"
          className="lg:hidden p-2.5 rounded-xl bg-white border border-gray-200 text-gray-700 hover:bg-gray-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
        >
          <Menu size={20} />
        </button>

        {leftSlot}

        <div className="min-w-0">
          {typeof title === "string" ? (
            <h1 className="text-2xl sm:text-3xl font-bold text-gray-900 tracking-tight truncate">
              {title}
            </h1>
          ) : (
            title
          )}
          {subtitle && <p className="text-sm font-medium text-gray-500 mt-0.5">{subtitle}</p>}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-3 sm:gap-4">
        {onSearchChange !== undefined && (
          <div className="bg-white px-4 py-2 rounded-full shadow-sm flex items-center border border-gray-200 w-full sm:w-64 focus-within:ring-2 focus-within:ring-indigo-500">
            <Search size={18} className="text-gray-400 mr-2 shrink-0" aria-hidden="true" />
            <input
              type="search"
              value={searchValue ?? ""}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder={searchPlaceholder}
              aria-label={searchPlaceholder}
              className="outline-none text-sm text-gray-700 bg-transparent w-full"
            />
          </div>
        )}

        {rightSlot}

        <NotificationBell />

        <button
          type="button"
          onClick={() => navigate("/settings")}
          aria-label={`Account settings for ${user?.username || "user"}`}
          className="w-11 h-11 rounded-2xl bg-gradient-to-tr from-amber-500 to-amber-600 flex items-center justify-center text-white font-bold cursor-pointer shadow-md shadow-amber-500/20 hover:scale-105 transition-transform overflow-hidden focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
        >
          {avatarUrl ? (
            <img
              src={avatarUrl}
              alt={user?.username || "Profile avatar"}
              className="w-full h-full object-cover"
            />
          ) : (
            userInitial
          )}
        </button>
      </div>
    </header>
  );
}
