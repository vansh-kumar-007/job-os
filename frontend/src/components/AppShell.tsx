import { useEffect, useMemo, useState, type ReactNode } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  Award,
  BarChart3,
  BellRing,
  Bot,
  Briefcase,
  Building2,
  Compass,
  FileText,
  FolderGit2,
  GraduationCap,
  HardDriveDownload,
  LayoutDashboard,
  Menu,
  MessageSquareCode,
  Moon,
  Search,
  Settings,
  Sparkles,
  Sun,
  UserCheck,
  Wrench,
  X,
} from "lucide-react";
import { NAV_GROUPS, NAV_ITEMS, type NavItem } from "../navigation";
import { StatusBadge } from "./StatusBadge";

const ICON_MAP: Record<string, typeof LayoutDashboard> = {
  overview: LayoutDashboard,
  jobs: Compass,
  applications: Briefcase,
  "follow-ups": BellRing,
  companies: Building2,
  interviews: MessageSquareCode,
  profile: UserCheck,
  skills: Wrench,
  learning: GraduationCap,
  projects: FolderGit2,
  certifications: Award,
  resumes: FileText,
  research: Search,
  agents: Bot,
  insights: Sparkles,
  analytics: BarChart3,
  activity: Activity,
  settings: Settings,
  backups: HardDriveDownload,
};

interface AppShellProps {
  theme: "light" | "dark";
  onToggleTheme: () => void;
  backendHealthy: boolean | null;
  children: ReactNode;
}

