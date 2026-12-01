import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import {
  Activity,
  CalendarClock,
  CheckCircle2,
  FolderOpen,
  Inbox,
  LayoutDashboard,
  ListTodo,
  LogOut,
  Plus,
  Settings,
  X,
} from "lucide-react";
import { useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "./AuthContext";

interface MobileNavContextValue {
  mobileOpen: boolean;
  openMobileNav: () => void;
  closeMobileNav: () => void;
}

const MobileNavContext = createContext<MobileNavContextValue>({
  mobileOpen: false,
  openMobileNav: () => {},
  closeMobileNav: () => {},
});

export function useMobileNav(): MobileNavContextValue {
  return useContext(MobileNavContext);
}

export const MobileNavProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();

  useEffect(() => {
    setMobileOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!mobileOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMobileOpen(false);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [mobileOpen]);

  const openMobileNav = useCallback(() => setMobileOpen(true), []);
  const closeMobileNav = useCallback(() => setMobileOpen(false), []);

  return (
    <MobileNavContext.Provider value={{ mobileOpen, openMobileNav, closeMobileNav }}>
      {children}
    </MobileNavContext.Provider>
  );
};

interface NavItemProps {
  icon: React.ReactNode;
  text: string;
  path: string;
  onSelect?: () => void;
}

const NavItem: React.FC<NavItemProps> = ({ icon, text, path, onSelect }) => {
  const navigate = useNavigate();
  const location = useLocation();
  const active =
    location.pathname === path ||
    (path !== "/dashboard" && location.pathname.startsWith(`${path}/`));

  return (
    <button
      type="button"
      onClick={() => {
        navigate(path);
        onSelect?.();
      }}
      aria-current={active ? "page" : undefined}
      className={`group flex items-center gap-3 py-3 px-4 rounded-xl cursor-pointer transition-all duration-200 w-full text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-amber-300 ${
        active
          ? "bg-white/15 text-white font-bold shadow-sm border border-white/10"
          : "text-white/80 hover:bg-white/10 hover:text-white font-medium"
      }`}
    >
      <span
        className={active ? "text-[#FCA311]" : "text-[#FCA311]/80 group-hover:text-[#FCA311]"}
        aria-hidden="true"
      >
        {icon}
      </span>
      <span className="text-[15px]">{text}</span>
    </button>
  );
};

interface SidebarProps {
  onAddTask?: () => void;
}

export default function Sidebar({ onAddTask }: SidebarProps) {
  const { logout } = useAuth();
  const navigate = useNavigate();
  const { mobileOpen, closeMobileNav } = useMobileNav();

  const handleLogout = async () => {
    closeMobileNav();
    await logout();
    navigate("/login", { replace: true });
  };

  const renderNavContent = (onSelectItem?: () => void) => (
    <nav
      aria-label="Primary navigation"
      className="w-[260px] bg-gradient-to-br from-[#3b2d87] via-[#4638a0] to-[#5546c2] flex flex-col p-6 h-full text-white shadow-[4px_0_24px_rgba(67,53,158,0.25)] relative"
    >
      <div className="flex items-center justify-between mb-10 px-2 mt-2">
        <div className="flex items-center gap-3">
          <div className="bg-white text-[#43359E] w-10 h-10 rounded-full flex items-center justify-center shadow-sm">
            <CheckCircle2 size={24} strokeWidth={3} aria-hidden="true" />
          </div>
          <div>
            <h2 className="text-[22px] font-bold tracking-tight leading-tight">PlanNex</h2>
            <p className="text-[11px] text-white/75 font-semibold tracking-wide uppercase">
              Workspace
            </p>
          </div>
        </div>
        {onSelectItem && (
          <button
            type="button"
            onClick={closeMobileNav}
            aria-label="Close navigation menu"
            className="lg:hidden p-1.5 rounded-lg text-white/80 hover:text-white hover:bg-white/10 focus:outline-none focus-visible:ring-2 focus-visible:ring-white"
          >
            <X size={20} />
          </button>
        )}
      </div>

      <div className="flex-1 flex flex-col gap-1.5 overflow-y-auto overflow-x-hidden pr-1">
        <span className="text-[11px] font-bold text-white/60 mt-2 mb-2 ml-4 uppercase tracking-wider">
          Menu
        </span>
        <NavItem
          icon={<LayoutDashboard size={20} strokeWidth={2.5} />}
          text="Dashboard"
          path="/dashboard"
          onSelect={onSelectItem}
        />
        <NavItem
          icon={<ListTodo size={20} strokeWidth={2.5} />}
          text="My Tasks"
          path="/my-tasks"
          onSelect={onSelectItem}
        />
        <NavItem
          icon={<FolderOpen size={20} strokeWidth={2.5} />}
          text="Projects"
          path="/projects"
          onSelect={onSelectItem}
        />
        <NavItem
          icon={<Activity size={20} strokeWidth={2.5} />}
          text="Tracking"
          path="/tracking"
          onSelect={onSelectItem}
        />
        <NavItem
          icon={<CalendarClock size={20} strokeWidth={2.5} />}
          text="Calendar"
          path="/calendar"
          onSelect={onSelectItem}
        />
        <NavItem
          icon={<Inbox size={20} strokeWidth={2.5} />}
          text="Messages"
          path="/inbox"
          onSelect={onSelectItem}
        />

        <span className="text-[11px] font-bold text-white/60 mt-6 mb-2 ml-4 uppercase tracking-wider">
          Configuration
        </span>
        <NavItem
          icon={<Settings size={20} strokeWidth={2.5} />}
          text="Settings"
          path="/settings"
          onSelect={onSelectItem}
        />
      </div>

      <div className="mt-4 pt-6 flex flex-col gap-4 border-t border-white/10">
        {onAddTask && (
          <button
            type="button"
            onClick={() => {
              onSelectItem?.();
              onAddTask();
            }}
            className="flex items-center justify-center gap-2 bg-[#FCA311] text-gray-900 rounded-xl py-3.5 px-4 hover:bg-[#F39C12] transition-colors shadow-lg shadow-[#FCA311]/20 font-bold text-[15px] focus:outline-none focus-visible:ring-2 focus-visible:ring-white"
          >
            <Plus size={20} strokeWidth={3} aria-hidden="true" />
            Add New Task
          </button>
        )}
        <button
          type="button"
          onClick={() => void handleLogout()}
          className="flex items-center gap-3 py-3 px-4 rounded-xl cursor-pointer transition-all duration-200 text-red-100 hover:bg-red-500/20 hover:text-white font-medium w-full focus:outline-none focus-visible:ring-2 focus-visible:ring-red-300"
        >
          <LogOut size={20} aria-hidden="true" />
          <span className="text-[15px]">Logout</span>
        </button>
      </div>
    </nav>
  );

  return (
    <>
      <aside className="hidden lg:block shrink-0 h-full">{renderNavContent()}</aside>

      {mobileOpen && (
        <div
          className="lg:hidden fixed inset-0 z-50 flex"
          role="dialog"
          aria-modal="true"
          aria-label="Navigation menu"
        >
          <div
            className="fixed inset-0 bg-black/40 backdrop-blur-xs"
            onClick={closeMobileNav}
            aria-hidden="true"
          />
          <div className="relative z-10 h-full">{renderNavContent(closeMobileNav)}</div>
        </div>
      )}
    </>
  );
}
