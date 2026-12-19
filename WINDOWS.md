# Fog Mode M1 on Windows

Extract the complete project, start Docker Desktop with Linux containers and open PowerShell in the folder containing Start-FogMode.cmd. The first build downloads images, packages and fonts. The local Compose project uses ports 3000, 8000 and 5432. Stop other copies of the same stack before switching versions. Docker reuses the existing fog-mode-local database volume.

- For a fresh demo, run ` .\Start-FogMode.cmd setup `. Answer Y only to load or reset the fictional journeys. Loading samples replaces the demo passenger's journeys, notifications and train status snapshots.
- For normal use run ` .\Start-FogMode.cmd `. It preserves journeys.
- Stop with ` .\Start-FogMode.cmd stop `. The database volume is retained.

Open [Demo Lab](http://localhost:3000/demo) and click **Run all scenarios**. Expect A Safe, B Caution, C High risk, D Missed. Inject stale status and look for Unverified. Refresh the scenarios before recording.

Open [Planner](http://localhost:3000/planner), load the demo route and look for Estimated margin. With the default safety buffer the 11.30 to 13.00 connection has 90 minutes available and needs 30. Create it and apply a 75-minute delay. Check High risk, alternative services and the notification centre. The railway information here is fictional. No booking or seat availability is verified.

[API health](http://localhost:8000/api/v1/health) should show an active database and simulated provider. If startup fails, run the following in PowerShell.

```powershell
docker compose -f infrastructure/local/docker-compose.yml --profile app ps
docker compose -f infrastructure/local/docker-compose.yml --profile app logs --tail 80 api web
```

## Engineering notes

The source snapshot is based on pushkar0112/fog-mode at 28a484b. The local Docker stack uses mock railway data. No AWS account is needed. The optional AWS SAM parameter SnsDemoRecipientId restricts publication to a single user UUID and formats a readable alert. Only use it with an isolated topic subscribed by that passenger alone. Other users' items fail delivery in this configuration. Leaving it empty retains the original JSON operations topic, which must never be used for passenger subscriptions. This is not multi-user delivery. No real messages were sent during verification.

When a station has only fictional walking times, RailRadar mode leaves transfer time unknown. Real passenger guidance needs trustworthy station data. The simulated test for delay transitions explicitly supplies mock walk estimates.
