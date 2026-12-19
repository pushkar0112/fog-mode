# API reference

Base URL: `http://localhost:8000/api/v1`

Interactive OpenAPI docs: <http://localhost:8000/docs> · schema: `/openapi.json`.

## Conventions

- JSON in, JSON out; datetimes are ISO-8601 **with an offset** (the demo uses `Asia/Kolkata`).
- IDs are UUID strings.
- Authentication uses `HttpOnly` access/refresh cookies (or a Bearer access token) with CSRF protection for browser writes. In `APP_ENV=production` the demo fallback is disabled; in local/development mode unauthenticated requests resolve the demo passenger. Journey, dashboard, notification, settings and connection routes are scoped to the current passenger.
- Successful writes return the updated resource or a small result envelope.
- Errors share one shape:

```json
{
  "error": {
    "code": "invalid_route",
    "message": "FM1001 does not serve both SBC and BZA.",
    "details": {"train_number": "FM1001"}
  }
}
```

Common status codes: `400` malformed request, `404` missing resource, `409` conflicting schedule,
`422` validation/business rule failure, `429` rate limited, `500` unexpected error.
The default limit is 240 requests/minute per client (`RATE_LIMIT_PER_MINUTE`).

## Health

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `/health` | DB connectivity, provider health, demo counts |
| `GET` | `/health/provider` | Provider health, data source, persistent quota usage, reset date, and cache diagnostics (no secrets) |
| `GET` | `/ready` | Lightweight readiness probe (not listed in OpenAPI) |

## Authentication & Admin (RBAC)

| Method | Path | Notes |
| --- | --- | --- |
| `POST` | `/auth/register` | Register a `passenger` account (Argon2id password hash, sets `HttpOnly` access/refresh cookies) |
| `POST` | `/auth/login` | Authenticate with email + password (generic `401` on failure) |
| `POST` | `/auth/refresh` | Rotate refresh token (revokes family on replay) |
| `POST` | `/auth/logout` | Revoke refresh token and clear auth cookies |
| `GET` | `/auth/me` | Return current authenticated user profile (`id`, `email`, `full_name`, `role`, `is_demo`) |
| `GET` | `/admin/monitoring` | System-wide monitoring & scheduler diagnostics (`admin` role required) |
| `POST` | `/admin/monitoring/run` | Trigger global monitoring cycle (`admin` role required) |
| `GET` | `/admin/users` | List users without password hashes (`admin` role required) |

## Stations

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `/stations?limit=100` | Station catalogue |
| `GET` | `/stations/search?q=chennai&limit=20` | Case-insensitive code/name/city search |

Station fields include code, name, city, state, timezone, platform count and the transfer defaults
used when a platform-pair estimate is unavailable.

## Trains and provider data

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `/trains?q=&limit=50&offset=0` | Train catalogue (`TrainListOut`: `items: TrainOut[]`, `total` = filtered count before pagination) |
| `GET` | `/trains/available?source=SBC&destination=MAS&date=2026-12-17` | Services for a route/date |
| `GET` | `/trains/{train_id}` | Timetable; `train_id` is a UUID or train number |
| `GET` | `/trains/{train_id}/status?service_date=2026-12-17` | Running status and per-stop estimates |
| `GET` | `/providers/health` | Provider name, source, last data time, notes |

`/trains/available` returns ordered options with departure/arrival, duration, platforms and data
source. The default mock provider reports `data_source: "simulated"` and `is_live: false`; the RailRadar provider reports live provenance. `TrainOut` items include `created_at`.

`/trains/{train_id}/status` returns `status`, nullable `delay_minutes`, `current_station` and
`current_station_code`/`name`, `next_station` and codes/names, `expected_arrival`,
`actual_arrival`, `platform`, `captured_at`, `source_updated_at`, `fetched_at`, freshness fields,
`is_live`/`simulated`, `data_quality`, and per-stop rows. For live data, expected/actual arrival and
platform values are serialized only when the provider supplied them; missing delay or source
freshness produces `UNKNOWN` and `delay_minutes: null`, never `0` or `on_time`. Per-stop
`estimated_arrival`/`estimated_departure`/`delay_minutes` are `null` for unknown/cancelled statuses.

## Journeys

