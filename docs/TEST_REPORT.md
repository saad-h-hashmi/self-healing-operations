# Test Report

All results below were produced on 30 November 2026 in the lab described in
[PROJECT_PROGRESS.md](../PROJECT_PROGRESS.md) (Ubuntu 26.04.1 VM on VMware, 2 vCPU, 9 GiB RAM,
6-node K3s v1.37.2 cluster). Raw evidence is in [`evidence/`](../evidence/). Nothing in this
report is estimated or invented: every number comes from a recorded run.

## Summary

| Area | Result |
|---|---|
| Baseline of the original project | done; gaps measured ([BASELINE_REPORT.md](BASELINE_REPORT.md)) |
| Unit tests (controller logic) | **33 / 33 pass** |
| Live failure tests T1–T6 | **8 / 8 pass** (T1–T4b and T6 in the final run, T5 after SMTP was configured) |
| Real, unplanned incidents handled | 3 sites recovered after disk-pressure evictions (section 4) |
| Least-privilege check (RBAC) | **16 / 16** permissions as designed (section 5) |
| Previous lab project unaffected | `make health` HEALTHY before and after (section 6) |
| **Email (T5)** | **PASS**: Gmail SMTP accepted the test email and all 3 incident emails (0 failures); arrival in the inboxes confirmed by the student (section 2) |

## 1. Unit tests

`make test-unit` (Python `unittest`, simulated cluster in `tests/fakes.py`): **Ran 33 tests, OK**.

| Group | Tests |
|---|---|
| Detection | healthy cluster opens no incident; temporary failure below threshold ignored; root cause (scale-down not reported as "unreachable"); API outage |
| Recovery | replica shortage restored; unready pod replaced; Service re-applied; Deployment re-created; crash loop moves to the next action after a failed attempt |
| No duplication | container restart and pod replacement reported, not repaired twice; **slow replacement pod not treated as a new failure (regression test, section 3.2)**; Kubernetes timeout hands over to normal handling |
| Limits | blocked recovery escalates and stops; retry limit; circuit breaker; flapping; no approved action → manual intervention; RBAC-forbidden action counts as a failed attempt; inapplicable action skipped |
| Safety and configuration | allowlist respected; dry run changes nothing; history and attempt count survive a restart; configuration validation (all errors listed); password never in `repr` |
| Alerts and email | Alertmanager alert → notification-only incident, resolved with the alert, no duplicates; handled alert only wakes the loop; every required field in the email; HTML escaped; deduplication within cooldown; disabled type / missing SMTP |

## 2. Live failure tests: final run

Run `evidence/tests/20261130-113045/` (`tests/failure-tests.sh`, final controller version).
For every test: **precondition** = all three sites HEALTHY and no open incident; **verification**
= incident state from the controller API **and** a real HTTP request to the site from inside the
cluster. Times are measured from the moment the failure was injected.

| # | Test | Procedure | Expected | Actual | Result | Detected after | Healthy and verified after |
|---|---|---|---|---|---|---|---|
| T1 | Application pod failure | `kubectl delete pod` (site-a) | Kubernetes replaces the pod; controller reports `POD_REPLACED` | `POD_REPLACED` → RECOVERED by Kubernetes, no controller action, HTTP 200 | **PASS** | 9.6 s | 9.6 s |
| T1b | Container crash | kill nginx (PID 1) in a site-b pod | kubelet restarts; `CONTAINER_RESTARTED` | → RECOVERED by Kubernetes, HTTP 200 | **PASS** | 9.6 s | 9.6 s |
| T2 | Application service failure | `kubectl delete service web` (site-a) | `SERVICE_MISSING`; Service re-applied | `reapply_manifest` = success, HTTP 200 | **PASS** | 18.2 s | 24.6 s |
| T3 | Replica shortage | scale site-b to 0 | `REPLICAS_SCALED_DOWN`; back to 2 | `scale_to_desired` = success, HTTP 200 | **PASS** | 25.6 s | 28.9 s |
| T4 | Application health failure | delete `index.html` in a site-a pod (readiness fails) | `POD_NOT_READY`; pod replaced | `delete_unhealthy_pods` = success, HTTP 200 | **PASS** | 22.4 s | 28.2 s |
| T4b | Workload deleted | `kubectl delete deployment web` (site-b) | `DEPLOYMENT_MISSING`; re-created | `reapply_manifest` = success, HTTP 200 | **PASS** | 18.4 s | 22.4 s |
| T5 | Email notification | site-b scaled to 0 with SMTP configured (run `20261130-123510`) | 3 emails accepted by the SMTP server and received | `INC-20261130-0023` RECOVERED; **3 emails accepted by Gmail, 0 failed** | **PASS** | 21.7 s | 29.8 s |
| T6 | Recovery failure | ResourceQuota `pods=0` in site-c, then delete a pod | retries within limit, stops, critical notification, no loop | see below | **PASS** | – | – |

