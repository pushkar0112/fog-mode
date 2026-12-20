# Fog Mode · Getting home through winter delays

Two travellers can be on the same late train and still need different advice. Imagine a winter journey from Bengaluru to Vijayawada with a change at Chennai. A 45-minute delay leaves 45 minutes between trains. With a 12-minute walk, 10 minutes for boarding and an eight-minute safety buffer, one traveller has 15 minutes spare. A family allowing 30 minutes for the walk is already three minutes short.

Fog Mode monitors both legs and explains the margin in minutes. Passengers can change their own transfer requirements. When updates go stale, the app flags uncertainty. When a connection becomes risky, Rescue Mode compares later trains and explains how much time each option leaves. The passenger confirms a new plan. Old booking details are cleared. An illustrative carriage and berth walkthrough helps the passenger practise finding the new seat.

The Next.js client and FastAPI backend use PostgreSQL. AWS SAM defines scheduled EventBridge monitoring, a Lambda function, an SNS topic and a dead-letter queue. A signed request triggers monitoring. Delivery acknowledgements and retry handling protect pending notifications. Local SAM validation, build and mocked integration tests cover this flow. Cloud delivery has not been demonstrated.

The demonstration uses fictional train data. The English, Hindi and Telugu companion uses deterministic tools by default. Bedrock is optional. The app does not reserve seats, verify fares or establish real coach stopping positions.

[Setup](../WINDOWS.md) · [Architecture](ARCHITECTURE.md) · [Verification](VERIFICATION_REPORT.md) · [Demo](HACKATHON_DEMO_SCRIPT.md)
