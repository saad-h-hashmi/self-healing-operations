# Project Progress: Self-Healing Operations

Extension of the instructor-assigned repository
[SanaMusarat56/multi-site-platform](https://github.com/SanaMusarat56/multi-site-platform)
(commit `90d278c`). Last updated: 30 November 2026.

**Group:** Saad Hussain Hashmi (70154663) and Sadia Alla Dita (70154570) · University of Lahore,
Department of Technology · Instructor: Ms. Sana

## Phases

| Phase | Status | Result |
|---|---|---|
| 1. Discovery | ✅ done | assessment below |
| 2. Baseline | ✅ done | [docs/BASELINE_REPORT.md](docs/BASELINE_REPORT.md) |
| 3. Monitoring | ✅ done | Prometheus, 13 alert rules, Alertmanager, blackbox exporter; all 14 targets UP |
| 4. Self-healing | ✅ done | controller with 4 allowlisted actions, verification, retries, cooldowns, circuit breaker, flapping |
| 5. Email | ✅ done | 6 notification types, deduplication, Gmail SMTP configured; T5 passed (emails accepted by Gmail) |
| 6. Dashboard | ✅ done | live page served by the controller from real data |
| 7. Testing | ✅ done | 33/33 unit tests; live T1–T6: 8/8 pass |
| 8. Documentation | ✅ done | README + 9 documents in `docs/` |
| 9. Final review | ✅ done | code, security, RBAC, secrets scan |
| 10. GitHub | ✅ done | <https://github.com/saad-h-hashmi/self-healing-operations> (public; upload verified: 108/108 files, same commit) |

## Definition of done

- [x] Exact instructor-assigned repository used (cloned from `SanaMusarat56/multi-site-platform`, history kept)
- [x] Original repository architecture understood
- [x] Existing functionality preserved (original files extended; original defaults kept as variables)
- [x] Original project baseline tested
- [x] Monitoring implemented or integrated
- [x] Automatic failure detection working (live tests)
- [x] Self-healing recovery implemented
- [x] Recovery verification implemented
- [x] Retry and cooldown protection implemented
- [x] Email notification system implemented
- [x] Actual email delivery tested (T5: Gmail accepted all emails; arrival in the inboxes confirmed by the student on 30 Nov 2026)
- [x] Failure simulation scripts provided (`scripts/simulate-failure.sh`, `tests/failure-tests.sh`)
- [x] Successful recovery demonstrated (T1–T4b)
- [x] Failed recovery handling demonstrated (T6)
- [x] Incident history implemented (persistent)
- [x] Frontend implemented (dashboard)
- [x] Dashboard connected to real data
- [x] Documentation completed
- [x] Architecture diagrams completed (Mermaid)
- [x] Testing report completed with genuine results
- [x] University demonstration guide completed
- [x] Viva preparation completed
- [x] Security review completed
- [x] No secrets committed
- [x] GitHub repository created under the student's account
- [x] Complete modified project uploaded (verified)
- [x] Final GitHub URL provided: <https://github.com/saad-h-hashmi/self-healing-operations>
- [x] Remaining limitations clearly explained ([SELF_HEALING.md §7](docs/SELF_HEALING.md#7-limitations), [TEST_REPORT.md §7](docs/TEST_REPORT.md#7-not-tested--environment-limitations))

## Implemented features

* Site manifests: 2 replicas, readiness (HTTP) and liveness (TCP) probes, resource limits, Service.
* site-c workload in Terraform; kubeconfig and replicas as variables.
* Ansible: parametrised original playbook, site-c via Terraform, self-healing deployment with
  secrets from `.env`, idempotent.
* Controller: 14 failure types, root-cause classification, time-based confirmation, 4 allowlisted
  actions, plans per failure, verification with timeout, 3 attempts, 15 s cooldown, 12 actions per
  site per hour, flapping detection, persistent history, structured JSON logs, `/metrics`,
  Alertmanager webhook, dry-run mode, configuration validation.
* Monitoring: own Prometheus (13 rules), Alertmanager (webhook + direct email for controller failure),
  blackbox HTTP probes; reuses the existing kube-state-metrics read-only.
* Email: SMTP (STARTTLS/SSL), 6 types, HTML + text, deduplication and cooldown, background sending with retries.
* Dashboard; `Makefile`; simulation and test scripts.

## Known issues

* After the disk incident (see below), the previous project's SitePulse replicas run in sites A and B
  only. Rebalance (optional): `kubectl -n sitepulse rollout restart deploy/sitepulse`.
* The VM disk is small (20 GB, about 2.2 GB free). Kubernetes evicts pods below about 1 GB free.
  Growing the VMware disk to 40 GB is recommended.

## Log

### 30 Nov 2026: Phase 1, initial assessment

**Assigned repository** (1 commit, 7 files): `kubernetes/site-a.yaml`, `site-b.yaml` (namespace +
nginx Deployment, 1 replica, no Service, no probes), `ansible/deploy.yml` (applies both with
`sudo /usr/local/bin/k3s kubectl`), `terraform/main.tf` (namespace `site-c` only, kubeconfig
`/etc/rancher/k3s/k3s.yaml`). No README, monitoring, tests or failure handling beyond the
Deployment controller.

**Environment:** Ubuntu 26.04.1 on VMware, 2 vCPU, 9 GiB RAM, 20 GB disk with 1.7 GB free;
Docker, kubectl, Ansible, Python present; **no native K3s, no Terraform, no gh**; sudo needs a
password. The previous project's 6-node K3s cluster (with Prometheus, without Alertmanager) was
running in Docker.

**Decision (by the student):** deploy into the existing lab cluster in separate namespaces, with
its own small monitoring stack, and **never modify the previous project**. Reasons: native K3s
missing, port 6443 occupied by the previous lab's load balancer, little disk space.

### 30 Nov 2026: Phases 2–9
* Baseline: the original playbook fails here (sudo / K3s missing); the manifests deploy; a broken
  site (HTTP 403) is **not** detected ([report](docs/BASELINE_REPORT.md)).
* Terraform 1.17.2 and gh 2.106.0 installed into `~/.local/bin` (checksum-verified, no sudo).
* First deployment caused **disk pressure** (pods evicted, including in the previous project). It
  was resolved with the student: root reserve lowered to 1%, system clean-up, an unused old tool version
  and unused images removed. The previous project was verified HEALTHY again with its data intact.
* The controller healed the evicted test sites by itself (first real incidents).
* Live tests found 2 defects (a test-script SIGPIPE, and the controller deleting a starting
  replacement pod); both were fixed and covered by tests ([TEST_REPORT.md §3](docs/TEST_REPORT.md#3-earlier-runs-and-the-defects-they-found)).

## Final completion status

All phases are complete and verified. Repository: <https://github.com/saad-h-hashmi/self-healing-operations>. The instructor's repository was not modified (its latest commit is still `90d278c`).
