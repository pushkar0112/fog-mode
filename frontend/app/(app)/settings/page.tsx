"use client";

import { useState } from "react";
import Link from "next/link";
import useSWR, { useSWRConfig } from "swr";
import {
  BellRing,
  Database,
  FlaskConical,
  Mail,
  MessageSquare,
  Save,
  ShieldCheck,
  Smartphone,
  UserRound,
} from "lucide-react";
import { api } from "@/services/api";
import type { UserSettings } from "@/types/api";
import { useToast } from "@/components/ui/toast";
import { SectionHeading, Card, CardHeader } from "@/components/ui/card";
import { Button, buttonClass } from "@/components/ui/button";
import { Field, Input, Switch } from "@/components/ui/field";
import { ErrorState, PageSkeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";

type Editable = Pick<
  UserSettings,
  | "full_name"
  | "email_notifications"
  | "sms_notifications"
  | "push_notifications"
  | "delay_alerts"
  | "risk_alerts"
  | "alternative_alerts"
  | "stale_data_alerts"
  | "safety_buffer_minutes"
  | "quiet_hours_start"
  | "quiet_hours_end"
>;

export default function SettingsPage() {
  const { toast } = useToast();
  const { mutate: globalMutate } = useSWRConfig();
  const { data, error, isLoading, mutate } = useSWR("/settings", api.settings);
  const [patch, setPatch] = useState<Partial<Editable>>({});
  const [saving, setSaving] = useState(false);

  const base: Editable | null = data
    ? {
        full_name: data.full_name,
        email_notifications: data.email_notifications,
        sms_notifications: data.sms_notifications,
        push_notifications: data.push_notifications,
        delay_alerts: data.delay_alerts,
        risk_alerts: data.risk_alerts,
        alternative_alerts: data.alternative_alerts,
        stale_data_alerts: data.stale_data_alerts,
        safety_buffer_minutes: data.safety_buffer_minutes,
        quiet_hours_start: data.quiet_hours_start,
        quiet_hours_end: data.quiet_hours_end,
      }
    : null;
  const form: Editable | null = base ? { ...base, ...patch } : null;

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (!form) return;
    setSaving(true);
    try {
      const updated = await api.updateSettings(form);
      setPatch({});
      await mutate(updated, { revalidate: false });
      await globalMutate((key) => typeof key === "string", undefined, { revalidate: true });
      toast({ title: "Preferences saved", tone: "success" });
    } catch (caught) {
      toast({
        title: "Could not save settings",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setSaving(false);
    }
  }

  if (isLoading) return <PageSkeleton />;
  if (error || !data || !form) {
    return (
      <ErrorState
        title="Settings unavailable"
        message={error instanceof Error ? error.message : "Could not load settings."}
        onRetry={() => mutate()}
      />
    );
  }

  const update = <K extends keyof Editable>(key: K, value: Editable[K]) =>
    setPatch((current) => ({ ...current, [key]: value }));

  return (
    <form onSubmit={save} className="space-y-6">
      <SectionHeading
        eyebrow="Preferences"
        title="Settings"
        description="Alert channels, risk sensitivity and quiet hours for the demo passenger. This is a single local demo account with no production authentication."
        action={
          <>
            <Link href="/notifications" className={buttonClass("secondary", "sm")}>
              <BellRing className="h-3.5 w-3.5" /> Alert centre
            </Link>
            <Button type="submit" size="sm" loading={saving} icon={<Save className="h-3.5 w-3.5" />}>
              Save changes
            </Button>
          </>
        }
      />

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1.3fr_1fr]">
        <div className="min-w-0 space-y-5">
          <Card className="p-5 sm:p-6">
            <CardHeader
              eyebrow="Identity"
              title="Demo passenger"
              subtitle="The backend resolves a single demo user. No password, token or third-party identity provider is used."
              action={<Badge tone="amber">non-production auth</Badge>}
            />
            <div className="mt-5 grid gap-4 sm:grid-cols-2">
              <Field label="Display name" htmlFor="full-name" required>
                <Input
                  id="full-name"
                  value={form.full_name}
                  onChange={(event) => update("full_name", event.target.value)}
                  minLength={2}
                  maxLength={120}
                />
              </Field>
              <Field label="Email" htmlFor="email" hint="read-only in demo">
                <Input id="email" value={data.email} readOnly disabled />
              </Field>
            </div>
            <div className="mt-4 flex items-center gap-3 rounded-xl border border-ink-900/[0.07] bg-mist-50 px-3.5 py-3">
              <span className="flex h-8 w-8 items-center justify-center rounded-full bg-ink-900 text-[10px] font-semibold text-white">
                <UserRound className="h-4 w-4" />
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-xs font-semibold text-ink-800">{data.full_name}</p>
                <p className="truncate font-mono text-[10px] text-ink-400">{data.id}</p>
              </div>
              <Badge tone="outline" className="ml-auto shrink-0 whitespace-nowrap">
                {data.is_demo ? "demo user" : "user"}
              </Badge>
            </div>
          </Card>

          <Card className="p-5 sm:p-6">
            <CardHeader
              eyebrow="Delivery"
              title="Notification channels"
              subtitle="Channel preferences are stored and returned by the API. In this local demo, alerts appear only in the in-app centre."
            />
            <div className="mt-3 divide-y divide-ink-900/[0.06]">
              <Switch
                id="email-notifications"
                checked={form.email_notifications}
                onChange={(value) => update("email_notifications", value)}
                label="Email"
                description="Receive delay and risk summaries by email."
              />
              <Switch
                id="sms-notifications"
                checked={form.sms_notifications}
                onChange={(value) => update("sms_notifications", value)}
                label="SMS"
                description="Text alerts for critical connection changes."
              />
              <Switch
                id="push-notifications"
                checked={form.push_notifications}
                onChange={(value) => update("push_notifications", value)}
                label="Push"
                description="Browser-style push alerts for approaching departures."
              />
            </div>
            <div className="mt-2 flex flex-wrap gap-2">
              <Badge tone="outline">
                <Mail className="h-3 w-3" /> email adapter not configured
              </Badge>
              <Badge tone="outline">
                <MessageSquare className="h-3 w-3" /> sms adapter not configured
              </Badge>
              <Badge tone="outline">
                <Smartphone className="h-3 w-3" /> push adapter not configured
              </Badge>
            </div>
          </Card>

          <Card className="p-5 sm:p-6">
            <CardHeader
              eyebrow="Alert rules"
              title="What deserves a notification"
              subtitle="Each category is deduplicated by journey, train, snapshot and transition."
            />
            <div className="mt-3 divide-y divide-ink-900/[0.06]">
              <Switch
                id="delay-alerts"
                checked={form.delay_alerts}
                onChange={(value) => update("delay_alerts", value)}
                label="Delay increases"
                description="When a train's simulated delay grows beyond the previous snapshot."
              />
              <Switch
                id="risk-alerts"
                checked={form.risk_alerts}
                onChange={(value) => update("risk_alerts", value)}
                label="Risk-state changes"
                description="When a connection moves between Safe, Caution, High risk or Missed."
              />
              <Switch
                id="alternative-alerts"
                checked={form.alternative_alerts}
                onChange={(value) => update("alternative_alerts", value)}
                label="New alternatives"
                description="When a feasible onward service is found for a broken connection."
              />
              <Switch
                id="stale-alerts"
                checked={form.stale_data_alerts}
                onChange={(value) => update("stale_data_alerts", value)}
                label="Stale data"
                description="When provider status is too old to support a reliable conclusion."
              />
            </div>
          </Card>
        </div>

        <div className="space-y-5">
          <Card className="p-5 sm:p-6">
            <CardHeader
              eyebrow="Risk sensitivity"
              title="Your safety buffer"
              subtitle="Added on top of the platform walk and boarding cutoff for new analyses."
            />
            <div className="mt-5">
              <div className="flex items-end justify-between">
                <label htmlFor="safety-buffer" className="text-xs font-medium text-ink-600">
                  Extra buffer
                </label>
                <span className="font-mono text-2xl font-semibold tabular-nums text-ink-900">
                  {form.safety_buffer_minutes}
                  <span className="ml-1 text-xs font-normal text-ink-400">min</span>
                </span>
              </div>
              <input
                id="safety-buffer"
                type="range"
                min={0}
                max={30}
                step={1}
                value={form.safety_buffer_minutes}
                onChange={(event) => update("safety_buffer_minutes", Number(event.target.value))}
                className="mt-3 w-full accent-[#0b7665]"
              />
              <div className="mt-1 flex justify-between font-mono text-[9px] text-ink-300">
                <span>0 · aggressive</span>
                <span>30 · conservative</span>
              </div>
              <p className="mt-3 text-[11px] leading-relaxed text-ink-400">
                A larger buffer makes Caution appear earlier. It never changes the transfer walk
                or boarding cutoff, which come from the provider and configuration.
              </p>
            </div>
          </Card>

          <Card className="p-5 sm:p-6">
            <CardHeader
              eyebrow="Quiet hours"
              title="Pause non-critical alerts"
              subtitle="Stored as local times. In this demo, quiet hours do not suppress the in-app centre."
            />
            <div className="mt-5 grid grid-cols-2 gap-3">
              <Field label="From" htmlFor="quiet-start">
                <Input
                  id="quiet-start"
                  type="time"
                  value={form.quiet_hours_start ?? ""}
                  onChange={(event) => update("quiet_hours_start", event.target.value || null)}
                />
              </Field>
              <Field label="Until" htmlFor="quiet-end">
                <Input
                  id="quiet-end"
                  type="time"
                  value={form.quiet_hours_end ?? ""}
                  onChange={(event) => update("quiet_hours_end", event.target.value || null)}
                />
              </Field>
            </div>
            <p className="mt-3 text-[11px] leading-relaxed text-ink-400">
              Leave either field empty to disable quiet hours.
            </p>
          </Card>

          <Card className="p-5 sm:p-6">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-ink-900">
              <Database className="h-4 w-4 text-ink-400" /> Data & privacy
            </h2>
            <ul className="mt-3 space-y-2.5 text-[11px] leading-relaxed text-ink-500">
              <li className="flex gap-2">
                <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-signal-600" />
                No production auth, payment data or live railway credentials are present.
              </li>
              <li className="flex gap-2">
                <FlaskConical className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#8a5a00]" />
                All trains, stations and statuses are fictional demonstration data.
              </li>
              <li className="flex gap-2">
                <Database className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-400" />
                Data lives in your local PostgreSQL container. Reset with the seeded demo state at
                any time.
              </li>
            </ul>
          </Card>

          <Button type="submit" loading={saving} className="w-full" icon={<Save className="h-4 w-4" />}>
            Save preferences
          </Button>
        </div>
      </div>
    </form>
  );
}
