import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { NavLink } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Clock,
  Database,
  GitFork,
  Menu,
  MessageSquareText,
  Moon,
  Network,
  PlusCircle,
  Scale,
  Sun,
  X,
} from "lucide-react";
import { memoryApi } from "../services/api";
import { useTheme } from "../context/ThemeContext";

interface AppShellLayoutProps {
  children: React.ReactNode;
}

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: Activity },
  { to: "/ask", label: "Ask MemoryMesh", icon: MessageSquareText },
  { to: "/memories", label: "Memories", icon: Database },
  { to: "/timeline", label: "Timeline", icon: Clock },
  { to: "/conflicts", label: "Conflicts", icon: AlertTriangle, showBadge: true },
  { to: "/graph", label: "Memory Graph", icon: GitFork },
  { to: "/impact", label: "Impact Analysis", icon: Network },
  { to: "/arena", label: "Memory Arena", icon: Scale },
  { to: "/evaluation", label: "Evaluation", icon: BarChart3 },
];

export function AppShellLayout({ children }: AppShellLayoutProps) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const { isDark, toggleTheme } = useTheme();

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: () => memoryApi.getHealth(),
    refetchInterval: 30000,
    retry: 1,
  });

  const summaryQuery = useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: () => memoryApi.getDashboardSummary(),
    refetchInterval: 15000,
  });

  const openConflicts = summaryQuery.data?.open_conflicts ?? 0;

  const sidebarContent = (
    <div
      className={`flex flex-col h-full border-r w-64 ${
        isDark
          ? "bg-zinc-950 border-zinc-800/90 text-zinc-200"
          : "bg-white border-slate-200 text-slate-800"
      }`}
    >
      <div
        className={`px-4 py-4 border-b flex items-center justify-between ${
          isDark ? "border-zinc-800/90" : "border-slate-200"
        }`}
      >
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-indigo-500/15 border border-indigo-500/40 flex items-center justify-center">
            <GitFork className="w-4 h-4 text-indigo-500 dark:text-indigo-400" />
          </div>
          <div>
            <div className={`font-semibold text-sm tracking-tight ${isDark ? "text-zinc-100" : "text-slate-900"}`}>
              MemoryMesh
            </div>
            <div className="text-[11px] text-zinc-500">Conflict-Aware AI Memory</div>
          </div>
        </div>
        <button
          onClick={() => setMobileOpen(false)}
          className={`lg:hidden p-1 ${isDark ? "text-zinc-400 hover:text-zinc-100" : "text-slate-500 hover:text-slate-900"}`}
          aria-label="Close navigation"
        >
          <X className="w-5 h-5" />
        </button>
      </div>

      <div className="p-3">
        <NavLink
          to="/ingest"
          onClick={() => setMobileOpen(false)}
          className={({ isActive }) =>
            `flex items-center justify-center gap-2 w-full py-2 px-3 rounded-lg text-xs font-medium border transition-colors ${
              isActive
                ? "bg-indigo-600 text-white border-indigo-500"
                : isDark
                ? "bg-indigo-500/15 text-indigo-300 border-indigo-500/30 hover:bg-indigo-500/25"
                : "bg-indigo-50 text-indigo-700 border-indigo-200 hover:bg-indigo-100"
            }`
          }
        >
          <PlusCircle className="w-4 h-4" />
          Ingest Information
        </NavLink>
      </div>

      <nav className="flex-1 px-3 py-1 space-y-1 overflow-y-auto">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                `flex items-center justify-between px-3 py-2 rounded-lg text-sm transition-colors ${
                  isActive
                    ? isDark
                      ? "bg-zinc-800/90 text-zinc-100 font-medium border border-zinc-700/70"
                      : "bg-slate-100 text-slate-900 font-medium border border-slate-200"
                    : isDark
                    ? "text-zinc-400 hover:text-zinc-100 hover:bg-zinc-900"
                    : "text-slate-600 hover:text-slate-900 hover:bg-slate-100/70"
                }`
              }
            >
              <span className="flex items-center gap-2.5">
                <Icon className="w-4 h-4" />
                {item.label}
              </span>
              {item.showBadge && openConflicts > 0 && (
                <span className="px-1.5 py-0.5 rounded-full text-[10px] font-semibold bg-amber-100 text-amber-800 border border-amber-300 dark:bg-amber-500/20 dark:text-amber-300 dark:border-amber-500/30">
                  {openConflicts}
                </span>
              )}
            </NavLink>
          );
        })}
      </nav>

      {/* API Status & Theme Control */}
      <div className={`p-3 border-t space-y-2.5 text-xs ${isDark ? "border-zinc-800/90" : "border-slate-200"}`}>
        <div
          className={`p-2.5 rounded-lg border space-y-1 ${
            isDark ? "bg-zinc-900/70 border-zinc-800" : "bg-slate-50 border-slate-200"
          }`}
        >
          <div className="flex items-center justify-between">
            <span className={isDark ? "text-zinc-400" : "text-slate-600"}>Backend API</span>
            {healthQuery.isLoading ? (
              <span className="text-zinc-500">Checking...</span>
            ) : healthQuery.isError ? (
              <span className="inline-flex items-center gap-1.5 text-rose-600 dark:text-rose-400">
                <span className="w-2 h-2 rounded-full bg-rose-500 dark:bg-rose-400" />
                Offline
              </span>
            ) : (
              <span className="inline-flex items-center gap-1.5 text-emerald-700 dark:text-emerald-400">
                <span className="w-2 h-2 rounded-full bg-emerald-500 dark:bg-emerald-400" />
                Connected
              </span>
            )}
          </div>
          {healthQuery.data && (
            <div className="space-y-1">
              <div className="text-[11px] text-zinc-500 font-mono truncate">
                llm:{healthQuery.data.llm_provider} · db:{healthQuery.data.database}
              </div>
              <div
                className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-medium border ${
                  healthQuery.data.llm_provider === "gemini"
                    ? "bg-indigo-500/15 text-indigo-300 border-indigo-500/30"
                    : "bg-amber-500/10 text-amber-300 border-amber-500/30"
                }`}
              >
                {healthQuery.data.llm_provider === "gemini"
                  ? "Gemini Live Extraction/QA"
                  : "Deterministic Fallback Mode"}
              </div>
            </div>
          )}
        </div>

        <button
          onClick={toggleTheme}
          aria-label={isDark ? "Switch to Light theme" : "Switch to Dark theme"}
          className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-md border transition-colors ${
            isDark
              ? "bg-zinc-900 hover:bg-zinc-800 border-zinc-800 text-zinc-400 hover:text-zinc-200"
              : "bg-slate-50 hover:bg-slate-100 border-slate-200 text-slate-700 hover:text-slate-900"
          }`}
        >
          <span>Theme</span>
          <span className="inline-flex items-center gap-1.5">
            {isDark ? <Moon className="w-3.5 h-3.5" /> : <Sun className="w-3.5 h-3.5" />}
            {isDark ? "Dark" : "Light"}
          </span>
        </button>
      </div>
    </div>
  );

  return (
    <div className={`min-h-screen flex ${isDark ? "bg-zinc-950 text-zinc-100" : "bg-slate-100 text-slate-900"}`}>
      {/* Desktop persistent sidebar */}
      <aside className="hidden lg:block shrink-0 sticky top-0 h-screen">{sidebarContent}</aside>

      {/* Mobile slide-over sidebar */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden flex">
          <div className="fixed inset-0 bg-black/50 dark:bg-black/70" onClick={() => setMobileOpen(false)} />
          <div className="relative z-50">{sidebarContent}</div>
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header
          className={`lg:hidden sticky top-0 z-30 flex items-center justify-between px-4 py-3 border-b backdrop-blur ${
            isDark ? "bg-zinc-950/95 border-zinc-800" : "bg-white/95 border-slate-200"
          }`}
        >
          <button
            onClick={() => setMobileOpen(true)}
            className={`p-1.5 rounded-md ${
              isDark ? "text-zinc-300 hover:bg-zinc-800" : "text-slate-700 hover:bg-slate-100"
            }`}
            aria-label="Open navigation"
          >
            <Menu className="w-5 h-5" />
          </button>
          <span className={`font-semibold text-sm ${isDark ? "text-zinc-100" : "text-slate-900"}`}>
            MemoryMesh
          </span>
          <span
            className={`w-2.5 h-2.5 rounded-full ${
              healthQuery.isError ? "bg-rose-500 dark:bg-rose-400" : "bg-emerald-500 dark:bg-emerald-400"
            }`}
            title={healthQuery.isError ? "Backend offline" : "Backend connected"}
          />
        </header>

        <main className="flex-1 p-4 sm:p-6 max-w-7xl w-full mx-auto">{children}</main>
      </div>
    </div>
  );
}

