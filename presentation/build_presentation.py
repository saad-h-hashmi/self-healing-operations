"""Builds presentation/Self-Healing-Operations.pptx (and PNG previews for checking).

Every slide is described once as a list of simple elements (boxes, text, lines, a chart).
The same description is written to PowerPoint and drawn into a preview image, and is
checked automatically for text overflow, overlaps and margins.

    python3 -m venv /tmp/pptvenv && /tmp/pptvenv/bin/pip install python-pptx
    /tmp/pptvenv/bin/python presentation/build_presentation.py [preview_dir]
"""
from __future__ import annotations

import os
import sys

from PIL import Image, ImageDraw, ImageFont
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "Self-Healing-Operations.pptx")
W, H = 13.333, 7.5
FONT = "Arial"

# ---------------------------------------------------------------- palette ----------
NAVY = "13233A"      # dominant dark
INK = "1B2A41"       # text on light
TEAL = "0F9D8A"      # "healing" accent
TEAL_L = "DDF3EF"
AMBER = "D9822B"     # alerts
CARD = "EEF2F6"
LINE = "C9D3DE"
MUTED = "5B6B7F"
WHITE = "FFFFFF"
ICE = "B9C7D8"       # muted text on navy
S_OK, S_WARN, S_CRIT, S_REC, S_FAIL = "15803D", "B45309", "B91C1C", "1D4ED8", "7F1D1D"


# ---------------------------------------------------------------- elements ---------
def box(x, y, w, h, fill=CARD, shape="round", line=None, name=None, top=True, radius=0.08):
    return dict(k="box", x=x, y=y, w=w, h=h, fill=fill, shape=shape, line=line, name=name,
                top=top, radius=radius)


def text(x, y, w, h, paras, size=16, color=INK, bold=False, align="l", anchor="t",
         name=None, top=False, fill=None):
    """paras: str | list of paragraphs; a paragraph is str | list of runs | dict(bullet=..)."""
    if isinstance(paras, str):
        paras = [paras]
    return dict(k="text", x=x, y=y, w=w, h=h, paras=paras, size=size, color=color, bold=bold,
                align=align, anchor=anchor, name=name, top=top, fill=fill)


def circle(x, y, d, label, fill=TEAL, color=WHITE, size=18, name=None):
    return [box(x, y, d, d, fill=fill, shape="oval", name=name, top=False),
            text(x, y, d, d, label, size=size, color=color, bold=True, align="c", anchor="m")]


def arrow(x1, y1, x2, y2, color=MUTED, width=2.0):
    return dict(k="arrow", x1=x1, y1=y1, x2=x2, y2=y2, color=color, width=width)


def chart(x, y, w, h, cats, series, colors, title):
    return dict(k="chart", x=x, y=y, w=w, h=h, cats=cats, series=series, colors=colors,
                title=title, top=True)


def B(t, color=None, size=None):          # bold run
    return dict(t=t, b=True, color=color, size=size)


def R(t, color=None, size=None, i=False):  # normal run
    return dict(t=t, b=False, color=color, size=size, i=i)


def bullet(*runs):
    return dict(bullet=True, runs=list(runs))


def title(t, color=INK):
    return text(0.6, 0.4, 12.1, 0.85, t, size=34, color=color, bold=True, anchor="m", top=True)


def kicker(t, color=TEAL):
    return text(0.6, 0.06, 8, 0.32, t.upper(), size=12, color=color, bold=True, anchor="b", top=True)


# ---------------------------------------------------------------- slides -----------
SLIDES = []


def slide(bg=WHITE, notes=""):
    def deco(fn):
        SLIDES.append(dict(bg=bg, els=fn(), notes=notes.strip()))
        return fn
    return deco


@slide(bg=NAVY, notes="""
Assalam o Alaikum. We are Saad Hussain Hashmi and Sadia Alla Dita. Our project is Self-Healing
Operations. We extended our instructor's multi-site platform so that it repairs itself when
something breaks, and sends an email to the administrator about every problem.
""")
def s_title():
    els = []
    for i, (lbl, c) in enumerate([("A", TEAL), ("B", TEAL), ("C", TEAL)]):
        els += circle(0.8 + i * 0.75, 0.9, 0.55, lbl, fill=c, size=18)
    els += [
        text(0.8, 1.85, 11.5, 1.2, "Self-Healing Operations", size=54, color=WHITE, bold=True, top=True),
        text(0.8, 3.05, 11.0, 1.0, "Automatic failure detection, recovery and email alerts "
             "for a multi-site Kubernetes platform", size=22, color=ICE, top=True),
        box(0.8, 4.3, 6.1, 2.45, fill="1E3350", top=True),
        text(1.0, 4.4, 5.8, 2.25, [[B("Saad Hussain Hashmi", WHITE, 19), R("  70154663", ICE, 14)],
                                   [B("Sadia Alla Dita", WHITE, 19), R("  70154570", ICE, 14)],
                                   [R("System and Network Administration (SNA)", ICE)],
                                   [R("Instructor: Ms. Sana", ICE)],
                                   [R("University of Lahore · Department of Technology", ICE)]],
             size=16, anchor="m"),
        text(7.2, 5.95, 5.4, 0.8, [[R("github.com/saad-h-hashmi/", ICE)],
                                   [B("self-healing-operations", WHITE)]],
             size=16, align="r", anchor="b", top=True),
    ]
    return els


@slide(notes="""
The task from our instructor was in Urdu: "System mein kharabi ho to usko automatically theek
kare aur notification mujhe mile." It has two goals. First, self-healing: the system must find
and fix its own problems. Second, notifications: the administrator must get an email whenever
there is an issue.
""")
def s_problem():
    els = [kicker("The task"), title("If something breaks, fix it and tell me")]
    els += [box(0.6, 1.55, 12.1, 1.45, fill=NAVY),
            text(0.95, 1.65, 11.4, 1.25,
                 [[R("“System mein kharabi ho to usko automatically theek kare aur notification "
                     "mujhe mile jo bhi issue ho.”", WHITE, 20, i=True)],
                  [R("If anything goes wrong, the system should repair itself, and I should get a "
                     "notification about every issue.", ICE, 15)]], anchor="m")]
    cards = [("A", "Self-healing", "Detect failures, repair them with safe actions, and verify "
                                   "that the site works again: without a human."),
             ("B", "Email notifications", "Send the administrator an email for every incident: "
                                          "what broke, what was done, and the result.")]
    for i, (n, head, body) in enumerate(cards):
        x = 0.6 + i * 6.15
        els += [box(x, 3.35, 5.95, 3.4, fill=CARD)]
        els += circle(x + 0.35, 3.7, 0.75, n, size=24)
        els += [text(x + 1.3, 3.7, 4.4, 0.75, head, size=24, bold=True, anchor="m"),
                text(x + 0.35, 4.75, 5.3, 1.8, body, size=18, color=INK)]
    return els


