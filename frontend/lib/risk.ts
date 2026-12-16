import type { ConnectionAnalysis, RiskLevel } from "@/types/api";

export interface RiskStyle {
  label: string;
  short: string;
  description: string;
  text: string;
  bg: string;
  border: string;
  dot: string;
  bar: string;
  ring: string;
  accent: string;
}

export const RISK_STYLES: Record<RiskLevel, RiskStyle> = {
  safe: {
    label: "Safe",
    short: "Safe",
    description: "Comfortable buffer remains after transfer and boarding cutoff.",
    text: "text-signal-700",
    bg: "bg-signal-50",
    border: "border-signal-200",
    dot: "bg-signal-500",
    bar: "bg-signal-500",
    ring: "ring-signal-300/50",
    accent: "text-signal-600",
  },
  caution: {
    label: "Caution",
    short: "Caution",
    description: "The connection works, but the buffer is thin. Keep watching.",
    text: "text-amber-ink",
    bg: "bg-amber-mist",
    border: "border-[#f0d69b]",
    dot: "bg-[#c58a12]",
    bar: "bg-[#d79b20]",
    ring: "ring-[#e6c477]/60",
    accent: "text-[#a06a06]",
  },
  high_risk: {
    label: "High risk",
    short: "High risk",
    description: "A small extra delay would likely break the connection.",
    text: "text-[#a33d16]",
    bg: "bg-[#fdeee6]",
    border: "border-[#f5c9b5]",
    dot: "bg-[#d9602c]",
    bar: "bg-[#d9602c]",
    ring: "ring-[#f0b295]/60",
    accent: "text-[#bf4c1c]",
  },
  missed: {
    label: "Missed",
    short: "Missed",
    description: "Arrival is past the onward train's boarding cutoff.",
    text: "text-[#a11d3c]",
    bg: "bg-[#fdeaef]",
    border: "border-[#f4bfcd]",
    dot: "bg-[#c82d52]",
    bar: "bg-[#c82d52]",
    ring: "ring-[#eda5b6]/60",
    accent: "text-[#b02446]",
  },
  unknown: {
    label: "Unverified",
    short: "Unknown",
    description: "Data is missing or stale, so no safe conclusion is possible.",
    text: "text-ink-600",
    bg: "bg-mist-100",
    border: "border-ink-300/40",
    dot: "bg-ink-400",
    bar: "bg-ink-400",
    ring: "ring-ink-300/40",
    accent: "text-ink-500",
  },
};

export const RISK_ORDER: RiskLevel[] = ["missed", "high_risk", "caution", "unknown", "safe"];

export function riskStyle(level: RiskLevel | string | null | undefined): RiskStyle {
  if (level && level in RISK_STYLES) {
    return RISK_STYLES[level as RiskLevel];
  }
  return RISK_STYLES.unknown;
}

export function riskRank(level: RiskLevel | string): number {
  const index = RISK_ORDER.indexOf(level as RiskLevel);
  return index === -1 ? RISK_ORDER.length : index;
}

export function worstRisk(levels: (RiskLevel | string)[]): RiskLevel {
  let worst: RiskLevel = "safe";
  for (const level of levels) {
    if (riskRank(level) < riskRank(worst)) worst = level as RiskLevel;
  }
  return worst;
}

export function feasibilityLabel(feasibility: string): string {
  const labels: Record<string, string> = {
    feasible: "Feasible",
    marginal: "Marginal",
    infeasible: "Not feasible",
    unknown: "Unverified",
  };
  return labels[feasibility] ?? feasibility;
}

export function confidenceLabel(confidence: string): string {
  const labels: Record<string, string> = {
    high: "High confidence",
    medium: "Medium confidence",
    low: "Low confidence",
  };
  return labels[confidence] ?? confidence;
}

export function riskSummary(analysis: ConnectionAnalysis): string {
  if (analysis.connection_buffer_minutes === null) {
    return "Buffer cannot be calculated from the available data.";
  }
  return `${analysis.connection_buffer_minutes > 0 ? "+" : ""}${Math.round(
    analysis.connection_buffer_minutes,
  )} min buffer after transfer and cutoff`;
}

export function isRiskAlert(level: RiskLevel | string): boolean {
  return level === "high_risk" || level === "missed" || level === "caution" || level === "unknown";
}
