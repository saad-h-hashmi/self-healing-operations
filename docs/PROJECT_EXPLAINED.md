# The Whole Project, Explained Simply

**Group members:** Saad Hussain Hashmi (70154663) and Sadia Alla Dita (70154570) · University of Lahore,
Department of Technology · Instructor: Ms. Sana

This guide explains the complete project in plain language, from the first idea to the
final tests. Read it from top to bottom once, and you will be able to explain and present
every part of the project. Technical words are explained the first time they appear, and
there is a small dictionary at the end (section 15).

---

## Table of contents

1. [The project in one minute](#1-the-project-in-one-minute)
2. [The problem we were asked to solve](#2-the-problem-we-were-asked-to-solve)
3. [Background: the basic ideas you need](#3-background-the-basic-ideas-you-need)
4. [What the instructor's original project did](#4-what-the-instructors-original-project-did)
5. [What we added (the big picture)](#5-what-we-added-the-big-picture)
6. [Part 1: Making the websites stronger](#6-part-1-making-the-websites-stronger)
7. [Part 2: Watching the system (monitoring)](#7-part-2-watching-the-system-monitoring)
8. [Part 3: Repairing problems (self-healing)](#8-part-3-repairing-problems-self-healing)
9. [Part 4: Telling the administrator (email)](#9-part-4-telling-the-administrator-email)
10. [Part 5: The dashboard](#10-part-5-the-dashboard)
11. [How everything is installed (automation)](#11-how-everything-is-installed-automation)
12. [Safety: why the system cannot do damage](#12-safety-why-the-system-cannot-do-damage)
13. [Testing: how we proved it works](#13-testing-how-we-proved-it-works)
14. [Problems we met and what we learned](#14-problems-we-met-and-what-we-learned)
15. [Small dictionary](#15-small-dictionary)
16. [Map of the project files](#16-map-of-the-project-files)
17. [Commands you need](#17-commands-you-need)
18. [Limitations and future improvements](#18-limitations-and-future-improvements)
19. [How to give the presentation](#19-how-to-give-the-presentation)
20. [Quick answers for questions](#20-quick-answers-for-questions)

---

## 1. The project in one minute

We have **three small websites** (called *site-a*, *site-b* and *site-c*) running on
**Kubernetes**, a system that runs programs on a group of computers.

Our project adds a **"robot caretaker"** that:

1. **watches** all three websites all the time (every 10 seconds);
2. **notices** when something breaks;
3. **repairs** it automatically, using only a short list of safe repairs;
4. **checks** that the website really works again;
5. **emails** the administrator about what happened;
6. **shows** everything on a live web page (the dashboard);
7. **stops and asks a human for help** if it cannot fix the problem, instead of trying forever.

That is the whole idea: **"If something breaks, fix it automatically and tell me."**

---

## 2. The problem we were asked to solve

Our instructor gave the task in Urdu:

> *"System mein kharabi ho to usko automatically theek kare aur notification mujhe mile jo bhi issue ho."*

Meaning: *"If anything goes wrong in the system, it should repair itself automatically,
and I should get a notification about every issue."*

So there were **two goals**:

| Goal | In simple words |
|---|---|
| **A. Self-healing** | The system finds and fixes its own problems |
| **B. Email notifications** | The administrator gets an email whenever there is a problem |

---

## 3. Background: the basic ideas you need

Before the project makes sense, you need these few ideas. Think of a **restaurant** as an
example.

### Container
A **container** is a program packed together with everything it needs, so it runs the same
way everywhere. Our websites run in containers with **nginx**, a popular web server program.
*Restaurant example: a container is like a ready-made meal box.*

### Pod
A **pod** is one running copy of a container in Kubernetes.
*Restaurant example: one cook working in the kitchen.*

### Kubernetes (K3s)
**Kubernetes** is a system that runs pods on a group of computers (called **nodes**) and
keeps them running. **K3s** is a small, lightweight version of Kubernetes.
*Restaurant example: Kubernetes is the restaurant manager who makes sure enough cooks are working.*

### Deployment and replicas
A **Deployment** tells Kubernetes "I want this program running, with **N copies**". Each copy
is a **replica**. We use **2 replicas** per website, so if one copy fails, the other
still serves the visitors.
*Restaurant example: "always have 2 cooks on duty".*

### Service
A **Service** gives the website one fixed name and address, for example
`web.site-a.svc.cluster.local`, and sends visitors to the healthy pods behind it.
*Restaurant example: the front door and the waiter who sends each order to a free cook.*

### Namespace
A **namespace** is a separate "room" inside Kubernetes. Each site has its own namespace
(`site-a`, `site-b`, `site-c`), and our new tools have their own (`self-healing`). Things in
different rooms do not disturb each other.

### Health checks (probes)
Kubernetes can test pods regularly:

| Probe | Question it asks | What Kubernetes does if the answer is "no" |
|---|---|---|
| **Liveness probe** | "Is the program still alive?" | **Restarts** the container |
| **Readiness probe** | "Can it serve visitors right now?" | **Stops sending visitors** to it, but does **not** restart it |

That last point is very important for our project (see section 8.1).

### Ansible and Terraform
Both are tools to set up systems **automatically from files** instead of typing commands by
hand. This idea is called **Infrastructure as Code**.
* **Ansible** runs a list of steps (a **playbook**).
* **Terraform** describes what should exist, and creates it.

---

## 4. What the instructor's original project did

The original project (by our instructor, on GitHub as `SanaMusarat56/multi-site-platform`)
was small. It had 5 important files:

| File | What it did |
|---|---|
| `kubernetes/site-a.yaml` | Created the room `site-a` and **1 copy** of an nginx website |
| `kubernetes/site-b.yaml` | The same for `site-b` |
| `ansible/deploy.yml` | Installed site-a and site-b using K3s |
| `ansible/inventory.ini` | Told Ansible to work on this computer |
| `terraform/main.tf` | Created an **empty** room `site-c` |

So the three "sites" were three namespaces. Sites A and B were made by Ansible, and site C by
Terraform.

### What was missing (we tested this, see `docs/BASELINE_REPORT.md`)

Before changing anything, we tested the original project:

* ✅ The websites started and answered visitors (HTTP 200 = "OK").
* ✅ If a pod was **deleted**, Kubernetes made a new one (in 19.3 seconds).
* ❌ When we **broke the website inside a pod** (deleted its web page, so it answered
  with error 403), Kubernetes **did not notice**. The pod still showed "Running", and nobody
  was told. **It would have stayed broken forever.**
* ❌ There was no Service, no health checks, no monitoring, no alerts, no emails, no tests
  and no documentation.

This test proved that the project **needed** self-healing and notifications.

---

## 5. What we added (the big picture)

We added **five parts**:

```
   ┌──────────────────────────────────────────────────────────────────┐
   │  1. STRONGER WEBSITES   2 copies, health checks, a Service       │
   │  2. WATCHING            controller checks + Prometheus           │
   │  3. REPAIRING           self-healing controller (4 safe repairs) │
   │  4. TELLING             emails to the administrator              │
   │  5. SHOWING             live dashboard                           │
   └──────────────────────────────────────────────────────────────────┘
```

And this is how they work together:

```mermaid
flowchart LR
  F["Something breaks<br/>in a website"] --> W["WATCH<br/>notice the problem"]
  W --> R["REPAIR<br/>use a safe fix"]
  R --> C{"CHECK<br/>works again?"}
  C -->|yes| OK["Fixed ✅<br/>email: success"]
  C -->|no| T{"more tries<br/>left?"}
  T -->|yes| R
  T -->|no| H["Stop and ask a human 🆘<br/>email: critical"]
  W -.-> E1["email: problem found"]
  R -.-> E2["email: repair started"]
```

**The main new program is the "self-healing controller"**, a small Python program that we
wrote. It does the watching, deciding, repairing, checking, recording and emailing. The other
new tools (Prometheus, Alertmanager, blackbox exporter) are well-known free monitoring tools
that help it.

**Important design decision:** all new parts live in their own namespace, `self-healing`.
We also used the existing Kubernetes cluster of our previous project, without changing that
project in any way (more in section 14).

---

## 6. Part 1: Making the websites stronger

We improved the website files (`kubernetes/site-a.yaml`, `site-b.yaml`, and the site-c part
of `terraform/main.tf`). Everything original was kept; we only **added**:

| Addition | Why |
|---|---|
| **2 replicas** instead of 1 | If one copy breaks, visitors still reach the other one |
| **Readiness probe**: every 5 s, ask for the web page (`GET /`) | To know if a copy can really serve visitors |
| **Liveness probe**: every 10 s, check that port 80 is open | Kubernetes restarts the program if it dies |
| **Resource limits** (CPU and memory) | One website cannot use up the whole computer |
| **A Service** named `web` | A fixed address for each site, so it can be reached and tested |
| **site-c now has a website too** (made by Terraform) | All three sites are equal |

We also made a few settings into **variables** (changeable values) whose default values are
the **original** values. So the instructor's original way of running the project is kept.

---

## 7. Part 2: Watching the system (monitoring)

**Monitoring** means watching the system all the time to notice problems. We watch in **two
independent ways**, so if one way misses something, the other one can still catch it.

### Way 1: The controller's own checks (main way)

Every **10 seconds** the controller looks at each site and collects facts:

* Does the site's room (namespace) exist?
* Does the Deployment exist? How many copies **should** run, and how many **are** working?
* Is any pod crashing, unable to start, or failing its health check?
* Does the Service exist? Does it have healthy pods behind it?
* **Does the website actually answer?** (It sends a real web request, like a visitor.)

### Way 2: Prometheus and Alertmanager (second, independent way)

* **Prometheus** is a famous monitoring tool. Every 10 seconds it collects numbers
  ("metrics") about the system, and it has **13 alarm rules** ("alert rules"). Example rule:
  *"if a website does not answer for 20 seconds, raise the alarm SiteHttpDown"*.
* The **blackbox exporter** is a helper that visits each website like a real visitor and
  tells Prometheus whether it answered.
* **kube-state-metrics** tells Prometheus about Kubernetes objects (copies, pods, Services).
  It already existed in our previous project, and we **only read** from it.
* **Alertmanager** receives the alarms from Prometheus and passes them to the controller.
  When the controller gets an alarm, it **checks that site immediately** instead of waiting
  for its next 10-second round.

**Who watches the watcher?** If the controller itself stops working, it cannot report
that. So Prometheus has a special rule for it (`SelfHealingControllerDown`), and Alertmanager
then **emails the administrator directly**.

### Not panicking over small glitches

Sometimes a check fails for a second (for example, while a new pod is starting). To avoid
false alarms, a problem must be seen **in at least 2 checks in a row, about 10 seconds
apart** before it counts as a real problem ("too few working copies" must last at least 30
seconds, because new copies need time to start). Prometheus rules do the same with a waiting
time ("for: 20s").

### Finding the real cause ("root cause")

When a site is scaled down to 0 copies, many things look wrong at once: no copies, no
healthy pods, the website does not answer. The controller reports only the **real cause**
("someone reduced the copies to 0"), not every symptom. Then it fixes the cause, and all the
symptoms disappear together.

### The 14 kinds of problems it recognises

| Problem name | Simple meaning |
|---|---|
| `NAMESPACE_MISSING` | the whole site room was deleted |
| `DEPLOYMENT_MISSING` | the website program definition was deleted |
| `SERVICE_MISSING` | the site's address (Service) was deleted |
| `REPLICAS_SCALED_DOWN` | someone lowered the number of copies |
| `IMAGE_PULL_FAILURE` | the program cannot be downloaded |
| `POD_CRASHLOOP` | the program keeps crashing again and again |
| `POD_NOT_READY` | a copy runs but fails its health check (cannot serve visitors) |
| `REPLICAS_UNAVAILABLE` | fewer working copies than needed (e.g. new ones cannot start) |
| `SERVICE_NO_ENDPOINTS` | the address exists but points to no working copy |
| `SITE_UNREACHABLE` | everything looks fine, but the website does not answer |
| `CONTAINER_RESTARTED` | the program crashed and Kubernetes restarted it |
| `POD_REPLACED` | a copy was killed and Kubernetes made a new one |
| `API_UNREACHABLE` | Kubernetes itself cannot be reached |
| `PROMETHEUS_ALERT` | another alarm from Prometheus (e.g. memory almost full) |

---

## 8. Part 3: Repairing problems (self-healing)

### 8.1 Who repairs what? (We do not repeat Kubernetes' work)

Kubernetes already repairs **some** problems by itself. We did **not** build a second repair
for those; the controller only **checks** that the site is healthy again and **reports** it.
The controller repairs the problems that Kubernetes **ignores**:

| Problem | Does Kubernetes fix it? | What our controller does |
|---|---|---|
| Program crashes | ✅ yes, restarts it | checks and reports it ("fixed by Kubernetes") |
| A copy is deleted | ✅ yes, makes a new one | checks and reports it ("fixed by Kubernetes") |
| A copy runs but fails its health check | ❌ **no**: it only stops sending visitors to it, forever | **replaces the broken copy** |
| Copies reduced to 0 | ❌ **no**: for Kubernetes this is the new wish | **sets the copies back to 2** |
| Service or Deployment deleted | ❌ **no**: for Kubernetes this is the new wish | **creates it again** from the project files |
| Program keeps crashing | it retries slower and slower, forever | restarts or re-creates it, then asks a human |

**This table is the heart of the project.** Kubernetes only keeps the system as it is *now*
told to be. Our controller remembers how the system **should** be (from the project files)
and brings it back to that.

### 8.2 The 4 approved repairs (the "allowlist")

The controller may do **only these four things**. Nothing else. This list is called the
**allowlist**.

| Repair | What it does | Like in a restaurant |
|---|---|---|
| `scale_to_desired` | sets the number of copies back to 2 | call back the missing cooks |
| `delete_unhealthy_pods` | removes only the broken copies; Kubernetes then makes fresh ones | send a sick cook home, a fresh one comes |
| `rollout_restart` | replaces all copies one by one, with no downtime | change shifts, one cook at a time |
| `reapply_manifest` | creates the Deployment and Service again, exactly as written in the project files | rebuild the counter exactly as on the plan |

### 8.3 The repair plan for each problem

For each kind of problem there is a **plan**: a list of repairs to try in order, one per
attempt. Examples:

| Problem | Plan (try in this order) |
|---|---|
| Copies reduced (`REPLICAS_SCALED_DOWN`) | scale back → re-create from files |
| Copy fails health check (`POD_NOT_READY`) | replace broken copies → restart all → re-create from files |
| Service deleted (`SERVICE_MISSING`) | re-create from files |
| Site room deleted (`NAMESPACE_MISSING`) | **none**: we do not allow it to create rooms → **ask a human** |

If a repair cannot help at that moment (for example "remove broken copies" when there are
no copies at all), it is **skipped** and does not use up a try.

**Special case, site-c:** site-c is managed by **Terraform**. If the controller re-created
Terraform's things itself, Terraform's records would no longer match reality. So for site-c
the controller does **not** re-create things; it asks the administrator to run
`terraform apply`.

### 8.4 The life of a problem ("incident")

Each problem gets an **incident**: a case file with an ID like `INC-20261130-0019`. An
incident goes through these stages:

```mermaid
stateDiagram-v2
  [*] --> DETECTED: problem confirmed
  DETECTED --> RECOVERING: try the next repair
  RECOVERING --> RECOVERED: healthy again ✅
  RECOVERING --> DETECTED: not healthy after 60 s,\nwait 15 s, then try again
  DETECTED --> RECOVERY_FAILED: no tries left 🆘
  RECOVERY_FAILED --> RESOLVED: a human fixed it
  RECOVERED --> [*]
  RESOLVED --> [*]
```

In words, step by step:

1. **Detected**: the problem is confirmed → email *"Failure detected"*.
2. **Plan**: choose the list of repairs for this problem.
3. **Recovering**: do the first repair → email *"Recovery initiated"*.
4. **Check**: for up to **60 seconds**, check every 3 seconds that the site is **fully**
   healthy: the right number of working copies, a working Service, and the website answers
   with "OK" (HTTP 200).
5. **Success** → status **RECOVERED** → email *"Recovery successful"*.
6. **Not fixed after 60 s** → email *"Recovery attempt failed"*, wait **15 seconds**, then
   try the **next** repair in the plan.
7. **After 3 tries** (or when the plan is used up) → status **RECOVERY FAILED** → email
   *"CRITICAL – manual intervention required"*. The controller **stops repairing** and only
   watches.
8. When a human fixes it → status **RESOLVED** → email *"Component restored to healthy"*.

### 8.5 No endless loops: the 4 safety brakes

A careless repair robot could repeat the same useless repair forever. Ours has **four brakes**:

| Brake | Rule |
|---|---|
| **Retry limit** | at most **3 repair tries** per incident |
| **Circuit breaker** | at most **12 repairs per site per hour** in total |
| **Flapping detection** | if the same problem comes back **4 times in 30 minutes**, stop and ask a human |
| **Memory on disk** | the number of tries is saved on disk, so restarting the controller does **not** reset the count |

Test T6 (section 13) proved that the controller really stops.

### 8.6 Incident history

Every incident is saved with: the site, the broken part, the kind of problem, how serious
it is, every repair tried and its result, every email, a timeline, and how long it took.
The history is stored on a disk that survives restarts (the last 200 incidents are kept).
You can see it on the dashboard or with `make incidents`.

---

## 9. Part 4: Telling the administrator (email)

### 9.1 The 6 kinds of email

| Email | Sent when |
|---|---|
| **Failure detected** | a problem is confirmed |
| **Recovery initiated** | a repair starts |
| **Recovery successful** | the repair worked and was checked |
| **Recovery attempt failed** | a repair did not work in time |
| **CRITICAL – manual intervention required** | the controller gave up and needs a human |
| **Component restored to healthy** | Kubernetes fixed it itself, or a human fixed a failed case |

A normal repaired problem sends **3 emails** (detected → started → successful).

### 9.2 What is inside each email

Project name, incident ID, date and time, which site, which part, what went wrong, how
serious it is, how it was detected, which repair was tried, the result, the current health of
the site, **what the administrator should do** (when the repair failed), and the timeline.
A real example is in `evidence/email-examples/`.

### 9.3 No email floods

* One ongoing problem = **one incident**, not a new email every 10 seconds.
* The same email for the same site and problem is not sent again within **5 minutes**.
* Emails are sent **in the background**, so a slow mail server never slows down repairs.
  Each email is tried up to 3 times.

### 9.4 How email works technically

Emails are sent with **SMTP** (the standard way programs send email) through **Gmail**.
Gmail does not accept your normal password from programs, so we use a **Gmail App
Password**: a special 16-letter password just for this program.

**The password is kept secret:**
* it is written only in the file `.env`, which is **never uploaded to GitHub** (`.gitignore`);
* Ansible puts it into a Kubernetes **Secret** (a safe box for passwords) without printing it;
* the program always shows it as `***`.

**Tested for real:** Gmail accepted the test email and the 3 incident emails, and they
arrived in the inboxes.

---

## 10. Part 5: The dashboard

The **dashboard** is a web page (served by the controller) that refreshes itself every 5
seconds. It shows only **real, live data**; nothing is fake.

What you see:

* **Overall status** at the top, with colours:

  | Status | Colour | Meaning |
  |---|---|---|
  | HEALTHY | green | everything works |
  | WARNING | orange | a smaller problem, or not confirmed yet |
  | CRITICAL | red | a serious problem |
  | RECOVERING | blue | a repair is running |
  | RECOVERY FAILED | dark red | the controller gave up, a human is needed |

* **Number tiles:** open incidents, problems found, repairs made, successful repairs, failed
  repairs, email status.
* **One card per site:** working copies, website check (OK / FAILING), who manages it
  (Ansible or Terraform), and a small square per copy (green = healthy, red = broken, grey =
  shutting down).
* **Active incidents** and **active Prometheus alarms**.
* **Incident history**: click an incident ID to see its full timeline.

Open it with `make dashboard`, then go to `http://127.0.0.1:8090`. From Windows, use
`http://<VM-IP>:8090`.

---

## 11. How everything is installed (automation)

Everything is installed with **one command: `make deploy`**. It takes about 3 minutes.
`make` just runs the right Ansible command for you.

What happens, step by step:

1. **Ansible** installs site-a and site-b from `kubernetes/site-a.yaml` and `site-b.yaml`.
2. **Terraform** creates site-c (its room, website and Service) from `terraform/main.tf`.
3. Ansible **waits** until all three sites work.
4. Ansible runs `ansible/self-healing.yml`, which:
   * reads the email settings from `.env` (if present);
   * writes the list of sites and their **desired state** (how they should look, taken from
     the project files), so the controller knows what to restore;
   * creates the Secrets (passwords) without showing them in the output;
   * installs the self-healing parts: controller, Prometheus, Alertmanager and blackbox
     exporter;
   * waits until all of them run.

Running `make deploy` again is safe: it only changes what is different. This is called
**idempotent**.

**Where it runs:** the instructor's files expected K3s installed directly on the computer.
On our VM, K3s was not installed that way, and installing it would have clashed with our
previous project (it already uses port 6443). So we used the **Kubernetes cluster of our
previous project** (6 computers simulated with Docker), in **separate namespaces**, without
changing that project. The original settings are still the defaults, so the original way of
running remains possible. (We could not test the original way on this VM.)

---

## 12. Safety: why the system cannot do damage

A program that changes things automatically must be safe. Our safety layers:

| Safety layer | What it means |
|---|---|
| **Allowlist** | the code can do only the 4 repairs |
| **RBAC (permissions)** | Kubernetes itself **forbids** everything else, even if the code had a bug |
| **Least privilege** | it has only the permissions those 4 repairs need, and only in site-a, site-b and site-c |
| **Non-root, read-only** | the controller runs as a normal user, cannot write to its own program files, and cannot gain extra powers |
| **Network rule** | only the self-healing tools can talk to the controller |
| **Secrets protected** | the email password is never uploaded, printed or logged |
| **Brakes** | retry limit, circuit breaker, flapping detection (section 8.5) |
| **Dry-run mode** | a setting to only *say* what it would do, without doing it |

We **tested** the permissions with Kubernetes (`evidence/rbac-check.log`), and all 16
results were as planned:

* ✅ **Allowed:** read the websites, change the number of copies, delete broken pods,
  update Services.
* ❌ **Forbidden:** delete Deployments, Services, rooms (namespaces) or disks; read
  passwords (Secrets); run commands inside pods; touch our previous project at all.

**Never done automatically:** delete stored data or disks, delete whole rooms, rebuild the
whole system, or touch anything outside the three sites.

---

## 13. Testing: how we proved it works

We tested in two ways.

### 13.1 Unit tests (33 tests, all pass)

Small automatic tests of the controller's logic. They use a **pretend (fake) Kubernetes**, so
they run in under one second without a real cluster. They test every repair, every brake,
the emails and the settings. Run them with `make test-unit`.

### 13.2 Live tests (8 tests, all pass)

These really break the websites on purpose, wait, and check the result
(`make test-failures`):

| Test | What we broke | What happened | Problem noticed after | Fixed and checked after |
|---|---|---|---|---|
| T1 | deleted a copy (pod) | Kubernetes made a new one; controller reported it | 9.6 s | 9.6 s |
| T1b | crashed the program | Kubernetes restarted it; controller reported it | 9.6 s | 9.6 s |
| T2 | deleted the Service | controller re-created it | 18.2 s | 24.6 s |
| T3 | reduced copies to 0 | controller set them back to 2 | 25.6 s | 28.9 s |
| T4 | broke the web page in one copy | controller replaced that copy | 22.4 s | 28.2 s |
| T4b | deleted the whole Deployment | controller re-created it | 18.4 s | 22.4 s |
| T5 | email test (copies reduced to 0) | repaired + **3 emails accepted by Gmail and received** | 21.7 s | 29.8 s |
| T6 | blocked all new pods (a quota) | tried the possible repair, **gave up, sent the critical email, made 0 more tries**, closed itself when the block was removed | – | – |

**In short:** problems are noticed in about **10–26 seconds**, and once noticed, they are
fixed and confirmed within a few seconds. After every test the website answered "OK"
(HTTP 200) again.

All results and logs are saved in `evidence/` and explained in `docs/TEST_REPORT.md`.

---

## 14. Problems we met and what we learned

Real projects have real problems. Explaining them honestly shows understanding.

### Problem 1: The disk became full
While installing, the virtual machine's disk (20 GB) became almost full. When less than
about **1 GB** is free, Kubernetes starts **removing pods** to protect the disk
("eviction"). This even affected our previous project for a short time.

* **Interesting:** our controller noticed the problem in all three sites and repaired them
  **on its own**: the first real, unplanned test!
* **Fix:** we freed space (old system files, old program versions, and a smaller disk
  reserve), and Kubernetes recovered by itself. The previous project was checked afterwards:
  healthy, and its data was unchanged.
* **Lesson:** always check free space before installing. `make deploy` now warns when space
  is low.

### Problem 2: A bug found by the live tests
In one test, after Kubernetes replaced a deleted copy, the controller thought the new copy
(still starting) was broken, and deleted it. It did not cause harm, but it was wrong.

* **Cause:** during a repair the controller checks every 3 s instead of 10 s, so "seen 4
  times in a row" happened too quickly.
* **Fix:** a problem must now last a minimum **time**, not just a number of checks. Also,
  while Kubernetes is repairing a site itself, the controller does not count its side
  effects as new problems.
* **Proof:** a new unit test that fails with the old code and passes with the new code, and
  the final live tests had no extra actions.
* **Lesson:** this is exactly why we test on the real system and not only on paper.

### Problem 3: A small bug in a test script
A test script stopped silently because of the way two commands were connected (a "pipe").
We fixed it, and it now records an error instead of stopping.

---

## 15. Small dictionary

| Word | Simple meaning |
|---|---|
| **Self-healing** | the system fixes its own problems |
| **Controller** | our Python program that watches and repairs |
| **Kubernetes / K3s** | the system that runs and manages the website programs |
| **Node** | one computer in the Kubernetes group |
| **Cluster** | the group of nodes |
| **Namespace** | a separate "room" inside Kubernetes |
| **Container** | a program packed with everything it needs |
| **Pod** | one running copy of a container |
| **Deployment** | instruction: "keep N copies of this program running" |
| **Replica** | one of those copies |
| **Service** | the fixed address of a website |
| **Probe** | an automatic health check (liveness = alive?, readiness = can serve?) |
| **HTTP 200** | the website's answer "OK" |
| **Monitoring** | watching the system all the time |
| **Metrics** | numbers about the system (copies, memory, and so on) |
| **Prometheus** | a tool that collects metrics and raises alarms |
| **Alert rule** | a rule like "if the website is down for 20 s, raise an alarm" |
| **Alertmanager** | passes alarms on (to our controller, or by email) |
| **Blackbox exporter** | visits the websites like a real visitor |
| **Incident** | one problem, from discovery to solution |
| **Root cause** | the real reason behind all the symptoms |
| **Allowlist** | the short list of allowed repairs |
| **RBAC** | Kubernetes permissions: who may do what |
| **Least privilege** | give only the permissions that are really needed |
| **Retry limit** | maximum number of tries |
| **Cooldown** | a waiting time between two tries (or two emails) |
| **Circuit breaker** | a brake: maximum number of repairs per hour |
| **Flapping** | a problem that keeps coming back again and again |
| **Desired state** | how the system should look, according to the project files |
| **SMTP** | the standard way programs send email |
| **App Password** | a special Gmail password for programs |
| **Secret** | a safe place for passwords in Kubernetes |
| **Infrastructure as Code** | setting up systems automatically from files |
| **Ansible / playbook** | an automation tool / its list of steps |
| **Terraform** | a tool that creates what a file describes |
| **Idempotent** | running it again is safe and gives the same result |
| **Eviction** | Kubernetes removing pods because a computer is short of disk or memory |

---

## 16. Map of the project files

```
README.md                      → short overview and quick start
Makefile                       → the simple "make ..." commands
.env.example                   → template for the email settings (.env itself is never uploaded)

kubernetes/site-a.yaml         → website A (original + 2 copies, health checks, Service)
kubernetes/site-b.yaml         → website B (the same)
terraform/main.tf              → website C (original room + website + Service)
ansible/deploy.yml             → installs everything (original playbook, extended)
ansible/self-healing.yml       → installs the self-healing parts and the secrets
ansible/vars/msha-lab.yml      → settings for our lab computer

self-healing/
  controller/selfheal/         → THE CONTROLLER (Python):
     config.py                 → reads and checks the settings
     k8s.py                    → talks to Kubernetes
     checks.py                 → finds problems and their root cause
     actions.py                → the 4 allowed repairs and the plans
     engine.py                 → the "brain": incidents, tries, brakes, history
     notifier.py               → writes and sends the emails
     server.py                 → dashboard, data API, alarm inbox
     dashboard.html            → the dashboard page
  controller/tests/            → 33 unit tests
  kubernetes/                  → permissions (rbac.yaml) and the controller's setup
  monitoring/                  → Prometheus, the 13 alert rules, Alertmanager, blackbox
  settings.env                 → timings: check every 10 s, 3 tries, 60 s, 15 s, ...

scripts/simulate-failure.sh    → break something on purpose (for demos and tests)
scripts/status.sh              → status in the terminal
scripts/dashboard.sh           → opens the dashboard
tests/failure-tests.sh         → the live tests T1–T6

docs/                          → all documentation (this file included)
evidence/                      → real logs and results (proof)
```

---

## 17. Commands you need

| Command | What it does |
|---|---|
| `make help` | lists all commands |
| `make deploy` | installs everything (about 3 min) |
| `make status` | shows if the sites are healthy |
| `make dashboard` | opens the dashboard (http://127.0.0.1:8090) |
| `make logs` | shows what the controller is thinking and doing, live |
| `make incidents` | the history of problems |
| `make simulate SCENARIO=scale-down` | breaks something on purpose (`make simulate` lists all) |
| `make test-email` | sends a test email |
| `make test-unit` | runs the 33 unit tests |
| `make test-failures` | runs the live tests (about 15 min) |
| `make prometheus` | opens Prometheus (http://127.0.0.1:9091) |

Scenarios you can break on purpose:

| Scenario | What breaks | Who fixes it |
|---|---|---|
| `pod-kill` | deletes one copy | Kubernetes (controller reports it) |
| `container-crash` | crashes the program | Kubernetes (controller reports it) |
| `unhealthy` | breaks the web page in one copy | **controller** |
| `scale-down` | copies reduced to 0 | **controller** |
| `service-delete` | deletes the Service | **controller** |
| `deployment-delete` | deletes the Deployment | **controller** |
| `blocked` | blocks new copies (cannot be fixed) | controller gives up → **human** (`unblock`) |

---

## 18. Limitations and future improvements

Being honest about limits is part of good engineering.

| Limitation | Possible improvement |
|---|---|
| Only one controller copy; if it stops, there is no automatic repair until Kubernetes restarts it (but an email is sent) | run 2 copies with "leader election" |
| All 3 "sites" are on one virtual machine and one disk; a full disk affects everything | real separate computers; a disk-space alarm |
| It knows 14 problem types and 4 repairs | add more checks (certificates, databases, DNS) |
| Prometheus keeps data only for 12 hours | permanent storage, nicer graphs with Grafana |
| Notifications only by email | also WhatsApp/Slack/SMS through Alertmanager |
| The dashboard has no login (it is only reachable through a private connection) | add a login |

---

## 19. How to give the presentation

A ready-made deck is in [`presentation/Self-Healing-Operations.pptx`](../presentation/Self-Healing-Operations.pptx) (16 slides; what to say is in each slide's **speaker notes**). The table below is the same story in short: About 10–15 minutes, plus the live
demo (`docs/DEMO_GUIDE.md`).

| # | Slide title | What to show | What to say (simple) |
|---|---|---|---|
| 1 | **Self-Healing Operations** | title, both group members, course, instructor | "Our project makes the multi-site platform repair itself and send emails." |
| 2 | **The problem** | the Urdu task + translation | "If something breaks, fix it automatically and tell the admin." |
| 3 | **Starting point** | the 5 original files (section 4) | "Three sites on Kubernetes, made by Ansible and Terraform." |
| 4 | **The gap (baseline test)** | broken page returned error 403, but the pod still said "Running" | "Kubernetes did not notice; it would stay broken forever, and nobody was told." |
| 5 | **The solution** | the five parts diagram (section 5) | "Stronger sites, watching, repairing, email, dashboard." |
| 6 | **Architecture** | diagram from `docs/ARCHITECTURE.md` | "Controller, Prometheus, Alertmanager, blackbox, all in their own namespace." |
| 7 | **How a repair works** | the incident life cycle (section 8.4) | "Detect, confirm, plan, repair, check, email, or give up after 3 tries." |
| 8 | **Kubernetes vs our controller** | the table in section 8.1 | "We fix what Kubernetes ignores, and we don't duplicate what it already does." |
| 9 | **Safety** | allowlist + permission results (section 12) | "Only 4 repairs, enforced by Kubernetes permissions; no endless loops." |
| 10 | **Email + dashboard** | a real email + dashboard screenshot | "Six email types, no floods; a live page with colours." |
| 11 | **Results** | the test table (section 13.2) | "33 unit tests and 8 live tests pass; noticed in 10–26 s, fixed seconds later." |
| 12 | **Lessons and future work** | sections 14 and 18 | "A full disk taught us to check resources; testing found a real bug, now fixed." |
| – | **Live demo** | follow `docs/DEMO_GUIDE.md` | scale down site-b → watch it repair → show the emails |

**Tips:**
* Start the demo **before** the slides finish (have the dashboard open in a second window).
* Use the restaurant example (section 3) if the audience is not technical.
* If asked something you are unsure about, open the right document: they are all linked
  from the README.

---

## 20. Quick answers for questions

**Why not just use Kubernetes?**
Kubernetes fixes crashes and deleted pods, but not a copy that runs and fails its health
check, not 0 copies, and not deleted Services. It also sends no emails. We add exactly that.

**How does it know a problem is real?**
It must be seen in at least 2 checks, about 10 s apart (30 s for missing copies).

**What if the repair does not work?**
It tries the next repair (up to 3 tries), then stops and sends a critical email to a human.

**Can it break something?**
No. It can do only 4 safe repairs, and Kubernetes permissions forbid everything else (tested).

**Where is the email password?**
Only in `.env` on our lab computer (never uploaded) and in a Kubernetes Secret. It is never printed.

**What if the controller crashes?**
Kubernetes restarts it, Alertmanager emails the admin directly, and the history is saved on disk.

**How fast is it?**
Noticed in about 10–26 seconds; fixed and confirmed within a few seconds after that (measured).

**What did you learn?**
Check resources before deploying (the full disk), test on the real system (the bug we
found), and design for safety (allowlist, permissions, brakes).

---

*For more detail, see the other documents:
[ARCHITECTURE](ARCHITECTURE.md) · [SELF_HEALING](SELF_HEALING.md) ·
[EMAIL_NOTIFICATIONS](EMAIL_NOTIFICATIONS.md) · [TEST_REPORT](TEST_REPORT.md) ·
[DEMO_GUIDE](DEMO_GUIDE.md) · [VIVA_PREPARATION](VIVA_PREPARATION.md)*