@slide(notes="""
This is the instructor's original project. Three sites, each a namespace on a K3s Kubernetes
cluster. Site A and site B were deployed with an Ansible playbook, site C was only an empty
namespace created with Terraform. Each site ran one copy of an nginx web server. There was no
Service, no health checks, no monitoring and no alerts.
""")
def s_original():
    els = [kicker("Starting point"), title("The instructor's multi-site platform")]
    sites = [("site-a", "Ansible", "1 × nginx"), ("site-b", "Ansible", "1 × nginx"),
             ("site-c", "Terraform", "empty namespace")]
    for i, (n, tool, what) in enumerate(sites):
        x = 0.6 + i * 2.75
        els += [box(x, 1.6, 2.5, 2.6, fill=CARD)]
        els += circle(x + 0.85, 1.85, 0.8, n[-1].upper(), size=26)
        els += [text(x, 2.8, 2.5, 0.5, n, size=20, bold=True, align="c"),
                text(x, 3.3, 2.5, 0.4, what, size=15, color=MUTED, align="c"),
                text(x, 3.7, 2.5, 0.4, [[R("made by "), B(tool, TEAL)]], size=15, align="c")]
    els += [box(0.6, 4.55, 7.9, 2.25, fill=WHITE, line=LINE),
            text(0.85, 4.65, 7.5, 2.1,
                 [[B("K3s Kubernetes cluster")],
                  [R("5 files: 2 Kubernetes manifests, an Ansible playbook + inventory, a "
                     "Terraform file", MUTED)],
                  [R("No README, tests or documentation", MUTED)]], size=16, anchor="m")]
    els += [box(8.95, 1.6, 3.75, 5.2, fill=NAVY),
            text(9.25, 1.8, 3.2, 0.6, "Missing", size=22, color=WHITE, bold=True),
            text(9.25, 2.45, 3.3, 4.2,
                 [bullet(R("Only 1 copy per site")), bullet(R("No Service (address)")),
                  bullet(R("No health checks")), bullet(R("No monitoring or alerts")),
                  bullet(R("No email notifications")), bullet(R("No tests"))],
                 size=17, color=WHITE)]
    return els


@slide(notes="""
Before changing anything we tested the original project. When we deleted a pod, Kubernetes
replaced it in 19 seconds: that works. But when we broke the website inside a pod, it answered
with error 403, and Kubernetes still showed the pod as Running. Nothing noticed it, nothing
repaired it, nobody was told. It would have stayed broken forever. This baseline test proves
why self-healing is needed.
""")
def s_gap():
    els = [kicker("Baseline test (before any change)"), title("The gap: a broken site goes unnoticed")]
    cols = [("19.3 s", S_OK, "Pod deleted", "Kubernetes created a replacement by itself: this works."),
            ("403", S_CRIT, "Web page broken inside the pod",
             "The site answered with an error, but the pod still showed “Running 1/1”."),
            ("0", S_CRIT, "Alerts or emails", "Nobody was told. The site would have stayed broken forever.")]
    for i, (big, col, head, body) in enumerate(cols):
        x = 0.6 + i * 4.1
        els += [box(x, 1.6, 3.85, 4.1, fill=CARD),
                text(x + 0.3, 1.85, 3.3, 1.3, big, size=60, color=col, bold=True),
                text(x + 0.3, 3.2, 3.3, 0.9, head, size=20, bold=True),
                text(x + 0.3, 4.1, 3.3, 1.5, body, size=16, color=MUTED)]
    els += [box(0.6, 6.0, 12.1, 0.85, fill=TEAL_L),
            text(0.85, 6.0, 11.6, 0.85,
                 [[B("Conclusion: "), R("Kubernetes only replaces pods that disappear. A pod that runs "
                                        "but serves errors needs something else.")]], size=17, anchor="m")]
    return els


@slide(notes="""
Our solution has five parts. One: stronger websites, with two copies, health checks and a
Service. Two: watching, so problems are noticed. Three: repairing with a small Python program,
the self-healing controller. Four: telling the administrator by email. Five: showing everything
on a live dashboard. All new parts live in their own namespace called self-healing.
""")
def s_solution():
    els = [kicker("The solution"), title("Five parts working together")]
    parts = [("1", "Stronger sites", "2 copies, health checks, a Service"),
             ("2", "Watching", "checks every 10 s + Prometheus alarms"),
             ("3", "Repairing", "self-healing controller, 4 safe repairs"),
             ("4", "Telling", "6 types of email to the administrator"),
             ("5", "Showing", "live dashboard and incident history")]
    for i, (n, head, body) in enumerate(parts):
        x = 0.6 + i * 2.45
        els += [box(x, 1.75, 2.25, 3.55, fill=CARD)]
        els += circle(x + 0.7, 2.05, 0.85, n, size=28)
        els += [text(x + 0.15, 3.1, 1.95, 0.55, head, size=19, bold=True, align="c"),
                text(x + 0.15, 3.7, 1.95, 1.5, body, size=15, color=MUTED, align="c")]
    els += [box(0.6, 5.65, 12.1, 1.2, fill=NAVY),
            text(0.95, 5.65, 11.5, 1.2,
                 [[B("Main new program: ", WHITE), R("the self-healing controller (Python, no extra "
                                                     "libraries). ", WHITE),
                   R("It watches, decides, repairs, verifies, records and emails.", ICE)]],
                 size=17, anchor="m")]
    return els


