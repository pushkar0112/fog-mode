"""Backend tools for the Fog Mode travel companion.

Every tool is scoped to the authenticated user's own journey. Tools only read
existing backend services (journey, risk, rescue, boarding). They never change
a plan. UI actions are validated against the same backend data before they are
offered to the passenger.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.api.serializers import journey_detail
from app.models import Journey, User
from app.services.boarding import boarding_overview
from app.services.companion.i18n import t
from app.services.rescue import build_rescue_state


def _iso(value: Any) -> str | None:
    if isinstance(value, datetime):
        return value.isoformat()
    if value is None:
        return None
    return str(value)


class CompanionTools:
    """Tool layer shared by the deterministic matcher and the Bedrock provider."""

    def __init__(
        self,
        db: Session,
        user: User,
        journey: Journey | None,
        language: str = "en",
    ) -> None:
        self.db = db
        self.user = user
        self.journey = journey
        self.language = language
        self.audit: list[dict[str, Any]] = []
        self.actions: list[dict[str, Any]] = []
        self._detail: dict[str, Any] | None = None
        self._detail_loaded = False
        self._boarding: dict[str, Any] | None = None
        self._rescue: dict[str, Any] | None = None

    # ------------------------------------------------------------------ helpers
    def _say(self, key: str, **kwargs: object) -> str:
        return t(self.language, key, **kwargs)

    def _error(self, key: str, **kwargs: object) -> dict[str, Any]:
        return {"error": self._say(key, **kwargs)}

    def _record(self, name: str, ok: bool, summary: str) -> None:
        self.audit.append({"name": name, "ok": ok, "summary": summary[:240]})

    def detail(self) -> dict[str, Any] | None:
        if not self._detail_loaded:
            self._detail_loaded = True
            if self.journey is not None:
                self._detail = journey_detail(self.db, self.journey)
        return self._detail

    def boarding(self) -> dict[str, Any] | None:
        if self._boarding is None and self.journey is not None:
            self._boarding = boarding_overview(self.journey)
        return self._boarding

    def rescue(self) -> dict[str, Any] | None:
        if self._rescue is None and self.journey is not None:
            self._rescue = build_rescue_state(self.db, self.journey, self.user)
        return self._rescue

    def _leg_payload(self, leg: dict[str, Any]) -> dict[str, Any]:
        return {
            "leg_id": str(leg["id"]),
            "sequence": leg["sequence"],
            "train_number": leg["train"]["number"],
            "train_name": leg["train"]["name"],
            "from_code": leg["from_station"]["code"],
            "from_name": leg["from_station"]["name"],
            "to_code": leg["to_station"]["code"],
            "to_name": leg["to_station"]["name"],
            "service_date": _iso(leg["service_date"]),
            "scheduled_departure": _iso(leg["scheduled_departure"]),
            "scheduled_arrival": _iso(leg["scheduled_arrival"]),
            "estimated_departure": _iso(leg["estimated_departure"]),
            "estimated_arrival": _iso(leg["estimated_arrival"]),
            "delay_minutes": leg["delay_minutes"],
            "status": leg["status"],
            "platform_from": leg["platform_from"],
            "platform_to": leg["platform_to"],
            "data_source": leg["data_source"],
            "is_live": leg["is_live"],
            "is_stale": leg["is_stale"],
            "booking_class": leg.get("booking_class"),
            "booking_coach": leg.get("booking_coach"),
            "booking_seat": leg.get("booking_seat"),
            "boarding_confirmed_at": _iso(leg.get("boarding_confirmed_at")),
        }

    # ------------------------------------------------------------------ read tools
    def get_journey(self) -> dict[str, Any]:
        detail = self.detail()
        if detail is None:
            result = self._error("tool_missing_journey")
            self._record("get_journey", False, result["error"])
            return result
        result = {
            "journey_id": str(detail["id"]),
            "name": detail["name"],
            "route_label": detail["route_label"],
            "travel_date": _iso(detail["travel_date"]),
            "status": detail["status"],
            "monitoring_state": detail["monitoring_state"],
            "worst_risk": detail["worst_risk"],
            "worst_risk_label": detail["worst_risk_label"],
            "worst_risk_score": detail["worst_risk_score"],
            "leg_count": detail["leg_count"],
            "connection_count": detail["connection_count"],
            "departure_time": _iso(detail["departure_time"]),
            "arrival_time": _iso(detail["arrival_time"]),
            "delay_minutes": detail["delay_minutes"],
            "provider_note": detail["provider_note"],
            "last_refreshed_at": _iso(detail["last_refreshed_at"]),
            "legs": [self._leg_payload(leg) for leg in detail["legs"]],
        }
        self._record(
            "get_journey",
            True,
            f"{detail['name']}: {detail['worst_risk_label']} on {detail['route_label']}",
        )
        return result

    def get_train_status(self) -> dict[str, Any]:
        detail = self.detail()
        if detail is None:
            result = self._error("tool_missing_journey")
            self._record("get_train_status", False, result["error"])
            return result
        legs = [
            {
                "sequence": leg["sequence"],
                "train_number": leg["train"]["number"],
                "train_name": leg["train"]["name"],
                "from_code": leg["from_station"]["code"],
                "to_code": leg["to_station"]["code"],
                "status": leg["status"],
                "delay_minutes": leg["delay_minutes"],
                "platform_from": leg["platform_from"],
                "platform_to": leg["platform_to"],
                "next_platform": leg["next_platform"],
                "scheduled_departure": _iso(leg["scheduled_departure"]),
                "estimated_departure": _iso(leg["estimated_departure"]),
                "estimated_arrival": _iso(leg["estimated_arrival"]),
                "data_source": leg["data_source"],
                "is_live": leg["is_live"],
                "is_stale": leg["is_stale"],
                "data_captured_at": _iso(leg["data_captured_at"]),
            }
            for leg in detail["legs"]
        ]
        result = {
            "journey_id": str(detail["id"]),
            "legs": legs,
            "provider_note": detail["provider_note"],
            "data_as_of": _iso(detail["last_refreshed_at"]),
        }
        self._record("get_train_status", True, f"{len(legs)} leg status entries")
        return result

    def _connections(self, *, explain: bool) -> dict[str, Any]:
        detail = self.detail()
        if detail is None:
            result = self._error("tool_missing_journey")
            self._record(
                "explain_risk" if explain else "get_connection_risk",
                False,
                result["error"],
            )
            return result
        connections: list[dict[str, Any]] = []
        for item in detail["connections"]:
            entry: dict[str, Any] = {
                "analysis_id": str(item["id"]),
                "interchange": {
                    "code": item["interchange"]["code"],
                    "name": item["interchange"]["name"],
                },
                "risk_level": item["risk_level"],
                "risk_score": item["risk_score"],
                "feasibility": item["feasibility"],
                "confidence": item["confidence"],
                "walking_requirement_minutes": item["walking_requirement_minutes"],
                "boarding_allowance_minutes": item["boarding_allowance_minutes"],
                "safety_buffer_minutes": item["safety_buffer_minutes"],
                "personalised_required_minutes": item["personalised_required_minutes"],
                "available_transfer_minutes": item["available_transfer_minutes"],
                "remaining_margin_minutes": item["remaining_margin_minutes"],
                "additional_delay_tolerance_minutes": item[
                    "additional_delay_tolerance_minutes"
                ],
                "is_data_stale": item["is_data_stale"],
                "data_source": item["data_source"],
                "is_live": item["is_live"],
                "reasons": item["reasons"],
                "recommended_action": item["recommended_action"],
                "alternatives_count": len(item["alternatives"]),
                "computed_at": _iso(item["created_at"]),
            }
            if explain:
                breakdown = item.get("breakdown") or {}
                personalisation = item.get("personalisation") or {}
                entry["calculation"] = breakdown.get("calculation") or {}
                entry["thresholds"] = breakdown.get("thresholds") or {}
                entry["explanation"] = personalisation.get("explanation") or []
                entry["profile"] = personalisation.get("profile")
            connections.append(entry)
        result = {
            "journey_id": str(detail["id"]),
            "worst_risk": detail["worst_risk"],
            "worst_risk_label": detail["worst_risk_label"],
            "connections": connections,
        }
        name = "explain_risk" if explain else "get_connection_risk"
        self._record(name, True, f"{len(connections)} connection(s)")
        return result

    def get_connection_risk(self) -> dict[str, Any]:
        return self._connections(explain=False)

    def explain_risk(self) -> dict[str, Any]:
        return self._connections(explain=True)

    def get_alternatives(self) -> dict[str, Any]:
        rescue = self.rescue()
        if rescue is None:
            result = self._error("tool_missing_journey")
            self._record("get_alternatives", False, result["error"])
            return result
        connections: list[dict[str, Any]] = []
        for connection in rescue["connections"]:
            analysis = connection["analysis"]
            connections.append(
                {
                    "analysis_id": str(analysis["id"]),
                    "interchange": {
                        "code": analysis["interchange"]["code"],
                        "name": analysis["interchange"]["name"],
                    },
                    "risk_level": analysis["risk_level"],
                    "message": connection["message"],
                    "provider_available": connection["provider_available"],
                    "alternatives": [
                        {
                            "alternative_id": str(item["id"]),
                            "train_number": item["train"]["number"],
                            "train_name": item["train"]["name"],
                            "from_code": item["from_station"]["code"],
                            "to_code": item["to_station"]["code"],
                            "scheduled_departure": _iso(item["scheduled_departure"]),
                            "estimated_departure": _iso(item["estimated_departure"]),
                            "estimated_arrival": _iso(item["estimated_arrival"]),
                            "transfer_buffer_minutes": item["transfer_buffer_minutes"],
                            "personalised_required_minutes": item[
                                "personalised_required_minutes"
                            ],
                            "waiting_minutes": item["waiting_minutes"],
                            "data_basis": item["data_basis"],
                            "feasibility": item["feasibility"],
                            "rank": item["rank"],
                            "can_replan": item["can_replan"],
                            "reason": item["reason"],
                        }
                        for item in analysis["alternatives"]
                    ],
                }
            )
        active = rescue["active_replan"]
        result = {
            "journey_id": str(rescue["journey_id"]),
            "activated": rescue["activated"],
            "headline": rescue["headline"],
            "summary": rescue["summary"],
            "connections": connections,
            "active_replan": (
                {
                    "train_number": active["alternative_train"]["number"],
                    "train_name": active["alternative_train"]["name"],
                    "from_code": active["from_station"]["code"],
                    "to_code": active["to_station"]["code"],
                    "confirmed_at": _iso(active["confirmed_at"]),
                }
                if active
                else None
            ),
            "ticket_disclaimer": rescue["ticket_disclaimer"],
            "data_note": rescue["data_note"],
        }
        count = sum(len(item["alternatives"]) for item in connections)
        self._record(
            "get_alternatives",
            True,
            f"Rescue active={rescue['activated']}, {count} alternative(s)",
        )
        return result

    def get_boarding_details(self) -> dict[str, Any]:
        boarding = self.boarding()
        if boarding is None:
            result = self._error("tool_missing_journey")
            self._record("get_boarding_details", False, result["error"])
            return result
        legs: list[dict[str, Any]] = []
        for leg in boarding["legs"]:
            booking = leg.get("booking")
            layout = leg.get("layout")
            legs.append(
                {
                    "leg_id": str(leg["leg_id"]),
                    "sequence": leg["sequence"],
                    "train_number": leg["train_number"],
                    "train_name": leg["train_name"],
                    "status": leg["status"],
                    "supported_classes": [item["code"] for item in leg["supported_classes"]],
                    "supported_coaches": leg["supported_coaches"],
                    "booking": (
                        {
                            "coach": booking["coach"],
                            "berth_number": booking["berth_number"],
                            "level": booking["berth"]["level"],
                            "bay": booking["berth"]["bay"],
                            "status": booking["status"],
                        }
                        if booking
                        else None
                    ),
                    "formation": [
                        {
                            "label": vehicle["label"],
                            "kind": vehicle["kind"],
                            "travel_class": vehicle["travel_class"],
                            "supported": vehicle["supported"],
                        }
                        for vehicle in leg["formation"]["vehicles"]
                    ],
                    "layout": (
                        {
                            "scheme": layout["scheme"],
                            "berth_count": layout["berth_count"],
                            "bays": layout["bays"],
                            "is_illustrative": layout["is_illustrative"],
                        }
                        if layout
                        else None
                    ),
                    "data_note": leg["data_note"],
                }
            )
        result = {
            "journey_id": str(boarding["journey_id"]),
            "data_note": boarding["data_note"],
            "legs": legs,
        }
        self._record("get_boarding_details", True, f"{len(legs)} leg(s)")
        return result

    # ------------------------------------------------------------------ UI action tools
    def _pick_leg(
        self, boarding: dict[str, Any], leg_sequence: int | None = None
    ) -> dict[str, Any] | None:
        legs = boarding["legs"]
        if not legs:
            return None
        if leg_sequence is not None:
            match = next((leg for leg in legs if leg["sequence"] == leg_sequence), None)
            return match
        booked = next((leg for leg in legs if leg.get("booking")), None)
        return booked or legs[0]

    def _add_action(self, action: dict[str, Any]) -> dict[str, Any]:
        self.actions.append(action)
        return {"ok": True, "action": action["type"], **action}

    def open_boarding(self, leg_sequence: int | None = None) -> dict[str, Any]:
        boarding = self.boarding()
        if boarding is None:
            result = self._error("tool_missing_journey")
            self._record("open_boarding", False, result["error"])
            return result
        leg = self._pick_leg(boarding, leg_sequence)
        if leg is None:
            result = self._error("tool_missing_journey")
            self._record("open_boarding", False, result["error"])
            return result
        result = self._add_action(
            {
                "type": "open_boarding",
                "label": self._say("action_open_boarding"),
                "leg_id": str(leg["leg_id"]),
                "train_number": leg["train_number"],
            }
        )
        self._record("open_boarding", True, f"Train {leg['train_number']}")
        return result

    def highlight_coach(
        self, coach: str | None = None, leg_sequence: int | None = None
    ) -> dict[str, Any]:
        boarding = self.boarding()
        if boarding is None:
            result = self._error("tool_missing_journey")
            self._record("highlight_coach", False, result["error"])
            return result
        leg = self._pick_leg(boarding, leg_sequence)
        if leg is None:
            result = self._error("tool_missing_journey")
            self._record("highlight_coach", False, result["error"])
            return result
        booking = leg.get("booking")
        chosen = (coach or (booking or {}).get("coach") or "").strip().upper()
        if not chosen:
            result = self._error("tool_no_berth")
            self._record("highlight_coach", False, result["error"])
            return result
        if chosen not in leg["supported_coaches"]:
            result = self._error("tool_bad_coach", coach=chosen)
            self._record("highlight_coach", False, result["error"])
            return result
        result = self._add_action(
            {
                "type": "highlight_coach",
                "label": self._say("action_highlight_coach", coach=chosen),
                "leg_id": str(leg["leg_id"]),
                "coach": chosen,
                "train_number": leg["train_number"],
            }
        )
        self._record("highlight_coach", True, f"Train {leg['train_number']} coach {chosen}")
        return result

    def highlight_seat(
        self,
        coach: str | None = None,
        berth_number: int | str | None = None,
        leg_sequence: int | None = None,
    ) -> dict[str, Any]:
        boarding = self.boarding()
        if boarding is None:
            result = self._error("tool_missing_journey")
            self._record("highlight_seat", False, result["error"])
            return result
        leg = self._pick_leg(boarding, leg_sequence)
        if leg is None:
            result = self._error("tool_missing_journey")
            self._record("highlight_seat", False, result["error"])
            return result
        booking = leg.get("booking") or {}
        chosen_coach = (coach or booking.get("coach") or "").strip().upper()
        chosen_berth = berth_number if berth_number is not None else booking.get("berth_number")
        if chosen_berth is None:
            result = self._error("tool_no_berth")
            self._record("highlight_seat", False, result["error"])
            return result
        try:
            berth_int = int(chosen_berth)
        except (TypeError, ValueError):
            result = self._error("tool_bad_berth")
            self._record("highlight_seat", False, result["error"])
            return result
        if not (1 <= berth_int <= 64):
            result = self._error("tool_bad_berth")
            self._record("highlight_seat", False, result["error"])
            return result
        if not chosen_coach:
            chosen_coach = leg["supported_coaches"][0]
        if chosen_coach not in leg["supported_coaches"]:
            result = self._error("tool_bad_coach", coach=chosen_coach)
            self._record("highlight_seat", False, result["error"])
            return result
        result = self._add_action(
            {
                "type": "highlight_seat",
                "label": self._say("action_highlight_seat", berth=berth_int),
                "leg_id": str(leg["leg_id"]),
                "coach": chosen_coach,
                "berth_number": berth_int,
                "train_number": leg["train_number"],
            }
        )
        self._record(
            "highlight_seat",
            True,
            f"Train {leg['train_number']} coach {chosen_coach} berth {berth_int}",
        )
        return result

    def propose_replan(self, alternative_id: str | None = None) -> dict[str, Any]:
        """Build a confirmation-gated replan proposal. Never applies a change."""
        rescue = self.rescue()
        if rescue is None:
            result = self._error("tool_missing_journey")
            self._record("propose_replan", False, result["error"])
            return result
        if not rescue["activated"]:
            result = self._error("tool_no_risk")
            self._record("propose_replan", False, result["error"])
            return result
        candidates: list[tuple[dict[str, Any], dict[str, Any]]] = []
        for connection in rescue["connections"]:
            analysis = connection["analysis"]
            for alternative in sorted(analysis["alternatives"], key=lambda item: item["rank"]):
                if alternative.get("can_replan", True):
                    candidates.append((analysis, alternative))
        if not candidates:
            result = self._error("tool_no_alternative")
            self._record("propose_replan", False, result["error"])
            return result
        chosen = None
        if alternative_id:
            chosen = next(
                (
                    pair
                    for pair in candidates
                    if str(pair[1]["id"]).lower() == str(alternative_id).lower()
                ),
                None,
            )
        if chosen is None:
            chosen = candidates[0]
        analysis, alternative = chosen
        train = alternative["train"]
        result = self._add_action(
            {
                "type": "replan",
                "label": self._say("action_confirm_replan", train=train["number"]),
                "analysis_id": str(analysis["id"]),
                "alternative_id": str(alternative["id"]),
                "train_number": train["number"],
                "requires_confirmation": True,
                "from_code": alternative["from_station"]["code"],
                "to_code": alternative["to_station"]["code"],
                "train_name": train["name"],
            }
        )
        result["requires_confirmation"] = True
        self._record(
            "propose_replan",
            True,
            f"Proposed {train['number']} (confirmation required, not applied)",
        )
        return result

    # ------------------------------------------------------------------ dispatcher
    def run(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """Execute a named tool with untrusted arguments. Unknown names fail safely."""
        args = arguments or {}
        handlers = {
            "get_journey": lambda: self.get_journey(),
            "get_train_status": lambda: self.get_train_status(),
            "get_connection_risk": lambda: self.get_connection_risk(),
            "explain_risk": lambda: self.explain_risk(),
            "get_alternatives": lambda: self.get_alternatives(),
            "get_boarding_details": lambda: self.get_boarding_details(),
            "open_boarding": lambda: self.open_boarding(
                leg_sequence=_opt_int(args.get("leg_sequence"))
            ),
            "highlight_coach": lambda: self.highlight_coach(
                coach=args.get("coach") if isinstance(args.get("coach"), str) else None,
                leg_sequence=_opt_int(args.get("leg_sequence")),
            ),
            "highlight_seat": lambda: self.highlight_seat(
                coach=args.get("coach") if isinstance(args.get("coach"), str) else None,
                berth_number=args.get("berth_number")
                if isinstance(args.get("berth_number"), (int, str))
                else None,
                leg_sequence=_opt_int(args.get("leg_sequence")),
            ),
            "propose_replan": lambda: self.propose_replan(
                alternative_id=args.get("alternative_id")
                if isinstance(args.get("alternative_id"), str)
                else None
            ),
        }
        handler = handlers.get(name)
        if handler is None:
            result = self._error("tool_unknown")
            self._record(str(name)[:60], False, result["error"])
            return result
        return handler()


def _opt_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None
