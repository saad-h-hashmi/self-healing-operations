# Multi-Site Platform with Self-Healing Operations

University project, **System and Network Administration (SNA)**.
This repository extends the instructor-provided
[**SanaMusarat56/multi-site-platform**](https://github.com/SanaMusarat56/multi-site-platform)
(three sites on K3s, deployed with Ansible and Terraform) with **automatic failure detection,
self-healing and email alerting**.

> 📘 **New here? Start with [docs/PROJECT_EXPLAINED.md](docs/PROJECT_EXPLAINED.md)**: the whole project explained in simple words, with a presentation outline.

## Project team

Group project, University of Lahore, Department of Technology. Instructor: Ms. Sana.

| Name | Registration number | GitHub |
|---|---|---|
| Saad Hussain Hashmi | 70154663 | [@saad-h-hashmi](https://github.com/saad-h-hashmi) |
| Sadia Alla Dita | 70154570 | [@SadiaAllah-ditta](https://github.com/SadiaAllah-ditta) |

## Problem statement

> *"System mein kharabi ho to usko automatically theek kare aur notification mujhe mile jo bhi issue ho."*
> If anything goes wrong in the system, it should repair itself automatically, and the
> administrator should receive an email about every issue.

In the original project, Kubernetes only replaces pods that exit. A site that runs but serves
errors, a site scaled to zero, or a deleted Service stays broken, and nobody is told
(see the measured [baseline](docs/BASELINE_REPORT.md)).

## Objectives

1. **Automatic failure detection and self-healing**: detect, classify, repair with approved
   actions, verify, record.
2. **Automated email notifications**: an email for every incident stage, without email floods.

## Features

* **Continuous monitoring** of every site every 10 s (Kubernetes objects + real HTTP requests),
  plus independent **Prometheus** alert rules (13) and **Alertmanager**.
* **Root-cause detection** of 14 failure types; temporary glitches are filtered out.
* **Self-healing** with an **allowlist of 4 safe actions** (scale back, replace unhealthy pods,
  rolling restart, re-apply the declared manifest), enforced by **least-privilege RBAC**.
* **Verification** after every action (replicas, endpoints, HTTP 200) with timeouts.
* **Retry limits, cooldowns, a circuit breaker, flapping detection** and persistent counters,
  so there is no infinite recovery loop.
* **Six email types** (detected, recovery initiated, successful, attempt failed, critical, restored)
  over SMTP (Gmail App Password), with deduplication and a cooldown.
* **Incident history** with IDs, timelines and measured durations, persisted across restarts.
* **Live dashboard** (HEALTHY / WARNING / CRITICAL / RECOVERING / RECOVERY FAILED) from real data.
* **Failure simulation scripts** and **automated live tests**, plus 31 unit tests.

## Existing infrastructure (instructor's project, preserved)

| Original file | Purpose | Change |
|---|---|---|
| `kubernetes/site-a.yaml`, `site-b.yaml` | Namespace + nginx Deployment | **extended**: 2 replicas, readiness and liveness probes, resource limits, a Service |
| `ansible/deploy.yml`, `inventory.ini` | `k3s kubectl apply` of both sites | **parametrised** (defaults = the original commands), + site-c and the self-healing stack |
| `terraform/main.tf` | namespace `site-c` | **extended**: kubeconfig variable (default = original path), site-c workload and Service |

## New: Self-Healing Operations

```mermaid
flowchart LR
  F["Failure in a site"] --> D["Detection<br/>controller check every 10 s<br/>+ Prometheus alert"]
  D --> C["Classification<br/>root cause, confirmed"]
  C --> A["Approved recovery action<br/>(allowlist, RBAC)"]
  A --> V{"Verified healthy?"}
  V -->|yes| OK["RECOVERED<br/>email: successful"]
  V -->|no| R{"attempts left?"}
  R -->|yes| A
  R -->|no| X["RECOVERY FAILED<br/>email: manual intervention"]
  D -.-> E1["email: failure detected"]
  A -.-> E2["email: recovery initiated"]
```

Full architecture and diagrams: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

## Technologies

K3s (Kubernetes 1.37) · Ansible · Terraform (kubernetes provider) · Kustomize · Prometheus 3.5 ·
Alertmanager 0.35 · blackbox exporter 0.29 · kube-state-metrics · Python 3.13 (standard library
only) · nginx · SMTP / Gmail · Bash · Mermaid.

## Prerequisites

Ubuntu 22.04+ with a K3s cluster, `kubectl`, `ansible`, `terraform`, `python3`, `make`, `jq`,
`curl`, and **at least 3 GB of free disk**. Details: [docs/INSTALLATION_GUIDE.md](docs/INSTALLATION_GUIDE.md).

## Installation, configuration and startup

```bash
git clone https://github.com/saad-h-hashmi/self-healing-operations.git
cd self-healing-operations

cp .env.example .env && chmod 600 .env && nano .env   # optional: email settings (Gmail App Password)
make deploy        # sites A+B (Ansible), site C (Terraform), self-healing stack: about 3 min
make status        # all sites HEALTHY?
make dashboard     # http://127.0.0.1:8090
```

* `make deploy` uses the lab cluster of `~/multi-site-ha-platform` (no sudo). The playbook's
  defaults are still the original ones (`sudo /usr/local/bin/k3s kubectl`,
  `/etc/rancher/k3s/k3s.yaml`), so on a host with **native K3s** the original command applies:
  `ansible-playbook -i ansible/inventory.ini ansible/deploy.yml -K`. *This path could not be
  tested here, because this VM has no native K3s; only the lab path is verified.*
* Email setup: [docs/EMAIL_NOTIFICATIONS.md](docs/EMAIL_NOTIFICATIONS.md).
* Tuning (intervals, retries, cooldowns, allowed actions): `self-healing/settings.env`.

## Everyday commands

| Command | Purpose |
|---|---|
| `make status` / `make incidents` | sites and open incidents / incident history |
| `make dashboard` | live dashboard (also from Windows: `http://<VM-IP>:8090`) |
| `make logs` | the controller's structured log |
| `make simulate SCENARIO=scale-down` | inject a controlled failure (`make simulate` lists all) |
| `make test-email` | send a test email |
| `make prometheus` / `make alertmanager` | open Prometheus (:9091) / Alertmanager (:9093) |
| `make self-healing` | re-deploy the stack after changing `.env` or `settings.env` |
| `make clean` | remove this project's namespaces (asks first) |

## Testing

```bash
make test-unit       # 31 unit tests of the controller (no cluster needed)
make test-failures   # live tests T1-T6: break the test sites, measure recovery (~15 min)
```

Guide: [docs/TESTING_GUIDE.md](docs/TESTING_GUIDE.md). Results with measured times:
**[docs/TEST_REPORT.md](docs/TEST_REPORT.md)**.

## Troubleshooting

| Problem | Fix |
|---|---|
| Pods `Evicted`, nodes have `DiskPressure` | free disk until about 3 GB is free ([guide](docs/INSTALLATION_GUIDE.md#6-troubleshooting)) |
| "email: awaiting configuration" | fill in `.env`, then `make self-healing` |
| Gmail `535 Username and Password not accepted` | use an App Password ([guide](docs/EMAIL_NOTIFICATIONS.md#4-gmail-app-password-setup)) |
| Controller in CrashLoopBackOff | invalid settings: `kubectl -n self-healing logs deploy/selfheal-controller` |
| A site stays "RECOVERY FAILED" | read the critical email's recommendation; after fixing, the incident closes by itself |

## Documentation

| | |
|---|---|
| Design | [Architecture](docs/ARCHITECTURE.md) · [Self-healing](docs/SELF_HEALING.md) · [Email](docs/EMAIL_NOTIFICATIONS.md) |
| Operate | [Installation](docs/INSTALLATION_GUIDE.md) · [Testing guide](docs/TESTING_GUIDE.md) |
| Results | [Baseline report](docs/BASELINE_REPORT.md) · [Test report](docs/TEST_REPORT.md) · [Progress](PROJECT_PROGRESS.md) |
| Present | [**Project explained simply**](docs/PROJECT_EXPLAINED.md) · [**Slides (PowerPoint)**](presentation/Self-Healing-Operations.pptx) · [Demo guide](docs/DEMO_GUIDE.md) · [Viva preparation](docs/VIVA_PREPARATION.md) |

## Attribution

Based on [SanaMusarat56/multi-site-platform](https://github.com/SanaMusarat56/multi-site-platform)
by the course instructor (original files: `kubernetes/site-a.yaml`, `kubernetes/site-b.yaml`,
`ansible/deploy.yml`, `ansible/inventory.ini`, `terraform/main.tf`). The original repository has
no licence file; its content is used here for the course assignment. The self-healing extension was
developed by the group members Saad Hussain Hashmi ([@saad-h-hashmi](https://github.com/saad-h-hashmi))
and Sadia Alla Dita ([@SadiaAllah-ditta](https://github.com/SadiaAllah-ditta)).
