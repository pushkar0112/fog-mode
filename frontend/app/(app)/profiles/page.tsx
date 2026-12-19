"use client";

import { useState } from "react";
import Link from "next/link";
import useSWR, { useSWRConfig } from "swr";
import {
  ArrowRight,
  Check,
  FlaskConical,
  Pencil,
  Plus,
  Save,
  Star,
  Trash2,
  UserRound,
  Users,
} from "lucide-react";
import { api } from "@/services/api";
import type {
  CompareConnectionsResponse,
  TransferProfile,
  TransferProfileInput,
} from "@/types/api";
import { cn } from "@/lib/cn";
import { localISODate } from "@/lib/format";
import {
  PROFILE_FLAGS,
  PROFILE_TYPE_LABELS,
  formatMinuteValue,
  profileTypeLabel,
} from "@/lib/personalisation";
import { useToast } from "@/components/ui/toast";
import { Card, CardHeader, EmptyState, SectionHeading } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button, buttonClass } from "@/components/ui/button";
import { Field, Input, Select, Switch, Textarea } from "@/components/ui/field";
import { ErrorState, PageSkeleton } from "@/components/ui/skeleton";
import { PassengerComparison } from "@/components/personalisation/passenger-comparison";

interface FormState {
  name: string;
  profile_type: string;
  walking_minutes: string;
  boarding_allowance_minutes: string;
  safety_buffer_minutes: string;
  has_children: boolean;
  travelling_with_elderly: boolean;
  heavy_luggage: boolean;
  reduced_mobility: boolean;
  wheelchair_assistance: boolean;
  is_default: boolean;
  notes: string;
}

const EMPTY_FORM: FormState = {
  name: "",
  profile_type: "individual",
  walking_minutes: "",
  boarding_allowance_minutes: "",
  safety_buffer_minutes: "",
  has_children: false,
  travelling_with_elderly: false,
  heavy_luggage: false,
  reduced_mobility: false,
  wheelchair_assistance: false,
  is_default: false,
  notes: "",
};

function formFromProfile(profile: TransferProfile): FormState {
  return {
    name: profile.name,
    profile_type: profile.profile_type,
    walking_minutes: profile.walking_minutes === null ? "" : String(profile.walking_minutes),
    boarding_allowance_minutes:
      profile.boarding_allowance_minutes === null
        ? ""
        : String(profile.boarding_allowance_minutes),
    safety_buffer_minutes:
      profile.safety_buffer_minutes === null ? "" : String(profile.safety_buffer_minutes),
    has_children: profile.has_children,
    travelling_with_elderly: profile.travelling_with_elderly,
    heavy_luggage: profile.heavy_luggage,
    reduced_mobility: profile.reduced_mobility,
    wheelchair_assistance: profile.wheelchair_assistance,
    is_default: profile.is_default,
    notes: profile.notes ?? "",
  };
}

function parseOptionalNumber(value: string, label: string): number | null {
  const trimmed = value.trim();
  if (!trimmed) return null;
  const parsed = Number(trimmed);
  if (!Number.isFinite(parsed) || parsed < 0) {
    throw new Error(`${label} must be a number of 0 or more.`);
  }
  return Math.round(parsed);
}

function toPayload(form: FormState): TransferProfileInput {
  return {
    name: form.name.trim(),
    profile_type: form.profile_type,
    walking_minutes: parseOptionalNumber(form.walking_minutes, "Walking minutes"),
    boarding_allowance_minutes: parseOptionalNumber(
      form.boarding_allowance_minutes,
      "Boarding allowance",
    ),
    safety_buffer_minutes: parseOptionalNumber(form.safety_buffer_minutes, "Safety buffer"),
    has_children: form.has_children,
    travelling_with_elderly: form.travelling_with_elderly,
    heavy_luggage: form.heavy_luggage,
    reduced_mobility: form.reduced_mobility,
    wheelchair_assistance: form.wheelchair_assistance,
    is_default: form.is_default,
    notes: form.notes.trim() || null,
  };
}

function demonstrationPayload() {
  // Today's date in IST, with an illustrative 11:30 arrival and 13:00 departure.
  const day = localISODate();
  return {
    first_train_number: "FM1001",
    connecting_train_number: "FM2001",
    interchange_station_code: "MAS",
    interchange_station_name: "MGR Chennai Central",
    first_train_scheduled_arrival: `${day}T11:30:00+05:30`,
    first_delay_minutes: 45,
    connecting_scheduled_departure: `${day}T13:00:00+05:30`,
    connecting_delay_minutes: 0,
    data_source: "simulated",
    is_live: false,
    provider_confidence: 0.9,
    passengers: [
      {
        label: "Passenger A",
        profile_type: "individual",
        walking_minutes: 12,
        boarding_allowance_minutes: 10,
        safety_buffer_minutes: 8,
      },
      {
        label: "Passenger B",
        profile_type: "heavy_luggage",
        walking_minutes: 30,
        boarding_allowance_minutes: 10,
        safety_buffer_minutes: 8,
        heavy_luggage: true,
      },
    ],
  };
}