@slide(notes="""
This is the architecture. On the left are the three sites. In the self-healing namespace, the
blackbox exporter visits every site like a real visitor. Prometheus collects metrics and has 13
alarm rules. Alertmanager passes alarms to the controller. The controller checks every site every
10 seconds by itself, repairs problems with approved actions, and sends emails through Gmail.
If the controller itself fails, Alertmanager emails the administrator directly.
""")
def s_arch():
    els = [kicker("Architecture"), title("How the parts are connected")]
    # sites
    els += [box(0.6, 1.55, 2.6, 5.3, fill=CARD),
            text(0.6, 1.62, 2.6, 0.45, "The three sites", size=15, bold=True, align="c", color=MUTED)]
    for i, (n, tool) in enumerate([("site-a", "Ansible"), ("site-b", "Ansible"), ("site-c", "Terraform")]):
        y = 2.2 + i * 1.5
        els += [box(0.85, y, 2.1, 1.25, fill=WHITE, line=LINE, top=False),
                text(0.85, y + 0.08, 2.1, 0.5, n, size=17, bold=True, align="c"),
                text(0.85, y + 0.55, 2.1, 0.6, f"2 × nginx · Service\n{tool}", size=12, color=MUTED, align="c")]
    # self-healing namespace
    els += [box(3.75, 1.55, 6.05, 5.3, fill=TEAL_L),
            text(3.75, 1.62, 6.05, 0.45, "namespace: self-healing", size=15, bold=True, align="c", color=TEAL)]
    comps = {
        "bb": (4.05, 2.25, "Blackbox exporter", "visits every site"),
        "pr": (6.95, 2.25, "Prometheus", "metrics · 13 alert rules"),
        "am": (6.95, 4.1, "Alertmanager", "routes the alarms"),
        "ct": (4.05, 4.1, "Self-healing controller", "check · repair · email"),
    }
    for _, (x, y, head, sub) in comps.items():
        fill = NAVY if head.startswith("Self") else WHITE
        els += [box(x, y, 2.55, 1.3, fill=fill, line=None if fill == NAVY else LINE, top=False),
                text(x, y + 0.12, 2.55, 0.55, head, size=15, bold=True, align="c",
                     color=WHITE if fill == NAVY else INK),
                text(x, y + 0.67, 2.55, 0.5, sub, size=12, align="c", color=ICE if fill == NAVY else MUTED)]
    els += [box(4.05, 5.85, 5.45, 0.8, fill=WHITE, line=LINE, top=False),
            text(4.05, 5.85, 5.45, 0.8, [[B("Dashboard"), R("  served by the controller", MUTED)]],
                 size=14, align="c", anchor="m")]
    # outside
    els += [box(10.3, 4.1, 2.4, 1.3, fill=WHITE, line=LINE),
            text(10.3, 4.22, 2.4, 1.1, [[B("Gmail SMTP")], [R("delivers the emails", MUTED, 12)]],
                 size=15, align="c"),
            box(10.3, 5.85, 2.4, 1.0, fill=AMBER),
            text(10.3, 5.85, 2.4, 1.0, [[B("Administrator", WHITE)], [R("email inbox", WHITE, 12)]],
                 size=15, align="c", anchor="m")]
    # arrows
    els += [arrow(4.05, 2.9, 3.0, 2.9, color=TEAL),            # blackbox -> sites
            arrow(6.62, 2.9, 6.93, 2.9),                      # blackbox -> prometheus
            arrow(8.22, 3.57, 8.22, 4.08),                    # prometheus -> alertmanager
            arrow(6.93, 4.75, 6.62, 4.75),                    # alertmanager -> controller
            arrow(4.05, 4.75, 3.0, 4.75, color=TEAL, width=3),  # controller -> sites
            arrow(5.32, 5.42, 5.32, 5.83),                    # controller -> dashboard
                        arrow(9.82, 4.75, 10.28, 4.75, color=AMBER, width=2.5),  # self-healing -> smtp
            arrow(11.5, 5.42, 11.5, 5.83, color=AMBER, width=2.5)]   # smtp -> admin
    return els


@slide(notes="""
This is the life of a problem, called an incident. The controller detects the problem and
confirms it is real, not a short glitch. It chooses a plan, runs the first safe repair, and then
verifies for up to 60 seconds that the site is fully healthy again. If yes, the incident is
RECOVERED and a success email goes out. If not, it waits 15 seconds and tries the next repair.
After 3 tries it stops, marks RECOVERY FAILED and sends a critical email to a human.
""")
def s_flow():
    els = [kicker("Self-healing"), title("The life of an incident")]
    steps = [("1", "Detect", "check every 10 s"), ("2", "Confirm", "seen twice, ~10 s apart"),
             ("3", "Plan", "list of safe repairs"), ("4", "Repair", "run the next one"),
             ("5", "Verify", "healthy within 60 s?"), ("6", "Notify", "email + history")]
    for i, (n, head, sub) in enumerate(steps):
        x = 0.6 + i * 2.05
        els += circle(x + 0.55, 1.65, 0.8, n, size=24)
        els += [text(x, 2.55, 1.9, 0.5, head, size=20, bold=True, align="c"),
                text(x, 3.05, 1.9, 0.75, sub, size=14, color=MUTED, align="c")]
        if i < 5:
            els.append(arrow(x + 1.43, 2.05, x + 2.53, 2.05, color=TEAL, width=2.5))
    outcomes = [(S_OK, "RECOVERED", "Site healthy again → email “Recovery successful”"),
                (S_REC, "TRY AGAIN", "Not healthy after 60 s → wait 15 s → next repair (max 3)"),
                (S_FAIL, "RECOVERY FAILED", "No tries left → stop → CRITICAL email to a human")]
    for i, (col, head, body) in enumerate(outcomes):
        y = 4.15 + i * 0.95
        els += [box(0.6, y, 3.2, 0.75, fill=col),
                text(0.6, y, 3.2, 0.75, head, size=16, color=WHITE, bold=True, align="c", anchor="m"),
                box(4.0, y, 8.7, 0.75, fill=CARD),
                text(4.25, y, 8.3, 0.75, body, size=17, anchor="m")]
    return els


