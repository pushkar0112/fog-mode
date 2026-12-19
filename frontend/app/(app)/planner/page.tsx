"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import useSWR, { useSWRConfig } from "swr";
import {
  ArrowRight,
  CalendarDays,
  Check,
  Compass,
  FlaskConical,
  GitBranch,
  MapPin,
  Plus,
  TrainFront,
  TriangleAlert,
} from "lucide-react";
import { api } from "@/services/api";
import type { TrainOption } from "@/types/api";
import { cn } from "@/lib/cn";
import { addDaysISO, formatDuration, formatSignedMinutes, formatTime } from "@/lib/format";
import { isConnectionImpossible } from "@/lib/train";
import { useToast } from "@/components/ui/toast";
import { SectionHeading } from "@/components/ui/card";
import { Button, buttonClass } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/field";
import { Skeleton } from "@/components/ui/skeleton";
import { DataSourceBanner } from "@/components/risk/data-source";
import { Badge } from "@/components/ui/badge";

type Mode = "connection" | "direct";

export default function PlannerPage() {
  const router = useRouter();
  const { toast } = useToast();
  const { mutate } = useSWRConfig();
  const { data: stationData, error: stationError } = useSWR("/stations", api.stations);

  const [mode, setMode] = useState<Mode>("connection");
  const [name, setName] = useState("Bengaluru → Vijayawada");
  const [date, setDate] = useState(addDaysISO(1));
  const [notes, setNotes] = useState("");
  const [leg1From, setLeg1From] = useState("SBC");
  const [leg1To, setLeg1To] = useState("MAS");
  const [leg2To, setLeg2To] = useState("BZA");
  const [leg1Choice, setLeg1Choice] = useState<string | null>(null);
  const [leg2Choice, setLeg2Choice] = useState<string | null>(null);
  const [preferred, setPreferred] = useState<{ first?: string; second?: string }>({});
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const today = addDaysISO(0);

  const stations = stationData?.items ?? [];
  const stationName = (code: string) => stations.find((s) => s.code === code)?.name ?? code;
  const stationCity = (code: string) => stations.find((s) => s.code === code)?.city ?? code;

  const leg1Key =
    leg1From && leg1To && leg1From !== leg1To && date
      ? `/trains/available/${leg1From}/${leg1To}/${date}`
      : null;
  const leg2Key =
    mode === "connection" && leg1To && leg2To && leg1To !== leg2To && date
      ? `/trains/available/${leg1To}/${leg2To}/${date}`
      : null;

  const leg1 = useSWR(leg1Key, () => api.availableTrains(leg1From, leg1To, date));


  const leg1Items = leg1.data?.items ?? [];
  const preferredFirst = preferred.first
    ? leg1Items.find((item) => item.train_number === preferred.first)
    : null;
  const first =
    leg1Items.find((item) => choiceKey(item) === leg1Choice) ?? preferredFirst ?? leg1Items[0] ?? null;

  const leg2 = useSWR(
    leg2Key && first ? [leg2Key, first.to_platform, "connections"] : null,
    () => api.connectionOptions(leg1To, leg2To, date, first?.to_platform ?? null),
  );
  const leg2Items = leg2.data?.items ?? [];
  const feasibleSecond = first
    ? leg2Items.filter((item) => !isConnectionImpossible(item, first))
    : [];
  const preferredSecond = preferred.second
    ? feasibleSecond.find((item) => item.train_number === preferred.second)
    : null;
  const chosenSecond = leg2Items.find((item) => choiceKey(item) === leg2Choice) ?? null;
  const second =
    chosenSecond && (!first || !isConnectionImpossible(chosenSecond, first))
      ? chosenSecond
      : preferredSecond ?? feasibleSecond[0] ?? null;
  const noFeasibleConnection = Boolean(first && leg2.data && !feasibleSecond.length);

  const transferMinutes = useMemo(() => {
    if (!first || !second) return null;
    return (new Date(second.departure).getTime() - new Date(first.arrival).getTime()) / 60000;
  }, [first, second]);

  function changeRoute(next: Partial<{ from: string; to: string; final: string }>) {
    if (next.from !== undefined) {
      const nextFrom = next.from;
      setLeg1From(nextFrom);
      if (nextFrom === leg1To) {
        const fallback = stations.find((station) => station.code !== nextFrom)?.code ?? "";
        setLeg1To(fallback);
        setLeg1Choice(null);
        setPreferred({});
      }
      if (nextFrom === leg2To) {
        const fallback = stations.find(
          (station) => station.code !== nextFrom && station.code !== leg1To,
        )?.code;
        if (fallback) setLeg2To(fallback);
      }
      if (nextFrom !== leg1From) setLeg1Choice(null);
    }
    if (next.to !== undefined) {
      setLeg1To(next.to);
      setLeg1Choice(null);
      setPreferred({});
    }
    if (next.final !== undefined) {
      setLeg2To(next.final);
      setLeg2Choice(null);
    }
  }

  function loadDemo() {
    setMode("connection");
    setName("Bengaluru → Vijayawada · Demo plan");
    setDate(addDaysISO(1));
    setLeg1From("SBC");
    setLeg1To("MAS");
    setLeg2To("BZA");
    setLeg1Choice(null);
    setLeg2Choice(null);
    setPreferred({ first: "FM1001", second: "FM2001" });
    setNotes("Planned from the Fog Mode demo route. All data simulated.");
    toast({
      title: "Demo route loaded",
      message: "FM1001 to Chennai, then FM2001 to Vijayawada.",
      tone: "info",
    });
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    if (!date || date < today) {
      setError("Choose today or a future travel date.");
      return;
    }
    if (!leg1From || !leg1To) {
      setError("Choose an origin and destination.");
      return;
    }
    if (leg1From === leg1To) {
      setError("Origin and destination must be different stations.");
      return;
    }
    if (mode === "connection" && (!leg1To || !leg2To)) {
      setError("Choose an interchange and final destination.");
      return;
    }
    if (mode === "connection" && (leg1To === leg2To || leg1From === leg2To)) {
      setError("The final destination must differ from the origin and interchange.");
      return;
    }
    if (!first) {
      setError("Select the first train.");
      return;
    }
    if (mode === "connection" && !second) {
      setError(
        noFeasibleConnection
          ? "No onward train fits your transfer time. Choose another first train or travel date."
          : "Select the connecting train.",
      );
      return;
    }
    if (!name.trim() || name.trim().length < 2) {
      setError("Give this journey a name.");
      return;
    }

    const legs =
      mode === "connection" && second
        ? [
            {
              train_number: first.train_number,
              from_station_code: leg1From,
              to_station_code: leg1To,
            },
            {
              train_number: second.train_number,
              from_station_code: leg1To,
              to_station_code: leg2To,
            },
          ]
        : [
            {
              train_number: first.train_number,
              from_station_code: leg1From,
              to_station_code: leg1To,
            },
          ];

    setSubmitting(true);
    try {
      const result = await api.createJourney({
        name: name.trim(),
        travel_date: date,
        notes: notes.trim() || null,
        legs,
      });
      await mutate((key) => typeof key === "string", undefined, { revalidate: true });
      toast({
        title: "Journey created",
        message: `${result.notifications_created} notification${
          result.notifications_created === 1 ? "" : "s"
        } generated from the initial analysis.`,
        tone: "success",
      });
      router.push(`/journeys/${result.journey.id}`);
    } catch (caught) {
      const message =
        caught instanceof Error ? caught.message : "The journey could not be created.";
      setError(message);
      toast({ title: "Could not create journey", message, tone: "error" });
    } finally {
      setSubmitting(false);
    }
  }

  if (stationError) {
    return (
      <div className="space-y-6">
        <SectionHeading eyebrow="Planner" title="Plan a journey" />
        <div className="rounded-2xl border border-[#f4bfcd] bg-[#fdeaef]/60 p-6 text-sm text-ink-700">
          Station data could not be loaded. Confirm the backend is running, then refresh.
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <SectionHeading
        eyebrow="Planner"
        title="Build a monitored connection"
        description="Pick a route and one or two trains. Fog Mode resolves each leg's timetable, calculates every transfer, and starts watching for changes."
        action={
          <button type="button" onClick={loadDemo} className={buttonClass("secondary", "sm")}>
            <FlaskConical className="h-3.5 w-3.5" /> Load demo route
          </button>
        }
      />

      <DataSourceBanner compact />

      <form onSubmit={submit} className="grid gap-5 xl:grid-cols-[1.55fr_1fr]">
        <div className="space-y-5">
          <section className="rounded-[1.35rem] border border-ink-900/[0.08] bg-white/90 p-5 sm:p-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex min-w-0 items-center gap-3">
                <StepDot number={1} active />
                <div>
                  <h2 className="text-sm font-semibold text-ink-900">Route & date</h2>
                  <p className="text-[11px] text-ink-400">Where and when you are travelling</p>
                </div>
              </div>
              <div className="flex rounded-full border border-ink-900/10 bg-mist-50 p-1">
                {(["connection", "direct"] as const).map((option) => (
                  <button
                    key={option}
                    type="button"
                    onClick={() => setMode(option)}
                    aria-pressed={mode === option}
                    className={cn(
                      "rounded-full px-3 py-1 text-[10px] font-semibold capitalize transition-colors",
                      mode === option ? "bg-white text-ink-900 shadow-sm" : "text-ink-400",
                    )}
                  >
                    {option === "connection" ? "1 connection" : "Direct"}
                  </button>
                ))}
              </div>
            </div>

            <div className="mt-5 grid gap-4 sm:grid-cols-2">
              <Field label="Journey name" htmlFor="journey-name" required>
                <Input
                  id="journey-name"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  placeholder="e.g. Diwali trip home"
                />
              </Field>
              <Field label="Travel date" htmlFor="travel-date" required hint="IST">
                <Input
                  id="travel-date"
                  type="date"
                  value={date}
                  min={today}
                  onChange={(event) => {
                    setDate(event.target.value);
                    setLeg1Choice(null);
                    setLeg2Choice(null);
                  }}
                />
              </Field>
            </div>

            <div className="mt-4 rounded-2xl border border-ink-900/[0.07] bg-mist-50 p-4">
              <div className="grid gap-3 sm:grid-cols-[1fr_auto_1fr_auto_1fr] sm:items-end">
                <Field label="From" htmlFor="leg1-from">
                  <Select
                    id="leg1-from"
                    value={leg1From}
                    onChange={(event) =>
                      changeRoute({ from: event.target.value, to: event.target.value === leg1To ? "" : leg1To })
                    }
                    disabled={!stations.length}
                  >
                    {!stations.length ? <option>Loading…</option> : null}
                    {stations.map((station) => (
                      <option key={station.code} value={station.code}>
                        {station.city} · {station.code}
                      </option>
                    ))}
                  </Select>
                </Field>
                <ArrowRight className="mb-3 hidden h-4 w-4 text-ink-300 sm:block" />
                <Field
                  label={mode === "connection" ? "Change at" : "To"}
                  htmlFor="leg1-to"
                  required
                >
                  <Select
                    id="leg1-to"
                    value={leg1To}
                    onChange={(event) => changeRoute({ to: event.target.value })}
                    disabled={!stations.length}
                  >
                    {stations
                      .filter((station) => station.code !== leg1From)
                      .map((station) => (
                        <option key={station.code} value={station.code}>
                          {station.city} · {station.code}
                        </option>
                      ))}
                  </Select>
                </Field>
                {mode === "connection" ? (
                  <>
                    <GitBranch className="mb-3 hidden h-4 w-4 text-ink-300 sm:block" />
                    <Field label="Then to" htmlFor="leg2-to" required>
                      <Select
                        id="leg2-to"
                        value={leg2To}
                        onChange={(event) => changeRoute({ final: event.target.value })}
                        disabled={!stations.length}
                      >
                        {stations
                          .filter((station) => station.code !== leg1To && station.code !== leg1From)
                          .map((station) => (
                            <option key={station.code} value={station.code}>
                              {station.city} · {station.code}
                            </option>
                          ))}
                      </Select>
                    </Field>
                  </>
                ) : null}
              </div>
              <p className="mt-3 flex items-center gap-1.5 text-[10px] text-ink-400">
                <MapPin className="h-3 w-3" />
                {stationCity(leg1From)} → {stationCity(leg1To)}
                {mode === "connection" ? ` → ${stationCity(leg2To)}` : ""} ·{" "}
                {stationName(leg1From)} to{" "}
                {mode === "connection" ? stationName(leg2To) : stationName(leg1To)}
              </p>
            </div>

            <div className="mt-4">
              <Field
                label="Notes"
                htmlFor="journey-notes"
                hint="optional · visible on the journey"
              >
                <Textarea
                  id="journey-notes"
                  value={notes}
                  onChange={(event) => setNotes(event.target.value)}
                  placeholder="Platform preferences, luggage, who is picking you up…"
                  className="min-h-20"
                />
              </Field>
            </div>
          </section>

          <section className="rounded-[1.35rem] border border-ink-900/[0.08] bg-white/90 p-5 sm:p-6">
            <div className="flex flex-wrap items-center gap-3">
              <StepDot number={2} active={Boolean(leg1From && leg1To)} />
              <div className="min-w-0">
                <h2 className="text-sm font-semibold text-ink-900">
                  {mode === "connection" ? "First leg" : "Train"}
                </h2>
                <p className="text-[11px] text-ink-400">
                  {leg1From} → {leg1To} · {date}
                </p>
              </div>
              {leg1.data ? (
                <Badge tone="outline" className="ml-auto">
                  {leg1.data.total} service{leg1.data.total === 1 ? "" : "s"}
                </Badge>
              ) : null}
            </div>

            {leg1.error ? (
              <p role="alert" className="mt-4 rounded-xl border border-[#f4bfcd] bg-[#fdeaef] px-3 py-2 text-[11px] text-[#a11d3c]">
                Services could not be loaded. Confirm the backend is running and the route is valid.
              </p>
            ) : null}
            <TrainOptions
              options={leg1.data?.items ?? []}
              loading={leg1.isLoading}
              selected={first ? choiceKey(first) : null}
              onSelect={(key) => {
                setLeg1Choice(key);
                setLeg2Choice(null);
                setPreferred((current) => ({ ...current, first: undefined }));
              }}
              emptyMessage="No service runs this route on the selected date."
            />
          </section>

          {mode === "connection" ? (
            <section className="rounded-[1.35rem] border border-ink-900/[0.08] bg-white/90 p-5 sm:p-6">
              <div className="flex flex-wrap items-center gap-3">
                <StepDot number={3} active={Boolean(leg1To && leg2To)} />
                <div className="min-w-0">
                  <h2 className="text-sm font-semibold text-ink-900">Connecting leg</h2>
                  <p className="text-[11px] text-ink-400">
                    {leg1To} → {leg2To} · {date}
                  </p>
                </div>
                {second && first ? (
                  <span
                    className={cn(
                      "ml-auto rounded-full px-2.5 py-1 font-mono text-[9px] uppercase tracking-[0.1em]",
                      (transferMinutes ?? 0) < 10
                        ? "bg-[#fdeaef] text-[#a11d3c]"
                        : (transferMinutes ?? 0) < 30
                          ? "bg-amber-mist text-amber-ink"
                          : "bg-signal-50 text-signal-700",
                    )}
                  >
                    {formatSignedMinutes(transferMinutes)} transfer
                  </span>
                ) : null}
              </div>

              {noFeasibleConnection ? (
                <div
                  role="alert"
                  className="mt-4 flex items-start gap-2 rounded-xl border border-[#f0d69b] bg-amber-mist/70 px-3 py-2.5 text-[11px] leading-relaxed text-amber-ink"
                >
                  <TriangleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  No onward train fits your transfer after {first?.train_number} arrives at{" "}
                  {formatTime(first?.arrival)}. Choose an earlier first train or another date.
                </div>
              ) : null}
              {leg2.error ? (
                <p role="alert" className="mt-4 rounded-xl border border-[#f4bfcd] bg-[#fdeaef] px-3 py-2 text-[11px] text-[#a11d3c]">
                  Onward services could not be loaded. Confirm the backend is running and the route is valid.
                </p>
              ) : null}
              <TrainOptions
                options={leg2Items}
                loading={leg2.isLoading}
                selected={second ? choiceKey(second) : null}
                onSelect={(key) => {
                  setLeg2Choice(key);
                  setPreferred((current) => ({ ...current, second: undefined }));
                }}
                emptyMessage="No onward service runs this route on the selected date."
                firstArrival={first?.arrival}
              />
            </section>
          ) : null}
        </div>

        <aside className="space-y-4 xl:sticky xl:top-20 xl:self-start">
          <div className="rounded-[1.35rem] border border-ink-900/[0.08] bg-white/90 p-5">
            <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-ink-400">
              Journey preview
            </p>
            <h2 className="mt-2 text-lg font-semibold tracking-[-0.03em] text-ink-900">{name}</h2>
            <p className="mt-1 flex items-center gap-1.5 text-xs text-ink-400">
              <CalendarDays className="h-3.5 w-3.5" /> {date} · {mode === "connection" ? "1 transfer" : "direct"}
            </p>

            <div className="mt-5 space-y-1">
              <PreviewLeg
                option={first}
                from={stationName(leg1From)}
                to={stationName(leg1To)}
                fromCode={leg1From}
              />
              {mode === "connection" ? (
                <PreviewLeg
                  option={second}
                  from={stationName(leg1To)}
                  to={stationName(leg2To)}
                  fromCode={leg1To}
                  transferMinutes={transferMinutes}
                />
              ) : null}
            </div>

            <dl className="mt-5 space-y-2.5 border-t border-ink-900/[0.07] pt-4 text-xs">
              <div className="flex items-center justify-between">
                <dt className="text-ink-400">Trains</dt>
                <dd className="font-mono font-medium text-ink-800">
                  {mode === "connection" ? 2 : 1}
                </dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-ink-400">Connections</dt>
                <dd className="font-mono font-medium text-ink-800">
                  {mode === "connection" ? 1 : 0}
                </dd>
              </div>
              <div className="flex items-center justify-between">
                <dt className="text-ink-400">Scheduled transfer</dt>
                <dd
                  className={cn(
                    "font-mono font-medium",
                    transferMinutes !== null && transferMinutes < 10
                      ? "text-[#b02446]"
                      : "text-ink-800",
                  )}
                >
                  {mode === "connection" && transferMinutes !== null
                    ? formatDuration(transferMinutes)
                    : "—"}
                </dd>
              </div>
            </dl>

            {mode === "connection" && noFeasibleConnection ? (
              <div className="mt-4 flex items-start gap-2 rounded-xl border border-[#f0d69b] bg-amber-mist/70 px-3 py-2.5 text-[11px] leading-relaxed text-amber-ink">
                <TriangleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                Try another date or an earlier arrival to allow enough time to change trains.
              </div>
            ) : mode === "connection" && second && transferMinutes !== null ? (
              <div className="mt-4 rounded-xl bg-mist-100 p-3 text-sm text-ink-700" aria-live="polite">
                {second.transfer?.required != null ? (
                  <>
                    <strong>Estimated margin · {formatSignedMinutes(transferMinutes - second.transfer.required)}</strong>
                    <p className="mt-1">
                      {second.transfer.walk} min walk · {second.transfer.boarding} min boarding · {second.transfer.safety} min safety
                    </p>
                    <p className="mt-1 text-xs">
                      {second.transfer.source === "platform_matrix" ? "Platform estimate" : "Station estimate"} ·
                      Based on scheduled times. Confirm platforms at the station.
                    </p>
                  </>
                ) : "Transfer time unverified. Check the platform change before relying on this journey."}
              </div>
            ) : null}

            {error ? (
              <div role="alert" className="mt-4 rounded-xl border border-[#f4bfcd] bg-[#fdeaef] px-3 py-2.5 text-[11px] leading-relaxed text-[#a11d3c]">
                {error}
              </div>
            ) : null}

            <Button
              type="submit"
              loading={submitting}
              disabled={
                !first || (mode === "connection" && (!second || noFeasibleConnection))
              }
              className="mt-5 w-full"
              icon={<Plus className="h-4 w-4" />}
            >
              Create journey & analyze
            </Button>
            <p className="mt-3 text-center font-mono text-[9px] uppercase tracking-[0.12em] text-ink-300">
              unconfirmed itinerary · no booking is made
            </p>
          </div>

          <div className="rounded-[1.35rem] border border-ink-900/[0.08] bg-mist-100/50 p-4">
            <p className="flex items-center gap-2 text-[11px] font-semibold text-ink-700">
              <Compass className="h-3.5 w-3.5" /> What happens next?
            </p>
            <ol className="mt-2.5 space-y-1.5 text-[11px] leading-relaxed text-ink-500">
              <li className="flex gap-2">
                <span className="font-mono text-ink-300">01</span> Timetables resolve for both legs.
              </li>
              <li className="flex gap-2">
                <span className="font-mono text-ink-300">02</span> Each connection is scored with
                the deterministic risk engine.
              </li>
              <li className="flex gap-2">
                <span className="font-mono text-ink-300">03</span> Alerts and alternatives are
                generated only when needed.
              </li>
            </ol>
          </div>
        </aside>
      </form>
    </div>
  );
}

function choiceKey(option: TrainOption | null | undefined): string {
  if (!option) return "";
  return `${option.train_number}@${option.departure}`;
}

function StepDot({ number, active }: { number: number; active?: boolean }) {
  return (
    <span
      className={cn(
        "flex h-8 w-8 shrink-0 items-center justify-center rounded-full font-mono text-[11px] font-semibold",
        active ? "bg-ink-900 text-white" : "bg-mist-100 text-ink-400",
      )}
    >
      {active ? <Check className="h-3.5 w-3.5" /> : `0${number}`}
    </span>
  );
}

function TrainOptions({
  options,
  loading,
  selected,
  onSelect,
  emptyMessage,
  firstArrival,
}: {
  options: TrainOption[];
  loading: boolean;
  selected: string | null;
  onSelect: (key: string) => void;
  emptyMessage: string;
  firstArrival?: string;
}) {
  if (loading) {
    return (
      <div className="mt-4 space-y-2">
        {[0, 1].map((item) => (
          <Skeleton key={item} className="h-20 rounded-2xl" />
        ))}
      </div>
    );
  }
  if (!options.length) {
    return (
      <div className="mt-4 rounded-2xl border border-dashed border-ink-900/12 px-4 py-8 text-center">
        <TrainFront className="mx-auto h-5 w-5 text-ink-300" />
        <p className="mt-2 text-xs text-ink-400">{emptyMessage}</p>
      </div>
    );
  }

  return (
    <div className="mt-4 space-y-2">
      {options.map((option) => {
        const key = choiceKey(option);
        const active = selected === key;
        const impossible =
          firstArrival !== undefined && isConnectionImpossible(option, { arrival: firstArrival });
        return (
          <button
            key={key}
            type="button"
            disabled={impossible}
            aria-disabled={impossible}
            onClick={() => {
              if (!impossible) onSelect(key);
            }}
            className={cn(
              "flex w-full flex-wrap items-center gap-3 rounded-2xl border px-3.5 py-3 text-left transition-all",
              impossible && "cursor-not-allowed opacity-55",
              active && !impossible
                ? "border-signal-500 bg-signal-50/70 ring-2 ring-signal-500/10"
                : "border-ink-900/[0.08] bg-white hover:border-ink-900/20",
            )}
          >
            <span
              className={cn(
                "flex h-9 w-9 shrink-0 items-center justify-center rounded-xl",
                active ? "bg-signal-600 text-white" : "bg-mist-100 text-ink-500",
              )}
            >
              <TrainFront className="h-4 w-4" />
            </span>
            <div className="min-w-0 flex-1">
              <p className="break-words text-xs font-semibold text-ink-900">
                {option.train_number} · {option.train_name}
              </p>
              <p className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 font-mono text-[10px] text-ink-400">
                <span>
                  {formatTime(option.departure)} → {formatTime(option.arrival)}
                </span>
                <span className="text-ink-200">·</span>
                <span>{formatDuration(option.duration_minutes)}</span>
                <span className="text-ink-200">·</span>
                <span>{option.operator}</span>
              </p>
            </div>
            <div className="ml-auto flex items-center gap-2">
              {option.from_platform ? (
                <span className="rounded-md bg-mist-100 px-1.5 py-0.5 font-mono text-[9px] text-ink-500">
                  PF {option.from_platform}
                </span>
              ) : null}
              {impossible ? (
                <span className="rounded-full bg-[#fdeaef] px-2 py-0.5 font-mono text-[9px] text-[#a11d3c]">
                  insufficient transfer time
                </span>
              ) : null}
              <span
                className={cn(
                  "flex h-5 w-5 items-center justify-center rounded-full border",
                  active
                    ? "border-signal-600 bg-signal-600 text-white"
                    : "border-ink-900/15 text-transparent",
                )}
              >
                <Check className="h-3 w-3" />
              </span>
            </div>
          </button>
        );
      })}
    </div>
  );
}

function PreviewLeg({
  option,
  from,
  to,
  fromCode,
  transferMinutes,
}: {
  option: TrainOption | null;
  from: string;
  to: string;
  fromCode: string;
  transferMinutes?: number | null;
}) {
  return (
    <div className="relative">
      {transferMinutes !== undefined ? (
        <div className="my-1 flex items-center gap-2 pl-3">
          <span className="h-4 w-px border-l border-dashed border-ink-300" />
          <span className="rounded-full bg-mist-100 px-2 py-0.5 font-mono text-[9px] text-ink-500">
            {transferMinutes === null ? "transfer" : `${Math.round(transferMinutes)} min at ${fromCode}`}
          </span>
        </div>
      ) : null}
      <div className="rounded-xl border border-ink-900/[0.07] bg-mist-50 px-3 py-2.5">
        <div className="flex items-center justify-between gap-2">
          <p className="text-[11px] font-semibold text-ink-800">
            {from} <span className="text-ink-300">→</span> {to}
          </p>
          {option ? (
            <span className="font-mono text-[10px] text-ink-600">{formatTime(option.departure)}</span>
          ) : (
            <span className="font-mono text-[9px] uppercase tracking-[0.1em] text-ink-300">
              unselected
            </span>
          )}
        </div>
        <p className="mt-0.5 truncate font-mono text-[9px] text-ink-400">
          {option ? `${option.train_number} · ${option.train_name}` : "Choose a train below"}
        </p>
      </div>
    </div>
  );
}
