# Failure test results (2026-11-30 11:38 CST)

| Test | Objective | Result | Detected after (s) | Recovered after (s) | Incident | Details |
|---|---|---|---|---|---|---|
| T1-pod-kill | Application pod terminated | **PASS** | 9.6 | 9.6 | INC-20261130-0016 | POD_REPLACED -> RECOVERED; actions: Kubernetes (automatic); site HTTP 200 |
| T1b-container-crash | Application container crashes | **PASS** | 9.6 | 9.6 | INC-20261130-0017 | CONTAINER_RESTARTED -> RECOVERED; actions: Kubernetes (automatic); site HTTP 200 |
| T2-service-failure | Application service failure (Service deleted) | **PASS** | 18.2 | 24.6 | INC-20261130-0018 | SERVICE_MISSING -> RECOVERED; actions: reapply_manifest=success; site HTTP 200 |
| T3-replica-shortage | Replica shortage (scaled to 0) | **PASS** | 25.6 | 28.9 | INC-20261130-0019 | REPLICAS_SCALED_DOWN -> RECOVERED; actions: scale_to_desired=success; site HTTP 200 |
| T4-health-failure | Application health check failure | **PASS** | 22.4 | 28.2 | INC-20261130-0020 | POD_NOT_READY -> RECOVERED; actions: delete_unhealthy_pods=success; site HTTP 200 |
| T4b-deployment-deleted | Application workload deleted | **PASS** | 18.4 | 22.4 | INC-20261130-0021 | DEPLOYMENT_MISSING -> RECOVERED; actions: reapply_manifest=success; site HTTP 200 |
| email | Email notification for a controlled incident | **SKIP** |  |  |  | SMTP awaiting configuration (.env not filled in) |
| blocked | Blocked recovery: retry limit, no loop, critical notification | **PASS** |  |  | INC-20261130-0022 | attempts=1 (max 3); reason: all approved actions tried or not applicable (delete_unhealthy_pods, rollout_restart) without success; actions during 90 s after escalation: 0; manual_intervention notifications: 1; after unblock: RESOLVED |

Times are measured from the moment the failure was injected. Passed: 7, failed: 0, skipped: 1.
