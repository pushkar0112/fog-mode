import type { ConnectionAnalysis, PersonalisationInfo, TransferProfileInput } from "@/types/api";

export const PROFILE_TYPE_LABELS: Record<string, string> = {
  individual: "Individual traveller",
  family_with_children: "Family with children",
  elderly_companion: "Travelling with an elderly companion",
  heavy_luggage: "Heavy luggage",
  reduced_mobility: "Reduced mobility",
  wheelchair_assistance: "Wheelchair assistance",
  custom: "Custom profile",
};

export const PROFILE_FLAGS: {
  key: keyof Pick<
    TransferProfileInput,
    | "has_children"
    | "travelling_with_elderly"
    | "heavy_luggage"
    | "reduced_mobility"
    | "wheelchair_assistance"
  >;
  label: string;
  description: string;
}[] = [
  {
    key: "has_children",
    label: "Travelling with children",
    description: "Planning tip only. Add walking minutes if you need more time.",
  },
  {
    key: "travelling_with_elderly",
    label: "Travelling with an elderly companion",
    description: "Age never sets your mobility. Enter the real walking requirement.",
  },
  {
    key: "heavy_luggage",
    label: "Heavy luggage",
    description: "Bags slow stairs and footbridges. Enter the walking time you expect.",
  },
  {
    key: "reduced_mobility",
    label: "Reduced mobility",
    description: "Enter your own walking requirement. Nothing is assumed from this flag.",
  },
  {
    key: "wheelchair_assistance",
    label: "Wheelchair assistance required",
    description: "Confirm assistance with station staff. Enter your own walking time.",
  },
];

export function profileTypeLabel(value: string): string {
  return PROFILE_TYPE_LABELS[value] ?? value;
}

export function walkingOriginLabel(origin: string | undefined | null): string {
  switch (origin) {
    case "profile":
      return "from profile";
    case "provider":
      return "from provider";
    case "manual_estimate":
      return "manual";
    case "user_preference":
      return "saved preference";
    case "system_default":
      return "system default";
    default:
      return origin ? origin.replace(/_/g, " ") : "not stated";
  }
}

export function profileOriginLabel(origin: string | undefined | null): string {
  switch (origin) {
    case "journey":
      return "Assigned to this journey";
    case "default":
      return "Your default profile";
    case "none":
      return "No profile — provider estimate and saved preference";
    case "comparison":
      return "Comparison demo";
    default:
      return origin ? origin.replace(/_/g, " ") : "Not stated";
  }
}

export function personalisationExplanation(
  info: PersonalisationInfo | undefined | null,
): string[] {
  if (!info) return [];
  if (Array.isArray(info.explanation) && info.explanation.length > 0) {
    return info.explanation;
  }
  return [];
}

export function walkingRequirementOf(analysis: ConnectionAnalysis): number | null {
  if (analysis.walking_requirement_minutes !== undefined) {
    return analysis.walking_requirement_minutes;
  }
  return analysis.transfer_minutes;
}

export function personalisedRequiredOf(analysis: ConnectionAnalysis): number | null {
  if (analysis.personalised_required_minutes !== undefined) {
    return analysis.personalised_required_minutes;
  }
  const walking = walkingRequirementOf(analysis);
  if (walking === null) return null;
  const boarding = analysis.boarding_allowance_minutes ?? analysis.boarding_cutoff_minutes;
  return Math.round((walking + boarding + analysis.safety_buffer_minutes) * 10) / 10;
}

export function extraDelayToleranceOf(analysis: ConnectionAnalysis): number {
  if (analysis.additional_delay_tolerance_minutes !== undefined) {
    return analysis.additional_delay_tolerance_minutes;
  }
  if (analysis.risk_level === "missed" || analysis.risk_level === "unknown") return 0;
  return Math.max(0, analysis.connection_buffer_minutes ?? 0);
}

export function formatMinuteValue(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  const rounded = Math.round(value * 10) / 10;
  return Number.isInteger(rounded) ? `${rounded} min` : `${rounded.toFixed(1)} min`;
}
