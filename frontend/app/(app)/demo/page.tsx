"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import useSWR, { useSWRConfig } from "swr";
import {
  ArrowRight,
  CircleAlert,
  Clock3,
  FlaskConical,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  TriangleAlert,
  Zap,
} from "lucide-react";
import { api } from "@/services/api";
import type { DemoScenario } from "@/types/api";
import { cn } from "@/lib/cn";
import { riskStyle } from "@/lib/risk";
import { formatTime } from "@/lib/format";
import { SectionHeading, Card, CardHeader } from "@/components/ui/card";
import { ErrorState, PageSkeleton } from "@/components/ui/skeleton";
import { Button, buttonClass } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/field";
import { RiskBadge } from "@/components/risk/risk-badge";
import { DataSourceBanner } from "@/components/risk/data-source";
import { useToast } from "@/components/ui/toast";

const SCENARIO_ORDER: Record<string, number> = { A: 0, B: 1, C: 2, D: 3 };

export default function DemoLabPage() {
  const { toast } = useToast();
  const { mutate: globalMutate } = useSWRConfig();
  const { data, error, isLoading, mutate } = useSWR("/simulation/demo", api.demoStatus);
  const { data: scenarios } = useSWR("/simulation/scenarios", api.scenarios);
  const [busy, setBusy] = useState<string | null>(null);
  const [selectedJourney, setSelectedJourney] = useState<string>("");
  const [delay, setDelay] = useState(60);
  const [customBusy, setCustomBusy] = useState<string | null>(null);

  const ordered = useMemo(
    () =>
      [...(data?.scenarios ?? [])].sort(
        (a, b) => (SCENARIO_ORDER[a.scenario] ?? 9) - (SCENARIO_ORDER[b.scenario] ?? 9),
      ),
    [data],
  );

  const activeJourneyId = selectedJourney || ordered[0]?.journey_id || "";

  async function revalidate() {
    await mutate();
    await globalMutate((key) => typeof key === "string", undefined, { revalidate: true });
  }

  async function applyScenario(scenario: DemoScenario) {
    setBusy(`scenario-${scenario.scenario}`);
    try {
      const result = await api.applyScenario(scenario.journey_id, scenario.scenario);
      await revalidate();
      toast({
        title: `Scenario ${scenario.scenario} applied`,
        message: `Injected ${scenario.delay_minutes} min delay. Current risk: ${result.journey.worst_risk_label}. ${result.notifications_created.length} notification(s).`,
        tone:
          scenario.expected_risk === "high_risk" || scenario.expected_risk === "missed"
            ? "info"
            : "success",
      });
    } catch (caught) {
      toast({
        title: "Scenario failed",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setBusy(null);
    }
  }

  async function resetScenario(scenario: DemoScenario) {
    setBusy(`reset-${scenario.scenario}`);
    try {
      await api.resetJourney(scenario.journey_id);
      await revalidate();
      toast({
        title: `Scenario ${scenario.scenario} reset`,
        message: "Running status is back on time and risk recalculated.",
        tone: "success",
      });
    } catch (caught) {
      toast({
        title: "Reset failed",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setBusy(null);
    }
  }

  async function runAll() {
    setBusy("all");
    try {
      for (const scenario of ordered) {
        await api.applyScenario(scenario.journey_id, scenario.scenario);
      }
      await revalidate();
      toast({
        title: "All scenarios applied",
        message: "A safe, caution, high-risk and missed connection are now seeded.",
        tone: "success",
      });
    } catch (caught) {
      toast({
        title: "Could not run all scenarios",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setBusy(null);
    }
  }

  async function refreshAll() {
    setBusy("refresh");
    try {
      const result = await api.refreshAll();
      await revalidate();
      toast({ title: "Status refreshed", message: result.message, tone: "success" });
    } catch (caught) {
      toast({
        title: "Refresh failed",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setBusy(null);
    }
  }

  async function customDelay(event: React.FormEvent) {
    event.preventDefault();
    if (!activeJourneyId) return;
    setCustomBusy("delay");
    try {
      const result = await api.simulateDelay(activeJourneyId, {
        delay_minutes: delay,
        confidence: 0.9,
        note: `Custom ${delay} min delay from demo lab. Simulated.`,
      });
      await revalidate();
      toast({
        title: `${delay} min delay injected`,
        message: `Worst risk is now ${result.journey.worst_risk_label}.`,
        tone: "info",
      });
    } catch (caught) {
      toast({
        title: "Custom delay failed",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setCustomBusy(null);
    }
  }

  async function injectStale() {
    if (!activeJourneyId) return;
    setCustomBusy("stale");
    try {
      const captured = new Date(Date.now() - 35 * 60 * 1000).toISOString();
      const result = await api.simulateDelay(activeJourneyId, {
        delay_minutes: delay,
        confidence: 0.9,
        captured_at: captured,
        note: "Deliberately stale status injected from demo lab. Simulated.",
      });
      await revalidate();
      toast({
        title: "Stale status injected",
        message: `Status is 35 min old. Worst risk is now ${result.journey.worst_risk_label}.`,
        tone: "info",
      });
    } catch (caught) {
      toast({
        title: "Stale injection failed",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setCustomBusy(null);
    }
  }

  if (isLoading) return <PageSkeleton />;
  if (error || !data) {
    return (
      <ErrorState
        title="Demo lab unavailable"
        message={error instanceof Error ? error.message : "Could not load demo scenarios."}
        onRetry={() => mutate()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <SectionHeading
        eyebrow="Demo lab"
        title="Break a connection. Watch the system respond."
        description="Four seeded journeys cover the full risk spectrum. Scenario controls mutate simulated running status only; the risk, alternatives and notification engines then run for real."
        action={
          <>
            <Button
              variant="secondary"
              size="sm"
              loading={busy === "refresh"}
              onClick={refreshAll}
              icon={<RefreshCw className="h-3.5 w-3.5" />}
            >
              Refresh status
            </Button>
            <Button
              size="sm"
              loading={busy === "all"}
              onClick={runAll}
              icon={<Zap className="h-3.5 w-3.5" />}
            >
              Run all scenarios
            </Button>
          </>
        }
      />

      <section className="rounded-2xl border border-ink-900/10 bg-white p-5">
  <p className="font-mono text-xs uppercase tracking-widest text-ink-500">Guided demonstration</p>
  <h2 className="mt-2 text-xl font-semibold">One delay. Two passengers. Different outcomes.</h2>
  <p className="mt-2 text-sm text-ink-500">Compare the same simulated 45-minute delay using each passenger’s transfer requirements.</p>
  <ol className="mt-4 grid gap-2 text-sm sm:grid-cols-3">
    <li className="rounded-xl bg-mist-100 p-3">1. Compare margins</li>
    <li className="rounded-xl bg-mist-100 p-3">2. Review risk and rescue</li>
    <li className="rounded-xl bg-mist-100 p-3">3. Explore boarding and the companion</li>
  </ol>
  <Link href="/profiles" className="mt-4 inline-flex items-center gap-2 font-semibold text-signal-700">Open transfer comparison <ArrowRight size={16}/></Link>
</section>

      <DataSourceBanner note={data.provider_note} />

      <div className="flex items-start gap-2 rounded-xl border border-ink-900/10 bg-mist-100/60 px-3.5 py-2.5">
        <Clock3 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-400" />
        <p className="text-[11px] leading-relaxed text-ink-500">
          Simulated statuses age out after 15 minutes, so a card can move to
          <span className="font-semibold text-ink-700"> Unverified</span> between demos. Use
          <span className="font-semibold text-ink-700"> Run all scenarios</span> to re-inject fresh
          data before showing the four-state walkthrough.
        </p>
      </div>
      {ordered.length === 0 ? (
        <div className="rounded-[1.35rem] border border-dashed border-ink-900/12 bg-white/60 p-8 text-center">
          <FlaskConical className="mx-auto h-6 w-6 text-ink-300" />
          <h2 className="mt-3 text-base font-semibold text-ink-900">No demo journeys found</h2>
          <p className="mx-auto mt-1 max-w-md text-xs leading-relaxed text-ink-500">
            The database has no seeded scenario journeys. Re-run the backend seed command
            (<code className="font-mono">make seed</code>) to recreate scenarios A–D.
          </p>
        </div>
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {ordered.map((scenario) => {
            const expected = riskStyle(scenario.expected_risk);
            const current = riskStyle(scenario.current_risk);
            const matches = scenario.expected_risk === scenario.current_risk;
            return (
              <div
                key={scenario.scenario}
                data-testid={`scenario-${scenario.scenario}`}
                className={cn(
                  "relative overflow-hidden rounded-[1.35rem] border bg-white/90 p-5 transition-all",
                  "border-ink-900/[0.08]",
                )}
              >
                <div className={cn("absolute inset-x-0 top-0 h-[3px]", expected.bar)} />
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-ink-900 font-mono text-sm font-semibold text-white">
                      {scenario.scenario}
                    </span>
                    <div>
                      <p className="text-sm font-semibold tracking-[-0.02em] text-ink-900">
                        {scenario.label}
                      </p>
                      <p className="font-mono text-[10px] text-ink-400">
                        expected {expected.label.toLowerCase()}
                      </p>
                    </div>
                  </div>
                  <div className="text-right">
                    <p className="font-mono text-[9px] uppercase tracking-[0.12em] text-ink-400">
                      injected delay
                    </p>
                    <p className="font-mono text-xl font-semibold tabular-nums text-ink-900">
                      {scenario.delay_minutes}
                      <span className="ml-0.5 text-[10px] font-normal text-ink-400">min</span>
                    </p>
                  </div>
                </div>

                <p className="mt-4 line-clamp-2 min-h-[32px] text-[11px] leading-relaxed text-ink-500">
                  {scenarios?.find((item) => item.id === scenario.scenario)?.description ??
                    "Simulated connection scenario."}
                </p>

                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <span className="font-mono text-[9px] uppercase tracking-[0.12em] text-ink-400">
                    current
                  </span>
                  <RiskBadge level={scenario.current_risk} size="sm" />
                  {matches ? (
                    <span className="inline-flex items-center gap-1 rounded-full bg-signal-50 px-2 py-0.5 font-mono text-[9px] text-signal-700">
                      <ShieldCheck className="h-2.5 w-2.5" /> matches
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded-full bg-mist-100 px-2 py-0.5 font-mono text-[9px] text-ink-400">
                      <CircleAlert className="h-2.5 w-2.5" /> differs
                    </span>
                  )}
                  <span className={cn("ml-auto text-[10px] font-semibold", current.text)}>
                    {current.label}
                  </span>
                </div>

                <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-ink-900/[0.06] pt-3.5">
                  <Button
                    size="sm"
                    variant={scenario.expected_risk === "safe" ? "primary" : "signal"}
                    loading={busy === `scenario-${scenario.scenario}`}
                    onClick={() => applyScenario(scenario)}
                    disabled={Boolean(busy)}
                    icon={<Play className="h-3 w-3" />}
                  >
                    Apply scenario
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    loading={busy === `reset-${scenario.scenario}`}
                    onClick={() => resetScenario(scenario)}
                    disabled={Boolean(busy)}
                    icon={<RotateCcw className="h-3 w-3" />}
                  >
                    Reset
                  </Button>
                  <Link
                    href={`/journeys/${scenario.journey_id}`}
                    className="ml-auto inline-flex items-center gap-1 text-[11px] font-semibold text-ink-400 hover:text-ink-900"
                  >
                    Journey <ArrowRight className="h-3 w-3" />
                  </Link>
                </div>
              </div>
            );
          })}
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[1.2fr_1fr]">
        <Card className="p-5 sm:p-6">
          <CardHeader
            eyebrow="Manual controls"
            title="Inject a custom delay"
            subtitle="Uses the same simulation endpoint as the scenario cards. Delay changes replace the prior snapshot for that train and date."
          />
          <form onSubmit={customDelay} className="mt-5 grid gap-3 sm:grid-cols-[1.3fr_0.7fr]">
            <Field label="Target journey" htmlFor="custom-journey">
              <Select
                id="custom-journey"
                value={activeJourneyId}
                onChange={(event) => setSelectedJourney(event.target.value)}
              >
                {ordered.map((scenario) => (
                  <option key={scenario.journey_id} value={scenario.journey_id}>
                    Scenario {scenario.scenario} · {scenario.label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Delay" htmlFor="custom-delay" hint="0–240 min">
              <Input
                id="custom-delay"
                type="number"
                min={0}
                max={240}
                value={delay}
                onChange={(event) => setDelay(Number(event.target.value))}
              />
            </Field>
            <div className="flex flex-wrap gap-2 sm:col-span-2">
              <Button
                type="submit"
                size="sm"
                loading={customBusy === "delay"}
                disabled={!activeJourneyId || Boolean(customBusy)}
                icon={<Clock3 className="h-3.5 w-3.5" />}
              >
                Inject {delay} min delay
              </Button>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                loading={customBusy === "stale"}
                disabled={!activeJourneyId || Boolean(customBusy)}
                onClick={injectStale}
                icon={<TriangleAlert className="h-3.5 w-3.5" />}
              >
                Inject stale status (35 min old)
              </Button>
            </div>
          </form>
          <div className="mt-4 flex items-start gap-2 rounded-xl border border-ink-900/10 bg-mist-100/60 px-3.5 py-2.5">
            <FlaskConical className="mt-0.5 h-3.5 w-3.5 shrink-0 text-ink-400" />
            <p className="text-[11px] leading-relaxed text-ink-500">
              Scenario endpoints are disabled when <code className="font-mono">APP_ENV=production</code>.
              Stale injection backdates the capture timestamp; the risk engine should return
              Unverified rather than trusting an old estimate.
            </p>
          </div>
        </Card>

        <Card className="p-5 sm:p-6">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-ink-900">
            <Sparkles className="h-4 w-4 text-signal-600" /> What to look for
          </h2>
          <ol className="mt-4 space-y-3">
            {[
              {
                title: "Risk recomputes deterministically",
                copy: "The same delay and timetable always produce the same buffer, score and state.",
              },
              {
                title: "Notifications deduplicate",
                copy: "Re-applying the same scenario does not duplicate the delay or risk alert.",
              },
              {
                title: "Alternatives only from timetables",
                copy: "High-risk and missed scenarios search the provider. Safe and caution do not.",
              },
              {
                title: "Staleness beats optimism",
                copy: "A 35-minute-old status is outside the 15-minute freshness limit, so the result is Unverified.",
              },
            ].map((item, index) => (
              <li key={item.title} className="flex gap-3">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-mist-100 font-mono text-[10px] font-semibold text-ink-500">
                  {index + 1}
                </span>
                <div>
                  <p className="text-xs font-semibold text-ink-800">{item.title}</p>
                  <p className="mt-0.5 text-[11px] leading-relaxed text-ink-400">{item.copy}</p>
                </div>
              </li>
            ))}
          </ol>
          <div className="mt-4 flex flex-wrap gap-2">
            <Link href="/risk" className={buttonClass("secondary", "sm")}>
              Risk board <ArrowRight className="h-3 w-3" />
            </Link>
            <Link href="/notifications" className={buttonClass("secondary", "sm")}>
              Notifications
            </Link>
            <Link href="/alternatives" className={buttonClass("secondary", "sm")}>
              Alternatives
            </Link>
          </div>
          <p className="mt-4 font-mono text-[9px] uppercase tracking-[0.12em] text-ink-300">
            demo state generated {formatTime(data.generated_at)}
          </p>
        </Card>
      </div>
    </div>
  );
}
