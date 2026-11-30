# Failure test results (2026-11-30 11:30 CST)

| Test | Objective | Result | Detected after (s) | Recovered after (s) | Incident | Details |
|---|---|---|---|---|---|---|
| T1-pod-kill | Application pod terminated | **PASS** | 2.9 | 9.9 | INC-20261130-0014 | POD_REPLACED -> RECOVERED; actions: Kubernetes (automatic); site HTTP 200 |
| T1-pod-kill | Application pod terminated | **PASS** | 8.5 | 8.5 | INC-20261130-0015 | POD_REPLACED -> RECOVERED; actions: Kubernetes (automatic); site HTTP 200 |

Times are measured from the moment the failure was injected. Passed: 2, failed: 0, skipped: 0.
