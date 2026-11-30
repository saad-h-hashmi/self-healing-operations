# Architecture

## 1. Overall architecture

The project extends the instructor's **multi-site platform** (three sites as Kubernetes
namespaces, deployed with Ansible and Terraform) with **Self-Healing Operations**:
continuous monitoring, automatic recovery, and email notifications.

```mermaid
flowchart TB
  subgraph IaC["Infrastructure as code (this repository)"]
    ANS["Ansible<br/>ansible/deploy.yml<br/>ansible/self-healing.yml"]
    TF["Terraform<br/>terraform/main.tf"]
  end

  subgraph K8S["Kubernetes cluster (K3s)"]
    subgraph SA["namespace site-a"]
      A1["Deployment web<br/>2 × nginx + probes"] --- AS["Service web"]
    end
    subgraph SB["namespace site-b"]
      B1["Deployment web<br/>2 × nginx + probes"] --- BS["Service web"]
    end
    subgraph SC["namespace site-c"]
      C1["Deployment web<br/>2 × nginx + probes"] --- CS["Service web"]
    end
    subgraph SH["namespace self-healing"]
      BB["blackbox exporter<br/>HTTP checks"]
      PR["Prometheus<br/>13 alert rules"]
      AM["Alertmanager"]
      CTRL["Self-healing controller<br/>(Python)"]
      DASH["Dashboard<br/>(served by the controller)"]
    end
    KSM["kube-state-metrics<br/>(existing, namespace monitoring)"]
  end

  SMTP["SMTP server<br/>(e.g. Gmail)"]
  ADMIN["Administrator<br/>(email inbox)"]

  ANS -->|kubectl apply| SA & SB & SH
  TF -->|Kubernetes provider| SC
  BB -->|GET /| AS & BS & CS
  PR -->|scrape| BB & KSM & CTRL
  PR -->|firing alerts| AM
  AM -->|webhook /api/alerts| CTRL
  CTRL -->|"checks every 10 s<br/>+ allowlisted actions"| SA & SB & SC
  CTRL --> DASH
  CTRL -->|incident emails| SMTP --> ADMIN
  AM -.->|"controller down: direct email"| SMTP
```

## 2. Infrastructure components

| Component | Where | Purpose | Managed by |
|---|---|---|---|
| `site-a`, `site-b` web | namespaces `site-a`, `site-b` | nginx web site, 2 replicas, readiness and liveness probes, Service | Ansible (`kubernetes/site-*.yaml`) |
| `site-c` web | namespace `site-c` | Same workload | Terraform (`terraform/main.tf`) |
| Self-healing controller | `self-healing` | Detection, recovery, verification, incident history, email, dashboard | Ansible + kustomize |
| Prometheus v3.5.0 | `self-healing` | Metrics and 13 alert rules (12 h retention, data in an emptyDir) | Ansible + kustomize |
| Alertmanager v0.35.1 | `self-healing` | Routes alerts to the controller (webhook); emails the administrator if the controller itself fails | Ansible + kustomize |
| blackbox exporter v0.29.1 | `self-healing` | Real HTTP requests to every site | Ansible + kustomize |
| kube-state-metrics | `monitoring` (existing) | Kubernetes object state. **Reused read-only**, not modified | Previous lab project |

**Lab environment.** The cluster is the 6-node K3s cluster (3 servers + 3 agents) of the
previous lab project, running in Docker on one Ubuntu VM. The instructor's playbook expects
a native single-node K3s. Both work: the default variables keep the original behaviour, and
`ansible/vars/msha-lab.yml` points Ansible and Terraform at the lab cluster
(see [INSTALLATION_GUIDE.md](INSTALLATION_GUIDE.md)).

## 3. Monitoring architecture

Two independent detection paths watch the sites:

1. **Controller health checks (primary).** Every 10 s (every 3 s while an incident is
   being handled), the controller reads each site's Namespace, Deployment, pods, Service
   and EndpointSlices from the Kubernetes API and sends an HTTP request to the site's
   Service. This path detects *and* repairs.
2. **Prometheus alerts (secondary, independent).** Prometheus scrapes kube-state-metrics,
   the blackbox HTTP probes, cAdvisor (container CPU and memory) and the controller's own
   `/metrics`. Alert rules fire after a `for:` period, so short glitches are ignored.
   Alertmanager sends every alert to the controller's webhook:
   * alerts labelled `handled_by: controller-check` make the controller check the site
     **immediately** (no waiting for the next 10 s cycle), and are added to the incident timeline;
   * other alerts (high memory or CPU, a monitoring component down) become
     **notification-only incidents**, so the administrator is emailed;
   * `SelfHealingControllerDown` / `SelfHealingControllerStalled` are emailed **directly** by
     Alertmanager, because a broken controller cannot report its own failure.

