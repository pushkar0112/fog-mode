"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";
import {
  ArrowLeft,
  ArrowRight,
  FlaskConical,
  GitBranch,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import { api } from "@/services/api";
import { formatDateLong } from "@/lib/format";
import { dataSourceProviderLabel } from "@/lib/train";
import { SectionHeading, Card, EmptyState } from "@/components/ui/card";
import { ErrorState, PageSkeleton } from "@/components/ui/skeleton";
import { FreshnessFrom } from "@/components/ui/relative-time";
import { Button, buttonClass } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { RiskBadge } from "@/components/risk/risk-badge";
import { RiskMeter } from "@/components/risk/risk-meter";
import { DataSourceBanner } from "@/components/risk/data-source";
import { ConnectionCard } from "@/components/risk/connection-card";

export default function JourneyRiskPage() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const { data: journey } = useSWR(id ? `/journeys/${id}` : null, () => api.journey(id));
  const { data: risk, error, isLoading, mutate } = useSWR(id ? `/journeys/${id}/risk` : null, () =>
    api.journeyRisk(id),
  );

  if (isLoading) return <PageSkeleton />;
  if (error || !risk) {
    return (
      <ErrorState
        title="Risk analysis unavailable"
        message={error instanceof Error ? error.message : "Could not load the risk analysis."}
        onRetry={() => mutate()}
      />
    );
  }
  const riskKind = risk.is_live ? "live" : risk.simulated ? "simulated" : "mixed";

  return (
    <div className="space-y-6">
      <div>
        <Link
          href={`/journeys/${id}`}
          className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-ink-400 transition-colors hover:text-ink-800"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back to journey
        </Link>
      </div>

      <SectionHeading
        eyebrow="Focused risk view"
        title={risk.journey_name}
        description={`Deterministic connection analysis for ${formatDateLong(risk.travel_date)}. Every number below is reproducible from the stored inputs.`}
        action={
          <>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => mutate()}
              icon={<RefreshCw className="h-3.5 w-3.5" />}
            >
              Recheck
            </Button>
            <Link href={`/journeys/${id}`} className={buttonClass("primary", "sm")}>
              Open journey <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </>
        }
      />

      <DataSourceBanner isLive={risk.is_live} source={risk.data_source} />

      <Card className="relative overflow-hidden p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-xl">
            <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-ink-400">
              Overall recommendation
            </p>
            <p className="mt-2 text-sm leading-relaxed text-ink-700">
              {risk.overall_recommendation}
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <RiskBadge level={risk.worst_risk} score={risk.worst_risk_score} size="lg" />
              <Badge tone="outline">{risk.connections.length} connection(s)</Badge>
              {journey ? <Badge tone="outline">{journey.leg_count} trains</Badge> : null}
            </div>
          </div>
          <div className="w-full max-w-xs">
            <RiskMeter level={risk.worst_risk} score={risk.worst_risk_score} />
            <p className="mt-3 font-mono text-[10px] leading-relaxed text-ink-400">
              generated <FreshnessFrom timestamp={risk.generated_at} />
              <br />
              {dataSourceProviderLabel(riskKind)} · {risk.data_source}
            </p>
          </div>
        </div>
      </Card>

      {risk.connections.length ? (
        <div className="space-y-3">
          {risk.connections.map((connection, index) => (
            <ConnectionCard
              key={connection.id}
              analysis={connection}
              journeyId={risk.journey_id}
              defaultOpen={index === 0}
            />
          ))}
        </div>
      ) : (
        <EmptyState
          icon={<ShieldCheck className="h-5 w-5" />}
          title="No transfer points"
          description="This is a direct journey, so there is no connection risk to calculate. Fog Mode still tracks train running status."
          action={
            <Link href="/journeys" className={buttonClass("secondary", "sm")}>
              Back to journeys
            </Link>
          }
        />
      )}

      {risk.worst_risk === "high_risk" || risk.worst_risk === "missed" ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#f5c9b5] bg-[#fdeee6]/70 px-4 py-3.5">
          <p className="flex items-center gap-2 text-xs text-[#a33d16]">
            <GitBranch className="h-4 w-4" />
            This connection needs recovery options.
          </p>
          <Link href="/alternatives" className={buttonClass("secondary", "sm")}>
            Review alternatives <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      ) : null}

      <div className="flex items-center justify-center gap-2 font-mono text-[9px] uppercase tracking-[0.14em] text-ink-300">
        {riskKind === "live" ? (
          <ShieldCheck className="h-3 w-3" />
        ) : (
          <FlaskConical className="h-3 w-3" />
        )}
        {riskKind === "live"
          ? "live provider data · confirm with official displays"
          : riskKind === "mixed"
            ? "mixed provider and simulated data · not for real travel"
            : "simulated data · not for real travel"}
      </div>
    </div>
  );
}
