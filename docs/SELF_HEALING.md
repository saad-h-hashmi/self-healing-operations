# Self-Healing: detection, recovery and limits

The self-healing controller is a small Python program (standard library only) in
`self-healing/controller/selfheal/`. It runs as one pod in the `self-healing` namespace.

| File | Responsibility |
|---|---|
| `config.py` | Reads and **validates** settings (environment, `sites.json`); masks the password |
| `k8s.py` | Minimal Kubernetes API client (ServiceAccount token) and HTTP check |
| `checks.py` | `observe()` collects facts; `classify()` finds the **root cause** |
| `actions.py` | The **allowlist** of recovery actions and the recovery plan per failure |
| `engine.py` | Incident life cycle, retries, cooldowns, loop protection, history |
| `notifier.py` | Email over SMTP with deduplication |
| `server.py` | Dashboard, JSON API, `/metrics`, Alertmanager webhook |

## 1. Failure detection mechanisms

| Failure type | How it is detected | Severity |
|---|---|---|
| `NAMESPACE_MISSING` | the site namespace does not exist | critical |
| `DEPLOYMENT_MISSING` | the `web` Deployment does not exist | critical |
| `SERVICE_MISSING` | the `web` Service does not exist | critical |
| `REPLICAS_SCALED_DOWN` | `spec.replicas` is lower than the declared desired count (2) | warning |
| `IMAGE_PULL_FAILURE` | a container waits with ImagePullBackOff / ErrImagePull | critical |
| `POD_CRASHLOOP` | a container waits with CrashLoopBackOff | critical |
| `POD_NOT_READY` | a pod is Running but fails its **readiness probe** (`GET /`) | warning |
| `REPLICAS_UNAVAILABLE` | available replicas < desired (e.g. pods cannot be scheduled or created) | warning |
| `SERVICE_NO_ENDPOINTS` | pods are ready but the Service has no ready endpoints (selector broken) | critical |
| `SITE_UNREACHABLE` | everything looks fine but an HTTP request to the Service fails | critical |
| `CONTAINER_RESTARTED` | a container's restart count increased (crash or failed **liveness probe**) | warning |
| `POD_REPLACED` | a pod disappeared and a new pod of the same version appeared | warning |
| `API_UNREACHABLE` | the Kubernetes API cannot be reached | critical |
| `PROMETHEUS_ALERT` | an Alertmanager alert without a built-in check (e.g. memory > 90%) | from alert |

**Temporary vs persistent.** An incident is opened only after the failure is seen in
`FAILURE_THRESHOLD` consecutive checks (default 2, i.e. about 10–20 s), or
`UNAVAILABLE_THRESHOLD` (4) for `REPLICAS_UNAVAILABLE`.

**Root cause only.** For example, a site scaled to 0 is reported as `REPLICAS_SCALED_DOWN`,
not also as "unreachable". While an incident is being handled, it *owns* its site: changed
symptoms (e.g. a crash loop turning into "replicas unavailable" after the pods are deleted)
stay with that incident instead of opening a competing one.

## 2. Recovery logic: who repairs what

The project **does not duplicate** what Kubernetes already does well:

| Situation | Repaired by | Controller's role |
|---|---|---|
| Container crashes / liveness probe fails | **kubelet** restarts the container | detect, verify, report (`CONTAINER_RESTARTED`) |
| Pod deleted or killed | **Deployment controller** creates a new pod | detect, verify, report (`POD_REPLACED`) |
| Pod fails readiness (serves errors) | Kubernetes only stops sending it traffic; **it stays broken forever** | replace the pod |
| Replicas scaled down / Deployment or Service deleted | **nothing** (Kubernetes treats it as the new desired state) | restore the declared state |
| Crash loop, bad image | Kubernetes retries forever with growing delays | restart / re-apply, then escalate |

## 3. Supported recovery actions (the allowlist)

