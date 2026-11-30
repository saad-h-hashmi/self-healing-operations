# Viva Preparation

For both group members: **Saad Hussain Hashmi** (70154663) and **Sadia Alla Dita** (70154570).

## 1. The project in simple words (30 seconds)

> Our instructor's project runs three websites ("sites") on Kubernetes, deployed with Ansible
> and Terraform. The task was: *"System mein kharabi ho to usko automatically theek kare aur
> notification mujhe mile"*: if something breaks, the system should repair itself and tell
> the administrator.
>
> We added three things. **Monitoring** (a Python controller checks every site every 10 seconds,
> and Prometheus watches the same things independently). **Self-healing** (the controller
> decides the root cause and applies one of four approved, safe repairs, then verifies that
> the site really works again). **Email** (the administrator receives an email at every step,
> with the incident details). A dashboard shows everything live.

## 2. Technical architecture (2 minutes)

* **Sites:** namespaces `site-a`, `site-b` (Ansible) and `site-c` (Terraform). Each has an
  nginx Deployment with 2 replicas, a readiness probe (HTTP `/`), a liveness probe (TCP 80),
  resource limits and a Service.
* **Namespace `self-healing`:**
  * **Controller** (Python, standard library only): detects, classifies, repairs, verifies,
    records, emails, serves the dashboard.
  * **Prometheus**: metrics from kube-state-metrics, blackbox HTTP probes, cAdvisor and the
    controller; 13 alert rules.
  * **Alertmanager**: sends alerts to the controller's webhook; emails the admin directly if
    the controller itself is down.
  * **Blackbox exporter**: performs real HTTP requests to every site.
* **Flow:** failure → detected (controller check or Prometheus alert) → confirmed (not a glitch)
  → incident opened, email → approved action → verification → success email, or the next
  action → after the limit, a critical email for manual work.

Diagrams: [ARCHITECTURE.md](ARCHITECTURE.md).

## 3. Terminology

| Term | Meaning in this project |
|---|---|
| **Self-healing** | the system repairs known failures without a human |
| **Deployment / ReplicaSet** | Kubernetes objects that keep N copies (replicas) of a pod running |
| **Pod** | one running instance of the website (an nginx container) |
| **Service** | a stable name and address in front of the pods (`web.site-a.svc.cluster.local`) |
| **Liveness probe** | "is the program alive?" If not, the kubelet **restarts** the container |
| **Readiness probe** | "can it serve users?" If not, the pod gets **no traffic**, but it is **not** restarted |
| **Desired state** | what the manifests declare (e.g. 2 replicas); the controller restores it |
| **Incident** | one failure from detection to resolution, with an ID like `INC-20261130-0004` |
| **Allowlist** | the fixed list of 4 actions the controller may perform |
| **RBAC / least privilege** | Kubernetes permissions; the controller gets only what the 4 actions need |
| **Retry limit / cooldown** | at most 3 attempts per incident, with a pause between them |
| **Circuit breaker** | at most 12 repairs per site per hour |
| **Flapping** | the same failure returns again and again; the controller stops and calls a human |
| **Deduplication** | the same email is not sent repeatedly for one ongoing problem |
| **Alertmanager webhook** | Alertmanager sends alerts to the controller over HTTP |
| **SMTP / App Password** | protocol for sending email / a special Gmail password for programs |
| **Idempotent** | running the deployment again gives the same result and breaks nothing |

## 4. Likely questions and answers

**Q: Kubernetes already restarts pods. Why do you need a controller?**
A: Kubernetes repairs only some failures: crashed containers and deleted pods. It does
**not** repair a pod that runs but fails its readiness check (it just stops sending it traffic,
forever), a Deployment scaled down to 0, or a deleted Service or Deployment, because for
Kubernetes these are the new desired state. It also sends no notification. Our controller
handles exactly those cases and reports all of them. When Kubernetes already repaired something,
the controller only verifies and reports it; it does not duplicate the repair.

**Q: How do you know a failure is real and not a short glitch?**
A: It must be seen in 2 consecutive checks (4 for "replicas unavailable", because new pods take
time to start). Prometheus rules also have `for:` periods. A single bad check is ignored; the
unit test `test_transient_failure_below_threshold_is_ignored` proves this.

**Q: What stops the controller from looping forever?**
A: Four limits: at most 3 attempts per incident; at most 12 actions per site per hour (circuit
breaker); a repeating failure is declared "flapping" and escalated; and the attempt count is
saved on disk, so restarting the controller does not reset it. Test T6 ("blocked") shows it:
the controller gives up, sends a critical email, and performs no further actions.

