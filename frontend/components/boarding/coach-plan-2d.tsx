import { TrainFront } from "lucide-react";
import type { BoardingLeg, BoardingLayout } from "@/types/api";
import { cn } from "@/lib/cn";

const LEVEL_STYLES: Record<string, string> = {
  lower: "bg-[#dbeafe] border-[#93c5fd] text-[#1e3a8a]",
  middle: "bg-[#ccfbf1] border-[#5eead4] text-[#115e59]",
  upper: "bg-[#ede9fe] border-[#c4b5fd] text-[#4c1d95]",
};

export function CoachPlan2D({
  leg,
  layout,
  selectedBerth,
  onSelectBerth,
  interactive = false,
}: {
  leg: BoardingLeg;
  layout: BoardingLayout | null;
  selectedBerth?: number | null;
  onSelectBerth?: (berth: number) => void;
  interactive?: boolean;
}) {
  const bookedCoach = leg.booking?.coach ?? null;
  const bookedBerth = leg.booking?.berth_number ?? null;

  return (
    <div
      data-testid="coach-plan-2d"
      className="rounded-2xl border border-white/10 bg-[#0b1426] p-4 text-white sm:p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-white/50">
          2D accessible plan · illustrative formation
        </p>
        <span className="rounded-full border border-white/15 px-2.5 py-1 font-mono text-[9px] uppercase tracking-[0.1em] text-white/60">
          Platform stopping position unknown
        </span>
      </div>

      <div className="mt-4 overflow-x-auto pb-1">
        <div className="flex min-w-max items-end gap-1.5" aria-label="Train formation">
          {leg.formation.vehicles.map((vehicle, index) => {
            const isBooked = vehicle.kind === "coach" && vehicle.label === bookedCoach;
            const isLoco = vehicle.kind === "locomotive";
            return (
              <div key={vehicle.id} className="flex items-end gap-1.5">
                <div
                  className={cn(
                    "flex h-12 items-center justify-center rounded-t-xl border px-2 font-mono text-[10px] font-semibold",
                    isLoco
                      ? "w-16 border-[#f08a68]/50 bg-[#3a1d18] text-[#ffb69f]"
                      : isBooked
                        ? "w-14 border-[#f6b24a] bg-[#f6b24a] text-[#162033]"
                        : vehicle.supported
                          ? "w-14 border-[#7aa7d9]/30 bg-[#172a46] text-[#b9d4f5]"
                          : "w-14 border-white/10 bg-white/[0.05] text-white/40",
                  )}
                >
                  {vehicle.label}
                </div>
                {index < leg.formation.vehicles.length - 1 ? (
                  <span className="mb-3 text-[9px] text-white/20">—</span>
                ) : null}
              </div>
            );
          })}
        </div>
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-[9px] uppercase tracking-[0.1em] text-white/40">
        <span className="inline-flex items-center gap-1.5">
          <TrainFront className="h-3 w-3" /> Loco left · coaches right
        </span>
        <span>{bookedCoach ? `Booked coach: ${bookedCoach}` : "No coach selected yet"}</span>
      </div>

      {layout ? (
        <>
          <div className="mt-5 flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs font-semibold text-white/90">
              {layout.name}
            </p>
            <div className="flex flex-wrap gap-2 font-mono text-[9px] uppercase tracking-[0.1em]">
              {(["lower", "middle", "upper"] as const).map((level) => (
                <span
                  key={level}
                  className={cn(
                    "rounded-full border px-2 py-0.5",
                    LEVEL_STYLES[level],
                  )}
                >
                  {level}
                </span>
              ))}
              <span className="rounded-full border border-[#f6b24a] bg-[#f6b24a] px-2 py-0.5 text-[#162033]">
                selected / booked
              </span>
            </div>
          </div>

          <div className="mt-3 grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
            {Array.from({ length: layout.bays }, (_, bayIndex) => {
              const bay = bayIndex + 1;
              const bayBerths = layout.berths.filter(
                (berth) => berth.bay === bay && berth.kind === "bay",
              );
              const sideBerths = layout.berths.filter(
                (berth) => berth.bay === bay && berth.kind === "side",
              );
              return (
                <div
                  key={bay}
                  className="rounded-xl border border-white/10 bg-white/[0.035] p-2.5"
                >
                  <p className="mb-1.5 font-mono text-[9px] uppercase tracking-[0.12em] text-white/40">
                    Bay {bay}
                  </p>
                  <div className="grid grid-cols-3 gap-1.5">
                    {bayBerths.map((berth) => {
                      const isSelected =
                        selectedBerth === berth.number || bookedBerth === berth.number;
                      const isBookedBerth = bookedBerth === berth.number;
                      const content = (
                        <>
                          <span className="font-mono text-[11px] font-semibold">
                            {berth.number}
                          </span>
                          <span className="text-[8px] uppercase opacity-70">
                            {String(berth.level).slice(0, 1)}
                          </span>
                        </>
                      );
                      const className = cn(
                        "flex h-8 flex-col items-center justify-center rounded-lg border leading-none transition-colors",
                        isSelected
                          ? "border-[#f6b24a] bg-[#f6b24a] text-[#162033]"
                          : LEVEL_STYLES[String(berth.level)],
                        interactive &&
                          onSelectBerth &&
                          "cursor-pointer hover:brightness-110 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#f6b24a]",
                      );
                      return interactive && onSelectBerth ? (
                        <button
                          key={berth.number}
                          type="button"
                          onClick={() => onSelectBerth(berth.number)}
                          aria-pressed={isSelected}
                          aria-label={`Berth ${berth.number}, ${berth.level}${isBookedBerth ? ", booked" : ""}`}
                          className={className}
                        >
                          {content}
                        </button>
                      ) : (
                        <span
                          key={berth.number}
                          aria-label={`Berth ${berth.number}, ${berth.level}`}
                          className={className}
                        >
                          {content}
                        </span>
                      );
                    })}
                  </div>
                  <div className="mt-1.5 grid grid-cols-2 gap-1.5">
                    {sideBerths.map((berth) => {
                      const isSelected =
                        selectedBerth === berth.number || bookedBerth === berth.number;
                      const isBookedBerth = bookedBerth === berth.number;
                      const className = cn(
                        "flex h-7 items-center justify-center gap-1 rounded-lg border font-mono text-[10px] font-semibold transition-colors",
                        isSelected
                          ? "border-[#f6b24a] bg-[#f6b24a] text-[#162033]"
                          : LEVEL_STYLES[String(berth.level)],
                        interactive &&
                          onSelectBerth &&
                          "cursor-pointer hover:brightness-110",
                      );
                      return interactive && onSelectBerth ? (
                        <button
                          key={berth.number}
                          type="button"
                          onClick={() => onSelectBerth(berth.number)}
                          aria-pressed={isSelected}
                          aria-label={`Berth ${berth.number}, side ${berth.level}${isBookedBerth ? ", booked" : ""}`}
                          className={className}
                        >
                          {berth.number} <span className="text-[8px] opacity-70">S</span>
                        </button>
                      ) : (
                        <span key={berth.number} className={className}>
                          {berth.number} <span className="text-[8px] opacity-70">S</span>
                        </span>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>

          {leg.booking ? (
            <div className="mt-4 rounded-xl border border-white/10 bg-white/[0.04] p-3.5">
              <p className="text-[11px] font-semibold text-white/85">
                Illustrative entrance-to-berth path
              </p>
              <p className="mt-1 text-[11px] leading-relaxed text-white/55">
                Door at the left end (x {layout.door.x}) → follow the centre aisle to bay{" "}
                {leg.booking.berth.bay} → turn to berth {leg.booking.berth_number} (
                {leg.booking.berth.level}
                {leg.booking.berth.kind === "side" ? ", side berth" : ""}). This path is
                illustrative and is not real coach geometry or platform guidance.
              </p>
            </div>
          ) : null}
          <p className="mt-3 text-[10px] leading-relaxed text-white/40">{layout.note}</p>
        </>
      ) : (
        <p className="mt-4 rounded-xl border border-dashed border-white/15 px-3.5 py-3 text-[11px] leading-relaxed text-white/55">
          Select a coach and berth to see the AC 3 Tier layout for this leg. Supported layout:
          3A, 64 berths (8 bays plus side berths).
        </p>
      )}
    </div>
  );
}
