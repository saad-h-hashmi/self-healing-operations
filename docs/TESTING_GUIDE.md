# Testing Guide

Three kinds of tests exist. **None of them touches anything outside the namespaces `site-a`,
`site-b`, `site-c` and `self-healing`.**

| Kind | Command | Needs a cluster | Duration |
|---|---|---|---|
| Unit tests of the controller logic (fake cluster) | `make test-unit` | no | < 1 s |
| Live failure tests T1–T6 | `make test-failures` | yes | about 15 min |
| Manual failure simulation (demo) | `make simulate SCENARIO=...` | yes | 1–3 min each |

## 1. Unit tests

`self-healing/controller/tests/` contains 31 tests (Python `unittest`, nothing to install)
that run the real engine against a simulated cluster (`fakes.py`). They cover: no false
alarms, temporary failures ignored, every recovery path, Kubernetes-repaired failures
reported without duplicate actions, retry limit, plan exhaustion, circuit breaker, flapping,
forbidden (RBAC) actions, API outage, allowlist, dry run, history surviving a restart,
Alertmanager webhook, configuration validation, password masking, email content, HTML
escaping and email deduplication.

```bash
make test-unit
```

## 2. How to simulate failures

```bash
make simulate                                   # list of scenarios
make simulate SCENARIO=<scenario> [SITE=site-x] # default site depends on the scenario
```

| Scenario | What it does | Expected result |
|---|---|---|
| `pod-kill` | `kubectl delete pod` (one web pod) | Kubernetes replaces it; incident `POD_REPLACED` → RECOVERED (by Kubernetes) |
| `container-crash` | kills nginx (PID 1) inside one pod | kubelet restarts the container; `CONTAINER_RESTARTED` → RECOVERED |
| `unhealthy` | deletes the web page in one pod → readiness probe fails | `POD_NOT_READY`; controller deletes the pod; a fresh pod is healthy |
| `scale-down` | scales the site to 0 replicas | `REPLICAS_SCALED_DOWN`; controller scales back to 2 |
| `service-delete` | deletes the Service | `SERVICE_MISSING`; controller re-applies it (site-c: escalation, Terraform-managed) |
| `deployment-delete` | deletes the Deployment (site-a/b) | `DEPLOYMENT_MISSING`; controller re-creates it |
| `blocked` | ResourceQuota `pods=0` in site-c, then deletes a pod | recovery **cannot** succeed: retries, then RECOVERY_FAILED + critical email |
| `unblock` | removes that ResourceQuota | incident becomes RESOLVED + "restored" email |

## 3. How recovery is triggered

Nothing has to be triggered by hand. The controller checks every 10 s; Prometheus alerts
additionally make it check at once. Follow it with:

```bash
make dashboard     # live page, refreshes every 5 s
make status        # one screen in the terminal
make logs          # structured log of every decision
make incidents     # history with actions and results
```

## 4. How to verify recovery

1. `make status`: the site is `HEALTHY` with `replicas 2/2  HTTP 200`.
2. `make incidents`: the incident is `RECOVERED` (or `RESOLVED`) with its actions and duration.
3. Directly in Kubernetes: `kubectl -n site-b get deploy,pods,svc`.
4. From inside the cluster:
   `kubectl -n self-healing exec deploy/blackbox -- wget -qO- http://web.site-b.svc.cluster.local/ | head -3`.

## 5. How to verify email delivery

1. Fill in `.env` and run `make self-healing` ([EMAIL_NOTIFICATIONS.md](EMAIL_NOTIFICATIONS.md)).
2. `make test-email`: must print `test email sent`, then check the inbox (and spam).
3. `make simulate SCENARIO=scale-down`: three emails (detected, initiated, successful).
4. On the dashboard the Email tile shows `configured (sent N, suppressed M)`.

## 6. Automated live tests (T1–T6)

`make test-failures` (`tests/failure-tests.sh`) runs each scenario with:

* **precondition:** every site HEALTHY and no open incident (waits up to 3 min);
* **execution:** the simulation script;
* **expected result:** the incident type and final status listed in section 2;
* **verification:** the incident from the controller API, plus a real HTTP request to the site
  (must be 200 for RECOVERED);
* **measurement:** time from injecting the failure to detection and to verified recovery.

Results go to `evidence/tests/<timestamp>/` (`results.md`, `results.json`, one
`*.incident.json` per test with the full timeline). Individual tests:
`tests/failure-tests.sh scale-down blocked`.

The email test (T5) is reported as SKIP while SMTP is not configured.

## 7. Safety

* The tests break only the test workloads; no PersistentVolume, Secret or other namespace is touched.
* `blocked` always removes its ResourceQuota afterwards, also when the test fails.
* After the tests, everything is back at 2/2 replicas per site.
