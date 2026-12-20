"use client";

import { useEffect, useMemo, useState } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import useSWR, { useSWRConfig } from "swr";
import {
  ArrowLeft,
  Box,
  CheckCircle2,
  Compass,
  Focus,
  Info,
  Map as MapIcon,
  Scan,
  ShieldCheck,
  TrainFront,
} from "lucide-react";
import { api } from "@/services/api";
import type { BoardingLeg, BoardingOverview } from "@/types/api";
import { cn } from "@/lib/cn";
import { formatDateLong, formatTime } from "@/lib/format";
import { useToast } from "@/components/ui/toast";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { ErrorState, PageSkeleton } from "@/components/ui/skeleton";
import { CoachPlan2D } from "@/components/boarding/coach-plan-2d";

const BoardingScene = dynamic(
  () => import("@/components/boarding/boarding-scene").then((mod) => mod.BoardingScene),
  {
    ssr: false,
    loading: () => (
      <div className="flex h-full w-full items-center justify-center bg-[#081326]">
        <p className="animate-pulse font-mono text-[10px] uppercase tracking-[0.18em] text-white/50">
          Preparing 3D coach view…
        </p>
      </div>
    ),
  },
);

type StageView = "exterior" | "interior" | "plan2d";

const SUPPORTED_COACHES = ["B1", "B2", "B3", "B4"];

const FALLBACK_LEVELS = ["lower", "middle", "upper", "lower", "middle", "upper", "lower", "upper"] as const;

function berthMeta(number: number) {
  const index = number - 1;
  const bay = Math.floor(index / 8) + 1;
  const position = index % 8;
  return {
    bay,
    kind: position >= 6 ? ("side" as const) : ("bay" as const),
    level: FALLBACK_LEVELS[position],
  };
}

function detectWebGL(): boolean {
  try {
    const canvas = document.createElement("canvas");
    return Boolean(
      window.WebGLRenderingContext &&
        (canvas.getContext("webgl2") || canvas.getContext("webgl")),
    );
  } catch {
    return false;
  }
}

function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    const query = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => {
      setReduced(query.matches);
    };
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  return reduced;
}

function useWebGLSupport(): boolean | null {
  const [supported, setSupported] = useState<boolean | null>(true);
  useEffect(() => {
    const update = () => {
      setSupported(detectWebGL());
    };
    update();
  }, []);
  return supported;
}