export default function ProfilesPage() {
  const { toast } = useToast();
  const { mutate: globalMutate } = useSWRConfig();
  const { data, error, isLoading, mutate } = useSWR("/transfer-profiles", api.transferProfiles);
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const {
    data: comparison,
    error: comparisonError,
    isLoading: comparisonLoading,
    mutate: rerunComparison,
  } = useSWR<CompareConnectionsResponse>(
    "/connections/compare-demo",
    () => api.compareConnections(demonstrationPayload()),
    { revalidateOnFocus: false },
  );

  const update = <K extends keyof FormState>(key: K, value: FormState[K]) =>
    setForm((current) => ({ ...current, [key]: value }));

  function startEdit(profile: TransferProfile) {
    setEditingId(profile.id);
    setForm(formFromProfile(profile));
    setFormError(null);
    if (typeof window !== "undefined") {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  }

  function resetForm() {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setFormError(null);
  }

  async function refreshAll() {
    await mutate();
    await globalMutate((key) => typeof key === "string" && key !== "/transfer-profiles", undefined, {
      revalidate: true,
    });
  }

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setFormError(null);
    if (!form.name.trim()) {
      setFormError("Give this profile a name.");
      return;
    }
    let payload: TransferProfileInput;
    try {
      payload = toPayload(form);
    } catch (caught) {
      setFormError(caught instanceof Error ? caught.message : "Check the values.");
      return;
    }
    setSaving(true);
    try {
      if (editingId) {
        await api.updateTransferProfile(editingId, payload);
        toast({
          title: "Profile updated",
          message: "Journeys using this profile were recalculated.",
          tone: "success",
        });
      } else {
        await api.createTransferProfile(payload);
        toast({
          title: "Profile created",
          message: "Assign it to a journey or make it your default.",
          tone: "success",
        });
      }
      resetForm();
      await refreshAll();
    } catch (caught) {
      setFormError(caught instanceof Error ? caught.message : "Could not save profile.");
    } finally {
      setSaving(false);
    }
  }

  async function makeDefault(profile: TransferProfile) {
    setBusyId(profile.id);
    try {
      await api.setDefaultTransferProfile(profile.id);
      await refreshAll();
      toast({
        title: "Default profile updated",
        message: `${profile.name} now applies to journeys without an assigned profile.`,
        tone: "success",
      });
    } catch (caught) {
      toast({
        title: "Could not set default",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setBusyId(null);
    }
  }

  async function remove(profile: TransferProfile) {
    if (
      !window.confirm(
        `Delete “${profile.name}”? Journeys using it will fall back to your default or provider estimate.`,
      )
    ) {
      return;
    }
    setBusyId(profile.id);
    try {
      await api.deleteTransferProfile(profile.id);
      if (editingId === profile.id) resetForm();
      await refreshAll();
      toast({ title: "Profile deleted", tone: "success" });
    } catch (caught) {
      toast({
        title: "Could not delete profile",
        message: caught instanceof Error ? caught.message : "Unknown error",
        tone: "error",
      });
    } finally {
      setBusyId(null);
    }
  }

  if (isLoading) return <PageSkeleton />;
  if (error || !data) {
    return (
      <ErrorState
        title="Profiles unavailable"
        message={error instanceof Error ? error.message : "Could not load transfer profiles."}
        onRetry={() => mutate()}
      />
    );
  }

  const profiles = data.items;

  return (
    <div className="space-y-6">
      <SectionHeading
        eyebrow="Personalised connection intelligence"
        title="Your transfer profile"
        description="Tell Fog Mode how much time you need to change trains. Walking requirement, boarding allowance and safety buffer are counted once each, so two passengers on the same train can get different recommendations."
        action={
          <>
            <Link href="/journeys" className={buttonClass("secondary", "sm")}>
              <ArrowRight className="h-3.5 w-3.5" /> Open journeys
            </Link>
            <Button
              size="sm"
              variant="secondary"
              onClick={resetForm}
              icon={<Plus className="h-3.5 w-3.5" />}
            >
              New profile
            </Button>
          </>
        }
      />

      <Card className="p-5 sm:p-6">
        <CardHeader
          eyebrow="Signature demonstration"
          title="Same train, same delay, different passenger needs"
          subtitle="An illustrative 11:30 arrival with a 45-minute delay and a 13:00 connection. Both results are calculated by the real backend risk engine."
          action={
            <Button
              variant="secondary"
              size="sm"
              loading={comparisonLoading}
              onClick={() => void rerunComparison()}
              icon={<FlaskConical className="h-3.5 w-3.5" />}
            >
              Run comparison
            </Button>
          }
        />
        <div className="mt-5">
          {comparisonError ? (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#f5c9b5] bg-[#fdeee6] px-4 py-3 text-xs text-[#a33d16]">
              <span>
                {comparisonError instanceof Error
                  ? comparisonError.message
                  : "Comparison failed."}
              </span>
              <Button variant="secondary" size="sm" onClick={() => void rerunComparison()}>
                Retry
              </Button>
            </div>
          ) : comparison ? (
            <PassengerComparison result={comparison} />
          ) : (
            <p className="text-xs text-ink-400">Running the backend comparison…</p>
          )}
        </div>
      </Card>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1.15fr_0.85fr]">
        <div className="min-w-0 space-y-4">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold tracking-[-0.02em] text-ink-900">
                Saved profiles
              </h2>
              <p className="mt-0.5 text-[11px] text-ink-400">
                One profile can be your default. A journey can override it.
              </p>
            </div>
            <Badge tone="outline">
              {profiles.length} profile{profiles.length === 1 ? "" : "s"}
            </Badge>
          </div>

          {profiles.length === 0 ? (
            <EmptyState
              icon={<Users className="h-5 w-5" />}
              title="No transfer profiles yet"
              description="Create a profile to set your walking requirement, boarding allowance and safety buffer. Without one, Fog Mode uses the provider estimate and your saved safety buffer."
            />
          ) : (
            <div className="space-y-3">
              {profiles.map((profile) => (
                <article
                  key={profile.id}
                  className={cn(
                    "rounded-2xl border bg-white p-4",
                    profile.is_default ? "border-signal-300" : "border-ink-900/[0.08]",
                  )}
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="flex min-w-0 items-start gap-3">
                      <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-mist-100 text-ink-500">
                        <UserRound className="h-4 w-4" />
                      </span>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <h3 className="text-sm font-semibold text-ink-900">{profile.name}</h3>
                          {profile.is_default ? (
                            <Badge tone="signal">
                              <Star className="h-3 w-3" /> default
                            </Badge>
                          ) : null}
                          <Badge tone="outline">{profileTypeLabel(profile.profile_type)}</Badge>
                        </div>
                        <p className="mt-1 font-mono text-[10px] text-ink-500">
                          walking:{" "}
                          {profile.walking_minutes === null
                            ? "provider estimate"
                            : formatMinuteValue(profile.walking_minutes)}{" "}
                          · boarding:{" "}
                          {profile.boarding_allowance_minutes === null
                            ? "system default"
                            : formatMinuteValue(profile.boarding_allowance_minutes)}{" "}
                          · safety:{" "}
                          {profile.safety_buffer_minutes === null
                            ? "saved preference"
                            : formatMinuteValue(profile.safety_buffer_minutes)}
                        </p>
                        {profile.notes ? (
                          <p className="mt-1.5 text-[11px] leading-relaxed text-ink-400">
                            {profile.notes}
                          </p>
                        ) : null}
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {!profile.is_default ? (
                        <Button
                          variant="ghost"
                          size="sm"
                          loading={busyId === profile.id}
                          onClick={() => void makeDefault(profile)}
                          icon={<Star className="h-3.5 w-3.5" />}
                        >
                          Set default
                        </Button>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-signal-700">
                          <Check className="h-3.5 w-3.5" /> Used by default
                        </span>
                      )}
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => startEdit(profile)}
                        icon={<Pencil className="h-3.5 w-3.5" />}
                      >
                        Edit
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        disabled={busyId === profile.id}
                        onClick={() => void remove(profile)}
                        aria-label={`Delete ${profile.name}`}
                        icon={<Trash2 className="h-3.5 w-3.5" />}
                      >
                        Delete
                      </Button>
                    </div>
                  </div>
                  <p className="mt-3 text-[11px] leading-relaxed text-ink-400">
                    Walking values are your own requirements. Flags such as travelling with
                    children, elderly companions, luggage or mobility needs add planning notes
                    only; they never set your mobility or change the numbers automatically.
                  </p>
                </article>
              ))}
            </div>
          )}
        </div>

        <div className="min-w-0">
          <Card className="p-5 sm:p-6">
            <CardHeader
              eyebrow={editingId ? "Edit profile" : "New profile"}
              title={editingId ? "Update transfer requirements" : "Create a transfer profile"}
              subtitle="Leave a value empty to use the provider estimate or system default. Everything is editable."
              action={
                editingId ? (
                  <Button variant="ghost" size="sm" onClick={resetForm}>
                    Cancel
                  </Button>
                ) : undefined
              }
            />
            <form onSubmit={save} className="mt-5 space-y-4">
              <Field label="Profile name" htmlFor="profile-name" required>
                <Input
                  id="profile-name"
                  value={form.name}
                  onChange={(event) => update("name", event.target.value)}
                  placeholder="e.g. Travelling with Amma"
                  maxLength={80}
                  required
                />
              </Field>

              <Field
                label="Traveller description"
                htmlFor="profile-type"
                hint="tips only, not assumptions"
              >
                <Select
                  id="profile-type"
                  value={form.profile_type}
                  onChange={(event) => update("profile_type", event.target.value)}
                >
                  {Object.entries(PROFILE_TYPE_LABELS).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </Select>
              </Field>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <Field
                  label="Walking (min)"
                  htmlFor="profile-walking"
                  hint="blank = provider"
                >
                  <Input
                    id="profile-walking"
                    type="number"
                    inputMode="numeric"
                    min={0}
                    max={180}
                    value={form.walking_minutes}
                    onChange={(event) => update("walking_minutes", event.target.value)}
                    placeholder="provider"
                  />
                </Field>
                <Field
                  label="Boarding (min)"
                  htmlFor="profile-boarding"
                  hint="blank = 10"
                >
                  <Input
                    id="profile-boarding"
                    type="number"
                    inputMode="numeric"
                    min={0}
                    max={60}
                    value={form.boarding_allowance_minutes}
                    onChange={(event) => update("boarding_allowance_minutes", event.target.value)}
                    placeholder="10"
                  />
                </Field>
                <Field label="Safety (min)" htmlFor="profile-safety" hint="blank = saved">
                  <Input
                    id="profile-safety"
                    type="number"
                    inputMode="numeric"
                    min={0}
                    max={60}
                    value={form.safety_buffer_minutes}
                    onChange={(event) => update("safety_buffer_minutes", event.target.value)}
                    placeholder="8"
                  />
                </Field>
              </div>

              <div className="rounded-xl border border-ink-900/[0.07] bg-mist-50 px-3.5 py-1">
                {PROFILE_FLAGS.map((flag) => (
                  <Switch
                    key={flag.key}
                    id={`profile-${flag.key}`}
                    checked={form[flag.key]}
                    onChange={(value) => update(flag.key, value)}
                    label={flag.label}
                    description={flag.description}
                  />
                ))}
              </div>

              <Field label="Notes (optional)" htmlFor="profile-notes">
                <Textarea
                  id="profile-notes"
                  value={form.notes}
                  onChange={(event) => update("notes", event.target.value)}
                  maxLength={500}
                  placeholder="Example: Use lifts at Chennai Central; 30 min walk with two bags."
                />
              </Field>

              <div className="rounded-xl border border-ink-900/[0.07] px-3.5 py-1">
                <Switch
                  id="profile-default"
                  checked={form.is_default}
                  onChange={(value) => update("is_default", value)}
                  label="Make this my default profile"
                  description="Applies to journeys without an assigned profile. Only one profile can be the default."
                />
              </div>

              {formError ? (
                <p
                  role="alert"
                  className="rounded-xl border border-[#f5c9b5] bg-[#fdeee6] px-3.5 py-2.5 text-xs text-[#a33d16]"
                >
                  {formError}
                </p>
              ) : null}

              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="submit"
                  loading={saving}
                  icon={<Save className="h-4 w-4" />}
                >
                  {editingId ? "Save profile" : "Create profile"}
                </Button>
                {editingId ? (
                  <Button type="button" variant="ghost" onClick={resetForm}>
                    Cancel edit
                  </Button>
                ) : null}
              </div>
              <p className="text-[11px] leading-relaxed text-ink-400">
                Required time = walking + boarding allowance + safety buffer. The walking value
                replaces the provider estimate; it is never added to it. Saving recalculates
                journeys that use this profile.
              </p>
            </form>
          </Card>
        </div>
      </div>
    </div>
  );
}
