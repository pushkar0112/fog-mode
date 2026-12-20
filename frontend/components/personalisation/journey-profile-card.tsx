"use client";

import { useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { UserRound } from "lucide-react";
import { api } from "@/services/api";
import type { JourneyDetail } from "@/types/api";
import { profileOriginLabel, profileTypeLabel } from "@/lib/personalisation";
import { useToast } from "@/components/ui/toast";
import { Card } from "@/components/ui/card";
import { Select } from "@/components/ui/field";
import { Badge } from "@/components/ui/badge";

export function JourneyProfileCard({
  journey,
  onChanged,
}: {
  journey: JourneyDetail;
  onChanged: () => Promise<void> | void;
}) {
  const { toast } = useToast();
  const { data, error } = useSWR("/transfer-profiles", api.transferProfiles);
  const [busy, setBusy] = useState(false);
  const active = journey.transfer_profile ?? null;
  const selectedValue = active?.origin === "journey" ? active.id : "";

  async function change(value: string) {
    setBusy(true);
    try {
      const result = await api.assignJourneyProfile(journey.id, value || null);
      await onChanged();
      const profile = result.journey.transfer_profile;
      toast({
        title: value ? "Transfer profile applied" : "Profile assignment cleared",
        message: profile
          ? `Using “${profile.name}” (${profileOriginLabel(profile.origin).toLowerCase()}). Journey recalculated.`
          : "Using the provider estimate and your saved safety buffer.",
        tone: "success",
      });
    } catch (caught) {
      toast({
        title: "Could not update profile",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="p-5">
      <div className="flex items-start justify-between gap-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-ink-900">
          <UserRound className="h-4 w-4 text-signal-600" /> Transfer profile
        </h2>
        <Link
          href="/profiles"
          className="text-[11px] font-semibold text-signal-700 hover:text-signal-600"
        >
          Manage profiles
        </Link>
      </div>

      <label
        htmlFor="journey-transfer-profile"
        className="mt-3 block text-[11px] font-medium text-ink-500"
      >
        Personal transfer requirements for this journey
      </label>
      <div className="mt-1.5">
        <Select
          id="journey-transfer-profile"
          value={selectedValue}
          disabled={busy || Boolean(error)}
          onChange={(event) => void change(event.target.value)}
        >
          <option value="">
            {active?.origin === "default"
              ? `Default profile · ${active.name}`
              : "Default / provider estimate"}
          </option>
          {(data?.items ?? []).map((profile) => (
            <option key={profile.id} value={profile.id}>
              {profile.name}
              {profile.is_default ? " (default)" : ""}
            </option>
          ))}
        </Select>
      </div>

      {active ? (
        <div className="mt-3 rounded-xl border border-ink-900/[0.07] bg-mist-50 px-3.5 py-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-ink-800">{active.name}</span>
            <Badge tone={active.origin === "journey" ? "signal" : "outline"}>
              {profileOriginLabel(active.origin)}
            </Badge>
          </div>
          <p className="mt-1 text-[11px] text-ink-400">
            {profileTypeLabel(active.profile_type)}
            {active.flags.length ? ` · ${active.flags.join(", ")}` : ""}
          </p>
          <p className="mt-2 text-[11px] leading-relaxed text-ink-400">
            The connection analysis below uses this profile&apos;s walking, boarding and safety
            values. Open “Why this result?” on a connection to see where each value comes from.
          </p>
        </div>
      ) : (
        <p className="mt-3 rounded-xl border border-ink-900/[0.07] bg-mist-50 px-3.5 py-3 text-[11px] leading-relaxed text-ink-400">
          {error
            ? "Profiles could not be loaded. The provider estimate and your saved safety buffer are still used."
            : "No profile applies. The provider walking estimate, the 10-minute boarding allowance and your saved safety buffer are used."}
        </p>
      )}
    </Card>
  );
}
