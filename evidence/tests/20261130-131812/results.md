# Failure test results (2026-11-30 13:18 CST)

| Test | Objective | Result | Detected after (s) | Recovered after (s) | Incident | Details |
|---|---|---|---|---|---|---|
| email-incident | Incident that produces emails | **PASS** | 21.2 | 26.1 | INC-20261130-0024 | REPLICAS_SCALED_DOWN -> RECOVERED; actions: scale_to_desired=success; site HTTP 200 |
| email | Email notification for a controlled incident | **PASS** |  |  |  | 3 email(s) accepted by the SMTP server (failed: 0). Delivery to the inbox must be confirmed by the recipient. |

Times are measured from the moment the failure was injected. Passed: 2, failed: 0, skipped: 0.