@slide(notes="""
This table is the heart of the project. Kubernetes already repairs some failures: a crashed
program is restarted, a deleted pod is replaced. For those, our controller does not repeat the
work; it only verifies and reports. But Kubernetes ignores a pod that runs but fails its health
check, a site scaled down to zero, or a deleted Service or Deployment, because for Kubernetes
that is just the new desired state. Our controller remembers how the system should look, from the
project files, and restores it.
""")
def s_k8s():
    els = [kicker("Key idea"), title("Kubernetes vs. our controller")]
    rows = [("Program crashes", "YES: restarts it", "verifies and reports", False),
            ("Pod deleted", "YES: makes a new one", "verifies and reports", False),
            ("Pod runs but fails its health check", "NO: ignores it forever", "replaces the broken pod", True),
            ("Copies reduced to 0", "NO: accepts it", "scales back to 2", True),
            ("Service or Deployment deleted", "NO: accepts it", "re-creates it from the files", True),
            ("Program keeps crashing", "retries slower, forever", "restarts, then asks a human", True)]
    xs, ws = [0.6, 5.1, 8.9], [4.35, 3.65, 3.8]
    heads = ["Failure", "Kubernetes alone", "Our controller"]
    for j in range(3):
        els += [box(xs[j], 1.55, ws[j], 0.6, fill=NAVY, shape="rect"),
                text(xs[j] + 0.15, 1.55, ws[j] - 0.3, 0.6, heads[j], size=16, color=WHITE, bold=True, anchor="m")]
    for i, (f, k, c, ours) in enumerate(rows):
        y = 2.2 + i * 0.75
        for j, (val, col) in enumerate([(f, INK), (k, S_OK if k.startswith("YES") else (S_CRIT if k.startswith("NO") else S_WARN)),
                                        (c, TEAL if ours else MUTED)]):
            els += [box(xs[j], y, ws[j], 0.7, fill=TEAL_L if (ours and j == 2) else CARD, shape="rect"),
                    text(xs[j] + 0.15, y, ws[j] - 0.3, 0.7, val, size=15, color=col,
                         bold=(j == 2 and ours), anchor="m")]
    els += [text(0.6, 6.75, 12.1, 0.45, "We fix what Kubernetes ignores, and do not duplicate what it already does.",
                 size=15, color=MUTED, top=True)]
    return els


