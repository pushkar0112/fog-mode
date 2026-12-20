# Fog Mode M8 on Windows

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

The release extends pushkar0112/fog-mode at cherry f564640. The local Docker stack uses mock railway data. No AWS account is needed. The optional AWS SAM parameter SnsDemoRecipientId restricts publication to a single user UUID and formats a readable alert. Only use it with an isolated topic subscribed by that passenger alone. Other users' items fail delivery in this configuration. Leaving it empty retains the original JSON operations topic, which must never be used for passenger subscriptions. This is not multi-user delivery. No real messages were sent during verification.

When a station has only fictional walking times, RailRadar mode leaves transfer time unknown. Real passenger guidance needs trustworthy station data. The simulated test for delay transitions explicitly supplies mock walk estimates.

## Optional Amazon Bedrock demo

Normal startup keeps the local deterministic assistant. Rebuild once with `.\Start-FogMode.cmd` after updating. In the project directory use Windows PowerShell.

```powershell
.\scripts\Bedrock.ps1 -Mode Check
```

Check looks for AWS CLI v2 and a named profile called fog-mode. With that profile present it verifies AWS identity through STS. It never sends a chat or invokes a model.

If the CLI is missing, follow the [AWS CLI v2 Windows installer guide](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html). If your team uses IAM Identity Center, ask the account owner for the SSO start URL and region and a dedicated role allowed to invoke the selected model. Configure with `aws configure sso --profile fog-mode` and sign in with `aws sso login --profile fog-mode`. For another dedicated profile pass `-AwsProfile NAME`. Use only temporary credentials with narrow Bedrock permissions. Keep access keys and tokens out of chat, .env, source code and screenshots. Without an approved account keep using local mode.

Check that your account supports Converse tool use for the chosen region and model or inference profile. Defaults come from infrastructure/local/bedrock.yml. To change them set `$env:BEDROCK_REGION` and `$env:BEDROCK_MODEL_ID` in PowerShell before enabling. Identity success alone does not verify model permissions or quota.

Only enable for a supervised demo using fictional data and approved billing. Chat messages, history and requested journey fields may go to AWS. A question can take up to four model turns plus SDK retries. Anyone able to access this local demo API can trigger model calls while enabled. Keep ports on loopback.

```powershell
.\scripts\Bedrock.ps1 -Mode Enable
```

The launcher recreates just the API container using the overlay and streams a short-lived AWS CLI session through standard input to a private file in container memory. It does not mount your AWS directory. The database stays in place. Reload a journey, ask about connection risk and check the provider on the answer and the What I checked disclosure. A configured badge is not proof of a successful model reply. If model access fails or the session expires, replies fall back to the labelled local assistant. Renew SSO and repeat Enable for another session.

After the demo, remove the session by recreating the API in local mode.

```powershell
.\scripts\Bedrock.ps1 -Mode Disable
```

This does not deploy Lambda, EventBridge or SNS. Those require an approved AWS environment and a reachable HTTPS backend as described in [the AWS deployment guide](docs/AWS_SETUP_GUIDE.md).