| Alert rule | Fires when | for |
|---|---|---|
| SiteHttpDown | blackbox probe of a site fails | 20 s |
| SiteDeploymentMissing / SiteServiceMissing | a site has no `web` Deployment / Service | 20 s |
| SiteDeploymentScaledDown | `spec.replicas` < 2 | 20 s |
| SiteReplicasUnavailable | available < desired replicas | 1 m |
| SitePodCrashLooping | CrashLoopBackOff / ImagePullBackOff / ErrImagePull | 30 s |
| SitePodNotReady | a pod fails its readiness probe | 30 s |
| SiteContainerRestarted | a container restarted in the last 5 min | - |
| SiteContainerMemoryHigh / CpuHigh | > 90% of the container limit | 5 m |
| SelfHealingControllerDown / Stalled | controller not scraped / no check for 2 min | 1 m |
| MonitoringTargetDown | kube-state-metrics, blackbox or Alertmanager down | 2 m |

## 4. Failure detection workflow

```mermaid
flowchart LR
  OBS["observe(site)<br/>API objects + HTTP request"] --> CL["classify()<br/>root cause only"]
  CL -->|no problem| H["site HEALTHY"]
  CL -->|problem| CNT{"seen in N<br/>consecutive checks?"}
  CNT -->|"no (could be temporary)"| WAIT["count it, check again"]
  CNT -->|yes| INC["open incident<br/>+ 'failure detected' email"]
  PROM["Prometheus alert<br/>(webhook)"] -->|check now| OBS
```

* **Root cause only.** If a site is scaled to 0 it is also unreachable, but only
  `REPLICAS_SCALED_DOWN` is reported and repaired. Secondary symptoms (`SITE_UNREACHABLE`,
  `SERVICE_NO_ENDPOINTS`) are reported only when nothing else explains them.
* **Temporary vs persistent.** A failure must be seen in `FAILURE_THRESHOLD` (2) consecutive
  checks, or 4 for "replicas unavailable" because new pods need time to start. Failures that
  Kubernetes already repaired (a container restart, a pod replaced) are reported at once.

## 5. Self-healing workflow

```mermaid
stateDiagram-v2
  [*] --> DETECTED: failure confirmed
  DETECTED --> RECOVERING: run next allowlisted action
  RECOVERING --> RECOVERED: healthy within RECOVERY_TIMEOUT
  RECOVERING --> DETECTED: still unhealthy, wait RECOVERY_COOLDOWN
  DETECTED --> RECOVERY_FAILED: retry limit, plan exhausted,\ncircuit breaker or flapping
  RECOVERY_FAILED --> RESOLVED: healthy again (administrator fixed it)
  RECOVERED --> [*]
  RESOLVED --> [*]
```

Details (actions, retry policy, cooldowns, loop protection) are in
[SELF_HEALING.md](SELF_HEALING.md).

## 6. Email notification workflow

```mermaid
sequenceDiagram
  participant E as Engine
  participant N as Notifier
  participant Q as Send queue (thread)
  participant S as SMTP server
  E->>N: notify(type, incident, health)
  N->>N: type enabled? duplicate within EMAIL_COOLDOWN? SMTP configured?
  N->>Q: queue email (text + HTML)
  Q->>S: STARTTLS / SSL, login, send (3 tries)
  S-->>Q: accepted
  Note over E: the engine never waits for email
```

Details: [EMAIL_NOTIFICATIONS.md](EMAIL_NOTIFICATIONS.md).

## 7. Component interaction and security

* The controller's ServiceAccount has a **Role in each site namespace only**: read
  pods, Services, Deployments, EndpointSlices and events; delete *pods*; create and patch
  Deployments and Services; patch `deployments/scale`. It has **no** delete on Deployments,
  Services, PVCs or namespaces, **no** access to Secrets, and **no** exec. The cluster-wide
  permission is `get` on the three site namespaces only (`resourceNames`).
* Prometheus has read-only access to node metrics.
* The `self-healing` namespace enforces Pod Security **restricted**: every pod runs as
  non-root, with no privilege escalation, all capabilities dropped and a read-only root
  filesystem. A NetworkPolicy allows connections only from inside the namespace.
* SMTP credentials live only in `.env` (git-ignored) and in the Kubernetes Secret
  `selfheal-smtp`. They are never logged; the configuration's printed form masks the password.

## 8. Repository layout

```
kubernetes/site-a.yaml, site-b.yaml   original manifests + replicas, probes, limits, Service
terraform/main.tf                     original site-c namespace + site-c workload (variables)
ansible/deploy.yml                    original playbook (parametrised) + site-c + self-healing
ansible/self-healing.yml              deploys the self-healing stack, secrets from .env
ansible/vars/msha-lab.yml             settings for the lab cluster (no sudo)
self-healing/
  controller/selfheal/                controller: config, k8s, checks, actions, engine,
                                      notifier, server, dashboard.html
  controller/tests/                   31 unit tests (fake cluster)
  kubernetes/                         namespace, RBAC, controller Deployment
  monitoring/                         Prometheus, alert rules, Alertmanager, blackbox
  kustomization.yaml, settings.env    stack definition and tuning
scripts/                              simulate-failure, status, dashboard, send-test-email
tests/failure-tests.sh                live end-to-end failure tests
docs/                                 documentation;  evidence/  real logs and results
```