**T6 in detail** (incident `INC-20261130-0022`, times are UTC as stored by the controller):
```
17:33:52 failure detected: Fewer replicas are available than desired (available=1, desired=2;
         Kubernetes reports: pods "web-856598d56-d8ft8" is forbidden: exceeded quota: block-pods ...)
17:33:52 recovery plan: delete_unhealthy_pods -> rollout_restart
17:33:52 skipped delete_unhealthy_pods: there are no unhealthy pods
17:33:52 attempt 1/3: rolling restart of site-c/web started
17:34:31 Prometheus alert SiteReplicasUnavailable firing: site-c has fewer available replicas than desired
17:34:54 attempt 1 (rollout_restart) did not restore health
17:35:11 automatic recovery stopped: all approved actions tried or not applicable ... administrator notified
17:38:36 component is healthy again (after 284.0 s)        <- after the quota was removed
```
* Retry limit respected: 1 attempt executed (max 3), and the inapplicable action was skipped.
  `reapply_manifest` is excluded for site-c because site-c is managed by Terraform.
* **No loop:** 0 recovery actions in the 90 s after the escalation (counter from `/api/status`).
* Notifications generated: failure detected, recovery initiated, recovery attempt failed,
  **manual intervention**, restored. Each is recorded as "not sent (SMTP not configured)".
* The Prometheus → Alertmanager → controller path is visible in the timeline (17:34:31).

**Detection time.** Checks run every 10 s, and a failure must be confirmed for at least one
more interval, so detection took 18–26 s for failures the controller repairs. Failures that
Kubernetes repairs itself are reported in under 10 s. Once detected, the controller's repair was
verified within 3–7 s.

**Email (T5) and email content.** T5 ran after the student configured Gmail SMTP with an App
Password (`.env`, mode 600, git-ignored). First `make test-email` (log: `test email sent` to 3
recipients), then the controlled incident `INC-20261130-0023`: the controller's email counter rose
by 3 (failure detected, recovery initiated, recovery successful) with 0 failures, which means
`smtp.gmail.com` accepted them, and the student confirmed that the emails arrived in the inboxes. Email content:
every required field is present (unit test and [real rendered examples](../evidence/email-examples/)).
In the earlier runs, without SMTP, each notification was still generated at the right stage and
recorded as "not sent (SMTP not configured)".

## 3. Earlier runs and the defects they found

### 3.1 Test script defect (run at 11:10)
The first run stopped silently after starting T1. The cause was `kubectl … | head -1` in the
pod-selection helper: `head` closed the pipe early, `kubectl` received SIGPIPE, and with
`set -o pipefail` the script exited. **Fix:** select the pod with a jsonpath query instead,
and record a failed injection as FAIL instead of exiting.

### 3.2 Controller defect: replacement pod deleted (run `20261130-111210`)
That run passed 7/7 non-email tests, but the incident list showed two extra incidents
(`INC-…-0005`, `INC-…-0007`). After each pod kill, the controller opened
`REPLICAS_UNAVAILABLE` and **deleted the replacement pod that Kubernetes was still starting**.

*Cause:* while an incident is open, the loop polls every 3 s instead of 10 s, so "4
consecutive checks" took only about 12 s, which is shorter than the replacement pod's start-up.
Also, an incident where *Kubernetes* is repairing the site did not stop new incidents for
its side effects.
*Fix:* confirmation now also requires a minimum **time** ((threshold − 1) × poll interval), and
Kubernetes-repair incidents suppress new incidents for that site until verified or timed out.
*Regression test* `test_slow_replacement_pod_is_not_treated_as_a_new_failure`. It fails on the
old code: the replacement pod `web-h1-007` was deleted. It passes on the new code.
*Live confirmation:* two extra pod-kill runs (`INC-…-0014`, `0015`) and the final run produced
exactly one incident per failure, with consecutive incident IDs and no extra actions.

