# API reference

Base URL: `http://localhost:8000/api/v1`

Interactive OpenAPI docs: <http://localhost:8000/docs> · schema: `/openapi.json`.

## Conventions

- JSON in, JSON out; datetimes are ISO-8601 **with an offset** (the demo uses `Asia/Kolkata`).
- IDs are UUID strings.
- The API resolves a single local demo user. No `Authorization` header is required or honoured.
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
| `GET` | `/ready` | Lightweight readiness probe (not listed in OpenAPI) |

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
| `GET` | `/trains?q=&limit=50` | Simulated train catalogue |
| `GET` | `/trains/available?source=SBC&destination=MAS&date=2026-12-17` | Services for a route/date |
| `GET` | `/trains/{train_id}` | Timetable; `train_id` is a UUID or train number |
| `GET` | `/trains/{train_id}/status?service_date=2026-12-17` | Running status and per-stop estimates |
| `GET` | `/providers/health` | Provider name, source, last data time, notes |

`/trains/available` returns ordered options with departure/arrival, duration, platforms and data
source. All trains in this build report `data_source: "simulated"` and `is_live: false`.

## Journeys

| Method | Path | Notes |
| --- | --- | --- |
| `POST` | `/journeys` | Create and analyse a journey (`201`) |
| `GET` | `/journeys?status=active&limit=50` | List with worst risk per journey |
| `GET` | `/journeys/{journey_id}` | Detail: legs, analyses, alternatives, provider note |
| `PUT` | `/journeys/{journey_id}` | Rename, change status/date, or replace legs |
| `DELETE` | `/journeys/{journey_id}` | Delete journey and dependants (`204`) |
| `POST` | `/journeys/{journey_id}/refresh` | Re-run analysis against current status |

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
- The train must serve both stations in the correct order and run on the service date.
- The connection must be physically possible (`previous arrival < next departure`).
- Travel date cannot be in the past.

Response (`JourneyCreateOut`):

```json
{
  "journey": {"id": "…", "worst_risk": "safe", "connections": [ … ], "legs": [ … ]},
  "notifications_created": 2
}
```

`JourneyDetail` includes `leg_count`, `connection_count`, `route_label`, `worst_risk`,
`worst_risk_score`, `provider_note`, `last_refreshed_at` and the full `connections` evidence graph.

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
connection is high-risk or missed. When alternatives exist they are ranked provider timetables;
nothing is fabricated.

## Notifications

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `/notifications?unread_only=false&type=delay&limit=50` | Newest first plus unread count |
| `PATCH` | `/notifications/{notification_id}/read` | Mark one read |
| `PATCH` | `/notifications/read-all` | Mark all unread |

Types: `delay`, `risk_change`, `alternative`, `stale_data`, `journey`.
Severities: `info`, `warning`, `critical`. Creation is deduplicated by
`(user_id, dedupe_key)`; repeated refreshes with an unchanged state do not duplicate alerts.

## Dashboard

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `/dashboard/summary` | Active journeys, risk counts, next departure, unread alerts, provider health, recommended actions |

Risk counts are aggregated from each journey's latest analyses.

## Settings

| Method | Path | Notes |
| --- | --- | --- |
| `GET` | `/settings` | Demo passenger preferences |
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

## Errors and rate limiting

- `429` responses include `Retry-After`.
- Validation errors from FastAPI are normalised into the shared error envelope.
- `GET /health` degrades rather than crashing if PostgreSQL is unreachable at startup.