@slide(notes="""
The controller may only do these four repairs, called the allowlist. It can set the number of
copies back to two. It can remove only the broken copies, so Kubernetes makes fresh ones. It can
do a rolling restart with no downtime. And it can re-create the Deployment and Service exactly as
written in the project files. Nothing else is possible, and Kubernetes permissions enforce this.
""")
def s_actions():
    els = [kicker("The allowlist"), title("Only four approved repairs")]
    acts = [("1", "Scale back", "scale_to_desired", "Set the number of copies back to the declared number."),
            ("2", "Replace broken pods", "delete_unhealthy_pods",
             "Remove only unhealthy copies; Kubernetes starts fresh ones. Healthy pods are never touched."),
            ("3", "Rolling restart", "rollout_restart", "Replace all copies one by one, with zero downtime."),
            ("4", "Re-create from files", "reapply_manifest",
             "Apply the Deployment and Service exactly as written in the project files.")]
    for i, (n, head, code, body) in enumerate(acts):
        x = 0.6 + (i % 2) * 6.15
        y = 1.6 + (i // 2) * 2.45
        els += [box(x, y, 5.95, 2.2, fill=CARD)]
        els += circle(x + 0.3, y + 0.3, 0.75, n, size=24)
        els += [text(x + 1.25, y + 0.25, 4.5, 0.5, head, size=21, bold=True),
                text(x + 1.25, y + 0.75, 4.5, 0.4, code, size=13, color=TEAL, bold=True),
                text(x + 1.25, y + 1.15, 4.5, 0.95, body, size=15, color=MUTED)]
    els += [box(0.6, 6.5, 12.1, 0.6, fill=TEAL_L),
            text(0.85, 6.5, 11.6, 0.6, [[B("Plan per failure: "), R("e.g. broken pod → replace → restart → re-create.  "
                                                                       "site-c is Terraform-managed, so it is never re-created by the controller.")]],
                 size=14, anchor="m")]
    return els


@slide(notes="""
A program that changes things automatically must be safe. There are four brakes so it can never
loop forever: at most three tries per incident, at most twelve repairs per site per hour, a
repeating problem is called flapping and stops automation, and the try count is saved on disk.
On the right are the Kubernetes permissions. We tested 16 of them: everything allowed and
forbidden is exactly as designed. The controller cannot delete Deployments, Services, disks or
namespaces, cannot read passwords, and cannot even see our previous project.
""")
def s_safety():
    els = [kicker("Safety"), title("It cannot loop forever or do damage")]
    brakes = [("3", "tries per incident, then a human is asked"),
              ("12", "repairs per site per hour (circuit breaker)"),
              ("4×", "the same failure in 30 min = flapping → stop"),
              ("💾", "try count saved on disk: a restart does not reset it")]
    els += [text(0.6, 1.5, 6.0, 0.5, "Four brakes", size=20, bold=True, top=True)]
    for i, (n, body) in enumerate(brakes):
        y = 2.1 + i * 1.1
        els += [box(0.6, y, 6.0, 0.9, fill=CARD)]
        els += [box(0.75, y + 0.1, 1.2, 0.7, fill=NAVY, top=False),
                text(0.75, y + 0.1, 1.2, 0.7, n if n != "💾" else "disk", size=20 if n != "💾" else 16,
                     color=WHITE, bold=True, align="c", anchor="m"),
                text(2.15, y, 4.35, 0.9, body, size=15, anchor="m")]
    els += [box(7.0, 1.5, 5.7, 5.35, fill=NAVY),
            text(7.3, 1.65, 5.2, 0.5, "Kubernetes permissions (tested)", size=18, color=WHITE, bold=True),
            text(7.3, 2.2, 5.2, 1.6, [[B("Allowed", "7EE2C6")],
                                      [R("read the sites · change copy count · delete broken pods · "
                                         "update Services", WHITE)]], size=15),
            text(7.3, 3.75, 5.2, 2.2, [[B("Forbidden", "FF9C8F")],
                                       [R("delete Deployments, Services, disks or namespaces · read "
                                          "passwords · run commands in pods · touch the previous project",
                                          WHITE)]], size=15),
            text(7.3, 6.0, 5.2, 0.6, [[B("16 / 16", "7EE2C6", 22), R("  results as designed", ICE)]],
                 size=15, anchor="m")]
    return els


@slide(notes="""
The administrator receives six types of email: failure detected, recovery initiated, recovery
successful, recovery attempt failed, critical manual intervention, and component restored. Every
email has the incident ID, the site, what broke, what was done, the result and what to do next.
There are no floods: one ongoing problem is one incident, and the same email is not repeated within
five minutes. The password is only in a private file and a Kubernetes Secret. On the right are
the dashboard colours: green healthy, orange warning, red critical, blue recovering, dark red
recovery failed.
""")
def s_email():
    els = [kicker("Email and dashboard"), title("Telling and showing")]
    mails = [(S_WARN, "Failure detected"), (S_REC, "Recovery initiated"), (S_OK, "Recovery successful"),
             (S_CRIT, "Recovery attempt failed"), (S_FAIL, "CRITICAL – manual intervention"),
             (S_OK, "Component restored to healthy")]
    els += [text(0.6, 1.5, 6.6, 0.5, "6 email types (Gmail SMTP)", size=20, bold=True, top=True)]
    for i, (col, label) in enumerate(mails):
        y = 2.1 + i * 0.62
        els += [box(0.6, y, 0.3, 0.42, fill=col, shape="rect", top=False),
                box(0.9, y, 6.3, 0.42, fill=CARD, shape="rect", top=False),
                text(1.05, y, 6.0, 0.42, label, size=15, anchor="m")]
    els += [text(0.6, 5.95, 6.6, 1.0,
                 [[B("No floods: "), R("one problem = one incident; no repeat within 5 minutes.", MUTED)],
                  [B("Secret safe: "), R("password only in .env and a Kubernetes Secret.", MUTED)]],
                 size=14, top=True)]
    statuses = [(S_OK, "HEALTHY", "everything works"), (S_WARN, "WARNING", "small or unconfirmed problem"),
                (S_CRIT, "CRITICAL", "serious problem"), (S_REC, "RECOVERING", "a repair is running"),
                (S_FAIL, "RECOVERY FAILED", "a human is needed")]
    els += [box(7.6, 1.5, 5.1, 5.35, fill=CARD),
            text(7.85, 1.62, 4.7, 0.5, "Dashboard status colours", size=18, bold=True)]
    for i, (col, lbl, meaning) in enumerate(statuses):
        y = 2.3 + i * 0.85
        els += [box(7.85, y, 2.25, 0.55, fill=col, radius=0.5, top=False),
                text(7.85, y, 2.25, 0.55, lbl, size=13, color=WHITE, bold=True, align="c", anchor="m"),
                text(10.25, y, 2.35, 0.55, meaning, size=13, color=MUTED, anchor="m")]
    els += [text(7.85, 6.4, 4.7, 0.4, "Live data, refreshed every 5 seconds", size=12, color=MUTED)]
    return els


@slide(notes="""
These are the measured results. All 33 unit tests and all 8 live tests pass. The chart shows the
live tests where the controller itself repaired the site: the problem was noticed after 18 to 26
seconds, and the site was verified healthy only a few seconds later. When Kubernetes repaired
something by itself, like a killed pod, the controller reported it in under 10 seconds. Test T6
proved the brakes: when repair was impossible, it stopped after the possible try, sent the
critical email, and made zero further actions.
""")
def s_results():
    els = [kicker("Results (measured on 30 Nov 2026)"), title("It works: tested on the real system")]
    stats = [("33/33", "unit tests pass"), ("8/8", "live failure tests pass"), ("18–26 s", "to notice a problem")]
    for i, (big, lbl) in enumerate(stats):
        y = 1.55 + i * 1.75
        els += [box(0.6, y, 3.9, 1.55, fill=NAVY if i == 0 else CARD),
                text(0.85, y + 0.1, 3.5, 0.9, big, size=44, bold=True, color=WHITE if i == 0 else TEAL),
                text(0.85, y + 0.95, 3.5, 0.5, lbl, size=16, color=ICE if i == 0 else MUTED)]
    els += [chart(4.85, 1.5, 7.85, 4.45,
                  ["T2 Service\ndeleted", "T3 Scaled\nto 0", "T4 Health\ncheck", "T4b Deployment\ndeleted",
                   "T5 Email\ntest"],
                  [("Problem noticed (s)", [18.2, 25.6, 22.4, 18.4, 21.7]),
                   ("Healthy again (s)", [24.6, 28.9, 28.2, 22.4, 29.8])],
                  [AMBER, TEAL], "Seconds after the failure was caused")]
    els += [box(4.85, 6.1, 7.85, 0.75, fill=TEAL_L),
            text(5.1, 6.1, 7.4, 0.75, [[B("T6 (repair impossible): "),
                                        R("stopped safely, critical email, 0 further actions.")]],
                 size=15, anchor="m")]
    return els


@slide(notes="""
Real projects have real problems. First, the virtual machine's disk became full during the first
installation, and Kubernetes started evicting pods. Interestingly, our controller repaired the three
sites by itself: the first real, unplanned test. We freed space and Kubernetes recovered. Second,
the live tests found a real bug: the controller deleted a replacement pod that was still starting.
We fixed it, added a test that proves the fix, and the final tests were clean. Lesson: check
resources first, and always test on the real system.
""")
def s_lessons():
    els = [kicker("Honest engineering"), title("Problems we met and what we learned")]
    items = [("1", "The disk became full", S_WARN,
              "During installation free space fell below 1 GB and Kubernetes evicted pods.",
              "The controller repaired the 3 sites on its own. We freed space; “make deploy” now warns."),
             ("2", "Testing found a real bug", S_CRIT,
              "After a pod was killed, the controller deleted the replacement that was still starting.",
              "Confirmation is now time-based. A new test proves the fix; the final run was clean."),
             ("3", "A test script stopped silently", S_REC,
              "Two commands joined by a pipe ended the script early.",
              "Fixed; a failed step is now recorded as FAIL instead of stopping.")]
    for i, (n, head, col, problem, fix) in enumerate(items):
        y = 1.55 + i * 1.75
        els += [box(0.6, y, 12.1, 1.55, fill=CARD)]
        els += circle(0.85, y + 0.35, 0.85, n, fill=col, size=26)
        els += [text(2.0, y + 0.12, 4.0, 1.3, head, size=20, bold=True, anchor="m"),
                text(6.1, y + 0.12, 6.4, 1.3,
                     [[B("Problem: "), R(problem, MUTED)], [B("Fix: "), R(fix, MUTED)]],
                     size=14, anchor="m")]
    return els


@slide(notes="""
Being honest about limits is part of good engineering. There is only one controller copy; if it
stops, Kubernetes restarts it and Alertmanager emails the administrator. All sites are on one
virtual machine and one disk. It knows 14 failure types and 4 repairs. In the future we would run
two controller copies, use separate machines, add more checks, keep metrics longer, and add other
notification channels like WhatsApp or Slack.
""")
def s_limits():
    els = [kicker("Limitations and future work"), title("What could be better")]
    rows = [("One controller copy", "Two copies with leader election"),
            ("All sites on one VM and one disk", "Separate machines; disk-space alarm"),
            ("14 failure types, 4 repairs", "More checks: certificates, databases, DNS"),
            ("Prometheus keeps 12 hours of data", "Permanent storage and Grafana graphs"),
            ("Email only", "WhatsApp, Slack or SMS via Alertmanager"),
            ("Dashboard has no login", "Authentication and an Ingress")]
    els += [box(0.6, 1.55, 5.9, 0.6, fill=NAVY, shape="rect"),
            text(0.8, 1.55, 5.5, 0.6, "Limitation", size=16, color=WHITE, bold=True, anchor="m"),
            box(6.8, 1.55, 5.9, 0.6, fill=TEAL, shape="rect"),
            text(7.0, 1.55, 5.5, 0.6, "Future improvement", size=16, color=WHITE, bold=True, anchor="m")]
    for i, (lim, imp) in enumerate(rows):
        y = 2.25 + i * 0.75
        els += [box(0.6, y, 5.9, 0.65, fill=CARD, shape="rect"),
                text(0.8, y, 5.5, 0.65, lim, size=15, anchor="m"),
                arrow(6.52, y + 0.33, 6.78, y + 0.33, color=TEAL, width=2),
                box(6.8, y, 5.9, 0.65, fill=TEAL_L, shape="rect"),
                text(7.0, y, 5.5, 0.65, imp, size=15, anchor="m")]
    return els


@slide(bg=NAVY, notes="""
Now we will show it live. First, all three sites are healthy on the dashboard. Then we scale site-b
down to zero to break it. Watch: within about 20 seconds the controller notices it, scales it
back to two, verifies the site and closes the incident. The three emails arrive in the inbox.
Finally the dashboard and the incident history show exactly what happened. Commands: make status,
make simulate SCENARIO=scale-down, make logs, make incidents.
""")
def s_demo():
    els = [kicker("Live demonstration", color="7EE2C6"),
           title("Watch it repair itself", color=WHITE)]
    steps = [("1", "Running normally", "Dashboard: all sites HEALTHY", "make status"),
             ("2", "Break site-b", "Copies reduced to 0", "make simulate SCENARIO=scale-down"),
             ("3", "It repairs itself", "Detected → scaled back to 2 → verified", "make logs"),
             ("4", "Email + history", "3 emails arrive; incident recorded", "make incidents")]
    for i, (n, head, body, cmd) in enumerate(steps):
        x = 0.6 + i * 3.1
        els += [box(x, 1.65, 2.85, 4.2, fill="1E3350")]
        els += circle(x + 0.3, 1.95, 0.85, n, size=28)
        els += [text(x + 0.3, 3.0, 2.3, 0.85, head, size=20, color=WHITE, bold=True),
                text(x + 0.3, 3.85, 2.3, 0.9, body, size=15, color=ICE),
                box(x + 0.2, 4.95, 2.45, 0.65, fill=NAVY, top=False),
                text(x + 0.25, 4.95, 2.35, 0.65, cmd, size=11, color="7EE2C6", anchor="m")]
    els += [text(0.6, 6.15, 12.1, 0.7, "Other scenarios: pod-kill · container-crash · unhealthy · "
                                       "service-delete · deployment-delete · blocked", size=15, color=ICE, top=True)]
    return els


@slide(bg=NAVY, notes="""
To summarise: the system now finds its own problems, repairs them safely, checks the result,
and emails the administrator, exactly as the task asked. Everything is on GitHub with full
documentation and test evidence. Thank you. We are happy to answer your questions.
""")
def s_end():
    els = []
    for i in range(3):
        els += circle(0.8 + i * 0.75, 0.9, 0.55, "ABC"[i], size=18)
    els += [text(0.8, 1.85, 11.5, 1.1, "Thank you", size=54, color=WHITE, bold=True, top=True),
            text(0.8, 2.95, 11.0, 0.7, "Questions are welcome", size=24, color=ICE, top=True)]
    summary = [("Detects", "every 10 s + Prometheus"), ("Repairs", "4 safe actions, 3 tries"),
               ("Verifies", "replicas + HTTP 200"), ("Emails", "6 types, no floods")]
    for i, (head, sub) in enumerate(summary):
        x = 0.8 + i * 3.0
        els += [box(x, 4.15, 2.75, 1.4, fill="1E3350"),
                text(x + 0.2, 4.25, 2.35, 0.6, head, size=22, color="7EE2C6", bold=True),
                text(x + 0.2, 4.85, 2.35, 0.6, sub, size=14, color=WHITE)]
    els += [text(0.8, 5.9, 11.7, 0.5, [[R("Code, documentation and test evidence:  ", ICE),
                                        B("github.com/saad-h-hashmi/self-healing-operations", WHITE)]],
                 size=17, top=True),
            text(0.8, 6.5, 11.7, 0.45, "Saad Hussain Hashmi (70154663)  ·  Sadia Alla Dita (70154570)  ·  "
                 "University of Lahore", size=14, color=ICE, top=True)]
    return els


# ---------------------------------------------------------------- PowerPoint writer ---
def rgb(h):
    return RGBColor.from_string(h)


def set_bullet(paragraph):
    pPr = paragraph._p.get_or_add_pPr()
    pPr.set("marL", str(Emu(Inches(0.28))))
    pPr.set("indent", str(-Emu(Inches(0.28))))
    for tag in ("a:buNone", "a:buChar", "a:buAutoNum"):
        for el in pPr.findall(qn(tag)):
            pPr.remove(el)
    bu = pPr.makeelement(qn("a:buChar"), {"char": "•"})
    pPr.append(bu)


def write_text(shape, el):
    tf = shape.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    for side in ("left", "right"):
        setattr(tf, f"margin_{side}", Inches(0.05))
    tf.margin_top = tf.margin_bottom = Inches(0.03)
    tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[el["anchor"]]
    for idx, para in enumerate(el["paras"]):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[el["align"]]
        runs = para
        if isinstance(para, dict):
            set_bullet(p)
            p.space_after = Pt(6)
            runs = para["runs"]
        elif idx > 0:
            p.space_before = Pt(4)
        if isinstance(runs, str):
            runs = [R(runs)]
        for rd in runs:
            r = p.add_run()
            r.text = rd["t"]
            f = r.font
            f.name = FONT
            f.size = Pt(rd.get("size") or el["size"])
            f.bold = rd["b"] or el["bold"]
            f.italic = rd.get("i", False)
            f.color.rgb = rgb(rd.get("color") or el["color"])


def add_arrow(slide_, el, n):
    c = slide_.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(el["x1"]), Inches(el["y1"]),
                                    Inches(el["x2"]), Inches(el["y2"]))
    c.line.color.rgb = rgb(el["color"])
    c.line.width = Pt(el["width"])
    ln = c.line._get_or_add_ln()
    ln.append(ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"}))
    c.name = f"Arrow {n}"


def add_chart(slide_, el):
    data = CategoryChartData()
    data.categories = [c.replace("\n", " ") for c in el["cats"]]
    for name, vals in el["series"]:
        data.add_series(name, vals)
    gf = slide_.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(el["x"]), Inches(el["y"]),
                                 Inches(el["w"]), Inches(el["h"]), data)
    gf.name = "Results chart"
    ch = gf.chart
    ch.has_title = True
    ch.chart_title.text_frame.text = el["title"]
    tp = ch.chart_title.text_frame.paragraphs[0].runs[0].font
    tp.size, tp.bold, tp.name, tp.color.rgb = Pt(14), True, FONT, rgb(INK)
    ch.has_legend = True
    ch.legend.position = XL_LEGEND_POSITION.BOTTOM
    ch.legend.include_in_layout = False
    ch.legend.font.size, ch.legend.font.name = Pt(12), FONT
    ch.legend.font.color.rgb = rgb(MUTED)
    plot = ch.plots[0]
    plot.gap_width = 60
    plot.overlap = -10
    plot.has_data_labels = True
    dl = plot.data_labels
    dl.font.size, dl.font.name, dl.font.color.rgb = Pt(11), FONT, rgb(INK)
    dl.number_format, dl.number_format_is_linked = '0.0" s"', False
    dl.position = XL_LABEL_POSITION.OUTSIDE_END
    for s, col in zip(plot.series, el["colors"]):
        s.format.fill.solid()
        s.format.fill.fore_color.rgb = rgb(col)
    for ax in (ch.category_axis, ch.value_axis):
        ax.tick_labels.font.size, ax.tick_labels.font.name = Pt(11), FONT
        ax.tick_labels.font.color.rgb = rgb(MUTED)
        ax.format.line.color.rgb = rgb(LINE)
    ch.value_axis.has_major_gridlines = True
    ch.value_axis.major_gridlines.format.line.color.rgb = rgb("E3E8EE")
    ch.value_axis.maximum_scale = 35
    ch.value_axis.has_title = False