## 4. Real incident: disk pressure during the first deployment

Not a planned test. While the stack was first deployed (16:25 UTC), the VM's free disk dropped
below the kubelet's eviction threshold (5% ≈ 1 GB). Kubernetes evicted pods on 4 of 6 nodes,
in this project **and in the previous lab project**. The controller handled the three test
sites on its own (`evidence/incidents/real-eviction-incidents-2026-11-30.json`):

| Incident | Site | Failure | Action | Result |
|---|---|---|---|---|
| INC-20261130-0001 | site-b | REPLICAS_UNAVAILABLE (evicted pods) | delete_unhealthy_pods | attempt failed (node still under pressure); site healthy again 68 s after detection → RESOLVED |
| INC-20261130-0002 | site-c | REPLICAS_UNAVAILABLE | delete_unhealthy_pods | RECOVERED in 60.5 s |
| INC-20261130-0003 | site-a | REPLICAS_UNAVAILABLE | delete_unhealthy_pods | RECOVERED in 55.4 s |

The nodes themselves only recovered after about 3 GB was free (the kubelet's
`evictionMinimumReclaim` of 10% keeps evicting until 5% + 10% is free). This was done by
lowering the ext4 root reserve to 1% (`tune2fs -m 1`), system clean-up (old snap revisions, apt
cache, journal) and removing unused files. *Lessons:* a disk-space warning was added to
`make deploy`, and the requirement is documented in the installation guide. A "full disk"
cannot be repaired from inside the cluster; it is listed as a limitation.

## 5. Security checks

* **RBAC** (`evidence/rbac-check.log`, `kubectl auth can-i --as=…selfheal-controller`): allowed:
  get deployments, patch deployments/scale, delete pods, patch services (site namespaces only).
  Denied: delete deployments / services / namespaces / PVCs, get secrets (also in
  `self-healing`), pods/exec, any access to the previous project's `sitepulse` and `monitoring`
  namespaces, delete resourcequotas, create namespaces. **16/16 as designed.**
* **Pod Security:** the `self-healing` namespace enforces `restricted`; all four pods were
  admitted (non-root, no privilege escalation, capabilities dropped, read-only root filesystem).
* **Secrets:** a scan of all files to be published found no credentials, tokens or private keys.
  `.env`, `build/` (generated sites list and Alertmanager config) and `terraform.tfstate` are
  git-ignored. Ansible handles secrets with `no_log` and passes them through stdin.
* **NetworkPolicy:** only pods in `self-healing` can reach the controller. Verified indirectly:
  the API-server proxy is refused (502), while port-forward works.
* **HTTP interface:** malformed webhook body → 400, unknown path → 404, body size limited to 1 MB.

## 6. Previous lab project unaffected

| When | `make health` in `~/multi-site-ha-platform` | Evidence |
|---|---|---|
| Before any change | HEALTHY (6/6 nodes, etcd 3/3, SitePulse 3/3, visits 252) | `evidence/baseline/old-project-health-before.log` |
| After the disk incident was resolved | HEALTHY (6/6 nodes, etcd 3/3, SitePulse 3/3, **visits 252**: data intact) | `evidence/baseline/old-project-health-after-disk-recovery.log` |

No file of the previous project was modified. Its pods were evicted temporarily by the disk
incident (section 4), not by this project's code; the controller has no permissions there
(section 5). After the incident, the 3 SitePulse replicas run in sites A and B only, instead of
A, B and C. This can be rebalanced with `kubectl -n sitepulse rollout restart deploy/sitepulse`.

## 7. Not tested / environment limitations

| Item | Reason |
|---|---|
| Native single-node K3s path of the original playbook | no native K3s on this VM (sudo needs a password, port 6443 in use) |
| Node or VM failure | all nodes are containers on one VM; out of scope for the controller (the previous project tested node and site failover) |
| `SiteContainerMemoryHigh` / `CpuHigh` alerts firing | rules load and evaluate without errors; no load test was run to trigger them |
| Alertmanager direct email for `SelfHealingControllerDown` | the email route is configured and `amtool check-config` passes; the controller was not deliberately stopped to trigger it |
