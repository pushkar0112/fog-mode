# Phase 19.1 — Hackathon Video Final Revision Report

Date: 2026-12-20. Branch: `main`. No application code was changed. No commits or pushes were made. No AWS resources were deployed.

## 1. What was changed

- Revised the final 45 seconds of `artifacts/fog-mode-hackathon-demo.mp4`.
- Kept the first 135 seconds of the existing demonstration footage unchanged: winter problem, Fog Mode introduction, journey planning, delay and risk detection, Rescue Mode, Smart Boarding Navigator, Fog Companion, and feature views.
- Replaced the previous outro/final 45 seconds with three new segments:
  - 2:15-2:36 — Technology stack and architecture diagram.
  - 2:36-2:54 — AWS integration diagram.
  - 2:54-3:00 — Closing screen.
- Updated `artifacts/fog-mode-demo-script.txt` and `artifacts/fog-mode-demo-subtitles.srt` to match the new 8-segment timeline.
- Added new visuals to `artifacts/fog-mode-demo-scenes/`:
  - `architecture-diagram.png`
  - `aws-diagram.png`
  - `closing-screen.png`
  - `seg-arch.mp4`, `seg-aws.mp4`, `seg-close.mp4`, `new-45.mp4`
- Regenerated narration audio for the three revised segments using macOS `say` (voice Samantha) and padded it to the new segment durations.
- Original video preserved as `artifacts/fog-mode-hackathon-demo-original-backup.mp4`.

## 2. Judging criteria covered

1. About the project: Scenes 1-5 demonstrate the winter connection problem, Fog Mode introduction, two-train journey planning, delay simulation, connection-risk calculation, Rescue Mode, Smart Boarding Navigator, and Fog Companion.
2. Tech stack and architecture: Scene 6 names Next.js, TypeScript, FastAPI, and PostgreSQL, and shows the verified architecture flow Passenger → Next.js Frontend → FastAPI Backend → PostgreSQL and FastAPI Backend → Train Data Provider → Risk Engine → Notification System.
3. How AWS has been used: Scene 7 names Amazon EventBridge, AWS Lambda, SNS, SQS, and CloudWatch, and states that the AWS infrastructure is prepared in code but not deployed and that the demo uses deterministic mock train data.
4. Learning and growth: Communicated through the technology section (handling uncertain or incomplete train data, deterministic risk calculation, event-driven notification architecture, modular and extensible system).

## 3. Updated video timeline

| Time | Segment | Content |
|---|---|---|
| 0:00-0:20 | Scene 1 | Winter railway connection problem |
| 0:20-0:40 | Scene 2 | Fog Mode introduction |
| 0:40-1:10 | Scene 3 | Two-train journey planning |
| 1:10-1:45 | Scene 4 | Delay simulation and connection-risk calculation |
| 1:45-2:15 | Scene 5 | Rescue Mode and alternative trains |
| 2:15-2:36 | Scene 6 | Technology stack and architecture |
| 2:36-2:54 | Scene 7 | AWS integration |
| 2:54-3:00 | Scene 8 | Closing message and tagline |

## 4. AWS claims verified against actual implementation

Verified against `infrastructure/aws/template.yaml` and `infrastructure/aws/lambda/handler.py`:

- Amazon EventBridge: scheduled rule `MonitoringScheduleRule` with configurable schedule expression and state (default DISABLED).
- AWS Lambda: `MonitoringLambda` Python 3.12 function `handler.handler`, invokes the Fog Mode internal monitoring endpoint.
- Amazon SNS: `AlertTopic` for alert publication by Lambda.
- Amazon SQS: `DeadLetterQueue` used as the dead-letter queue for the EventBridge target and Lambda failure destination.
- Amazon CloudWatch: `MonitoringLogGroup` with configurable retention (default 14 days); structured JSON logs from the Lambda handler.
- AWS Secrets Manager: referenced by `MonitoringHmacSecretArn` for the shared HMAC secret.
- AWS IAM: least-privilege `MonitoringLambdaRole` with logs, secrets, SNS publish, and SQS send permissions.
- Internal boundary: `POST /api/v1/internal/monitoring/run` requires HMAC-SHA256 authentication and stores event ids for replay protection; `POST /api/v1/internal/notifications/delivery` acknowledges delivery.
- Durable outbox: `notification_delivery_outbox` rows are written in the same transaction as notifications when `SNS_OUTBOX_ENABLED=true`; Lambda publishes and acknowledges results.
- Status: AWS infrastructure is defined in code but has not been deployed. The schedule state defaults to DISABLED. The demo uses `TRAIN_DATA_PROVIDER=mock` with no API key. No live AWS, SNS, RailRadar, or Bedrock calls are made.

## 5. Technical video specifications

- File: `artifacts/fog-mode-hackathon-demo.mp4`
- Duration: 180.00 seconds
- Resolution: 1920 x 1080
- Aspect ratio: 16:9
- Frame rate: 30 FPS
- Video codec: H.264 (libx264, High profile, level 4.0)
- Audio codec: AAC (LC, 48000 Hz, stereo)
- Subtitle stream: mov_text (embedded)
- File size: approximately 17 MiB

## 6. Audio and subtitle verification

- Narration was generated with macOS `say` using voice Samantha and normalized to the 180-second timeline.
- Subtitle file contains 8 cues synchronized to the narration segments.
- Embedded mov_text subtitles were extracted and verified to match `artifacts/fog-mode-demo-subtitles.srt`.
- Architecture and AWS diagrams are static 1920 x 1080 images with a subtle zoom for visual interest; text was checked for readability.

## 7. Final duration

180.00 seconds (exactly 3 minutes, within the 180-second maximum).

## 8. Limitations and unverified claims

- AWS infrastructure has not been deployed; no live AWS dashboard or notification delivery is shown.
- The architecture and AWS diagrams are created visuals based on repository code, not screenshots of running AWS consoles.
- The first 135 seconds reuse the existing recorded application footage; no new browser recording was performed for this revision.
- The original video is preserved as `artifacts/fog-mode-hackathon-demo-original-backup.mp4`.
- No commits or pushes were made.
