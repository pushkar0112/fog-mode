# Fog Mode — Known Limitations

Current status: M6 complete (M0–M6 implemented and verified). M7 (Winter Midnight redesign /
accessibility) and M8 (final packaging) remain partially addressed.

## Product / data

- All trains, stations, timetables, platforms and running statuses are fictional simulated demo
  data from `MockTrainDataProvider` unless `TRAIN_DATA_PROVIDER=railradar` is configured. Nothing
  in the M2 screens should be used for real travel decisions.
- Transfer profiles are passenger-entered planning values. Flags (children, elderly companion, heavy
  luggage, reduced mobility, wheelchair assistance) add planning tips only. They never infer
  mobility, fitness or assistance needs, and never change the numbers automatically.
- Additional delay tolerance assumes the onward train departs as currently estimated. One extra
  minute of incoming delay reduces the margin by one minute. It is not a probability forecast.
- The `/profiles` signature comparison uses an illustrative timetable (11:30 arrival, 45 min delay,
  13:00 departure) so the demonstration does not depend on seeded journey dates. Both results still
  come from the real backend risk engine.
- Timezone handling is IST for display; API datetimes are timezone-aware ISO strings.

## Engineering / test coverage

- Playwright E2E was not re-run in this pass (11 tests reported by the previous agent). Browser
  binaries were not installed in the fresh workspace.
- Docker image builds, Compose runtime and AWS SAM validation were not re-run in this pass.
- No AWS credentials, `aws` CLI or `sam` CLI were available. No cloud deployment was attempted.
- AI provider (Bedrock) is optional: when credentials are absent the companion uses the labelled
  deterministic fallback. Voice/TTS is not implemented.
- Automatic journey recalculation after profile edits/deletes calls `refresh_journey(...,
  notify=False)`) so automatic profile maintenance does not spam notifications. Explicit assignment
  via `PUT /journeys/{id}/transfer-profile` uses normal deduplicated notifications.
- Deleting a profile detaches journeys that referenced it (`ON DELETE SET NULL`) and they fall back
  to the default profile or the legacy provider estimate + saved safety preference.
- Default profile uniqueness is enforced by a partial unique index; the API demotes previous
  defaults within the same transaction.
- Existing seeded analysis rows created before M2 have no `personalisation` block. The serializer
  derives personalised numbers from stored columns and falls back to empty personalisation detail
  for those older rows. Running a refresh recalculates them with full metadata.
- M7 full Winter Midnight redesign, Simple/Advanced modes and a complete accessibility audit are
  not yet done; the existing UI keeps reduced-motion support and focus-visible outlines.
- M8 packaging (Docker, Makefile, .env.example, scripts, docs) is present; final submission assets
  (architecture diagram, demo video) remain optional.

## Local environment notes

- The workspace initially had no `.env`. The app defaults work for local development; copy
  `.env.example` to `.env` and `frontend/.env.local` before running the launcher or Docker setup.
- Existing process on ports 3000/8000 belonged to an unrelated project (`D:\Hackathon\aws`) and was
  left untouched. Verification used ports 8100 (API) and 3100 (web) with a temporary database.
- `next typegen` must run before a standalone `tsc --noEmit` on a clean checkout because Next.js
  generates `LayoutProps` in `.next/types`. `npm run build` runs type generation itself.
