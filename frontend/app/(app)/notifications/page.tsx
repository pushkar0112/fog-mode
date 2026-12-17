"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import useSWR, { useSWRConfig } from "swr";
import {
  Bell,
  BellOff,
  CheckCheck,
  FlaskConical,
  Inbox,
  Settings,
} from "lucide-react";
import { api } from "@/services/api";
import type { NotificationItem } from "@/types/api";
import { cn } from "@/lib/cn";
import { formatDate, formatDateTime } from "@/lib/format";
import { SectionHeading, Card, EmptyState } from "@/components/ui/card";
import { ErrorState, PageSkeleton } from "@/components/ui/skeleton";
import { Button, buttonClass } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { NotificationRow } from "@/components/notifications/notification-row";
import { DataSourceBanner } from "@/components/risk/data-source";
import { useToast } from "@/components/ui/toast";

const FILTERS = [
  { id: "all", label: "All" },
  { id: "delay", label: "Delays" },
  { id: "risk_change", label: "Risk changes" },
  { id: "alternative", label: "Alternatives" },
  { id: "stale_data", label: "Stale data" },
] as const;

export default function NotificationsPage() {
  const { toast } = useToast();
  const { mutate: globalMutate } = useSWRConfig();
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["id"]>("all");
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [busy, setBusy] = useState(false);

  const key = `/notifications?type=${filter}&unread=${unreadOnly}`;
  const { data, error, isLoading, mutate } = useSWR(key, () =>
    api.notifications({
      type: filter === "all" ? undefined : filter,
      unread_only: unreadOnly,
    }),
  );

  const grouped = useMemo(() => {
    const items = data?.items ?? [];
    const groups: { label: string; items: NotificationItem[] }[] = [];
    for (const item of items) {
      const label = formatDate(item.created_at);
      const group = groups.find((entry) => entry.label === label);
      if (group) group.items.push(item);
      else groups.push({ label, items: [item] });
    }
    return groups;
  }, [data]);

  async function refreshRelated() {
    await mutate();
    await globalMutate((key) => typeof key === "string", undefined, { revalidate: true });
  }

  async function markAll() {
    setBusy(true);
    try {
      await api.markAllRead();
      await refreshRelated();
      toast({ title: "All notifications marked read", tone: "success" });
    } catch (caught) {
      toast({
        title: "Could not mark all read",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setBusy(false);
    }
  }

  async function markOne(id: string) {
    try {
      await api.markRead(id);
      await refreshRelated();
    } catch (caught) {
      toast({
        title: "Could not mark read",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    }
  }

  if (isLoading) return <PageSkeleton />;
  if (error || !data) {
    return (
      <ErrorState
        title="Notifications unavailable"
        message={error instanceof Error ? error.message : "Could not load notifications."}
        onRetry={() => mutate()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <SectionHeading
        eyebrow="Alert centre"
        title="Notifications"
        description="Delay increases, risk-state transitions, stale data and feasible alternatives. Deduplicated so a refresh cannot spam you."
        action={
          <>
            <Link href="/settings" className={buttonClass("secondary", "sm")}>
              <Settings className="h-3.5 w-3.5" /> Alert settings
            </Link>
            <Button
              size="sm"
              onClick={markAll}
              loading={busy}
              disabled={data.unread === 0}
              icon={<CheckCheck className="h-3.5 w-3.5" />}
            >
              Mark all read
            </Button>
          </>
        }
      />

      <DataSourceBanner
        compact
        note="Alert content is generated from the configured train data provider. Check source and freshness labels before travel; delivery is in-app only in this demo."
      />

      <div className="flex flex-wrap items-center gap-3">
        <div className="flex flex-wrap gap-1 rounded-full border border-ink-900/10 bg-white p-1">
          {FILTERS.map((option) => (
            <button
              key={option.id}
              type="button"
              onClick={() => setFilter(option.id)}
              aria-pressed={filter === option.id}
              className={cn(
                "rounded-full px-3 py-1.5 text-[11px] font-semibold transition-colors",
                filter === option.id ? "bg-ink-900 text-white" : "text-ink-500 hover:text-ink-900",
              )}
            >
              {option.label}
            </button>
          ))}
        </div>
        <label className="flex cursor-pointer items-center gap-2 rounded-full border border-ink-900/10 bg-white px-3 py-2 text-[11px] font-medium text-ink-500">
          <input
            type="checkbox"
            checked={unreadOnly}
            onChange={(event) => setUnreadOnly(event.target.checked)}
            className="h-3.5 w-3.5 accent-[#0b7665]"
          />
          Unread only
        </label>
        <div className="ml-auto flex items-center gap-2">
          <Badge tone={data.unread ? "critical" : "outline"}>{data.unread} unread</Badge>
          <Badge tone="outline">{data.total} shown</Badge>
        </div>
      </div>

      {data.items.length ? (
        <Card className="overflow-hidden">
          {grouped.map((group) => (
            <section key={group.label}>
              <div className="flex items-center gap-3 border-b border-ink-900/[0.06] bg-mist-50/70 px-4 py-2">
                <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-ink-400">
                  {group.label}
                </p>
                <span className="h-px flex-1 bg-ink-900/[0.06]" />
                <span className="font-mono text-[9px] text-ink-300">{group.items.length}</span>
              </div>
              <ul className="divide-y divide-ink-900/[0.06]">
                {group.items.map((item) => (
                  <li key={item.id}>
                    <NotificationRow notification={item} onRead={markOne} />
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </Card>
      ) : (
        <EmptyState
          icon={<BellOff className="h-5 w-5" />}
          title={unreadOnly ? "No unread notifications" : "No notifications in this view"}
          description={
            data.total === 0
              ? "Simulate a delay from the demo lab to generate a delay alert, risk change and alternatives."
              : "Change the filter to see the rest of the alert history."
          }
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <Link href="/demo" className={buttonClass("primary", "sm")}>
                <FlaskConical className="h-3.5 w-3.5" /> Open demo lab
              </Link>
              {unreadOnly ? (
                <button
                  type="button"
                  onClick={() => setUnreadOnly(false)}
                  className={buttonClass("secondary", "sm")}
                >
                  Show all
                </button>
              ) : null}
            </div>
          }
        />
      )}

      <Card className="flex flex-wrap items-center justify-between gap-4 p-5">
        <div className="flex items-start gap-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-mist-100 text-ink-500">
            <Inbox className="h-4 w-4" />
          </span>
          <div>
            <p className="text-sm font-semibold text-ink-900">Notification hygiene</p>
            <p className="mt-0.5 max-w-xl text-[11px] leading-relaxed text-ink-400">
              Each delay, risk transition, alternative set and staleness event uses a dedupe key.
              Refreshing the same status repeatedly will not duplicate alerts. Email and SMS
              toggles are stored but not delivered in this local demo.
            </p>
          </div>
        </div>
        <Link href="/settings" className={buttonClass("secondary", "sm")}>
          <Bell className="h-3.5 w-3.5" /> Manage channels
        </Link>
      </Card>

      <p className="text-center font-mono text-[9px] uppercase tracking-[0.12em] text-ink-300">
        last fetched {formatDateTime(data.items[0]?.created_at ?? null)}
      </p>
    </div>
  );
}