**Q: Is it dangerous to let a program change the cluster?**
A: It can do only 4 things: scale back to the declared size, delete unhealthy pods, rolling
restart, and re-apply the declared Deployment/Service. RBAC enforces this: it cannot delete
Deployments, Services, volumes or namespaces, cannot read Secrets, and has rights only in the
three site namespaces. It runs as non-root with a read-only filesystem.

**Q: Why is re-applying not done for site-c?**
A: site-c is managed by Terraform. If the controller re-created Terraform's objects, Terraform's
state would no longer match reality. So for site-c a missing Service is escalated with the
advice to run `terraform apply`.

**Q: Where are the email password and other secrets?**
A: Only in `.env` (git-ignored) and in the Kubernetes Secret created from it. Ansible passes
them through stdin with `no_log`, so they never appear in logs; the controller prints the
password as `***`. `.env.example` contains no real values.

**Q: What happens if the controller itself crashes?**
A: Kubernetes restarts it (liveness probe on `/healthz`). Prometheus fires
`SelfHealingControllerDown`, which Alertmanager emails **directly**. The incident history is on
a PersistentVolume, so nothing is lost.

**Q: How long does recovery take?**
A: See the measured times in [TEST_REPORT.md](TEST_REPORT.md). Detection takes about 10–25 s,
because checks run every 10 s and a failure needs 2 confirmations. A scale-down is repaired in
under a minute.

**Q: Why did you use the cluster of your previous project?**
A: The instructor's playbook needs K3s installed directly on the VM. On our VM, K3s was not
installed, sudo needs a password, and port 6443 is used by the previous lab. Instead of breaking
that lab, we reused its working cluster, in separate namespaces, and made the playbook
configurable. The original values (`/usr/local/bin/k3s`, `/etc/rancher/k3s/k3s.yaml`) are still the
defaults for a host with native K3s; we could not test that path on our VM.

**Q: What went wrong during the project?**
A: The VM's disk filled up while deploying: Kubernetes evicted pods because less than 1 GB was
free. Our controller detected and repaired the evicted site pods (incidents INC-…-0001 to 0003 in
the test report). We freed space (a smaller root reserve and system cleanup), and we added a disk
warning to `make deploy` and the installation guide. Lesson: check resources before deploying.

**Q: Why Python without libraries?**
A: No dependencies to install or secure, a tiny container (the official `python:3.13-alpine`
image with the code from a ConfigMap), and the code is easy to read and explain.

**Q: How did you test it?**
A: 31 unit tests on a simulated cluster (all recovery paths, limits, email), plus live
end-to-end tests T1–T6 that really break the test sites and measure recovery. See
[TESTING_GUIDE.md](TESTING_GUIDE.md).

## 5. How self-healing works (step by step)

1. **Observe** (every 10 s): read the Deployment, pods, Service and endpoints of each site,
   and send an HTTP request.
2. **Classify**: decide the root cause (e.g. `REPLICAS_SCALED_DOWN`).
3. **Confirm**: seen twice? Then open an incident, and send the *Failure detected* email.
4. **Plan**: e.g. `scale_to_desired → reapply_manifest`, filtered by the allowlist.
5. **Act**: run the first action; send *Recovery initiated*.
6. **Verify**: until 60 s pass, the site must be fully healthy (replicas, endpoints, HTTP 200).
7. **Result**: success → *Recovery successful*. Otherwise → *Recovery attempt failed*, wait
   15 s, try the next action. After 3 attempts or no more actions → **RECOVERY FAILED** and a
   *Critical* email; afterwards it only watches, and sends *Restored* when someone fixes it.

## 6. Monitoring and email in one paragraph

Prometheus scrapes metrics every 10 s and evaluates 13 rules. Alerts go to Alertmanager, which
calls the controller's webhook; the controller then checks the site immediately. Alerts without
a built-in repair (high memory or CPU) become notification-only incidents. The controller sends
emails through SMTP (Gmail with an App Password) from a background thread, never twice for the
same thing within 5 minutes.

## 7. Limitations and future improvements

| Limitation | Possible improvement |
|---|---|
| One controller replica | leader election with 2 replicas |
| All "sites" on one VM and one disk | real separate machines; disk-usage alerts on the host |
| Fixed list of failure types | more checks (certificates, DNS, database), more actions |
| Prometheus data is temporary (12 h, emptyDir) | PersistentVolume, or Grafana for long-term graphs |
| Email only | Slack/Teams/SMS receivers in Alertmanager |
| Dashboard has no login (only reachable through port-forward) | authentication and Ingress |
