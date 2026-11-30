# Demonstration Guide (about 15 minutes)

Presenters: **Saad Hussain Hashmi** and **Sadia Alla Dita**. A simple split: one person runs the
commands (terminal 3), the other explains what appears on the dashboard and in the emails.

Goal: show the full sequence
**running normally → controlled failure → detection → automatic recovery → healthy again →
email → dashboard and logs.**

## Before the demo (10 minutes beforehand)

```bash
cd ~/SNA-Self-Healing/multi-site-platform
df -h /                 # at least 3 GB free (see INSTALLATION_GUIDE.md)
make status             # all three sites HEALTHY, email: configured
make test-email         # an email arrives → SMTP works
```

Open **three terminal windows** and a browser:

| Window | Command | Shows |
|---|---|---|
| Terminal 1 | `make dashboard` | keeps the dashboard reachable |
| Browser | http://127.0.0.1:8090 (from Windows: http://192.168.30.128:8090) | live dashboard |
| Terminal 2 | `make logs` | the controller's decisions, live |
| Terminal 3 | your commands | failures and checks |
| Phone or email client | the alert inbox | the emails |

If something is not HEALTHY: wait 1 minute (an earlier incident may still be finishing), then
`make incidents`.

## Part 1: The system runs normally (2 min)

* Dashboard: overall **HEALTHY**, three site cards with `2 available / 2 running / 2 desired`
  and `HTTP check OK (200)`, 0 open incidents.
* Terminal 3:
  ```bash
  kubectl get pods -n site-a -n site-b -n site-c   # 2 pods each
  make status
  ```
* Say: *"Three sites. site-a and site-b are deployed by Ansible and site-c by Terraform, as in
  the original project. We added health checks, a second replica, a Service, and the
  self-healing stack."*

## Part 2: Failure the controller must repair: replica shortage (3 min)

```bash
make simulate SCENARIO=scale-down        # site-b scaled to 0: the site is DOWN
```

What to point out, in order:
1. **Logs**: within about 10–20 s, `failure detected: The Deployment runs fewer replicas than
   the declared desired number (spec.replicas=0, desired=2)`.
2. **Dashboard**: site-b turns **WARNING**, then **RECOVERING**.
3. **Logs**: `attempt 1/3: scaled site-b/web from 0 to 2 replicas`, then
   `recovery verified: scale_to_desired succeeded`.
4. **Dashboard**: site-b **HEALTHY** again; the incident appears in *Incident history* with
   its duration. Click the incident ID to see the timeline.
5. **Email**: three messages: *Failure detected*, *Recovery initiated*, *Recovery
   successful*. Open one and show incident ID, site, component, action, result and health.

Say: *"Kubernetes alone would never fix this, because for Kubernetes 0 replicas is just a new
desired state. The controller knows the declared state from the manifests and restores it."*

## Part 3: Unhealthy application (2 min)

```bash
make simulate SCENARIO=unhealthy         # one site-a pod stops serving its page
```

* The pod shows as **red** on the dashboard (Running but not Ready). The site itself stays up,
  thanks to the second replica.
* After about 20 s the controller deletes the unhealthy pod; Kubernetes creates a fresh one;
  the incident becomes **RECOVERED**.

Say: *"A readiness failure only removes the pod from the Service. Kubernetes never restarts it,
so it would stay broken forever. The controller replaces it."*

## Part 4: Kubernetes heals it, the controller verifies and reports (1 min)

```bash
make simulate SCENARIO=pod-kill
```

The incident shows **"Kubernetes (automatic)"**: the controller did not act, because Kubernetes
already replaced the pod. It verified the site and sent *Component restored*.
Say: *"We don't duplicate mechanisms that already work."*

## Part 5: Recovery that cannot succeed (4 min)

```bash
make simulate SCENARIO=blocked           # quota in site-c blocks every new pod
```

* The incident tries the approved actions (the inapplicable "delete unhealthy pods" is skipped,
  then a rolling restart is attempted and verified for 60 s), then stops: **RECOVERY FAILED**
  (dark red).
* Email: *Recovery attempt failed* and **CRITICAL – MANUAL INTERVENTION REQUIRED**, with the
  reason (`exceeded quota`) and the recommended command.
* `make logs`: no further actions, so there is no infinite loop.
* Now act as the administrator:
  ```bash
  make simulate SCENARIO=unblock
  ```
  → the incident becomes **RESOLVED**, and email *Component restored to healthy*.

## Part 6: Evidence (1 min)

```bash
make incidents                 # the whole history
make test-unit                 # 31 unit tests pass
ls evidence/tests/             # automated test runs with measured recovery times
```
Show [TEST_REPORT.md](TEST_REPORT.md).

## If something goes wrong during the demo

| Symptom | Action |
|---|---|
| No email | Check spam; `make logs \| grep email`; the dashboard Email tile shows sent/failed counts |
| Dashboard "Cannot reach the controller" | the port-forward in terminal 1 stopped: run `make dashboard` again |
| A site stays RECOVERY FAILED after `blocked` | `make simulate SCENARIO=unblock` |
| Pods `Evicted` | the disk is full; see INSTALLATION_GUIDE.md → Troubleshooting |
| You want to restart cleanly | `make deploy` (idempotent) |
