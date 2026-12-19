import { Clock3, MapPin, TrainFront } from "lucide-react";
import type { JourneyLeg } from "@/types/api";
import { formatDate, formatSignedMinutes, formatTime } from "@/lib/format";
import { legStatus } from "@/lib/train";
import { Badge } from "@/components/ui/badge";
import { FreshnessFrom } from "@/components/ui/relative-time";

export function LegTimeline({ legs }: { legs: JourneyLeg[] }) {
  return (
    <ol className="relative">
      {legs.map((leg, index) => {
        const last = index === legs.length - 1;
        const status = legStatus(leg);
        const hasProviderDetails = Boolean(
          leg.current_station_code ||
            leg.current_station_name ||
            leg.next_station_code ||
            leg.next_station_name ||
            leg.provider_expected_arrival ||
            leg.provider_actual_arrival ||
            leg.fetched_at ||
            leg.source_updated_at,
        );
        return (
          <li key={leg.id} className="relative grid grid-cols-[64px_minmax(0,1fr)] gap-4 pb-5 last:pb-0">
            <div className="relative pt-1 text-right">
              <p className="font-mono text-sm font-semibold tabular-nums text-ink-900">
                {formatTime(leg.scheduled_departure)}
              </p>
              <p className="font-mono text-[10px] text-ink-400">{leg.from_station.code}</p>
            </div>

            <div className="relative min-w-0 border-l border-dashed border-ink-900/15 pl-5">
              <span className="absolute -left-[5px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-white bg-signal-500" />
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="break-words text-sm font-semibold text-ink-900">
                    {leg.from_station.name}
                  </p>
                  <p className="mt-0.5 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 break-words font-mono text-[10px] text-ink-400">
                    <TrainFront className="h-3 w-3 shrink-0" />
                    {leg.train.number} · {leg.train.name}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {leg.platform_from ? (
                    <Badge tone="outline">PF {leg.platform_from}</Badge>
                  ) : null}
                  {status.label === "Stale" && (leg.delay_minutes ?? 0) > 0 ? (
                    <Badge tone="amber">{formatSignedMinutes(leg.delay_minutes)}</Badge>
                  ) : null}
                  <Badge tone={status.tone}>{status.label}</Badge>
                </div>
              </div>

              <div className="mt-3 rounded-xl border border-ink-900/[0.07] bg-mist-50 px-3 py-2">
                <p className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs text-ink-500">
                  <Clock3 className="h-3.5 w-3.5 text-ink-300" />
                  Scheduled arrival{" "}
                  <span className="font-mono font-medium text-ink-800">
                    {formatTime(leg.scheduled_arrival)}
                  </span>
                  {leg.estimated_arrival &&
                  leg.estimated_arrival !== leg.scheduled_arrival ? (
                    <>
                      <span className="text-ink-300">·</span>
                      estimated{" "}
                      <span className="font-mono font-semibold text-[#8a5a00]">
                        {formatTime(leg.estimated_arrival)}
                      </span>
                    </>
                  ) : null}
                </p>
                {leg.note ? (
                  <p className="mt-1 break-words text-[10px] leading-relaxed text-ink-400">
                    {leg.note}
                  </p>
                ) : null}
                {hasProviderDetails ? (
                  <dl className="mt-2 grid gap-x-3 gap-y-1 border-t border-ink-900/[0.06] pt-2 text-[10px] text-ink-400 sm:grid-cols-2">
                    {leg.current_station_name || leg.current_station_code ? (
                      <div className="min-w-0">
                        <dt className="inline">Current location: </dt>
                        <dd className="inline break-words font-medium text-ink-600">
                          {leg.current_station_name || leg.current_station_code}
                          {leg.current_station_name && leg.current_station_code
                            ? ` (${leg.current_station_code})`
                            : ""}
                        </dd>
                      </div>
                    ) : null}
                    {leg.next_station_name || leg.next_station_code ? (
                      <div className="min-w-0">
                        <dt className="inline">Next halt: </dt>
                        <dd className="inline break-words font-medium text-ink-600">
                          {leg.next_station_name || leg.next_station_code}
                          {leg.next_station_name && leg.next_station_code
                            ? ` (${leg.next_station_code})`
                            : ""}
                          {leg.next_platform ? ` · PF ${leg.next_platform}` : ""}
                        </dd>
                      </div>
                    ) : null}
                    {leg.provider_actual_arrival ? (
                      <div>
                        <dt className="inline">Actual arrival: </dt>
                        <dd className="inline font-mono font-medium text-ink-600">
                          {formatTime(leg.provider_actual_arrival)}
                        </dd>
                      </div>
                    ) : null}
                    {leg.provider_expected_arrival ? (
                      <div>
                        <dt className="inline">Provider expected arrival: </dt>
                        <dd className="inline font-mono font-medium text-[#8a5a00]">
                          {formatTime(leg.provider_expected_arrival)}
                        </dd>
                      </div>
                    ) : null}
                    {leg.source_updated_at ? (
                      <div>
                        <dt className="inline">Source updated: </dt>
                        <dd className="inline font-mono">
                          <FreshnessFrom timestamp={leg.source_updated_at} />
                        </dd>
                      </div>
                    ) : null}
                    {leg.fetched_at ? (
                      <div>
                        <dt className="inline">Fetched: </dt>
                        <dd className="inline font-mono">
                          <FreshnessFrom timestamp={leg.fetched_at} />
                        </dd>
                      </div>
                    ) : null}
                  </dl>
                ) : null}
              </div>

              {last ? (
                <div className="mt-4 flex items-start gap-2">
                  <span className="absolute -left-[5px] bottom-0 h-2.5 w-2.5 rounded-full border-2 border-white bg-ink-800" />
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="break-words text-sm font-semibold text-ink-900">
                      {leg.to_station.name}
                    </p>
                    <span className="font-mono text-[10px] text-ink-400">
                      arrives {formatTime(leg.estimated_arrival ?? leg.scheduled_arrival)} ·{" "}
                      {formatDate(leg.scheduled_arrival)} · {leg.to_station.code}
                    </span>
                    <MapPin className="h-3 w-3 text-ink-300" />
                  </div>
                </div>
              ) : (
                <p className="mt-2 flex flex-wrap items-center gap-x-1 gap-y-0.5 font-mono text-[10px] text-ink-400">
                  <MapPin className="h-3 w-3 shrink-0" /> Arrives {leg.to_station.name} ·{" "}
                  {formatTime(leg.estimated_arrival ?? leg.scheduled_arrival)}
                </p>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
