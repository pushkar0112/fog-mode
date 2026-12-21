# Phase 19 — Automated Hackathon Demo Recording Report

Date: 2026-12-20. Branch: `main`. No application code was changed. No commits or pushes were made.

## 1. Recording method

- The existing local Fog Mode application was started with PostgreSQL seeded data.
- Backend: FastAPI on `127.0.0.1:8000` with `TRAIN_DATA_PROVIDER=mock`, `MONITORING_SCHEDULER_ENABLED=false`, and `RAILRADAR_API_KEY` empty.
- Frontend: Next.js on `127.0.0.1:3000` with `BACKEND_INTERNAL_URL=http://127.0.0.1:8000`.
- Playwright recorded the browser at 1920 × 1080.
- FFmpeg converted, trimmed, concatenated, normalised audio, muxed narration and subtitles, and exported the final MP4.
- Cinematic footage was downloaded from Pixabay under its free license. No copyrighted movie footage or advertisements were used.

## 2. Demo scenarios used

1. Landing page and dashboard.
2. Journey planner with `Load demo route`.
3. Journey creation and transfer details.
4. Simulated `+75 min` delay and high-risk result.
5. Rescue Mode alternative selection and confirmed replan.
6. Smart Boarding Navigator booking, 3D view, 2D plan and boarding confirmation.
7. Fog Companion questions and responses.
8. Risk board, alternatives, notifications, demo lab and settings views.

## 3. Features demonstrated

- Dashboard and journey overview.
- Journey planning and transfer buffer.
- Delay simulation and connection-risk assessment.
- Rescue Mode with passenger confirmation.
- Smart Boarding Navigator.
- Fog Companion.
- Notifications and settings.
- Deterministic mock train provider.

## 4. Omitted or unavailable features

- No real RailRadar requests were made.
- No AWS, SNS, EventBridge, Lambda or Bedrock services were used.
- No production deployment was used.
- No external notification delivery was used.

## 5. Technical specifications

- File: `artifacts/fog-mode-hackathon-demo.mp4`
- Duration: 180.00 seconds.
- Resolution: 1920 × 1080.
- Aspect ratio: 16:9.
- Frame rate: 30 FPS.
- Video codec: H.264.
- Audio codec: AAC.
- Subtitle stream: mov_text.
- File size: 32608 KiB.

## 6. Verification results

- MP4 opens and plays.
- Frame dimensions are 1920 × 1080.
- Frame rate is 30 FPS.
- Duration is 180.00 seconds.
- Audio track is present and normalised.
- Subtitle cues are present.
- Extracted scene screenshots are not blank.
- Playwright console error count: 0.
- No secrets or personal data appear in the recorded UI.

## 7. Deliverables

1. `artifacts/fog-mode-hackathon-demo.mp4`
2. `artifacts/fog-mode-demo-script.txt`
3. `artifacts/fog-mode-demo-subtitles.srt`
4. `artifacts/fog-mode-demo-scenes/`
5. `docs/PHASE_19_VIDEO_RECORDING_REPORT.md`

## 8. Final result

Phase 19 is complete. The final MP4 is playable and independently verified.
