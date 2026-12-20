"""Personalised transfer requirement resolution.

A passenger profile may override three independent inputs to the deterministic
risk engine:

* walking requirement (walking only, never boarding allowance or safety buffer),
* boarding allowance (minutes before departure that boarding closes),
* safety buffer (personal margin on top of walking and boarding).

When a profile does not set a value, the provider estimate or configured
default is used and its origin is recorded. A profile override *replaces* the
provider walking estimate; it is never added to it. This prevents double
counting.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.core.config import settings
from app.models import TransferProfile, User

PLANNING_TIPS: dict[str, str] = {
    "family_with_children": (
        "Travelling with children: allow time for toilets, lifts and keeping the group "
        "together. Add walking minutes above if you need them."
    ),
    "elderly_companion": (
        "Travelling with an elderly companion: set walking minutes to your companion's "
        "real pace. Age alone is never used to guess mobility."
    ),
    "heavy_luggage": (
        "Heavy luggage: stairs and footbridges take longer. Set walking minutes to match "
        "your luggage and use lifts where available."
    ),
    "reduced_mobility": (
        "Reduced mobility: set walking minutes to your own real requirement and ask "
        "station staff about lifts or assistance."
    ),
    "wheelchair_assistance": (
        "Wheelchair assistance: confirm station assistance and lift access in advance. "
        "The walking estimate is yours to set; it is not assumed from this flag."
    ),
}

FLAG_LABELS: dict[str, str] = {
    "has_children": "Travelling with children",
    "travelling_with_elderly": "Travelling with an elderly companion",
    "heavy_luggage": "Heavy luggage",
    "reduced_mobility": "Reduced mobility",
    "wheelchair_assistance": "Wheelchair assistance required",
}

WALKING_SOURCE_PROFILE = "profile_walking_estimate"
WALKING_SOURCE_LEGACY = "manual_estimate"


@dataclass(frozen=True)
class ResolvedRequirements:
    """Effective inputs for one connection, with their origin."""

    walking_minutes: float | None
    walking_source: str
    walking_origin: str
    provider_walking_minutes: float | None
    provider_transfer_source: str
    boarding_allowance_minutes: int
    boarding_origin: str
    safety_buffer_minutes: float
    safety_origin: str
    profile: dict[str, Any] | None = None
    explanation: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "walking_minutes": self.walking_minutes,
            "walking_source": self.walking_source,
            "walking_origin": self.walking_origin,
            "provider_walking_minutes": self.provider_walking_minutes,
            "provider_transfer_source": self.provider_transfer_source,
            "walking_overridden": self.walking_origin == "profile",
            "boarding_allowance_minutes": self.boarding_allowance_minutes,
            "boarding_origin": self.boarding_origin,
            "safety_buffer_minutes": self.safety_buffer_minutes,
            "safety_origin": self.safety_origin,
            "profile": self.profile,
            "explanation": list(self.explanation),
        }


def profile_brief(profile: TransferProfile | None, origin: str) -> dict[str, Any] | None:
    if profile is None:
        return None
    return {
        "id": str(profile.id),
        "name": profile.name,
        "profile_type": profile.profile_type,
        "is_default": bool(profile.is_default),
        "origin": origin,
        "flags": [label for key, label in FLAG_LABELS.items() if getattr(profile, key)],
    }


def _profile_payload(profile: TransferProfile) -> dict[str, Any]:
    return {
        "id": str(profile.id) if profile.id is not None else None,
        "name": profile.name,
        "profile_type": profile.profile_type,
        "walking_minutes": profile.walking_minutes,
        "boarding_allowance_minutes": profile.boarding_allowance_minutes,
        "safety_buffer_minutes": profile.safety_buffer_minutes,
        "flags": [label for key, label in FLAG_LABELS.items() if getattr(profile, key)],
        "notes": profile.notes,
    }


def _planning_tips(
    profile: TransferProfile | None, flags: dict[str, bool] | None = None
) -> list[str]:
    tips: list[str] = []
    if profile is not None:
        if profile.profile_type in PLANNING_TIPS:
            tips.append(PLANNING_TIPS[profile.profile_type])
        for key, label in FLAG_LABELS.items():
            if getattr(profile, key) and key != profile.profile_type:
                tips.append(f"{label}: flags never change your required time automatically.")
        if profile.notes:
            tips.append(f"Passenger note: {profile.notes}")
    elif flags:
        for key, active in flags.items():
            if active:
                label = FLAG_LABELS.get(key, key)
                tips.append(f"{label}: flags never change your required time automatically.")
    return tips


def resolve_requirements(
    *,
    profile: TransferProfile | None,
    provider_walking_minutes: float | None,
    provider_transfer_source: str,
    user_safety_buffer_minutes: float | int | None,
    default_boarding_allowance_minutes: int | None = None,
    default_safety_buffer_minutes: float | None = None,
) -> ResolvedRequirements:
    """Resolve walking, boarding allowance and safety buffer without double counting."""
    boarding_default = (
        default_boarding_allowance_minutes
        if default_boarding_allowance_minutes is not None
        else int(settings.risk_boarding_cutoff_minutes)
    )
    safety_default = (
        float(default_safety_buffer_minutes)
        if default_safety_buffer_minutes is not None
        else float(settings.risk_safety_buffer_minutes)
    )
    explanation: list[str] = []

    # Walking requirement: profile override replaces the provider estimate.
    if profile is not None and profile.walking_minutes is not None:
        walking_minutes: float | None = float(profile.walking_minutes)
        walking_source = WALKING_SOURCE_PROFILE
        walking_origin = "profile"
        explanation.append(
            f"Walking requirement {profile.walking_minutes} min comes from profile "
            f"'{profile.name}'. It replaces the provider estimate"
            + (
                f" ({provider_walking_minutes:g} min)."
                if provider_walking_minutes is not None
                else " (no provider estimate applies to this comparison)."
            )
        )
    else:
        walking_minutes = provider_walking_minutes
        walking_source = provider_transfer_source
        walking_origin = "provider"
        if walking_minutes is None:
            explanation.append(
                "Walking requirement is unavailable: the provider has no estimate and the "
                "profile does not set one. It is never treated as zero."
            )
        else:
            explanation.append(
                f"Walking requirement {walking_minutes:g} min comes from the provider "
                f"({provider_transfer_source})."
            )

    # Boarding allowance: profile override or system default.
    if profile is not None and profile.boarding_allowance_minutes is not None:
        boarding = int(profile.boarding_allowance_minutes)
        boarding_origin = "profile"
        explanation.append(
            f"Boarding allowance {boarding} min comes from profile '{profile.name}'."
        )
    else:
        boarding = int(boarding_default)
        boarding_origin = "system_default"
        explanation.append(f"Boarding allowance {boarding} min uses the system default.")

    # Safety buffer: profile override, then the saved user preference, then system default.
    if profile is not None and profile.safety_buffer_minutes is not None:
        safety = float(profile.safety_buffer_minutes)
        safety_origin = "profile"
        explanation.append(f"Safety buffer {safety:g} min comes from profile '{profile.name}'.")
    elif user_safety_buffer_minutes is not None:
        safety = float(user_safety_buffer_minutes)
        safety_origin = "user_preference"
        explanation.append(f"Safety buffer {safety:g} min comes from your saved preference.")
    else:
        safety = safety_default
        safety_origin = "system_default"
        explanation.append(f"Safety buffer {safety:g} min uses the system default.")

    explanation.append(
        "Required time = walking + boarding allowance + safety buffer. Each value is "
        "counted once; the profile walking value replaces, and is never added to, the "
        "provider estimate."
    )
    explanation.extend(_planning_tips(profile))

    return ResolvedRequirements(
        walking_minutes=walking_minutes,
        walking_source=walking_source,
        walking_origin=walking_origin,
        provider_walking_minutes=provider_walking_minutes,
        provider_transfer_source=provider_transfer_source,
        boarding_allowance_minutes=boarding,
        boarding_origin=boarding_origin,
        safety_buffer_minutes=safety,
        safety_origin=safety_origin,
        profile=_profile_payload(profile) if profile is not None else None,
        explanation=explanation,
    )


def resolve_journey_profile(
    db, journey, user: User | None = None  # type: ignore[no-untyped-def]
) -> tuple[TransferProfile | None, str]:
    """Return the profile that applies to a journey and why.

    Priority: the journey's assigned profile, then the passenger's default
    profile, then no profile (legacy user preference only).
    """
    from sqlalchemy import select

    owner = user or journey.user
    if journey.transfer_profile_id is not None:
        profile = db.get(TransferProfile, journey.transfer_profile_id)
        if profile is not None and owner is not None and profile.user_id == owner.id:
            return profile, "journey"
    query = select(TransferProfile).where(TransferProfile.user_id == owner.id)
    if journey.transfer_profile_id is not None:
        # Ignore a dangling/stale id; fall back to the default profile below.
        pass
    profile = db.scalar(
        query.where(TransferProfile.is_default.is_(True)).order_by(TransferProfile.created_at.asc())
    )
    if profile is not None:
        return profile, "default"
    return None, "none"