export function AppShell({
  theme,
  onToggleTheme,
  backendHealthy,
  children,
}: AppShellProps) {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [query, setQuery] = useState("");
  const location = useLocation();
  const navigate = useNavigate();

  const currentNav = useMemo(
    () => NAV_ITEMS.find((item) => item.path === location.pathname) ?? NAV_ITEMS[0],
    [location.pathname],
  );

  const filteredNav = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return NAV_ITEMS;
    return NAV_ITEMS.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        item.summary.toLowerCase().includes(q) ||
        item.phaseLabel.toLowerCase().includes(q),
    );
  }, [query]);

  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen((prev) => !prev);
      } else if (e.key === "Escape") {
        setSearchOpen(false);
        setSidebarOpen(false);
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  const renderSidebarContent = () => (
    <div className="flex h-full flex-col bg-[var(--bg-sidebar)] text-[var(--text-on-dark)]">
      <div className="flex items-center justify-between border-b border-[#879078]/25 px-4 py-4">
        <div>
          <span className="text-sm font-bold tracking-[0.14em] text-[#E9E2D0]">
            JOB OS
          </span>
          <p className="mt-0.5 text-[11px] text-[#879078]">
            Local-First Career System
          </p>
        </div>
        <button
          type="button"
          aria-label="Close navigation"
          onClick={() => setSidebarOpen(false)}
          className="rounded p-1 text-[#879078] hover:bg-white/10 lg:hidden"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      <nav aria-label="Primary sidebar" className="flex-1 overflow-y-auto px-3 py-3">
        {NAV_GROUPS.map((group) => {
          const items = NAV_ITEMS.filter((i) => i.group === group.id);
          return (
            <div key={group.id} className="mb-4">
              <p className="mb-1.5 px-2.5 text-[10px] font-semibold tracking-[0.12em] text-[#879078]">
                {group.label}
              </p>
              <ul className="space-y-0.5">
                {items.map((item: NavItem) => {
                  const Icon = ICON_MAP[item.id] ?? LayoutDashboard;
                  return (
                    <li key={item.id}>
                      <NavLink
                        to={item.path}
                        end={item.path === "/"}
                        onClick={() => setSidebarOpen(false)}
                        className={({ isActive }) =>
                          `flex items-center justify-between rounded-md px-2.5 py-1.5 text-[13px] transition ${
                            isActive
                              ? "bg-[#354C3C] font-medium text-[#E9E2D0]"
                              : "text-[#E9E2D0]/80 hover:bg-white/8 hover:text-[#E9E2D0]"
                          }`
                        }
                      >
                        <span className="flex items-center gap-2.5">
                          <Icon className="h-3.5 w-3.5 shrink-0 opacity-85" />
                          <span>{item.label}</span>
                        </span>
                        {item.status === "planned" && (
                          <span className="text-[10px] text-[#879078]">•</span>
                        )}
                      </NavLink>
                    </li>
                  );
                })}
              </ul>
            </div>
          );
        })}
      </nav>

      <div className="border-t border-[#879078]/25 px-4 py-3 text-[11px] text-[#879078]">
        <div className="flex items-center justify-between">
          <span>Cost Guardrail</span>
          <span className="font-mono-tabular font-semibold text-[#E9E2D0]">₹0</span>
        </div>
        <p className="mt-0.5 truncate">Data: D:\JobOS_Data\</p>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      {/* Desktop sidebar */}
      <aside className="hidden w-60 shrink-0 lg:block">{renderSidebarContent()}</aside>

      {/* Mobile slide-over sidebar */}
      {sidebarOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-[#292D28]/60"
            onClick={() => setSidebarOpen(false)}
          />
          <aside className="relative z-50 w-64 max-w-[80vw]">
            {renderSidebarContent()}
          </aside>
        </div>
      )}

      {/* Main area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-4 py-3 lg:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              aria-label="Open navigation"
              onClick={() => setSidebarOpen(true)}
              className="rounded-md border border-[var(--border-subtle)] p-1.5 text-[var(--text-primary)] lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div>
              <h1 className="text-base font-semibold tracking-tight text-[var(--text-primary)]">
                {currentNav.label}
              </h1>
              <p className="text-xs text-[var(--text-secondary)]">
                {currentNav.phaseLabel}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setSearchOpen(true)}
              className="inline-flex items-center gap-2 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs text-[var(--text-secondary)] transition hover:border-[var(--accent-forest)]"
            >
              <Search className="h-3.5 w-3.5" />
              <span>Quick Jump</span>
              <kbd className="font-mono-tabular rounded border border-[var(--border-subtle)] px-1 text-[10px]">
                Ctrl+K
              </kbd>
            </button>

            <StatusBadge
              label={
                backendHealthy === null
                  ? "API: Checking"
                  : backendHealthy
                    ? "API: Connected"
                    : "API: Offline"
              }
              tone={
                backendHealthy === null
                  ? "sage"
                  : backendHealthy
                    ? "forest"
                    : "earth"
              }
            />

            <button
              type="button"
              onClick={onToggleTheme}
              aria-label="Toggle color theme"
              className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-xs font-medium text-[var(--text-primary)] transition hover:border-[var(--accent-forest)]"
            >
              {theme === "light" ? (
                <>
                  <Moon className="h-3.5 w-3.5" />
                  <span className="hidden sm:inline">Charcoal</span>
                </>
              ) : (
                <>
                  <Sun className="h-3.5 w-3.5" />
                  <span className="hidden sm:inline">Parchment</span>
                </>
              )}
            </button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 p-4 lg:p-6">{children}</main>
      </div>

      {/* Quick Jump Modal */}
      {searchOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Quick navigation"
          className="fixed inset-0 z-50 flex items-start justify-center bg-[#292D28]/60 p-4 pt-20"
        >
          <div className="w-full max-w-lg rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-elevated)] shadow-xl">
            <div className="flex items-center gap-2 border-b border-[var(--border-subtle)] px-3 py-2.5">
              <Search className="h-4 w-4 text-[var(--text-secondary)]" />
              <input
                type="text"
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Jump to module (e.g., Settings, Job Discovery, Resume)..."
                className="w-full bg-transparent text-sm text-[var(--text-primary)] outline-none placeholder:text-[var(--text-secondary)]"
              />
              <button
                type="button"
                aria-label="Close quick jump"
                onClick={() => setSearchOpen(false)}
                className="rounded p-1 text-[var(--text-secondary)] hover:bg-[var(--bg-surface)]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <ul className="max-h-72 overflow-y-auto p-2">
              {filteredNav.length === 0 ? (
                <li className="px-3 py-4 text-center text-xs text-[var(--text-secondary)]">
                  No matching modules found.
                </li>
              ) : (
                filteredNav.map((item) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => {
                        navigate(item.path);
                        setSearchOpen(false);
                        setQuery("");
                      }}
                      className="flex w-full items-center justify-between rounded-md px-3 py-2 text-left text-sm hover:bg-[var(--bg-surface)]"
                    >
                      <span>
                        <span className="font-medium text-[var(--text-primary)]">
                          {item.label}
                        </span>
                        <span className="ml-2 text-xs text-[var(--text-secondary)]">
                          {item.phaseLabel}
                        </span>
                      </span>
                      <StatusBadge
                        label={item.status === "active" ? "Active" : "Planned"}
                        tone={item.status === "active" ? "forest" : "sage"}
                      />
                    </button>
                  </li>
                ))
              )}
            </ul>
          </div>
        </div>
      )}
    </div>
  );
}
