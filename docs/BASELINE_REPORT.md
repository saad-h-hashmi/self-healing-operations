# Baseline Test Report: Original Project (before any changes)

Date: 30 November 2026. Repository: `SanaMusarat56/multi-site-platform`, commit `90d278c`, **unmodified**.
Environment: Ubuntu 26.04.1 VM (VMware), 2 vCPU, 9 GiB RAM, using the existing 6-node K3s v1.37.2 lab cluster
(see [PROJECT_PROGRESS.md](../PROJECT_PROGRESS.md) for why this cluster is used).
All logs are in [`evidence/baseline/`](../evidence/baseline/).

| # | Test | Result | Evidence |
|---|---|---|---|
| B1 | Run `ansible-playbook -i ansible/inventory.ini ansible/deploy.yml` as written | **FAIL**: `sudo: interactive authentication is required`. Even with sudo it would fail, because `/usr/local/bin/k3s` is not installed. The playbook only works on a host with native K3s | `original-ansible-run.log` |
| B2 | Apply `kubernetes/site-a.yaml` and `site-b.yaml` unchanged with `kubectl apply` | **PASS**: namespaces and Deployments created, 1/1 replica each, rollout finished in about 30 s | `original-manifests-apply.log` |
| B3 | HTTP request to each site (through `kubectl port-forward`, since there is no Service) | **PASS**: site-a 200, site-b 200 | `original-functional-checks.log` |
| B4 | Delete the site-a pod | **PASS**: the built-in Deployment controller created a replacement, Ready after **19.3 s** | `original-functional-checks.log` |
| B5 | Break the website inside the pod (remove `index.html`) | **NOT DETECTED**: the site returned **HTTP 403**, yet the pod stayed `Running 1/1`. There are no probes, so nothing noticed or repaired it. (The pod was then replaced by hand) | `original-functional-checks.log` |
| B6 | `terraform init` / `validate` / `plan` on `terraform/main.tf` unchanged | `init` and `validate` **PASS**. `plan` **FAIL**: `config_path` is hardcoded to `/etc/rancher/k3s/k3s.yaml`, which does not exist here | `original-terraform-run.log` |
| B7 | Health of the previous lab project before the extension | **PASS**: `make health` reports HEALTHY (6/6 nodes, 3/3 etcd, 3/3 app replicas) | `old-project-health-before.log` |

## Findings

1. **Hardcoded environment.** Ansible calls `/usr/local/bin/k3s kubectl` with `become: true`, and Terraform points at `/etc/rancher/k3s/k3s.yaml`. Both only work on a host with native K3s and root access.
2. **No health checks.** Kubernetes can only replace a pod that has *exited*. A pod that runs but serves errors (B5) stays broken indefinitely.
3. **No Service.** The sites cannot be reached inside or outside the cluster without a port-forward.
4. **No monitoring, alerting or notifications** of any kind.
5. **site-c** is an empty namespace with no workload.
6. **No README, tests or documentation.**

## Conclusion

The manifests themselves are correct and deploy successfully. The only recovery available is the default Deployment controller (B4). Silent application failures (B5), replica shortages, missing services and notification of any incident are not handled. The self-healing extension addresses these.