def build_pptx():
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(W), Inches(H)
    prs.core_properties.title = "Self-Healing Operations"
    prs.core_properties.author = "Saad Hussain Hashmi; Sadia Alla Dita"
    prs.core_properties.subject = "SNA project: self-healing and email alerting for a multi-site K3s platform"
    blank = prs.slide_layouts[6]
    for si, sd in enumerate(SLIDES, 1):
        s = prs.slides.add_slide(blank)
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = rgb(sd["bg"])
        n = 0
        for el in sd["els"]:
            n += 1
            if el["k"] == "box":
                kind = {"round": MSO_SHAPE.ROUNDED_RECTANGLE, "rect": MSO_SHAPE.RECTANGLE,
                        "oval": MSO_SHAPE.OVAL}[el["shape"]]
                sh = s.shapes.add_shape(kind, Inches(el["x"]), Inches(el["y"]), Inches(el["w"]), Inches(el["h"]))
                if el["shape"] == "round":
                    sh.adjustments[0] = min(0.5, el["radius"] / min(el["w"], el["h"]))
                sh.fill.solid()
                sh.fill.fore_color.rgb = rgb(el["fill"])
                if el["line"]:
                    sh.line.color.rgb = rgb(el["line"])
                    sh.line.width = Pt(1)
                else:
                    sh.line.fill.background()
                sh.shadow.inherit = False
                sh.name = el["name"] or f"Shape {n}"
            elif el["k"] == "text":
                tb = s.shapes.add_textbox(Inches(el["x"]), Inches(el["y"]), Inches(el["w"]), Inches(el["h"]))
                write_text(tb, el)
                tb.name = el["name"] or f"Text {n}"
            elif el["k"] == "arrow":
                add_arrow(s, el, n)
            elif el["k"] == "chart":
                add_chart(s, el)
        if sd["notes"]:
            s.notes_slide.notes_text_frame.text = " ".join(sd["notes"].split())
    prs.save(OUT)
    return OUT


