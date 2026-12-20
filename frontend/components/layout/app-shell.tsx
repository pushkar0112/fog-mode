"use client";

import { BrandMark } from "./brand-mark";
import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { DisplayControls } from "./display-controls";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import useSWR, { useSWRConfig } from "swr";
import {
  Bell,
  ChevronRight,
  Compass,
  FlaskConical,
  GitBranch,
  LayoutDashboard,
  LogOut,
  Menu,
  Plane,
  Plus,
  RefreshCw,
  Route,
  Settings,
  ShieldAlert,
  TrainFront,
  UserRound,
  X,
} from "lucide-react";
import { api } from "@/services/api";
import { ApiError } from "@/lib/api";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import { useToast } from "@/components/ui/toast";

const NAV = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/journeys", label: "Journeys", icon: Route },
  { href: "/planner", label: "Plan a trip", icon: Compass },
  { href: "/risk", label: "Risk board", icon: ShieldAlert },
  { href: "/alternatives", label: "Alternatives", icon: GitBranch },
  { href: "/notifications", label: "Notifications", icon: Bell },
  { href: "/flights", label: "Flight mode", icon: Plane },
  { href: "/profiles", label: "Transfer profile", icon: UserRound },
  { href: "/demo", label: "Demo lab", icon: FlaskConical },
  { href: "/settings", label: "Settings", icon: Settings },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const collapsed = useSyncExternalStore(subscribeSidebar, sidebarSnapshot, () => false);
  function toggleSidebar() {
    const next = !collapsed;
    localStorage.setItem("fog-sidebar-collapsed", String(next));
    window.dispatchEvent(new Event("fog-sidebar-change"));
  }
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const drawerRef = useRef<HTMLDivElement>(null);
  const { mutate } = useSWRConfig();
  const { toast } = useToast();
  const [refreshing, setRefreshing] = useState(false);
  const { data, error } = useSWR("/dashboard/summary", api.dashboard, {
    revalidateOnFocus: false,
  });

  useEffect(() => {
    if (error instanceof ApiError && error.status === 401) {
      api
        .refreshSession()
        .then(() => mutate(() => true, undefined, { revalidate: true }))
        .catch(() => router.replace("/login"));
    }
  }, [error, mutate, router]);

  async function signOut() {
    try {
      await api.logout();
    } finally {
      await mutate(() => true, undefined, { revalidate: false });
      router.push("/login");
    }
  }

  const unread = data?.unread_notifications ?? 0;
  const provider = data?.provider;
  const routeJourneyId = pathname.match(/^\/journeys\/([0-9a-fA-F-]{36})/)?.[1];
  const activeJourney =
    (routeJourneyId
      ? data?.active_journeys?.find((journey) => journey.id === routeJourneyId)
      : null) ?? data?.active_journeys?.[0];

  async function refreshAll() {
    setRefreshing(true);
    try {
      const result = await api.refreshAll();
      await mutate((key) => typeof key === "string", undefined, { revalidate: true });
      toast({
        title: "Freshness check complete",
        message: result.message,
        tone: "success",
      });
    } catch (error) {
      toast({
        title: "Refresh failed",
        message: error instanceof Error ? error.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setRefreshing(false);
    }
  }

  useEffect(() => {
    if (!open) return;
    const previousFocus = document.activeElement as HTMLElement | null;
    const fallbackFocus = menuButtonRef.current;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeButtonRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setOpen(false);
        return;
      }
      if (event.key !== "Tab" || !drawerRef.current) return;
      const focusable = Array.from(
        drawerRef.current.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((element) => element.offsetParent !== null);
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      document.body.style.overflow = previousOverflow;
      (previousFocus ?? fallbackFocus)?.focus();
    };
  }, [open]);

  const isActive = (href: string) =>
    pathname === href || (href !== "/dashboard" && pathname.startsWith(`${href}/`));

  return (
    <div className="min-h-screen bg-mist-50">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[100] focus:rounded-full focus:bg-ink-900 focus:px-4 focus:py-2 focus:text-sm focus:text-white"
      >
        Skip to content
      </a>

      {/* Mobile top bar */}
      <header className="sticky top-0 z-40 flex h-16 items-center justify-between border-b border-ink-900/[0.08] bg-mist-50/90 px-4 backdrop-blur-xl lg:hidden">
        <Link href="/dashboard" className="flex items-center gap-2.5">
          <BrandMark />
          <span className="text-[15px] font-semibold tracking-[-0.03em]">Fog Mode</span>
        </Link>
        <div className="flex items-center gap-1"><DisplayControls/>
          <Link
            href="/notifications"
            className="relative rounded-full p-2.5 text-ink-500 hover:bg-ink-900/5"
            aria-label={`Notifications (${unread} unread)`}
          >
            <Bell className="h-5 w-5" />
            {unread > 0 ? (
              <span className="absolute right-1.5 top-1.5 flex h-2 w-2 rounded-full bg-[#c82d52]" />
            ) : null}
          </Link>
          <button
            ref={menuButtonRef}
            type="button"
            onClick={() => setOpen(true)}
            className="rounded-full p-2.5 text-ink-700 hover:bg-ink-900/5"
            aria-label="Open menu"
            aria-controls="mobile-navigation"
            aria-expanded={open}
          >
            <Menu className="h-5 w-5" />
          </button>
        </div>
      </header>

      {open ? (
        <div className="fixed inset-0 z-50 lg:hidden">
          <button
            type="button"
            className="absolute inset-0 bg-ink-950/40 backdrop-blur-sm"
            aria-label="Close menu"
            onClick={() => setOpen(false)}
          />
          <div
            ref={drawerRef}
            id="mobile-navigation"
            role="dialog"
            aria-modal="true"
            aria-label="Main navigation"
            className="absolute inset-y-0 right-0 w-[86%] max-w-sm overflow-y-auto bg-mist-50 p-5 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <BrandMark />
                <span className="text-[15px] font-semibold tracking-[-0.03em]">Fog Mode</span>
              </div>
              <button
                ref={closeButtonRef}
                type="button"
                onClick={() => setOpen(false)}
                className="rounded-full p-2 text-ink-500 hover:bg-ink-900/5"
                aria-label="Close menu"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <nav className="mt-7 space-y-1" aria-label="Main">
              {NAV.map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  onClick={() => setOpen(false)}
                  className={cn(
                    "flex items-center gap-3 rounded-xl px-3.5 py-3 text-sm font-medium transition-colors",
                    isActive(item.href)
                      ? "bg-ink-900 text-white"
                      : "text-ink-600 hover:bg-ink-900/5 hover:text-ink-900",
                  )}
                >
                  <item.icon className="h-[18px] w-[18px]" />
                  {item.label}
                  {item.href === "/notifications" && unread > 0 ? (
                    <span className="ml-auto rounded-full bg-[#c82d52] px-1.5 py-0.5 font-mono text-[9px] text-white">
                      {unread}
                    </span>
                  ) : null}
                </Link>
              ))}
            </nav>
          </div>
        </div>
      ) : null}

      {/* Desktop sidebar */}
      <aside className={cn("fixed inset-y-0 left-0 z-40 hidden overflow-y-auto flex-col border-r border-ink-900/[0.08] bg-mist-50 px-4 py-6 lg:flex", collapsed ? "w-[76px]" : "w-[264px]")}>
        <Link href="/dashboard" className="flex items-center gap-2.5 px-2">
          <BrandMark />
          <div className={collapsed ? "hidden" : ""}>
            <p className="text-[16px] font-semibold leading-none tracking-[-0.04em]">Fog Mode</p>
            <p className="mt-1 font-mono text-[9px] uppercase tracking-[0.18em] text-ink-400">
              Travel beyond uncertainty.
            </p>
          </div>
        </Link>

        <div className={collapsed ? "hidden" : "mt-7 px-2"}>
          <Link
            href="/planner"
            className="flex h-10 items-center justify-center gap-1.5 rounded-full bg-ink-900 text-[13px] font-semibold text-white transition-colors hover:bg-ink-800"
          >
            <Plus className="h-3.5 w-3.5" /> Plan a journey
          </Link>
        </div>

        <nav className="mt-7 space-y-0.5" aria-label="Main">
          {NAV.map((item) => {
            const active = isActive(item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                title={collapsed ? item.label : undefined}
                aria-label={item.label}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "group flex items-center gap-3 rounded-xl px-3 py-2.5 text-[13px] font-medium transition-all duration-200",
                  active
                    ? "bg-white text-ink-900 shadow-[0_8px_24px_-20px_rgba(6,21,18,0.6)]"
                    : "text-ink-500 hover:bg-white/60 hover:text-ink-800",
                )}
              >
                <item.icon
                  className={cn(
                    "h-[17px] w-[17px]",
                    active ? "text-signal-600" : "text-ink-300 group-hover:text-ink-500",
                  )}
                />
                {!collapsed && item.label}
                {!collapsed && item.href === "/notifications" && unread > 0 ? (
                  <span className="ml-auto flex h-5 min-w-5 items-center justify-center rounded-full bg-[#c82d52] px-1.5 font-mono text-[9px] font-semibold text-white">
                    {unread > 9 ? "9+" : unread}
                  </span>
                ) : null}
                {active && !collapsed ? (
                  <ChevronRight className="ml-auto h-3.5 w-3.5 text-ink-300" />
                ) : null}
              </Link>
            );
          })}
        </nav>

        <div className={collapsed ? "hidden" : "mt-auto space-y-3 pt-6"}>
          <div className="flex items-center gap-2 px-2 text-xs text-ink-500">
            <span className={cn("h-2 w-2 rounded-full",
              ["healthy", "ok"].includes(provider?.status ?? "") ? "bg-signal-500" : "bg-amber-500")} />
            {provider ? (provider.is_live ? "Live data" : "Simulation") : "Connecting"}
            {provider && <span className="ml-auto">{provider.status}</span>}
          </div>
          <div className="flex items-center gap-2.5 rounded-2xl px-2 py-1">
            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-ink-900 text-[10px] font-semibold text-white">
              DP
            </span>
            <div className="min-w-0">
              <p className="truncate text-[11px] font-semibold text-ink-800">
                {data?.user?.name ?? "Demo passenger"}
              </p>
              <p className="truncate font-mono text-[9px] text-ink-400">
                {data?.user?.is_demo ? "demo account" : "authenticated"}
              </p>
            </div>
            <Link
              href="/settings"
              className="ml-auto rounded-lg p-1.5 text-ink-300 hover:bg-white hover:text-ink-600"
              aria-label="Settings"
            >
              <Settings className="h-3.5 w-3.5" />
            </Link>
            {data?.user && !data.user.is_demo ? (
              <button
                type="button"
                onClick={signOut}
                className="rounded-lg p-1.5 text-ink-300 hover:bg-white hover:text-ink-600"
                aria-label="Sign out"
                title="Sign out"
              >
                <LogOut className="h-3.5 w-3.5" />
              </button>
            ) : null}
          </div>
        </div>
      </aside>

      <div className={collapsed ? "lg:pl-[76px]" : "lg:pl-[264px]"}>
        <div className="sticky top-0 z-30 hidden h-14 items-center justify-between gap-4 border-b border-ink-900/[0.07] bg-mist-50/80 px-8 backdrop-blur-xl lg:flex">
          <div className="flex min-w-0 items-center gap-2 font-mono text-[10px] uppercase tracking-[0.14em] text-ink-400">
            <TrainFront className="h-3.5 w-3.5 text-ink-300" />
            <span className="truncate">
              {activeJourney ? activeJourney.name : "No active journey"}
            </span>
            {activeJourney ? (
              <>
                <span className="text-ink-200">/</span>
                <span className="text-ink-500">{formatDate(activeJourney.travel_date)}</span>
              </>
            ) : null}
          </div>
          <div className="flex items-center gap-2">
            <button type="button" onClick={toggleSidebar} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"} title={collapsed ? "Expand sidebar" : "Collapse sidebar"} className="rounded-lg p-2 text-ink-500 hover:bg-ink-900/5">
              {collapsed ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
            </button>
            <DisplayControls/>
            <button
              type="button"
              onClick={refreshAll}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 rounded-full border border-ink-900/10 bg-white px-3 py-1.5 text-[11px] font-semibold text-ink-600 transition-colors hover:border-ink-900/25 hover:text-ink-900 disabled:opacity-50"
            >
              <RefreshCw className={cn("h-3 w-3", refreshing && "animate-spin")} />
              {refreshing ? "Refreshing" : "Refresh all"}
            </button>
          </div>
        </div>

        <main id="main" className="mx-auto w-full max-w-[1240px] px-4 py-6 pb-24 sm:px-6 sm:py-8 lg:px-8 lg:pb-12">
          {children}
        </main>
      </div>

      {/* Mobile navigation */}
      <nav
        aria-label="Quick navigation"
        className="fixed inset-x-0 bottom-0 z-40 flex items-center justify-around border-t border-ink-900/10 bg-mist-50/95 px-2 pb-[env(safe-area-inset-bottom)] pt-1.5 backdrop-blur-xl lg:hidden"
      >
        {NAV.slice(0, 5).map((item) => {
          const active = isActive(item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              className={cn(
                "flex flex-1 flex-col items-center gap-0.5 rounded-lg py-1.5 text-[9px] font-medium",
                active ? "text-signal-700" : "text-ink-400",
              )}
            >
              <item.icon className="h-[19px] w-[19px]" />
              {item.label.replace("Plan a trip", "Plan").replace("Risk board", "Risk")}
            </Link>
          );
        })}
      </nav>
    </div>
  );
}

function sidebarSnapshot() {
  return localStorage.getItem("fog-sidebar-collapsed") === "true";
}
function subscribeSidebar(callback: () => void) {
  window.addEventListener("fog-sidebar-change", callback);
  window.addEventListener("storage", callback);
  return () => {
    window.removeEventListener("fog-sidebar-change", callback);
    window.removeEventListener("storage", callback);
  };
}
