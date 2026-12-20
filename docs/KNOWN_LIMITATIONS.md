# Fog Mode — Known Limitations

See [release verification](RELEASE.md) for the final local test scope.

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

- Desktop and mobile browser checks use Chromium emulation. Windows Docker and physical phone testing remain outstanding.
- Cloud resources, real SNS delivery, RailRadar and live Bedrock have not been verified.
- The companion falls back to labelled deterministic answers. Read aloud needs an installed local voice for the reply language. No microphone input.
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
- The 3A walkthrough covers fictional coaches B1–B4 with berths 1–64. It cannot locate a coach on a physical platform.