| Method | Path | Notes |
| --- | --- | --- |
| `POST` | `/journeys` | Create and analyse a journey (`201`) |
| `GET` | `/journeys?status=active&limit=50` | List with worst risk per journey |
| `GET` | `/journeys/{journey_id}` | Detail: legs, analyses, alternatives, provider note |
| `PUT` | `/journeys/{journey_id}` | Rename, change status/date, or replace legs |
| `DELETE` | `/journeys/{journey_id}` | Delete journey and dependants (`204`) |
| `POST` | `/journeys/{journey_id}/refresh` | Re-run analysis against current status |
| `POST` | `/journeys/{journey_id}/monitoring/activate` | Activate live monitoring for a journey |
| `POST` | `/journeys/{journey_id}/monitoring/pause` | Pause monitoring for a journey |
| `POST` | `/journeys/{journey_id}/monitoring/resume` | Resume paused monitoring |
| `POST` | `/journeys/{journey_id}/monitoring/stop` | Stop monitoring (`not_monitored`) |
| `GET` | `/monitoring/status` | Monitoring state counts, background scheduler diagnostics (`running`, last/next cycle, errors), and persistent quota diagnostics |
| `POST` | `/monitoring/run` | Run one quota-aware monitoring cycle for active/disrupted journeys |

### Create request

```json
{
  "name": "Bengaluru → Vijayawada · Demo plan",
  "travel_date": "2026-12-17",
  "notes": "Planned from the Fog Mode demo route. All data simulated.",
  "legs": [
    {"train_number": "FM1001", "from_station_code": "SBC", "to_station_code": "MAS"},
    {"train_number": "FM2001", "from_station_code": "MAS", "to_station_code": "BZA"}
  ]
}
```

Rules enforced server-side:

- 1–4 legs; consecutive legs must meet at the same station and use different trains.
- Journey names, train numbers and station codes must contain at least two non-space characters; the travel date cannot be in the past.
- The train must serve both stations in the correct order and run on the service date. Trains returned by a live provider but not yet in the local catalogue are resolved from the provider timetable and persisted as non-demo timetable records.
- The connection must be physically possible (`previous arrival < next departure`).
- In the planner UI, connecting trains departing before the first train arrives are disabled, infeasible selections are cleared, and submission is blocked with an explicit message.

Response (`JourneyCreateOut`):

```json
{
  "journey": {"id": "…", "worst_risk": "safe", "connections": [ … ], "legs": [ … ]},
  "notifications_created": 2
}
```

`JourneyDetail` includes `leg_count`, `connection_count`, `route_label`, nullable `delay_minutes`,
`worst_risk`, `worst_risk_score`, `provider_note`, `last_refreshed_at`, plus the full `connections`
evidence graph. Each leg also exposes provider metadata when available: `source_updated_at`,
`fetched_at`, current/next station codes and names, provider expected/actual arrival, and
`next_platform`. `simulated` is true only when every leg is simulated; a mixed journey is labelled
Mixed in the UI. A single-leg journey with unknown, stale or cancelled status is `unknown`, not
`safe`.

## Connection risk

| Method | Path | Notes |
| --- | --- | --- |
| `POST` | `/connections/analyze` | Stateless analysis of arbitrary inputs |
| `GET` | `/journeys/{journey_id}/risk` | Latest analysis for every connection |
| `GET` | `/journeys/{journey_id}/alternatives` | Recovery options on risky connections |

`POST /connections/analyze` accepts the same fields as `ConnectionRiskContext` (see
[RISK_ENGINE.md](RISK_ENGINE.md)) and returns a complete `RiskAssessment`: level, score, feasibility,
confidence, buffer arithmetic, reasons, recommended action, breakdown and thresholds. Datetimes
must be timezone-aware; missing transfer time or a missing capture timestamp returns `unknown`.
Use it to reproduce or explain a verdict without touching stored journeys.

`GET /journeys/{id}/risk` returns:

```json
{
  "journey_id": "…",
  "worst_risk": "high_risk",
  "worst_risk_score": 78,
  "simulated": true,
  "connections": [
    {
      "risk_level": "high_risk",
      "feasibility": "infeasible",
      "connection_buffer_minutes": -3.0,
      "available_transfer_minutes": 12.0,
      "required_transfer_minutes": 17.0,
      "reasons": ["…"],
      "recommended_action": "…",
      "breakdown": {"formula": {…}, "calculation": {…}, "result": {…}},
      "alternatives": [ … ]
    }
  ],
  "overall_recommendation": "…"
}
```

`GET /journeys/{id}/alternatives` returns `available: false` with an explicit message when no
connection is high-risk or missed. When alternatives exist they are ranked from provider timetables
(earliest feasible departure, then larger buffer), with validated departure/arrival ordering,
explicit transfer feasibility, live/simulated provenance per alternative, and a reason comparing
the option with the booked connecting train. Nothing is fabricated.

