export const IST = "Asia/Kolkata";

const isDate = (value: Date | string) =>
  value instanceof Date ? value : new Date(value);

export function formatTime(value: Date | string | null | undefined): string {
  if (!value) return "—";
  return new Intl.DateTimeFormat("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: IST,
  }).format(isDate(value));
}

export function formatDate(
  value: Date | string | null | undefined,
  options: Intl.DateTimeFormatOptions = {},
): string {
  if (!value) return "—";
  return new Intl.DateTimeFormat("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: IST,
    ...options,
  }).format(isDate(value));
}

export function formatDateLong(value: Date | string | null | undefined): string {
  return formatDate(value, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
}

export function formatDateTime(value: Date | string | null | undefined): string {
  if (!value) return "—";
  return `${formatDate(value)} · ${formatTime(value)}`;
}

export function formatDayOffset(value: Date | string | null | undefined, base?: Date | string): string {
  if (!value) return "";
  if (!base) return "";
  const day = 24 * 60 * 60 * 1000;
  const diff = Math.round(
    (new Date(value).setHours(0, 0, 0, 0) - new Date(base).setHours(0, 0, 0, 0)) / day,
  );
  if (diff === 0) return "";
  if (diff === 1) return "+1 day";
  if (diff === -1) return "−1 day";
  return diff > 0 ? `+${diff} days` : `${diff} days`;
}

export function formatDuration(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined || Number.isNaN(minutes)) return "—";
  const abs = Math.abs(Math.round(minutes));
  const hours = Math.floor(abs / 60);
  const mins = abs % 60;
  const sign = minutes < 0 ? "−" : "";
  if (!hours) return `${sign}${mins} min`;
  if (!mins) return `${sign}${hours} hr`;
  return `${sign}${hours} hr ${mins} min`;
}

export function formatSignedMinutes(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined) return "—";
  const rounded = Math.round(minutes);
  if (rounded === 0) return "0 min";
  return `${rounded > 0 ? "+" : "−"}${Math.abs(rounded)} min`;
}

export function formatFreshness(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "No timestamp";
  if (seconds < 45) return "Just now";
  if (seconds < 90) return "1 min ago";
  if (seconds < 3600) return `${Math.round(seconds / 60)} min ago`;
  if (seconds < 7200) return "1 hr ago";
  return `${Math.round(seconds / 3600)} hr ago`;
}

export function relativeTime(value: Date | string | null | undefined, now = new Date()): string {
  if (!value) return "—";
  const target = isDate(value);
  const diffSeconds = Math.round((target.getTime() - now.getTime()) / 1000);
  const formatter = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
  const abs = Math.abs(diffSeconds);
  if (abs < 60) return formatter.format(diffSeconds, "second");
  if (abs < 3600) return formatter.format(Math.round(diffSeconds / 60), "minute");
  if (abs < 86400) return formatter.format(Math.round(diffSeconds / 3600), "hour");
  return formatter.format(Math.round(diffSeconds / 86400), "day");
}

export function localISODate(date = new Date()): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    timeZone: IST,
  }).formatToParts(date);
  const value = (type: Intl.DateTimeFormatPartTypes) =>
    parts.find((part) => part.type === type)?.value ?? "";
  return `${value("year")}-${value("month")}-${value("day")}`;
}

export function addDaysISO(days: number, from = new Date()): string {
  const [year, month, day] = localISODate(from).split("-").map(Number);
  const next = new Date(Date.UTC(year, month - 1, day + days));
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${next.getUTCFullYear()}-${pad(next.getUTCMonth() + 1)}-${pad(next.getUTCDate())}`;
}

export function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase())
    .join("");
}

export function pluralize(count: number, singular: string, plural = `${singular}s`): string {
  return `${count} ${count === 1 ? singular : plural}`;
}
