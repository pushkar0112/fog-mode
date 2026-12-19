# Database

PostgreSQL 16, accessed through SQLAlchemy 2.0 and migrated with Alembic. Two databases are
created by the local Compose stack:

| Database | Purpose |
| --- | --- |
| `fogmode` | Development/demo data |
| `fogmode_test` | Isolated database used by Pytest |

Bootstrap SQL lives in `infrastructure/local/init-db.sql`; the schema is created by
`alembic upgrade head` (initial revision `6c78aadcadac`, followed by `8f3c2a1b7d9e` which makes
the alternative rank index unique).

## Entity relationship

```text
users 1──* journeys 1──* journey_legs *──1 trains *──* stations (via train_stops)
  │            │
  │            └──* connection_analyses 1──* alternative_recommendations
  │                         │
  └──* notifications        └── from_leg / to_leg → journey_legs

trains 1──* train_status_snapshots *──1 stations (current_station)
```

All primary keys are UUIDs. `created_at`/`updated_at` are timezone-aware UTC.

## Tables

### `users`

Single seeded demo passenger (`is_demo = true`). Holds notification channel/type preferences,
`safety_buffer_minutes` (default 8) and optional `quiet_hours_start`/`quiet_hours_end`.
There is no password, token or production identity column.

### `stations`

Fictional station catalogue: unique `code`, name, city, state, IANA `timezone`, coordinates,
platform count and transfer assumptions:

- `minimum_transfer_minutes` — hard floor.
- `default_transfer_minutes` — used when platforms are unknown.
- `platform_transfer_matrix` — JSON map such as `{"8-3": 11}` for platform-pair estimates.

The matrix is the preferred source. Unknown platforms fall back to the station default and are
flagged; transfer time is never assumed to be zero.

### `trains` and `train_stops`

`trains` stores the fictional number/name/operator, source/destination stations, `runs_on` weekday
list (JSON) and `data_source` (`simulated`).

`train_stops` stores the ordered timetable. Times are offsets from local midnight
(`arrival_offset_minutes`, `departure_offset_minutes`) plus `day_offset`, which keeps overnight
services correct. Platform and cumulative distance are optional. A timetable for a date is built
from these offsets in the station's timezone, so no per-date timetable rows are duplicated.

### `journeys` and `journey_legs`

A journey belongs to a user and has a `travel_date`, status (`active`, `completed`, `cancelled`),
`monitoring_state` (`not_monitored`, `active`, `paused`, `completed`, `disrupted`),
`last_monitored_at`, and optional notes.

Legs are concrete and dated: each points at a train, from/to stations, `service_date`, and
timezone-aware `scheduled_departure`/`scheduled_arrival`. The check constraint
`scheduled_arrival >= scheduled_departure` mirrors the validation service. Changing legs deletes and
rebuilds the legs and analyses because the connections themselves change.

### `train_status_snapshots`

Append-only provider observations for a `(train_id, service_date)`:

| Column | Meaning |
| --- | --- |
| `captured_at` | When the provider observed the status (drives freshness) |
| `delay_minutes` | Whole-train delay |
| `stop_delays` | Optional per-station overrides (JSON) |
| `status` | `on_time`, `delayed`, `cancelled`, `unknown` |
| `current_station_id` | Optional position |
| `confidence` | Provider confidence 0–1 |
| `data_source`, `is_live` | Provenance, always simulated here |
| `stale_after_seconds` | Provider-side freshness hint |
| `note` | Human explanation, e.g. scenario injection |

The latest row by `captured_at` is used. No row means the mock returns a fresh, clearly simulated
on-time baseline at read time. Baselines are **not** persisted when a journey is created, so a new
journey does not inherit an arbitrarily old observation.

### `connection_analyses`

Append-only record of every assessment. Indexed by `(journey_id, created_at)`.

- Verdict: `risk_level`, `risk_score` (0–100), `feasibility`, `confidence`.
- Arithmetic: available / usable / required / connection buffer minutes, boarding cutoff,
  transfer minutes, safety buffer, prediction uncertainty.
- Evidence: `reasons` (JSON list), `recommended_action`, `data_freshness_seconds`,
  `is_data_stale`.
- Reproducibility: `inputs` (the full context) and `breakdown` (formula, thresholds, calculation,
  blocking reason, result).

Rows are never updated; `monitor.latest_analyses()` groups the newest row per leg pair.

### `alternative_recommendations`

Recovery options attached to one high-risk/missed analysis. Stores the chosen train, from/to
stations, service date, scheduled/estimated times, transfer buffer, feasibility, rank, reason and
data source. Rank is 1-based and unique per analysis via index. Alternatives come only from
provider timetables; there is no seat/fare table and the API says availability is not modelled.

### `notifications`

In-app alerts with `type`, `severity`, title/message, optional journey/analysis links, JSON payload,
`read_at`, and `dedupe_key`. A unique constraint on `(user_id, dedupe_key)` guarantees each
meaningful event is delivered once; the service also checks before inserting and catches the
constraint race. Indexes cover unread and recent queries.

## Seed data

`python -m app.db.seed` (or `make seed`) is idempotent for the demo user, stations and trains:

- **10 stations** across India with platform transfer matrices.
- **10 fictional trains** (prefix `FM`) with multi-stop timetables, including overnight services.
- **5 journeys** for the demo passenger: scenarios A–D plus one single-leg trip. Each scenario uses
  a different travel date (today … today+3, IST) so status snapshots do not collide.
- Scenario snapshots are inserted for the **first leg only**; second legs use the provider's fresh
  simulated baseline. Delays: A 0, B 45, C 75, D 95 minutes.
- Re-seeding clears that user's journeys, notifications and snapshots for the demo trains, then
  recreates everything. This also discards journeys created during manual testing.

Dates are anchored to `Asia/Kolkata`; re-run the seed if the demo dates have fallen into the past.

## Migration workflow

```bash
cd backend
../backend/.venv/bin/python -m alembic revision --autogenerate -m "describe change"
../backend/.venv/bin/python -m alembic upgrade head
```

Environment-aware URL resolution lives in `backend/alembic/env.py`; `alembic.ini` holds the local
default. Do not commit database URLs containing credentials.

## Transfer profiles (M2)

- `transfer_profiles`: `id`, `user_id` (FK `users`, CASCADE), `name`, `profile_type`, nullable
  `walking_minutes`, `boarding_allowance_minutes`, `safety_buffer_minutes`, boolean planning flags
  (`has_children`, `travelling_with_elderly`, `heavy_luggage`, `reduced_mobility`,
  `wheelchair_assistance`), `is_default`, `notes`, timestamps. Check constraints bound numeric values
  and profile types; partial unique index `uq_transfer_profiles_user_default` on `user_id` where
  `is_default` enforces one default per passenger. Migration `d4e5f6a7b8c9`.
- `journeys.transfer_profile_id`: nullable FK to `transfer_profiles` with `ON DELETE SET NULL`,
  indexed. `NULL` means use the passenger's default profile or legacy preferences.
- Profile details for historical analyses are stored in `connection_analyses.breakdown.personalisation`
  and `inputs.personalisation`; no existing analysis columns were removed.

## Query patterns

- Journey detail loads legs, stations, trains and the newest analyses with `selectinload` to avoid
  N+1 queries.
- `latest_analyses()` sorts descending and keeps the first row per leg pair, then returns them in
  leg order.
- Dashboard aggregation reuses each journey's latest analyses; no risk is recalculated on read.
- Status lookup is a single indexed query per leg/date.
