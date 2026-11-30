# Installation Guide

## 1. Ubuntu prerequisites

| | Minimum | This lab |
|---|---|---|
| OS | Ubuntu 22.04+ (x86-64) | Ubuntu 26.04.1 LTS on VMware Workstation |
| CPU / RAM | 2 vCPU / 4 GB (native K3s) | 2 vCPU / 9 GB (6-node lab cluster) |
| **Free disk** | **3 GB** | see the warning below |
| Network | internet access (container images, Terraform provider) | NAT |

> **Disk space warning.** Kubernetes evicts pods when a node's disk falls below its
> threshold. In the lab cluster this is 5% free (about 1 GB), and once triggered it keeps
> evicting until 15% (about 3 GB) is free again. Keep **at least 3 GB free** before deploying
> (`df -h /`). `make deploy` prints a warning below 1.5 GB. See
> [TEST_REPORT.md](TEST_REPORT.md) for the real incident this caused, and section 6 for the fix.

## 2. Required packages

| Tool | Version used | Install (if missing) |
|---|---|---|
| A Kubernetes cluster | K3s v1.37.2 | native: `curl -sfL https://get.k3s.io \| sh -` · or the lab cluster of `multi-site-ha-platform` |
| kubectl | 1.37 | bundled with K3s (`k3s kubectl`), or `sudo snap install kubectl --classic` |
| Ansible | core 2.20 | `sudo apt install ansible` |
| Terraform | 1.17.2 | see below (no sudo needed) |
| Python 3 | 3.11+ (3.14 here) | preinstalled; **no pip packages needed** |
| git, make, curl, jq | - | `sudo apt install git make curl jq` |

Terraform without sudo (downloads the official binary into `~/.local/bin`, checksum verified):

```bash
V=1.17.2; cd /tmp
curl -fLO https://releases.hashicorp.com/terraform/$V/terraform_${V}_linux_amd64.zip
curl -fLO https://releases.hashicorp.com/terraform/$V/terraform_${V}_SHA256SUMS
grep linux_amd64.zip terraform_${V}_SHA256SUMS | sha256sum -c -
python3 -c "import zipfile;zipfile.ZipFile('terraform_${V}_linux_amd64.zip').extract('terraform','$HOME/.local/bin')"
chmod +x ~/.local/bin/terraform && terraform version
```

## 3. Get the code

```bash
git clone https://github.com/saad-h-hashmi/self-healing-operations.git
cd self-healing-operations
```

## 4. Configuration

**a) Which cluster.** Two ways to deploy:

| Target | Command | What happens |
|---|---|---|
| **Native K3s** (the instructor's original setup) | `ansible-playbook -i ansible/inventory.ini ansible/deploy.yml -K` | `sudo /usr/local/bin/k3s kubectl`, kubeconfig `/etc/rancher/k3s/k3s.yaml` (the original defaults; *not tested in this lab, which has no native K3s*) |
| **Lab cluster** (default of the Makefile) | `make deploy` | `kubectl --kubeconfig ~/multi-site-ha-platform/build/kubeconfig`, no sudo |

Another cluster: `export KUBECONFIG=/path/to/kubeconfig` before `make deploy`.

**b) Email (optional, recommended).** See [EMAIL_NOTIFICATIONS.md](EMAIL_NOTIFICATIONS.md):

```bash
cp .env.example .env && chmod 600 .env && nano .env
```

Without `.env` everything works, and email shows as "awaiting configuration".

**c) Tuning (optional).** Edit `self-healing/settings.env` (intervals, retries, cooldowns,
allowed actions, notification types). See [SELF_HEALING.md](SELF_HEALING.md#4-retry-policy-cooldowns-and-loop-protection).

## 5. Deployment

```bash
df -h /            # at least 3 GB free
make deploy        # site-a, site-b (Ansible), site-c (Terraform), self-healing stack (~3 min)
make status        # all sites HEALTHY?
make dashboard     # http://127.0.0.1:8090  (from Windows: http://<VM-IP>:8090)
```

What `make deploy` does (`ansible/deploy.yml`):
1. `kubectl apply` of `kubernetes/site-a.yaml` and `site-b.yaml`;
2. `terraform init` + `terraform apply` in `terraform/` (namespace and workload of site-c);
3. waits for all three sites;
4. `ansible/self-healing.yml`: reads `.env`, builds `build/sites.json` (the desired state
   taken from the manifests), creates the Secrets and ConfigMaps (secrets go through stdin,
   never into the log), `kubectl apply -k self-healing/`, and waits for the 4 components.

Re-running is safe (idempotent). After changing `.env` or `settings.env`, run
`make self-healing`.

**Verify:**
```bash
kubectl get pods -n site-a -n site-b -n site-c -n self-healing   # all Running
make check-config        # controller configuration (password masked)
make test-unit           # 31 unit tests, no cluster needed
make prometheus          # http://127.0.0.1:9091 → Status → Targets: all UP
```

## 6. Troubleshooting

| Problem | Fix |
|---|---|
| Original playbook: `sudo: interactive authentication is required` | add `-K`, or use the lab settings (`make deploy`) |
| `config_path refers to an invalid path: /etc/rancher/k3s/k3s.yaml` | pass `-var kubeconfig_path=...` (done by `make deploy`) |
| Pods `Evicted` / `ContainerStatusUnknown`, nodes have `DiskPressure` | free disk space until about 3 GB is free: `sudo apt-get clean`, `sudo journalctl --vacuum-size=50M`, remove disabled snaps, `sudo tune2fs -m 1 /dev/sda2` (lowers the root reserve from 5% to 1%), or grow the VMware disk (`sudo growpart /dev/sda 2 && sudo resize2fs /dev/sda2`). Nodes recover about 5 min after enough space is free |
| `make status`: `cannot reach the self-healing controller` | `kubectl -n self-healing get pods`; `make logs` |
| `kubectl get --raw .../services/...:8080/proxy/...` returns 502 | expected: the NetworkPolicy only admits traffic from inside the namespace. Use `make dashboard` / `make status` (port-forward) |
| Controller in CrashLoopBackOff | invalid configuration: `kubectl -n self-healing logs deploy/selfheal-controller` lists every problem |
| `terraform apply` very slow the first time | it downloads the Kubernetes provider (about 50 MB) |

## 7. Removal

`make clean` asks for confirmation, then deletes only this project's namespaces (`site-a`,
`site-b`, `site-c` via `terraform destroy`, `self-healing`) and its cluster roles. The previous
lab project is not touched.
