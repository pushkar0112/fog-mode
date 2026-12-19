import Link from "next/link";
import {
  ArrowRight,
  Bell,
  Clock3,
  FlaskConical,
  GitBranch,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import type { NotificationItem } from "@/types/api";
import { cn } from "@/lib/cn";
import { relativeTime } from "@/lib/format";

const TYPE_META = {
  delay: { label: "Delay", icon: Clock3, className: "bg-amber-mist text-[#8a5a00]" },
  risk_change: { label: "Risk", icon: ShieldAlert, className: "bg-[#fdeee6] text-[#a33d16]" },
  alternative: { label: "Alternative", icon: GitBranch, className: "bg-signal-50 text-signal-700" },
  stale_data: { label: "Stale data", icon: FlaskConical, className: "bg-mist-100 text-ink-500" },
  journey: { label: "Journey", icon: Bell, className: "bg-mist-100 text-ink-500" },
} as const;

export function NotificationRow({
  notification,
  onRead,
  compact = false,
}: {
  notification: NotificationItem;
  onRead?: (id: string) => void;
  compact?: boolean;
}) {
  const meta = TYPE_META[notification.type as keyof typeof TYPE_META] ?? TYPE_META.journey;
  const Icon = meta.icon;
  const unread = !notification.read_at;

  return (
    <div
      className={cn(
        "relative flex items-start gap-3.5 px-4 py-4 transition-colors sm:px-5",
        unread ? "bg-signal-50/40" : "bg-transparent",
      )}
    >
      <span
        className={cn(
          "mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl",
          meta.className,
        )}
      >
        <Icon className="h-4 w-4" />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <p className={cn("text-[13px] text-ink-900", unread ? "font-semibold" : "font-medium")}>
            {notification.title}
          </p>
          {unread ? (
            <span className="h-1.5 w-1.5 rounded-full bg-signal-500" aria-label="Unread" />
          ) : null}
          <span className="ml-auto font-mono text-[10px] text-ink-400">
            {relativeTime(notification.created_at)}
          </span>
        </div>
        <p className={cn("mt-0.5 text-xs leading-relaxed text-ink-500", compact && "line-clamp-2")}>
          {notification.message}
        </p>
        <div className="mt-1.5 flex flex-wrap items-center gap-3">
          <span className="font-mono text-[9px] uppercase tracking-[0.12em] text-ink-300">
            {meta.label} · {notification.severity}
          </span>
          {notification.journey_id ? (
            <Link
              href={`/journeys/${notification.journey_id}`}
              className="inline-flex items-center gap-0.5 text-[11px] font-semibold text-ink-600 hover:text-signal-700"
            >
              View journey <ArrowRight className="h-3 w-3" />
            </Link>
          ) : null}
          {unread && onRead ? (
            <button
              type="button"
              onClick={() => onRead(notification.id)}
              className="text-[11px] font-medium text-ink-400 hover:text-ink-800"
            >
              Mark read
            </button>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export function NotificationSummary({ items }: { items: NotificationItem[] }) {
  if (!items.length) {
    return (
      <div className="px-5 py-8 text-center text-sm text-ink-400">
        No notifications yet. Simulate a delay to see alerts appear here.
      </div>
    );
  }
  return (
    <ul className="divide-y divide-ink-900/[0.06]">
      {items.map((item) => (
        <li key={item.id}>
          <NotificationRow notification={item} compact />
        </li>
      ))}
    </ul>
  );
}

export function NotificationTypeIcon({ type }: { type: string }) {
  const meta = TYPE_META[type as keyof typeof TYPE_META] ?? TYPE_META.journey;
  const Icon = meta.icon;
  return <Icon className="h-4 w-4" />;
}

export { Sparkles };
