# Risk engine

The connection risk engine is a pure, deterministic function. Given the same timetable, status,
transfer estimate and thresholds it always returns the same verdict, score and explanation.

Source: `backend/app/services/risk_engine/engine.py` · tests: `backend/tests/test_risk_engine.py`.

## Inputs

`ConnectionRiskContext` (dataclasses in `risk_engine/types.py`):

| Input | Meaning |
| --- | --- |
| `first_train_scheduled_arrival` | Timetabled arrival at the interchange |
| `first_train_estimated_arrival` | Provider estimate, or `null` when unknown |
| `connecting_scheduled_departure` | Scheduled departure of the onward train, unless it is itself delayed, in which case its estimated departure is used |
| `boarding_cutoff_minutes` | Minutes before departure that boarding closes |
| `platform_transfer_minutes` | Walk/transfer estimate, or `null` when unknown |
| `transfer_source` | `platform_matrix`, `station_default_known_platforms`, `station_default_unknown_platform`, `manual_estimate`, … |
| `safety_buffer_minutes` | Passenger preference (default 8) |
| `from_platform`, `to_platform` | Used for the transfer estimate and confidence |
| `data_captured_at` | When the status was observed |
| `data_source`, `is_live` | Provenance (`simulated` in this build) |
| `provider_confidence` | Provider quality signal 0–1 |
| `first_train_cancelled`, `connecting_train_cancelled` | Hard failures |
| `now` | Evaluation instant; must be timezone-aware |

All datetimes must be timezone-aware. Naive datetimes raise `ValueError` rather than being guessed.

## Thresholds

Configurable through environment variables and surfaced in every response:

| Setting | Default | Effect |
| --- | --- | --- |
| `RISK_HIGH_RISK_BUFFER_MINUTES` | 5 | Buffer below this is `HIGH_RISK` |
| `RISK_CAUTION_BUFFER_MINUTES` | 20 | Buffer below this is at most `CAUTION` |
| `RISK_SAFETY_BUFFER_MINUTES` | 8 | Passenger margin required on top of the transfer |
| `RISK_BOARDING_CUTOFF_MINUTES` | 10 | Boarding closes this long before departure |
| `RISK_FRESH_DATA_SECONDS` | 300 | Older status adds a caution reason |
| `RISK_STALE_DATA_SECONDS` | 900 | Older status is `UNKNOWN` |
| `RISK_MIN_SAFE_CONFIDENCE` | 0.55 | Below this, never `SAFE` |

`RiskThresholds.__post_init__` rejects inconsistent configuration (e.g. caution ≤ high-risk,
fresh window > stale window).

## Arithmetic

```text
available = connecting_departure - first_train_estimated_arrival      (minutes)
usable    = available - boarding_cutoff
required  = platform_transfer_minutes + safety_buffer
buffer    = usable - required
```

The boarding cutoff is also converted to an absolute deadline:

```text
cutoff_deadline = connecting_departure - boarding_cutoff_minutes
```

A negative available time means the first train is estimated to arrive after the onward train has
already left. A negative buffer means the transfer is not realistically achievable.

## Decision order

The order matters; later rules never override an earlier blocker.

1. **First train cancelled → `MISSED`.** Infeasible; book another first train.
2. **Connecting train cancelled → `MISSED`.** Choose another onward service.
3. **Missing estimated arrival → `UNKNOWN`.** Fog Mode does not assume on-time.
4. **Missing platform transfer time → `UNKNOWN`.** A missing estimate is never treated as zero.
5. **Missing status timestamp → `UNKNOWN`.** Freshness cannot be verified.
6. **Stale status (`freshness > stale_data_seconds`) → `UNKNOWN`.** The last estimate is reported
   for context but cannot support a verdict.
7. **Arrival at/after the boarding-cutoff deadline → `MISSED`.** Records how many minutes late.
8. **Buffer `< high_risk_buffer_minutes` → `HIGH_RISK`.**
9. **Buffer `< caution_buffer_minutes`, or stale-but-usable, old, low-confidence, unknown-platform
   data → `CAUTION`.**
10. **Otherwise → `SAFE`.**

Additional caution triggers:

- Status older than `fresh_data_seconds` but not stale yet.
- Platforms unknown (station-level transfer estimate used).
- Confidence score below `min_safe_confidence`.
- Prediction uncertainty could consume the remaining margin:
  `buffer < caution_threshold + uncertainty`.

## Confidence and uncertainty

```text
confidence = clamp(provider_confidence or 0.85, 0, 1)
           - min(0.30, freshness_ratio * 0.30)      # freshness_ratio = freshness / stale_window
           - 0.20 if transfer source unknown
           - 0.08 if transfer source is a station default rather than a platform matrix
           - 0.04 if either platform is unknown
uncertainty_minutes = (1 - confidence) * 20
```

Bands: `high` ≥ 0.70, `medium` ≥ 0.45, otherwise `low`. Blocking unknowns force confidence to
`low` and cap the score.

The provider confidence is not inflated for simulated data: simulated status is internally
consistent but explicitly marked `is_live = false` in every response.

## Risk score (0–100)

Higher means more dangerous. It is derived from the level and buffer, not random:

| Level | Score |
| --- | --- |
| `MISSED` | 100 |
| `UNKNOWN` | 50 |
| `HIGH_RISK` | 70 → 90 as buffer falls from +5 to −10 |
| `CAUTION` | 35 → 55 as buffer falls toward the caution threshold |
| `SAFE` | 5 → 20 as buffer approaches the caution threshold |

