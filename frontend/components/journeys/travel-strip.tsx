import Link from "next/link";
import { ArrowUpRight, TrainFront } from "lucide-react";
import { formatDate, formatTime } from "@/lib/format";
import { riskStyle } from "@/lib/risk";
import type { JourneyDetail, JourneySummary } from "@/types/api";

export function TravelStrip({
  trip,
  detail,
}: {
  trip: JourneySummary;
  detail?: JourneyDetail;
}) {
  const legs = trip.legs;
  if (!legs.length) return null;
  const connection =
    detail?.connections.find((c) => c.risk_level === trip.worst_risk) ??
    detail?.connections[0];
  const margin =
    connection?.remaining_margin_minutes ??
    connection?.connection_buffer_minutes;
  const stale = legs.some((l) => l.is_stale) || connection?.is_data_stale;
  const risk = stale ? "unknown" : trip.worst_risk;
  const label = riskStyle(risk).label;
  const missed = risk === "missed" || risk === "high_risk";
  const show =
    margin != null &&
    risk !== "unknown" &&
    !legs.some((l) => l.status === "cancelled");
  const prompt =
    trip.status !== "active"
      ? "Journey " + trip.status
      : risk === "unknown"
        ? "Check the latest train updates"
        : missed
          ? "Review your backup trains"
          : risk === "caution"
            ? "Keep an eye on your transfer"
            : "Check your journey";
  const stops = [
    ...legs.map((leg) => ({
      code: leg.from_station.code,
      city: leg.from_station.city,
      time: leg.scheduled_departure,
    })),
    {
      code: legs.at(-1)!.to_station.code,
      city: legs.at(-1)!.to_station.city,
      time: legs.at(-1)!.scheduled_arrival,
    },
  ];
  return (
    <section className="travel-strip" aria-label="Journey at a glance">
      <div className="travel-top">
        <span>
          <TrainFront size={16} />{" "}
          {"Journey overview"} ·{" "}
          {formatDate(trip.travel_date)}
        </span>
        <strong data-risk={risk}>{label}</strong>
      </div>
      <div className="mt-4">
        <h2 className="text-xl font-semibold tracking-tight sm:text-2xl">{trip.name}</h2>
        <p className="mt-1 text-sm text-[#bdd5ef]">
          {legs.map((leg) => `${leg.train.number} · ${leg.train.name}`).join(" / ")}
        </p>
      </div>
      <div className="travel-grid">
        <ol aria-label="Scheduled train times in IST">
          {stops.map((stop, i) => (
            <li key={i}>
              <b>{stop.code}</b>
              <span>{stop.city}</span>
              <time dateTime={stop.time}>{formatTime(stop.time)}</time>
            </li>
          ))}
        </ol>
        <div className="trip-action">
          {show ? (
            <>
              <b>
                {Math.abs(margin)} min {margin < 0 ? "short" : "spare"}
              </b>
              <span>
                At {connection?.interchange.code} ·{" "}
                {connection?.available_transfer_minutes} min available ·{" "}
                {connection?.personalised_required_minutes ??
                  (connection?.required_transfer_minutes ?? 0) +
                    (connection?.boarding_cutoff_minutes ?? 0)}{" "}
                min needed
              </span>
            </>
          ) : null}
          {(
            <Link href={"/journeys/" + trip.id}>
              {prompt} <ArrowUpRight size={17} />
            </Link>
          )}
        </div>
      </div>
      <p className="travel-note">
        Scheduled times · IST · {legs.map((l) => l.train.number).join(" → ")}
        {stale ? " · Status unverified" : ""}
      </p>
    </section>
  );
}
