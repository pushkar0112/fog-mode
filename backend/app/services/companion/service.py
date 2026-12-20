"""Contextual travel companion orchestration.

The companion answers from real backend tools only. It uses Amazon Bedrock when
available and otherwise a deterministic, localised intent matcher. The reply
always states which provider produced it. Plan changes are never applied here:
a replan is returned as a confirmation-gated action for the passenger.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import format_ist_time
from app.core.errors import AppError, NotFoundError
from app.models import Journey, User
from app.schemas.companion import CompanionMessageRequest
from app.services.companion import provider as bedrock_provider
from app.services.companion.i18n import (
    GREETING_WORDS,
    LANGUAGES,
    QUICK_PROMPTS,
    SUGGESTIONS,
    t,
)
from app.services.companion.tools import CompanionTools
from app.services.journeys import get_journey
from app.services.rescue import TICKET_DISCLAIMER

logger = logging.getLogger(__name__)

COACH_RE = re.compile(r"\b(b\d{1,2})\b", re.IGNORECASE)
BERTH_NUMBER_RE = re.compile(r"\b(\d{1,2})\b")

HELP_WORDS = (
    "help",
    "what can you do",
    "how do you work",
    "मदद",
    "सहायता",
    "क्या कर सकते",
    "సహాయం",
    "ఏం చేయగలవు",
)
BERTH_WORDS = ("berth", "seat", "बर्थ", "सीट", "బెర్త్", "సీటు")
COACH_WORDS = ("coach", "bogie", "कोच", "बोगी", "కోచ్")
BOOKING_WORDS = ("booking", "booked", "बुकिंग", "बुक", "బుకింగ్")
BOARDING_WORDS = (
    "boarding",
    "navigator",
    "3d",
    "cutaway",
    "train model",
    "बोर्डिंग",
    "नेविगेटर",
    "3डी",
    "నావిగేటర్",
    "బోర్డింగ్",
    "3డి",
)
ALT_WORDS = (
    "replan",
    "alternative",
    "rescue",
    "switch",
    "change my plan",
    "another train",
    "other train",
    "next train",
    "विकल्प",
    "बचाव",
    "बदल",
    "ప్రత్యామ్నాయం",
    "రక్షణ",
    "మార్చు",
    "మార్పు",
)
EXPLAIN_WORDS = (
    "why",
    "explain",
    "reason",
    "because",
    "क्यों",
    "कारण",
    "समझा",
    "ఎందుకు",
    "కారణం",
    "వివరించు",
)
RISK_WORDS = (
    "risk",
    "safe",
    "caution",
    "miss",
    "connection",
    "buffer",
    "margin",
    "transfer",
    "जोखिम",
    "रिस्क",
    "सुरक्षित",
    "कनेक्शन",
    "రిస్క్",
    "కనెక్షన్",
    "ప్రమాదం",
)
STATUS_WORDS = (
    "delay",
    "late",
    "status",
    "platform",
    "running",
    "when",
    "time",
    "train",
    "देरी",
    "स्थिति",
    "प्लेटफ़ॉर्म",
    "ट्रेन",
    "कब",
    "ఆలస్యం",
    "స్థితి",
    "ప్లాట్‌ఫారమ్",
    "రైలు",
    "ఎప్పుడు",
)
JOURNEY_WORDS = (
    "journey",
    "trip",
    "itinerary",
    "summary",
    "my plan",
    "यात्रा",
    "योजना",
    "ప్రయాణం",
    "సారాంశం",
)


def _has_any(text: str, words: tuple[str, ...]) -> bool:
    return any(word in text for word in words)


def _is_greeting(text: str) -> bool:
    cleaned = re.sub(r"[^\w\s\u0900-\u097F\u0C00-\u0C7F]", " ", text).strip()
    if not cleaned:
        return False
    first = cleaned.split()[0]
    return first in GREETING_WORDS or cleaned in GREETING_WORDS


def _num(value: Any) -> str:
    if isinstance(value, bool) or value is None:
        return "unknown"
    if isinstance(value, (int, float)):
        return f"{value:g}"
    return str(value)


def _clock(value: str | None) -> str:
    if not value:
        return "unknown"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return format_ist_time(parsed)
    except ValueError:
        return value


def _deterministic(
    tools: CompanionTools, message: str, language: str
) -> tuple[str, str]:
    """Match the message to a backend tool and build a localised reply."""
    text = message.lower()
    say = lambda key, **kwargs: t(language, key, **kwargs)  # noqa: E731

    if tools.journey is None:
        if _is_greeting(text):
            return "greeting", f"{say('greeting')} {say('no_journey')}"
        if _has_any(text, HELP_WORDS):
            return "help", f"{say('help')} {say('no_journey')}"
        return "no_journey", say("no_journey")

    if _is_greeting(text) and len(text.split()) <= 4:
        return "greeting", say("greeting")

    if _has_any(text, HELP_WORDS) and not _has_any(
        text,
        RISK_WORDS
        + STATUS_WORDS
        + ALT_WORDS
        + BERTH_WORDS
        + COACH_WORDS
        + BOARDING_WORDS
        + BOOKING_WORDS
        + JOURNEY_WORDS,
    ):
        return "help", say("help")

    coach_match = COACH_RE.search(text)
    explicit_coach = coach_match.group(1).upper() if coach_match else None

    # Berth / seat highlight (booked berth or an explicit berth number).
    if _has_any(text, BERTH_WORDS):
        boarding = tools.boarding()
        leg = tools._pick_leg(boarding) if boarding else None  # noqa: SLF001
        booking = leg.get("booking") if leg else None
        berth_match = BERTH_NUMBER_RE.search(text)
        berth_number = int(berth_match.group(1)) if berth_match else None
        if booking is None and berth_number is None:
            tools.open_boarding()
            return "boarding", say("no_booking")
        result = tools.highlight_seat(coach=explicit_coach, berth_number=berth_number)
        if "error" in result:
            return "highlight_seat", result["error"]
        return "highlight_seat", say(
            "highlight_seat",
            coach=result["coach"],
            berth=result["berth_number"],
            number=result["train_number"],
        )

    # Coach highlight.
    if _has_any(text, COACH_WORDS) or explicit_coach:
        boarding = tools.boarding()
        leg = tools._pick_leg(boarding) if boarding else None  # noqa: SLF001
        booking = leg.get("booking") if leg else None
        if booking is None and explicit_coach is None:
            tools.open_boarding()
            return "boarding", say("no_booking")
        result = tools.highlight_coach(coach=explicit_coach)
        if "error" in result:
            return "highlight_coach", result["error"]
        return "highlight_coach", say(
            "highlight_coach", coach=result["coach"], number=result["train_number"]
        )

    # Booking details.
    if _has_any(text, BOOKING_WORDS):
        data = tools.get_boarding_details()
        if "error" in data:
            return "boarding_details", data["error"]
        booked = [leg for leg in data["legs"] if leg["booking"]]
        if not booked:
            tools.open_boarding()
            return "boarding_details", say("no_booking")
        lines = [
            say(
                "booking_info",
                number=leg["train_number"],
                coach=leg["booking"]["coach"],
                berth=leg["booking"]["berth_number"],
                level=leg["booking"]["level"],
                status=leg["booking"]["status"],
            )
            for leg in booked
        ]
        return "boarding_details", " ".join(lines)

    # Open the boarding navigator.
    if _has_any(text, BOARDING_WORDS):
        result = tools.open_boarding()
        if "error" in result:
            return "open_boarding", result["error"]
        return "open_boarding", say("open_boarding", number=result["train_number"])

    # Rescue Mode alternatives and confirmation-gated replan proposal.
    if _has_any(text, ALT_WORDS):
        data = tools.get_alternatives()
        if "error" in data:
            return "alternatives", data["error"]
        if not data["activated"]:
            return "alternatives", say("alternatives_none")
        parts: list[str] = []
        for connection in data["connections"]:
            interchange = connection["interchange"]["code"]
            alternatives = connection["alternatives"]
            if not alternatives:
                parts.append(say("alternatives_no_alt", interchange=interchange))
                continue
            items = "; ".join(
                say(
                    "alternatives_item",
                    rank=item["rank"],
                    number=item["train_number"],
                    name=item["train_name"],
                    depart=_clock(item["estimated_departure"] or item["scheduled_departure"]),
                    basis=str(item["data_basis"]).replace("_", " "),
                    buffer=_num(item["transfer_buffer_minutes"]),
                )
                for item in alternatives[:3]
            )
            parts.append(say("alternatives_intro", interchange=interchange, items=items))
        proposal = tools.propose_replan()
        if "ok" in proposal:
            parts.append(
                say(
                    "replan_proposal",
                    number=proposal["train_number"],
                    name=proposal.get("train_name", ""),
                    from_code=proposal.get("from_code", ""),
                    to_code=proposal.get("to_code", ""),
                )
            )
        return "alternatives", " ".join(parts)

    # Explain the risk calculation.
    if _has_any(text, EXPLAIN_WORDS):
        data = tools.explain_risk()
        if "error" in data:
            return "explain_risk", data["error"]
        if not data["connections"]:
            return "explain_risk", say("risk_none", risk=data["worst_risk_label"])
        lines = []
        for connection in data["connections"]:
            reasons = "; ".join(connection["reasons"][:4]) or "no specific reason recorded"
            lines.append(
                say(
                    "explain_detail",
                    interchange=connection["interchange"]["code"],
                    risk=str(connection["risk_level"]).replace("_", " "),
                    required=_num(connection["personalised_required_minutes"]),
                    walking=_num(connection["walking_requirement_minutes"]),
                    boarding=_num(connection["boarding_allowance_minutes"]),
                    safety=_num(connection["safety_buffer_minutes"]),
                    available=_num(connection["available_transfer_minutes"]),
                    margin=_num(connection["remaining_margin_minutes"]),
                    reasons=reasons,
                    action=connection["recommended_action"] or "",
                )
            )
        return "explain_risk", " ".join(lines)

    # Connection risk overview.
    if _has_any(text, RISK_WORDS):
        data = tools.get_connection_risk()
        if "error" in data:
            return "connection_risk", data["error"]
        if not data["connections"]:
            return "connection_risk", say("risk_none", risk=data["worst_risk_label"])
        lines = [
            say(
                "risk_overview",
                interchange=connection["interchange"]["code"],
                risk=str(connection["risk_level"]).replace("_", " "),
                score=connection["risk_score"],
                required=_num(connection["personalised_required_minutes"]),
                available=_num(connection["available_transfer_minutes"]),
                margin=_num(connection["remaining_margin_minutes"]),
                action=connection["recommended_action"] or "",
            )
            for connection in data["connections"]
        ]
        return "connection_risk", " ".join(lines)

    # Train status and delays.
    if _has_any(text, STATUS_WORDS):
        data = tools.get_train_status()
        if "error" in data:
            return "train_status", data["error"]
        lines = [
            say(
                "status_overview",
                number=leg["train_number"],
                from_code=leg["from_code"],
                to_code=leg["to_code"],
                status=leg["status"],
                delay=(
                    f"{leg['delay_minutes']} min"
                    if leg["delay_minutes"] is not None
                    else "unknown"
                ),
                platform=leg["platform_from"] or "unknown",
                data_source=leg["data_source"],
            )
            for leg in data["legs"]
        ]
        return "train_status", " ".join(lines)

    # Journey summary.
    if _has_any(text, JOURNEY_WORDS):
        data = tools.get_journey()
        if "error" in data:
            return "journey", data["error"]
        legs_sentence = " ".join(
            say(
                "leg_line",
                number=leg["train_number"],
                from_code=leg["from_code"],
                to_code=leg["to_code"],
                status=leg["status"],
                delay_text=(
                    say("delay_phrase", delay=leg["delay_minutes"])
                    if leg["delay_minutes"]
                    else ""
                ),
            )
            for leg in data["legs"]
        )
        return "journey", say(
            "journey_summary",
            name=data["name"],
            route=data["route_label"],
            date=data["travel_date"],
            status=data["status"],
            risk=data["worst_risk_label"],
            legs_sentence=legs_sentence,
        )

    return "not_understood", say("not_understood")


def companion_meta() -> dict[str, Any]:
    available = bedrock_provider.bedrock_available()
    return {
        "provider_configured": bedrock_provider.configured_provider(),
        "generative_available": available,
        "provider_label": t(
            "en", "provider_bedrock" if available else "provider_deterministic"
        ),
        "languages": LANGUAGES,
        "quick_prompts": QUICK_PROMPTS,
        "voice_supported": False,
        "ticket_disclaimer": TICKET_DISCLAIMER,
        "limits": {
            "max_message_chars": settings.companion_max_message_chars,
            "max_history_turns": settings.companion_max_history_turns,
            "rate_limit": "shared API rate limit",
        },
        "disclaimer": t("en", "disclaimer"),
    }


def handle_message(
    db: Session, user: User, payload: CompanionMessageRequest
) -> dict[str, Any]:
    message = payload.message.strip()
    if len(message) > settings.companion_max_message_chars:
        raise AppError(
            f"Message must be at most {settings.companion_max_message_chars} characters.",
            status_code=422,
            code="message_too_long",
        )
    language = payload.language

    journey: Journey | None = None
    if payload.journey_id is not None:
        journey = get_journey(db, payload.journey_id)
        if journey.user_id != user.id:
            raise NotFoundError("Journey not found.", code="journey_not_found")

    tools = CompanionTools(db, user, journey, language)
    history = [
        {"role": item.role, "content": item.content}
        for item in payload.history[-settings.companion_max_history_turns :]
    ]

    provider_used = "deterministic"
    fallback_reason: str | None = None
    reply: str | None = None
    intent = "not_understood"

    if (
        bedrock_provider.configured_provider() != "deterministic"
        and not bedrock_provider.bedrock_available()
    ):
        fallback_reason = "bedrock_disabled"

    if bedrock_provider.bedrock_available():
        try:
            text = bedrock_provider.converse(tools, history, message, language)
            if text:
                provider_used = "bedrock"
                reply = text
                intent = "bedrock"
            else:
                fallback_reason = "empty_model_response"
        except Exception as exc:  # noqa: BLE001 - provider failure must never break the API
            logger.warning(
                "companion_bedrock_failed", extra={"error": type(exc).__name__}
            )
            fallback_reason = "bedrock_unavailable"

    if reply is None:
        intent, reply = _deterministic(tools, message, language)

    detail = tools.detail()
    data_as_of = detail.get("last_refreshed_at") if detail else None
    is_generative = provider_used == "bedrock"
    return {
        "provider": provider_used,
        "provider_label": t(
            language, "provider_bedrock" if is_generative else "provider_deterministic"
        ),
        "is_generative": is_generative,
        "fallback_active": fallback_reason is not None,
        "fallback_reason": fallback_reason,
        "language": language,
        "intent": intent,
        "reply": reply,
        "actions": tools.actions,
        "tool_calls": tools.audit,
        "data_as_of": data_as_of,
        "journey_id": journey.id if journey is not None else None,
        "disclaimer": t(language, "disclaimer"),
        "suggestions": SUGGESTIONS.get(language, SUGGESTIONS["en"]),
    }