`GET /journeys/{id}/risk` derives `data_source`, `is_live` and `simulated` from the analyzed leg
inputs (`mixed` when sources differ). A single-leg journey with unknown/cancelled/unavailable
status returns `unknown` with score 50 and an explicit unverified recommendation.

## Notifications

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `/notifications?unread_only=false&type=delay&limit=50` | Newest first plus unread count |
| `PATCH` | `/notifications/{notification_id}/read` | Mark one read |
| `PATCH` | `/notifications/read-all` | Mark all unread |

Types: `delay`, `risk_change`, `alternative`, `stale_data`, `journey`.
Severities: `info`, `warning`, `critical`. Creation is deduplicated by
`(user_id, dedupe_key)`; repeated refreshes with an unchanged state do not duplicate alerts.
Delay alerts include the observation `captured_at` in the dedupe key, so a later re-escalation to
the same delay after a recovery is delivered, while the same observation is suppressed. Alternative
alerts dedupe on journey/connection/train/service date without the analysis row id, so repeated
risk analyses do not send duplicate alternative alerts. Notification messages are provider-neutral
and carry a `simulated` payload flag derived from the relevant data provenance.

## Dashboard

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `/dashboard/summary` | Active journeys, risk counts, next departure, unread alerts, provider health, recommended actions |

Risk counts are aggregated from each journey's latest analyses.

## Settings

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `/settings` | Current passenger preferences |
| `PUT` | `/settings` | Partial update |

Editable fields: name, channel toggles (`email`, `sms`, `push`), alert toggles (`delay`, `risk`,
`alternative`, `stale_data`), `safety_buffer_minutes` (0–60), quiet hours (`HH:MM` or `null`).
Email/SMS adapters only log locally; no real messages are sent.

## Simulation (local only)

Every endpoint below returns `403 simulation_disabled` when `APP_ENV=production`.

| Method | Path | Body / notes |
| --- | --- | --- |
| `POST` | `/simulation/journeys/{journey_id}/delay` | `delay_minutes`, optional `train_number`, `confidence`, `status`, `captured_at`, `stale_after_seconds`, `note`, `stop_delays` |
| `POST` | `/simulation/journeys/{journey_id}/scenario` | `{"scenario": "A" \| "B" \| "C" \| "D"}` |
| `POST` | `/simulation/journeys/{journey_id}/reset` | Restore on-time status |
| `GET` | `/simulation/scenarios` | Scenario metadata |
| `GET` | `/simulation/demo` | Seeded scenarios and their current verdict |
| `POST` | `/simulation/refresh` | Refresh all active journeys |

A delay request replaces the previous snapshot for that train and service date, so a backdated
`captured_at` genuinely produces staleness. Each response includes the updated journey, the
notifications created, the simulated timestamp and a human message.

## Personalised transfer profiles (M2)

Authenticated passenger endpoints (ownership enforced; foreign ids return `404
transfer_profile_not_found`):

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `/transfer-profiles` | List own profiles (default first) |
| `POST` | `/transfer-profiles` | Create; `is_default: true` demotes previous default |
| `PUT` | `/transfer-profiles/{id}` | Partial update; send `null` for walking/boarding/safety/notes to clear an override |
| `POST` | `/transfer-profiles/{id}/default` | Make default and recalculate unassigned journeys |
| `DELETE` | `/transfer-profiles/{id}` | Delete; journeys detach and fall back |
| `GET` | `/journeys/{journey_id}/transfer-profile` | Effective profile + origin (`journey`, `default`, `none`) |
| `PUT` | `/journeys/{journey_id}/transfer-profile` | Body `{"profile_id": uuid \| null}`; assigns/clears and recalculates the journey |
| `POST` | `/connections/compare` | Stateless comparison of 2–5 passenger profiles on one connection using the real risk engine |

Profile fields: `name`, `profile_type` (`individual`, `family_with_children`, `elderly_companion`,
`heavy_luggage`, `reduced_mobility`, `wheelchair_assistance`, `custom`), optional `walking_minutes`
(0–180), `boarding_allowance_minutes` (0–60), `safety_buffer_minutes` (0–60), flags `has_children`,
`travelling_with_elderly`, `heavy_luggage`, `reduced_mobility`, `wheelchair_assistance`,
`is_default`, `notes`.

