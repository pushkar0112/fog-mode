import type { CompareConnectionsResponse } from "@/types/api";
import { cn } from "@/lib/cn";
import { formatSignedMinutes, formatTime } from "@/lib/format";
import { riskStyle } from "@/lib/risk";
import { formatMinuteValue, personalisationExplanation } from "@/lib/personalisation";
import { RiskBadge } from "@/components/risk/risk-badge";

export function PassengerComparison({ result }: { result: CompareConnectionsResponse }) {
  return (
    <div className="space-y-4">
      <div className="grid gap-2 rounded-2xl border border-ink-900/[0.07] bg-mist-50 p-3.5 sm:grid-cols-3">
        <Basis
          label="Scheduled arrival → estimated"
          value={`${formatTime(result.scheduled_arrival)} → ${formatTime(result.estimated_arrival)}`}
          sub={`${result.delay_minutes} min delay (same for both)`}
        />
        <Basis
          label="Connecting departure"
          value={formatTime(result.connecting_departure)}
          sub={`${result.first_train_number} → ${result.connecting_train_number} · ${result.interchange_station_code}`}
        />
        <Basis
          label="Available time"
          value={formatMinuteValue(result.available_transfer_minutes)}
          sub={result.data_source === "simulated" ? "simulated provider · fresh" : result.data_source}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        {result.passengers.map((passenger) => {
          const style = riskStyle(passenger.risk_level);
          const explanation = personalisationExplanation(passenger.personalisation);
          return (
            <article
              key={passenger.label}
              className={cn("rounded-2xl border bg-white p-4", style.border)}
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="font-mono text-[10px] uppercase tracking-[0.14em] text-ink-400">
                    {passenger.label}
                  </p>
                  <h3 className="mt-0.5 text-base font-semibold tracking-[-0.02em] text-ink-900">
                    {formatSignedMinutes(passenger.remaining_margin_minutes)} remaining margin
                  </h3>
                </div>
                <RiskBadge level={passenger.risk_level} score={passenger.risk_score} />
              </div>

              <dl className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
                <NumberCell
                  label="Available"
                  value={formatMinuteValue(passenger.available_transfer_minutes)}
                />
                <NumberCell
                  label="Required"
                  value={formatMinuteValue(passenger.personalised_required_minutes)}
                />
                <NumberCell
                  label="Margin"
                  value={formatSignedMinutes(passenger.remaining_margin_minutes)}
                />
                <NumberCell
                  label="Extra delay"
                  value={formatMinuteValue(passenger.additional_delay_tolerance_minutes)}
                />
              </dl>

              <p className="mt-3 font-mono text-[11px] text-ink-500">
                {formatMinuteValue(passenger.walking_requirement_minutes)} walking +{" "}
                {formatMinuteValue(passenger.boarding_allowance_minutes)} boarding +{" "}
                {formatMinuteValue(passenger.safety_buffer_minutes)} safety ={" "}
                {formatMinuteValue(passenger.personalised_required_minutes)} required
              </p>

              {passenger.additional_delay_tolerance_minutes > 0 ? (
                <p className="mt-1.5 text-[11px] leading-relaxed text-ink-500">
                  Can absorb {formatMinuteValue(passenger.additional_delay_tolerance_minutes)}{" "}
                  more incoming delay before the margin reaches zero;{" "}
                  {formatMinuteValue(passenger.delay_tolerance_before_high_risk_minutes)} before it
                  becomes High risk.
                </p>
              ) : (
                <p className="mt-1.5 text-[11px] leading-relaxed text-ink-500">
                  No extra delay can be absorbed without making the margin worse.
                </p>
              )}

              <p className={cn("mt-3 text-xs font-medium leading-relaxed", style.text)}>
                {passenger.recommended_action}
              </p>

              {explanation.length ? (
                <ul className="mt-3 space-y-1.5 border-t border-ink-900/[0.06] pt-3">
                  {explanation.slice(0, 3).map((line, index) => (
                    <li key={index} className="text-[11px] leading-relaxed text-ink-400">
                      {line}
                    </li>
                  ))}
                </ul>
              ) : null}
            </article>
          );
        })}
      </div>
    </div>
  );
}

function Basis({ label, value, sub }: { label: string; value: string; sub: string }) {
  return (
    <div>
      <p className="font-mono text-[9px] uppercase tracking-[0.14em] text-ink-400">{label}</p>
      <p className="mt-0.5 font-mono text-sm font-semibold text-ink-900">{value}</p>
      <p className="mt-0.5 text-[10px] text-ink-400">{sub}</p>
    </div>
  );
}

function NumberCell({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl bg-mist-50 px-2.5 py-2">
      <dt className="font-mono text-[9px] uppercase tracking-[0.12em] text-ink-400">{label}</dt>
      <dd className="mt-0.5 font-mono text-sm font-semibold tabular-nums text-ink-900">{value}</dd>
    </div>
  );
}