# ---------------------------------------------------------------- preview + checks -----
FONTS = "/usr/share/fonts/truetype/liberation/"
PX = 100   # pixels per inch


def font(size, bold):
    return ImageFont.truetype(FONTS + ("LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf"),
                              max(1, round(size / 72 * PX)))


def layout_text(el):
    """Wrap the text like PowerPoint would. Returns list of lines: (width_px, [(text, font, color)], h_px)."""
    inner_w = (el["w"] - 0.1) * PX
    lines = []
    for idx, para in enumerate(el["paras"]):
        is_b = isinstance(para, dict)
        runs = para["runs"] if is_b else para
        if isinstance(runs, str):
            runs = [R(runs)]
        indent = 0.28 * PX if is_b else 0
        words = []
        for rd in runs:
            f = font(rd.get("size") or el["size"], rd["b"] or el["bold"])
            col = rd.get("color") or el["color"]
            for chunk in rd["t"].replace("\n", " \n ").split(" "):
                words.append((chunk, f, col))
        cur, cur_w = [], 0.0
        size_max = max((rd.get("size") or el["size"]) for rd in runs)
        lh = size_max / 72 * PX * 1.2
        gap = (4 if idx > 0 and not is_b else 0) / 72 * PX
        after = (6 / 72 * PX) if is_b else 0
        first = True

        def flush():
            nonlocal cur, cur_w, first, gap
            lines.append(dict(w=cur_w, parts=cur, h=lh, gap=gap if first else 0, bullet=is_b and first,
                              indent=indent))
            cur, cur_w, first = [], 0.0, False
        for wd, f, col in words:
            if wd == "\n":
                flush(); continue
            if wd == "":
                continue
            piece = (" " if cur else "") + wd
            pw = f.getlength(piece)
            if cur and cur_w + pw > inner_w - indent:
                flush()
                piece, pw = wd, f.getlength(wd)
            if pw > inner_w - indent:
                cur.append((piece, f, col, "WORD-TOO-LONG"))
            else:
                cur.append((piece, f, col, ""))
            cur_w += pw
        flush()
        if after:
            lines[-1]["after"] = after
    return lines