## Worked example — the seeded demo connection

FM1001 arrives Chennai (MAS) at **11:30**; FM2001 departs **13:00** from platform 3. The platform
matrix gives an 8→3 transfer of **12 min**, boarding cutoff **10 min**, safety buffer **8 min**.

```text
available = 13:00 - 11:30 = 90 min
usable    = 90 - 10       = 80 min
required  = 12 + 8        = 20 min
buffer    = 80 - 20       = +60 min  → SAFE (score 5)
```

| Scenario | Delay | Estimated arrival | Available | Buffer | Verdict |
| --- | --- | --- | --- | --- | --- |
| A | 0 min | 11:30 | 90 | +60 | `SAFE` |
| B | 45 min | 12:15 | 45 | +15 | `CAUTION` |
| C | 75 min | 12:45 | 15 | −15 | `HIGH_RISK` |
| D | 95 min | 13:05 | −5 | −25 | `MISSED` (cutoff 12:50 passed by 15 min) |

### Stale variant

If the same status was captured 35 minutes ago with `stale_data_seconds = 900` (15 min), rule 6 wins:
the verdict is `UNKNOWN`, `is_data_stale = true`, confidence is capped low, and the action says to
check official updates. The buffer implied by the old estimate is still recorded for transparency,
but it is never presented as a safe conclusion.

### Unknown transfer variant

Removing `platform_transfer_minutes` (or setting it to `null`) produces `UNKNOWN` at rule 4 with the
reason “A missing transfer time is never treated as zero.” This is the core safety property.

## Midnight and timezone handling

- Timetables are built from station-local midnight plus stored offsets and `day_offset`; overnight
  services and next-day arrivals use the correct calendar day.
- All comparisons use timezone-aware datetimes; `datetime.timestamp()` is used for the boarding
  deadline so different offsets remain comparable.
- No naive “minutes since midnight” arithmetic is used across day boundaries.

## Alternatives trigger

The monitor asks the alternatives engine only when the verdict is `HIGH_RISK` or `MISSED`.
Alternatives are searched from the provider timetable between the first train's estimated arrival
and 12 hours later, ranked by earliest departure, deduplicated per train, and marked feasible,
marginal or infeasible using the same buffer logic. No result means an explicit “no services found”
message — never invented inventory.

## Reproducing a verdict

`POST /api/v1/connections/analyze` accepts a context and returns the full assessment. Every stored
analysis also persists its `inputs` and `breakdown`, including:

```json
{
  "formula": {
    "available_transfer": "connecting_departure - first_train_estimated_arrival",
    "required_transfer": "platform_transfer + safety_buffer",
    "usable_transfer": "available_transfer - boarding_cutoff",
    "connection_buffer": "usable_transfer - required_transfer"
  },
  "thresholds": {"caution_buffer_minutes": 20, "high_risk_buffer_minutes": 5, "...": "..."},
  "calculation": {"available_transfer_minutes": 15, "connection_buffer_minutes": -15},
  "blocking_reason": "stale_data"
}
```

The UI renders this in **Why this result?** on each connection card.

## Personalised connection intelligence (M2)

The formula is unchanged, but the inputs can now come from a passenger transfer profile
(`backend/app/services/personalisation.py`):

```text
available_time           = connecting_departure - incoming_estimated_arrival
personalised_required    = walking_requirement + boarding_allowance + safety_buffer
remaining_margin         = available_time - personalised_required
                         = (available_time - boarding_allowance) - (walking + safety)
```

- `walking_requirement`: profile value (source `profile_walking_estimate`) **replaces** the provider
  platform transfer estimate. It is never added to it.
- `boarding_allowance`: profile value, else `RISK_BOARDING_CUTOFF_MINUTES` (default 10).
- `safety_buffer`: profile value, else the passenger's saved safety buffer, else system default (8).
- Each component is counted once. `required_transfer_minutes` keeps its M1 meaning (walking +
safety); `personalised_required_minutes` is walking + boarding + safety and equals
  `available_transfer_minutes - connection_buffer_minutes`.

Additional fields in `breakdown.calculation` and `breakdown.delay_tolerance`:

- `personalised_required_minutes`, `remaining_margin_minutes`, `walking_requirement_minutes`,
  `boarding_allowance_minutes`.
- `additional_delay_tolerance_minutes = max(0, remaining_margin)` for usable connections, `0` for
  `MISSED`/`UNKNOWN`. It assumes the onward train departs as currently estimated.
- `delay_tolerance_before_high_risk_minutes = max(0, remaining_margin - high_risk_threshold)` for
  usable connections, `0` for `MISSED`/`UNKNOWN`.
- `breakdown.personalisation` records profile identity, origins (`profile`, `provider`,
  `user_preference`, `system_default`), provider estimate that was overridden, flags (tips only)
  and explanation lines.

Flags such as travelling with children, an elderly companion, heavy luggage, reduced mobility or
wheelchair assistance are planning information only. They never infer mobility and never change the
numbers automatically.

### Signature demonstration (backend result)

Same train and 45-minute delay: arrival 11:30 → estimated 12:15, connecting departure 13:00
(available 45 min).

| Passenger | Walking | Boarding | Safety | Required | Margin | Verdict | Extra delay tolerated |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A | 12 | 10 | 8 | 30 | +15 | `CAUTION` | 15 (10 before High risk) |
| B | 30 | 10 | 8 | 48 | −3 | `HIGH_RISK` | 0 |

`POST /api/v1/connections/compare` runs both through `evaluate_connection`; `/profiles` displays the
result.