`POST /connections/compare` body: shared `first_train_scheduled_arrival`,
`first_delay_minutes`, `connecting_scheduled_departure`, optional `connecting_delay_minutes`,
`data_captured_at`, `data_source`, `is_live`, `provider_confidence`, platforms, and `passengers[]`
with `label`, `profile_type`, `walking_minutes`, `boarding_allowance_minutes`,
`safety_buffer_minutes`, optional flags. Response includes `available_transfer_minutes`, formula,
and per-passenger `personalised_required_minutes`, `remaining_margin_minutes`,
`additional_delay_tolerance_minutes`, `delay_tolerance_before_high_risk_minutes`, risk result,
reasons and `personalisation` explanation.

Connection analysis responses also include `walking_requirement_minutes`, `boarding_allowance_minutes`,
`personalised_required_minutes`, `remaining_margin_minutes`, `additional_delay_tolerance_minutes`,
`delay_tolerance_before_high_risk_minutes`, `personalisation` and `data_captured_at`. Journey
summaries include `transfer_profile` (id, name, type, origin, flags).

## Errors and rate limiting

- `429` responses include `Retry-After`.
- Validation errors from FastAPI are normalised into the shared error envelope.
- `GET /health` degrades rather than crashing if PostgreSQL is unreachable at startup.

## M3 Rescue Mode endpoints

- `GET /api/v1/journeys/{id}/rescue` — rescue state: `activated`, `headline`, `summary`,
  `profile`, `connections[]` (latest `analysis`, `message`, `provider_available`),
  `active_replan`, `ticket_disclaimer`, `data_note`, `rules`. Alternatives include
  `walking_requirement_minutes`, `boarding_allowance_minutes`, `safety_buffer_minutes`,
  `personalised_required_minutes`, `waiting_minutes`, `additional_transfers`, `data_basis`
  (`fresh_running` | `timetable_only`), `booking_verification_required`, `can_replan`.
- `POST /api/v1/journeys/{id}/rescue/replan` — `{analysis_id, alternative_id, confirm: true}`.
  `422 confirmation_required` if not confirmed; `404` for other users' journeys/analyses/
  alternatives; `409` for stale analysis, rescue no longer required, unavailable first-train
  arrival, unreachable alternative, or cancelled alternative. Returns `journey`, `replan`,
  `notifications_created`, `ticket_disclaimer`. Never books a ticket.
- `GET /api/v1/journeys/{id}/rescue/active-replan` — latest confirmed replan.

## M5 Smart Boarding Navigator endpoints

All endpoints require an active journey owned by the caller (`404` for foreign journeys).

- `GET /api/v1/journeys/{id}/boarding` — `journey_id`, `train_number`, `supported_classes`
  (`3A` only), `legs[]` with `leg_id`, `sequence`, `train_number`, `from_station`, `to_station`,
  `status`, `supported`, `unsupported_reason`, `formation` (`vehicles[]` with `id`, `position`,
  `kind` (`locomotive` | `coach` | `pantry` | `luggage`), `label`, `travel_class`, `supported`,
  `is_illustrative`, `booking`), `layout` (illustrative 64-berth AC 3 Tier: 8 bays × 6 bay berths
  + 8 side berths; `level` = `lower` | `middle` | `upper` | `side_lower` | `side_upper`, `kind` =
  `bay` | `side`, `position {x,y,z}`, door at `x=-7.6`), `booking` (`id`, `class_code`,
  `coach`, `berth_number`, `berth`, `status` `saved` | `confirmed`, `confirmed_at`) or null.
- `PUT /api/v1/journeys/{id}/legs/{leg_id}/booking` — body `{class_code, coach, berth_number}`.
  Validates supported class `3A`, coach `B1`–`B4`, berth `1`–`64`. Saving replaces the leg booking
  details and clears any previous confirmation for that leg. Returns the updated boarding overview.
- `POST /api/v1/journeys/{id}/legs/{leg_id}/boarding/confirm` — body `{confirm: true}`. `422
  confirmation_required` without explicit confirmation. Sets `boarding_confirmed_at`, marks the leg
  `boarded`, sets journey `monitoring_state` to `completed` when the final leg is confirmed, and
  suppresses obsolete delay and connection alerts for the boarded leg. Returns `leg`, `booking`,
  `journey`, `notifications_suppressed`, `message`.

Leg objects in journey responses now include `booking_class`, `booking_coach`, `booking_seat`,
`booking_reference`, `boarding_confirmed_at`. Replanning (M3) clears these fields.

Never claims real coach geometry, real berth availability, or platform stopping positions.