export default function BoardingPage() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const searchParams = useSearchParams();
  const queryLeg = searchParams.get("leg");
  const queryCoachRaw = (searchParams.get("coach") ?? "").trim().toUpperCase();
  const queryCoach = SUPPORTED_COACHES.includes(queryCoachRaw) ? queryCoachRaw : undefined;
  const queryBerthRaw = searchParams.get("berth") ?? "";
  const queryBerthValue = /^\d{1,2}$/.test(queryBerthRaw) ? Number(queryBerthRaw) : null;
  const queryBerth =
    queryBerthValue !== null && queryBerthValue >= 1 && queryBerthValue <= 64
      ? queryBerthValue
      : null;
  const queryView = searchParams.get("view");
  const { toast } = useToast();
  const { mutate: globalMutate } = useSWRConfig();
  const { data, error, isLoading, mutate } = useSWR<BoardingOverview>(
    id ? `/journeys/${id}/boarding` : null,
    () => api.boarding(id),
  );
  const [selection, setSelection] = useState<{
    legId?: string;
    coach?: string;
    berth?: number | null;
    dirty: boolean;
  }>(() => ({
    legId: queryLeg ?? undefined,
    coach: queryCoach,
    berth: queryBerth,
    dirty: Boolean(queryCoach || queryBerth !== null),
  }));
  const [view, setView] = useState<StageView>(() =>
    queryView === "interior" || queryView === "plan2d" ? queryView : "exterior",
  );
  const [focusSignal, setFocusSignal] = useState(() =>
    queryCoach && queryView !== "interior" ? 1 : 0,
  );
  const [busy, setBusy] = useState<"save" | "confirm" | null>(null);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const reducedMotion = useReducedMotion();
  const webgl = useWebGLSupport();

  const leg: BoardingLeg | null = useMemo(() => {
    if (!data?.legs.length) return null;
    const found = selection.legId
      ? data.legs.find((item) => item.leg_id === selection.legId)
      : undefined;
    if (found) return found;
    return data.legs.find((item) => item.booking) ?? data.legs[0];
  }, [data, selection.legId]);

  const coach = leg
    ? (selection.coach ?? leg.booking?.coach ?? leg.supported_coaches[0] ?? "B1")
    : "B1";
  const berth = leg
    ? selection.dirty
      ? (selection.berth ?? null)
      : (leg.booking?.berth_number ?? null)
    : null;
  const effectiveView: StageView =
    view === "interior" && leg && !leg.layout ? "exterior" : view;

  function selectLeg(nextLegId: string) {
    setSelection({ legId: nextLegId, dirty: false });
    setView("exterior");
    setFocusSignal(0);
    setConfirmOpen(false);
  }

  function chooseCoach(nextCoach: string) {
    if (!leg) return;
    setSelection({
      legId: leg.leg_id,
      coach: nextCoach,
      berth,
      dirty: true,
    });
    setConfirmOpen(false);
  }

  function chooseBerth(nextBerth: number) {
    if (!leg) return;
    setSelection({
      legId: leg.leg_id,
      coach,
      berth: nextBerth,
      dirty: true,
    });
    setConfirmOpen(false);
  }

  async function saveBooking() {
    if (!id || !leg || berth === null) return;
    setBusy("save");
    try {
      const travelClass = leg.supported_classes[0]?.code ?? "3A";
      const updated = await api.setBooking(id, leg.leg_id, {
        travel_class: travelClass,
        coach,
        berth_number: berth,
      });
      await mutate(updated, { revalidate: false });
      setSelection({ legId: leg.leg_id, dirty: false });
      await globalMutate(`/journeys/${id}`);
      toast({
        title: "Booking saved",
        message: `${travelClass} · Coach ${coach} · Berth ${berth}. The illustrative 3D view now highlights your booked coach and berth.`,
        tone: "success",
      });
    } catch (caught) {
      toast({
        title: "Could not save booking",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setBusy(null);
    }
  }

  async function confirmBoarding() {
    if (!id || !leg || !leg.booking) return;
    setBusy("confirm");
    try {
      const result = await api.confirmBoarding(id, leg.leg_id, true);
      await mutate(result.boarding, { revalidate: false });
      await globalMutate(`/journeys/${id}`);
      setConfirmOpen(false);
      toast({
        title: "Boarding confirmed",
        message:
          "Your booking is marked boarded. Delay and connection alerts for this boarded leg are now suppressed.",
        tone: "success",
      });
    } catch (caught) {
      toast({
        title: "Could not confirm boarding",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setBusy(null);
    }
  }

  if (isLoading) return <PageSkeleton />;
  if (error) {
    return (
      <ErrorState
        title="Boarding view unavailable"
        message={error instanceof Error ? error.message : "Could not load this journey."}
        onRetry={() => mutate()}
      />
    );
  }
  if (!data || !leg) {
    return (
      <ErrorState
        title="Journey not found"
        message="This journey does not exist or you do not have access to it."
      />
    );
  }

  const showPlan = effectiveView === "plan2d" || webgl === false;
  const supportedClass = leg.supported_classes[0];
  const savedBooking = leg.booking;
  const saved = Boolean(savedBooking);
  const selectedBerthMeta = berth ? (leg.layout ? leg.layout.berths.find((b) => b.number === berth) : null) : null;
  const unsavedChange =
    saved &&
    savedBooking &&
    (savedBooking.coach !== coach || savedBooking.berth_number !== berth);
  const canSave = berth !== null && !busy && Boolean(supportedClass) && (!saved || Boolean(unsavedChange));
  const trainLabel = `${leg.train_number} ${leg.train_name}`;

  return (
    <div className="space-y-5">
      <div>
        <Link
          href={`/journeys/${data.journey_id}`}
          className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-ink-400 transition-colors hover:text-ink-800"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back to journey
        </Link>
        <div className="mt-3 flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="amber">Simulated · illustrative</Badge>
              <Badge tone="outline">{data.journey_name}</Badge>
              <span className="font-mono text-[10px] uppercase tracking-[0.12em] text-ink-400">
                {formatDateLong(data.travel_date)} · {data.legs.length} leg
                {data.legs.length === 1 ? "" : "s"}
              </span>
            </div>
            <h1 className="mt-3 text-balance text-[clamp(1.8rem,3.2vw,2.6rem)] font-semibold leading-[1.02] tracking-[-0.05em] text-ink-900">
              Smart Boarding Navigator
            </h1>
            <p className="mt-2 max-w-2xl text-xs leading-relaxed text-ink-500">
              Pick your coach and berth, orbit the illustrative train model, and open the
              cutaway coach to see your berth and entrance path. Coach formation and berth
              geometry are simulated demo visuals — never a real platform stopping position.
            </p>
          </div>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2" role="tablist" aria-label="Journey legs">
        {data.legs.map((item) => {
          const active = item.leg_id === leg.leg_id;
          return (
            <button
              key={item.leg_id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => selectLeg(item.leg_id)}
              className={cn(
                "flex items-center gap-2 rounded-full border px-3.5 py-2 text-left text-[11px] font-semibold transition-colors",
                active
                  ? "border-ink-900 bg-ink-900 text-white"
                  : "border-ink-900/10 bg-white text-ink-600 hover:border-ink-900/25",
              )}
            >
              <span className="font-mono text-[9px] uppercase tracking-[0.12em] opacity-60">
                Leg {item.sequence + 1}
              </span>
              {item.train_number} · {item.from_station.code} → {item.to_station.code}
              {item.booking ? (
                <span
                  className={cn(
                    "inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-mono text-[9px] uppercase tracking-[0.08em]",
                    item.booking.status === "confirmed"
                      ? "bg-emerald-400/20 text-emerald-200"
                      : "bg-amber-400/20 text-amber-200",
                  )}
                >
                  {item.booking.status === "confirmed" ? (
                    <CheckCircle2 className="h-3 w-3" />
                  ) : null}
                  {item.booking.coach} · {item.booking.berth_number}
                </span>
              ) : null}
            </button>
          );
        })}
      </div>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1.5fr_1fr]">
        <div className="min-w-0 space-y-4">
          <div
            className={cn(
              "relative overflow-hidden rounded-[1.75rem] border border-white/10 bg-[#081326] shadow-[0_30px_80px_-40px_rgba(3,10,24,0.85)] xl:sticky xl:top-4",
              showPlan ? "min-h-[440px]" : "h-[440px] sm:h-[500px] xl:h-[540px]",
            )}
          >
            {showPlan ? (
              <div className="h-full max-h-[620px] overflow-y-auto p-3 sm:p-4">
                {webgl === false && effectiveView !== "plan2d" ? (
                  <div className="mb-3 flex flex-wrap items-center gap-2 rounded-xl border border-amber-300/25 bg-amber-300/10 px-3 py-2 text-[11px] text-amber-100">
                    <Info className="h-3.5 w-3.5 shrink-0" />
                    3D view is unavailable on this device (WebGL not supported). Showing the
                    accessible 2D plan instead.
                  </div>
                ) : null}
                <CoachPlan2D leg={leg} layout={leg.layout} selectedBerth={berth} />
              </div>
            ) : (
              <>
                <div className="absolute inset-0">
                  <BoardingScene
                    leg={leg}
                    mode={effectiveView === "exterior" ? "exterior" : "interior"}
                    focusSignal={focusSignal}
                    reducedMotion={reducedMotion}
                  />
                </div>
                <div className="pointer-events-none absolute inset-x-0 top-0 z-10 flex flex-wrap items-start justify-between gap-2 bg-gradient-to-b from-[#040b18]/85 to-transparent p-3.5">
                  <div
                    className="pointer-events-auto flex flex-wrap gap-1 rounded-full border border-white/10 bg-[#081326]/85 p-1 backdrop-blur"
                    role="group"
                    aria-label="3D view controls"
                  >
                    {(
                      [
                        { key: "exterior", label: "Exterior train", icon: Box },
                        { key: "interior", label: "Interior cutaway", icon: Scan },
                        { key: "plan2d", label: "2D plan", icon: MapIcon },
                      ] as const
                    ).map((item) => {
                      const Icon = item.icon;
                      const disabled = item.key === "interior" && !leg.layout;
                      return (
                        <button
                          key={item.key}
                          type="button"
                          disabled={disabled}
                          aria-pressed={effectiveView === item.key}
                          title={
                            disabled
                              ? "Save a booking to open the interior cutaway"
                              : undefined
                          }
                          onClick={() => setView(item.key)}
                          className={cn(
                            "inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[10px] font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-35",
                            effectiveView === item.key
                              ? "bg-[#f6b24a] text-[#162033]"
                              : "text-white/70 hover:bg-white/10 hover:text-white",
                          )}
                        >
                          <Icon className="h-3.5 w-3.5" /> {item.label}
                        </button>
                      );
                    })}
                  </div>
                  <div className="pointer-events-auto flex flex-wrap gap-2">
                    {effectiveView === "exterior" ? (
                      <button
                        type="button"
                        disabled={!leg.booking}
                        onClick={() => setFocusSignal((value) => value + 1)}
                        className="inline-flex items-center gap-1.5 rounded-full border border-white/15 bg-[#081326]/85 px-3 py-2 text-[10px] font-semibold text-white/80 backdrop-blur transition-colors hover:border-[#f6b24a]/60 hover:text-white disabled:opacity-35"
                      >
                        <Focus className="h-3.5 w-3.5" /> Focus booked coach
                      </button>
                    ) : null}
                  </div>
                </div>
                <div className="pointer-events-none absolute inset-x-0 bottom-0 z-10 flex flex-wrap items-end justify-between gap-2 bg-gradient-to-t from-[#040b18]/90 to-transparent p-3.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-full border border-white/10 bg-[#081326]/80 px-2.5 py-1 font-mono text-[9px] uppercase tracking-[0.12em] text-white/55 backdrop-blur">
                      {leg.formation.is_illustrative
                        ? "Illustrative formation · drag to orbit · scroll to zoom"
                        : "Formation data"}
                    </span>
                    {leg.booking ? (
                      <span className="rounded-full border border-[#f6b24a]/50 bg-[#f6b24a]/15 px-2.5 py-1 font-mono text-[9px] uppercase tracking-[0.12em] text-[#ffd995] backdrop-blur">
                        {leg.booking.coach} · berth {leg.booking.berth_number} ·{" "}
                        {leg.booking.berth.level}
                      </span>
                    ) : null}
                  </div>
                  {reducedMotion ? (
                    <span className="rounded-full border border-white/10 bg-[#081326]/80 px-2.5 py-1 font-mono text-[9px] uppercase tracking-[0.1em] text-white/50 backdrop-blur">
                      Reduced motion
                    </span>
                  ) : null}
                </div>
              </>
            )}
          </div>

          {showPlan && webgl !== false ? (
            <div className="flex justify-end">
              <button
                type="button"
                onClick={() => setView("exterior")}
                className="inline-flex items-center gap-1.5 rounded-full border border-ink-900/10 bg-white px-3 py-2 text-[11px] font-semibold text-ink-600 hover:border-ink-900/25"
              >
                <Compass className="h-3.5 w-3.5" /> Return to 3D view
              </button>
            </div>
          ) : null}

          <div className="flex items-start gap-2.5 rounded-2xl border border-amber-300/40 bg-amber-50 px-4 py-3 text-[11px] leading-relaxed text-amber-950">
            <Info className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
            <p>
              <span className="font-semibold">Simulated visuals:</span> the coach formation,
              doors, windows, wheels, bogies, berth slabs and entrance path are generated for
              this prototype. They do not represent the real train rake, real coach interior or
              where the train stops on the platform. Only your saved booking and journey data
              are stored for your account.
            </p>
          </div>
        </div>

        <div className="min-w-0 space-y-4">
          <section className="rounded-[1.5rem] border border-ink-900/[0.08] bg-white p-5 sm:p-6">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <p className="font-mono text-[9px] uppercase tracking-[0.16em] text-ink-400">
                  Leg {leg.sequence + 1} · {leg.from_station.code} → {leg.to_station.code}
                </p>
                <h2 className="mt-1 text-lg font-semibold tracking-[-0.03em] text-ink-900">
                  {trainLabel}
                </h2>
                <p className="mt-1 text-[11px] text-ink-500">
                  {leg.from_station.name} → {leg.to_station.name} · departs{" "}
                  {formatTime(leg.scheduled_departure)}
                  {leg.platform_from ? ` · platform ${leg.platform_from} (timetable data)` : ""}
                </p>
              </div>
              {leg.status === "confirmed" ? (
                <Badge tone="signal">
                  <CheckCircle2 className="mr-1 h-3 w-3" /> Boarding confirmed
                </Badge>
              ) : leg.status === "selected" ? (
                <Badge tone="amber">Booking saved</Badge>
              ) : (
                <Badge tone="outline">Not booked</Badge>
              )}
            </div>

            <div className="mt-5 space-y-4">
              <div>
                <label
                  htmlFor="boarding-travel-class"
                  className="font-mono text-[9px] uppercase tracking-[0.14em] text-ink-400"
                >
                  1 · Travel class
                </label>
                <select
                  id="boarding-travel-class"
                  value={supportedClass?.code ?? "3A"}
                  disabled
                  className="mt-1.5 w-full rounded-xl border border-ink-900/10 bg-mist-50 px-3 py-2.5 text-xs font-semibold text-ink-800"
                >
                  <option value={supportedClass?.code ?? "3A"}>
                    {supportedClass
                      ? `${supportedClass.code} · ${supportedClass.name} (${supportedClass.berth_count} berths)`
                      : "3A · AC 3 Tier"}
                  </option>
                </select>
                <p className="mt-1.5 text-[10px] leading-relaxed text-ink-400">
                  {supportedClass?.description ??
                    "Supported interactive layout: AC 3 Tier (3A), 64 berths."}
                </p>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label
                    htmlFor="boarding-coach"
                    className="font-mono text-[9px] uppercase tracking-[0.14em] text-ink-400"
                  >
                    2 · Coach
                  </label>
                  <select
                    id="boarding-coach"
                    value={coach}
                    onChange={(event) => chooseCoach(event.target.value)}
                    className="mt-1.5 w-full rounded-xl border border-ink-900/10 bg-white px-3 py-2.5 text-xs font-semibold text-ink-800 focus:border-ink-900/40 focus:outline-none"
                  >
                    {leg.supported_coaches.map((item) => (
                      <option key={item} value={item}>
                        {item} · 3A
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-ink-400">
                    3 · Berth
                  </p>
                  <div className="mt-1.5 flex h-[38px] items-center rounded-xl border border-ink-900/10 bg-mist-50 px-3 text-xs font-semibold text-ink-800">
                    {berth !== null
                      ? `Berth ${berth} · ${selectedBerthMeta?.level ?? berthMeta(berth).level}`
                      : "Choose below"}
                  </div>
                </div>
              </div>

              <div>
                <p className="mb-2 font-mono text-[9px] uppercase tracking-[0.14em] text-ink-400">
                  64-berth AC 3 Tier map · bay berths 1–6, side berths 7–8 per bay
                </p>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-2">
                  {Array.from({ length: 8 }, (_, bayIndex) => bayIndex + 1).map((bay) => (
                    <div
                      key={bay}
                      className="rounded-xl border border-ink-900/[0.07] bg-mist-50/70 p-2"
                    >
                      <p className="mb-1.5 font-mono text-[8px] uppercase tracking-[0.12em] text-ink-400">
                        Bay {bay}
                      </p>
                      <div className="grid grid-cols-4 gap-1">
                        {Array.from({ length: 8 }, (_, offset) => bay * 8 - 7 + offset).map(
                          (number) => {
                            const meta = berthMeta(number);
                            const active = berth === number;
                            const isSaved = savedBooking?.berth_number === number;
                            return (
                              <button
                                key={number}
                                type="button"
                                onClick={() => chooseBerth(number)}
                                aria-pressed={active}
                                aria-label={`Berth ${number}, ${meta.level}${meta.kind === "side" ? ", side" : ""}${isSaved ? ", saved" : ""}`}
                                className={cn(
                                  "flex h-7 items-center justify-center rounded-md border font-mono text-[10px] font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-ink-900",
                                  active
                                    ? "border-ink-900 bg-ink-900 text-white"
                                    : isSaved
                                      ? "border-amber-500 bg-amber-100 text-amber-900"
                                      : "border-ink-900/10 bg-white text-ink-600 hover:border-ink-900/35",
                                  meta.kind === "side" && !active && "border-dashed",
                                )}
                              >
                                {number}
                              </button>
                            );
                          },
                        )}
                      </div>
                    </div>
                  ))}
                </div>
                <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[10px] text-ink-400">
                  <span>Solid = bay berth (lower / middle / upper)</span>
                  <span>Dashed = side berth (lower / upper)</span>
                </div>
              </div>

              <Button
                variant="primary"
                size="sm"
                className="w-full"
                loading={busy === "save"}
                disabled={!canSave}
                onClick={saveBooking}
              >
                {saved ? (unsavedChange ? "Save updated booking" : "Booking saved") : "Save booking"}
              </Button>
              {unsavedChange ? (
                <p className="text-[10px] text-amber-700">
                  You have unsaved changes. Saving replaces the booking and clears any boarding
                  confirmation for this leg.
                </p>
              ) : null}
            </div>
          </section>

          <section className="rounded-[1.5rem] border border-ink-900/[0.08] bg-white p-5 sm:p-6">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-signal-600" />
              <h2 className="text-sm font-semibold tracking-[-0.02em] text-ink-900">
                Boarding confirmation
              </h2>
            </div>
            {savedBooking?.status === "confirmed" ? (
              <div className="mt-3 rounded-2xl border border-emerald-200 bg-emerald-50 p-3.5">
                <p className="flex items-center gap-1.5 text-xs font-semibold text-emerald-900">
                  <CheckCircle2 className="h-4 w-4" /> Boarded {savedBooking.coach} · berth{" "}
                  {savedBooking.berth_number}
                </p>
                <p className="mt-1.5 text-[11px] leading-relaxed text-emerald-800">
                  Confirmed at{" "}
                  {savedBooking.boarding_confirmed_at
                    ? new Date(savedBooking.boarding_confirmed_at).toLocaleString()
                    : "just now"}
                  .
                  {leg.sequence === data.legs.length - 1
                    ? " This is your final leg, so journey monitoring is marked completed."
                    : " Obsolete delay and connection alerts for this boarded leg are suppressed."}
                </p>
              </div>
            ) : savedBooking ? (
              <>
                <p className="mt-2 text-[11px] leading-relaxed text-ink-500">
                  Confirm only when you are actually boarding this train. Once confirmed, alerts
                  that are no longer useful for this leg stop.
                </p>
                {confirmOpen ? (
                  <div className="mt-3 rounded-2xl border border-amber-300 bg-amber-50 p-3.5">
                    <p className="text-xs font-semibold text-amber-950">
                      Confirm boarding {trainLabel}?
                    </p>
                    <p className="mt-1 text-[11px] leading-relaxed text-amber-900">
                      Coach {savedBooking.coach}, berth {savedBooking.berth_number} (
                      {savedBooking.travel_class_name}). This updates your journey state and
                      alert preferences for this leg.
                    </p>
                    <div className="mt-3 flex flex-wrap gap-2">
                      <Button
                        variant="primary"
                        size="sm"
                        loading={busy === "confirm"}
                        onClick={confirmBoarding}
                      >
                        Yes, confirm boarding
                      </Button>
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={busy === "confirm"}
                        onClick={() => setConfirmOpen(false)}
                      >
                        Cancel
                      </Button>
                    </div>
                  </div>
                ) : (
                  <Button
                    variant="primary"
                    size="sm"
                    className="mt-3 w-full"
                    onClick={() => setConfirmOpen(true)}
                    disabled={Boolean(unsavedChange)}
                  >
                    Confirm boarding
                  </Button>
                )}
              </>
            ) : (
              <p className="mt-2 text-[11px] leading-relaxed text-ink-500">
                Save a coach and berth first. Then you can confirm boarding for this leg.
              </p>
            )}
            <p className="mt-3 border-t border-ink-900/[0.06] pt-3 text-[10px] leading-relaxed text-ink-400">
              <TrainFront className="mr-1 inline h-3 w-3" />
              {leg.data_note}
            </p>
          </section>

          {leg.layout ? (
            <section className="rounded-[1.5rem] border border-ink-900/[0.08] bg-white p-5 sm:p-6">
              <h2 className="text-sm font-semibold tracking-[-0.02em] text-ink-900">
                Accessible 2D berth plan
              </h2>
              <p className="mb-3 mt-1 text-[11px] leading-relaxed text-ink-500">
                The same layout as the 3D cutaway, readable by screen readers and usable without
                WebGL.
              </p>
              <CoachPlan2D leg={leg} layout={leg.layout} selectedBerth={berth} />
            </section>
          ) : null}
        </div>
      </div>
    </div>
  );
}