These four actions are the **only** changes the controller can make. Kubernetes RBAC
enforces the same limits (see [ARCHITECTURE.md](ARCHITECTURE.md#7-component-interaction-and-security)).

| Action | What it does | Needs RBAC |
|---|---|---|
| `scale_to_desired` | sets `spec.replicas` back to the declared number | patch `deployments/scale` |
| `delete_unhealthy_pods` | deletes only the unready / crashing pods; healthy pods are never touched | delete pods |
| `rollout_restart` | rolling restart (new pods, zero downtime), like `kubectl rollout restart` | patch deployments |
| `reapply_manifest` | server-side apply of the Deployment and Service exactly as declared in `kubernetes/site-*.yaml` | create/patch deployments, services |

Recovery plan per failure (actions are tried in this order, one per attempt):

| Failure | Plan |
|---|---|
| DEPLOYMENT_MISSING, SERVICE_MISSING | reapply_manifest |
| REPLICAS_SCALED_DOWN | scale_to_desired → reapply_manifest |
| IMAGE_PULL_FAILURE | reapply_manifest → rollout_restart |
| POD_CRASHLOOP, POD_NOT_READY, REPLICAS_UNAVAILABLE | delete_unhealthy_pods → rollout_restart → reapply_manifest |
| SERVICE_NO_ENDPOINTS, SITE_UNREACHABLE | reapply_manifest → rollout_restart |
| NAMESPACE_MISSING, API_UNREACHABLE, PROMETHEUS_ALERT | none: **administrator notified** |

* **site-c is managed by Terraform**, so `reapply_manifest` is never used there; re-creating
  Terraform objects from outside Terraform would cause state drift. A deleted site-c Service is
  therefore escalated to the administrator with the advice to run `terraform apply`.
* An action that cannot do anything useful at that moment (e.g. "delete unhealthy pods" when
  no pod exists) is **skipped** and does not use up an attempt.
* `ALLOWED_ACTIONS` can switch actions off. `DRY_RUN=true` decides and logs but executes nothing.

**Never done automatically:** deleting PersistentVolumes or volumes, deleting namespaces,
Deployments or Services, touching databases or Secrets, rebuilding the environment, or
touching any namespace other than site-a, site-b and site-c.

## 4. Retry policy, cooldowns and loop protection

| Setting (`self-healing/settings.env`) | Default | Meaning |
|---|---|---|
| `POLL_INTERVAL` / `FAST_POLL_INTERVAL` | 10 s / 3 s | check interval normally / while an incident is handled |
| `FAILURE_THRESHOLD` / `UNAVAILABLE_THRESHOLD` | 2 / 4 | confirmations before an incident is opened |
| `MAX_RECOVERY_ATTEMPTS` | 3 | actions per incident |
| `RECOVERY_TIMEOUT` | 60 s | time an action has to make the site healthy |
| `RECOVERY_COOLDOWN` | 15 s | pause between two attempts |
| `MAX_ACTIONS_PER_HOUR` | 12 | per site: **circuit breaker** |
| `FLAP_LIMIT` / `FLAP_WINDOW` | 4 / 30 min | the same failure 4 times in 30 min = **flapping**: stop auto-recovery |
| `EMAIL_COOLDOWN` | 300 s | the same email is not repeated within this time |

**Why an infinite recovery loop cannot happen:**
1. at most `MAX_RECOVERY_ATTEMPTS` actions per incident; afterwards the incident is
   `RECOVERY_FAILED` and only *monitored* until it is healthy again;
2. at most `MAX_ACTIONS_PER_HOUR` actions per site across all incidents;
3. a failure that keeps coming back is declared *flapping* and escalated;
4. attempts are stored in the history file on a PersistentVolume, so a controller restart
   does **not** reset the counters (an interrupted attempt is re-evaluated, not repeated blindly).

## 5. Recovery verification

After an action, the incident is `RECOVERING` until **all** of these hold, re-checked every 3 s:
the failure is no longer observed; namespace, Deployment and Service exist;
`spec.replicas` ≥ desired; available replicas ≥ desired; the Service has ready endpoints;
an **HTTP request to the site succeeds**; and no pod is waiting in an error state.
If this is not reached within `RECOVERY_TIMEOUT`, the attempt is marked `failed`, a
"recovery attempt failed" email is sent, and the next action runs after the cooldown.

## 6. Incident history

Every incident has an ID (`INC-YYYYMMDD-NNNN`) and records site, component, failure type,
severity, details, detection source, every attempt (action, result, message, times), every
notification (and whether it was sent or suppressed), and a timeline. The history is stored
in `/data/incidents.json` on a PersistentVolume (last 200 closed incidents). It is shown on
the dashboard and available at `/api/incidents`.

Logs are structured JSON (one object per line), e.g.:
```json
{"time": "2026-11-30T16:28:11", "level": "INFO", "logger": "selfheal.engine", "msg": "attempt 1/3: deleted unhealthy pod(s): web-6896568656-d46k6", "incident": "INC-20261130-0003", "site": "site-a", "type": "REPLICAS_UNAVAILABLE", "status": "RECOVERING"}
```

## 7. Limitations

* **One controller replica.** If the controller pod fails, Kubernetes restarts it, and
  Alertmanager emails the administrator (`SelfHealingControllerDown`). There is no automatic
  recovery during that time; pod restarts by Kubernetes still work.
* **Lab cluster.** All six nodes are containers on one VM sharing one 20 GB disk. A host
  failure or a full disk affects every "site" at once (see the disk incident in
  [TEST_REPORT.md](TEST_REPORT.md)).
* **Application-level faults** that a restart cannot fix (a wrong page or configuration
  baked into the image) are detected, but the plan ends in escalation, by design.
* **Desired replica count** comes from the manifests; the Prometheus rule
  `SiteDeploymentScaledDown` uses the fixed value 2.
* **Prometheus data** is kept for 12 h in an emptyDir (lost when the pod moves). The
  incident history is on a PersistentVolume.
* **Email delivery** depends on the SMTP provider; the controller retries 3 times and then
  records the failure.