def render_and_check(preview_dir):
    os.makedirs(preview_dir, exist_ok=True)
    problems = []
    for si, sd in enumerate(SLIDES, 1):
        img = Image.new("RGB", (round(W * PX), round(H * PX)), "#" + sd["bg"])
        d = ImageDraw.Draw(img)
        tops = []
        for el in sd["els"]:
            if el["k"] in ("box", "text", "chart"):
                x0, y0, x1, y1 = el["x"], el["y"], el["x"] + el["w"], el["y"] + el["h"]
                if x0 < 0.45 or y0 < 0.05 or x1 > W - 0.45 or y1 > H - 0.3:
                    problems.append(f"slide {si}: element outside safe margins {el.get('paras', el['k'])!s:.40}")
                if el.get("top"):
                    tops.append((x0, y0, x1, y1, str(el.get("paras", el["k"]))[:30]))
            if el["k"] == "box":
                xy = [el["x"] * PX, el["y"] * PX, (el["x"] + el["w"]) * PX, (el["y"] + el["h"]) * PX]
                outline = "#" + el["line"] if el["line"] else None
                if el["shape"] == "oval":
                    d.ellipse(xy, fill="#" + el["fill"], outline=outline)
                elif el["shape"] == "round":
                    d.rounded_rectangle(xy, radius=el["radius"] * PX, fill="#" + el["fill"], outline=outline)
                else:
                    d.rectangle(xy, fill="#" + el["fill"], outline=outline)
            elif el["k"] == "arrow":
                p1 = (el["x1"] * PX, el["y1"] * PX); p2 = (el["x2"] * PX, el["y2"] * PX)
                d.line([p1, p2], fill="#" + el["color"], width=max(1, round(el["width"] * 1.4)))
                import math
                ang = math.atan2(p2[1] - p1[1], p2[0] - p1[0]); L = 11
                d.polygon([p2, (p2[0] - L * math.cos(ang - 0.45), p2[1] - L * math.sin(ang - 0.45)),
                           (p2[0] - L * math.cos(ang + 0.45), p2[1] - L * math.sin(ang + 0.45))],
                          fill="#" + el["color"])
            elif el["k"] == "chart":
                x, y, w, h = (v * PX for v in (el["x"], el["y"], el["w"], el["h"]))
                d.rectangle([x, y, x + w, y + h], outline="#" + LINE)
                d.text((x + w / 2, y + 18), el["title"], fill="#" + INK, font=font(14, True), anchor="mm")
                base, top_ = y + h - 70, y + 45
                n = len(el["cats"]); slot = (w - 60) / n
                for ci, cat in enumerate(el["cats"]):
                    for sj, (_, vals) in enumerate(el["series"]):
                        bh = vals[ci] / 35 * (base - top_)
                        bx = x + 50 + ci * slot + slot * 0.18 + sj * slot * 0.32
                        d.rectangle([bx, base - bh, bx + slot * 0.3, base], fill="#" + el["colors"][sj])
                        d.text((bx + slot * 0.15, base - bh - 10), f"{vals[ci]:.1f} s", fill="#" + INK,
                               font=font(11, False), anchor="mm")
                    d.multiline_text((x + 50 + ci * slot + slot / 2, base + 22), cat, fill="#" + MUTED,
                                     font=font(11, False), anchor="mm", align="center")
                for sj, (name, _) in enumerate(el["series"]):
                    lx = x + w / 2 - 150 + sj * 170
                    d.rectangle([lx, y + h - 22, lx + 12, y + h - 10], fill="#" + el["colors"][sj])
                    d.text((lx + 18, y + h - 16), name, fill="#" + MUTED, font=font(12, False), anchor="lm")
            elif el["k"] == "text":
                if el.get("fill"):
                    d.rectangle([el["x"] * PX, el["y"] * PX, (el["x"] + el["w"]) * PX, (el["y"] + el["h"]) * PX],
                                fill="#" + el["fill"])
                lines = layout_text(el)
                total = sum(l["h"] + l["gap"] + l.get("after", 0) for l in lines)
                avail = (el["h"] - 0.06) * PX
                if total > avail + 1:
                    problems.append(f"slide {si}: TEXT OVERFLOW ({total/PX:.2f}in > {avail/PX:.2f}in): "
                                    f"{str(el['paras'])[:60]}")
                for l in lines:
                    for part in l["parts"]:
                        if part[3]:
                            problems.append(f"slide {si}: word wider than its box: {part[0]!r}")
                y = el["y"] * PX + 0.03 * PX
                if el["anchor"] == "m":
                    y += (avail - total) / 2
                elif el["anchor"] == "b":
                    y += avail - total
                for l in lines:
                    y += l["gap"]
                    inner_x = el["x"] * PX + 0.05 * PX
                    inner_w = (el["w"] - 0.1) * PX
                    if el["align"] == "c":
                        x = inner_x + (inner_w - l["w"]) / 2
                    elif el["align"] == "r":
                        x = inner_x + inner_w - l["w"]
                    else:
                        x = inner_x + l["indent"]
                    if l["bullet"]:
                        f0 = l["parts"][0][1] if l["parts"] else font(el["size"], False)
                        d.text((x - l["indent"], y + l["h"] * 0.1), "•", fill="#" + (l["parts"][0][2] if l["parts"] else el["color"]), font=f0)
                    for txt, f, col, _ in l["parts"]:
                        d.text((x, y + l["h"] * 0.1), txt, fill="#" + col, font=f)
                        x += f.getlength(txt)
                    y += l["h"] + l.get("after", 0)
        for a in range(len(tops)):
            for b in range(a + 1, len(tops)):
                A, Bb = tops[a], tops[b]
                if A[0] < Bb[2] - 0.01 and Bb[0] < A[2] - 0.01 and A[1] < Bb[3] - 0.01 and Bb[1] < A[3] - 0.01:
                    problems.append(f"slide {si}: overlap between top-level elements {A[4]!r} and {Bb[4]!r}")
        img.save(os.path.join(preview_dir, f"slide-{si:02d}.png"))
    return problems


if __name__ == "__main__":
    out = build_pptx()
    print("written:", out, f"({len(SLIDES)} slides)")
    if len(sys.argv) > 1:
        issues = render_and_check(sys.argv[1])
        print("layout check:", "OK" if not issues else "")
        for p in issues:
            print("  -", p)
