"""The self-healing engine: detect -> classify -> act -> verify -> record -> notify.

Incident life cycle
-------------------
    DETECTED --(allowlisted action)--> RECOVERING --(healthy within timeout)--> RECOVERED
        ^                                   |
        |<----(not healthy: wait cooldown)--+   after MAX_RECOVERY_ATTEMPTS, an exhausted
                                                plan, the hourly action budget or flapping:
                                                --> RECOVERY_FAILED --(healthy later)--> RESOLVED

Failures that Kubernetes repairs by itself (container restart, pod replacement) are only
verified and reported; the controller does not duplicate that mechanism.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections import deque
from dataclasses import dataclass, field

from . import actions as act
from . import checks as c
from .k8s import ApiError

log = logging.getLogger("selfheal.engine")

OPEN = {"DETECTED", "RECOVERING", "RECOVERY_FAILED"}
CLOSED = {"RECOVERED", "RESOLVED"}


@dataclass
class SiteState:
    prev: c.Observation | None = None
    last: c.Observation | None = None
    problems: list = field(default_factory=list)
    counters: dict = field(default_factory=dict)
    first_seen: dict = field(default_factory=dict)    # failure type -> time first observed
    ignored_pods: dict = field(default_factory=dict)  # pods deleted by the controller -> timestamp
    checked_at: float = 0.0
    healthy: bool = False


class Engine:
    def __init__(self, settings, client, notifier, clock=time.time):
        self.s = settings
        self.client = client
        self.notifier = notifier
        self.clock = clock
        self.sites = {site.name: site for site in settings.sites}
        self.by_namespace = {site.namespace: site for site in settings.sites}
        self.state = {name: SiteState() for name in self.sites}
        self.incidents: list[dict] = []
        self.seq = 0
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.action_times: dict = {name: deque() for name in self.sites}
        self.occurrences: dict = {}
        self.alerts: dict = {}
        self.last_tick = 0.0
        self.started_at = clock()
        self.load()

    # ------------------------------------------------------------------ persistence --
    def load(self) -> None:
        try:
            with open(self.s.state_file, encoding="utf-8") as fh:
                data = json.load(fh)
        except FileNotFoundError:
            return
        except (OSError, json.JSONDecodeError) as exc:
            log.error("could not read incident history, starting empty", extra={"error": str(exc)})
            return
        self.seq = int(data.get("seq", 0))
        self.incidents = data.get("incidents", [])
        now = self.clock()
        for inc in self.incidents:
            if inc["status"] == "RECOVERING" and not inc.get("auto_healed"):
                # The controller restarted during a recovery: re-check before acting again.
                # Attempts already made still count, so a crash loop cannot reset the retry limit.
                if inc["attempts"] and inc["attempts"][-1].get("result") == "verifying":
                    inc["attempts"][-1]["result"] = "interrupted"
                inc["status"] = "DETECTED"
                inc["next_action_at"] = now + self.s.action_cooldown
                self._event(inc, "controller restarted during recovery; re-evaluating")
        log.info("incident history loaded", extra={"incidents": len(self.incidents), "seq": self.seq})

    def save(self) -> None:
        closed = [i for i in self.incidents if i["status"] in CLOSED]
        if len(closed) > self.s.history_limit:
            drop = {i["id"] for i in closed[: len(closed) - self.s.history_limit]}
            self.incidents = [i for i in self.incidents if i["id"] not in drop]
        tmp = self.s.state_file + ".tmp"
        try:
            os.makedirs(os.path.dirname(self.s.state_file) or ".", exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"seq": self.seq, "incidents": self.incidents}, fh, indent=1)
            os.replace(tmp, self.s.state_file)
        except OSError as exc:
            log.error("could not save incident history", extra={"error": str(exc)})

    # ------------------------------------------------------------------ helpers --------
    def _event(self, inc: dict, text: str) -> None:
        now = self.clock()
        inc["updated_at"] = now
        inc.setdefault("timeline", []).append({"at": now, "event": text})
        log.info(text, extra={"incident": inc["id"], "site": inc["site"], "type": inc["type"],
                              "status": inc["status"]})

    def _notify(self, kind: str, inc: dict) -> None:
        result = self.notifier.notify(kind, inc, self.health_text(inc["site"]))
        inc.setdefault("notifications", []).append({"at": self.clock(), "kind": kind, "result": result})

    def health_text(self, site_name: str) -> str:
        st = self.state.get(site_name)
        if st is None or st.last is None:
            return f"{site_name}: {self.site_status(site_name)}"
        o = st.last
        if not o.ok_api:
            return f"{site_name}: UNKNOWN (Kubernetes API unreachable)"
        http = f"HTTP {o.http_status}" if o.http_status else f"HTTP error ({o.http_error})"
        return (f"{site_name}: {self.site_status(site_name)} - {o.available_replicas}/"
                f"{self.sites[site_name].desired_replicas} replicas available, {http}")

    def _open_for(self, site_name: str) -> list:
        return [i for i in self.incidents if i["site"] == site_name and i["status"] in OPEN]

    def _new_incident(self, site_name, namespace, problem: c.Problem, source: str, key: str) -> dict:
        now = self.clock()
        self.seq += 1
        inc = {
            "id": time.strftime("INC-%Y%m%d-", time.localtime(now)) + f"{self.seq:04d}",
            "site": site_name, "namespace": namespace, "component": problem.component,
            "type": problem.type, "key": key, "severity": problem.severity,
            "description": problem.description, "details": problem.details, "source": source,
            "status": "DETECTED", "auto_healed": problem.type in c.AUTO_HEALED,
            "detected_at": now, "updated_at": now, "resolved_at": None, "recovery_seconds": None,
            "plan": [], "attempts": [], "max_attempts": self.s.max_attempts,
            "next_action_at": now, "verify_deadline": None, "notifications": [], "timeline": [],
        }
        self.incidents.append(inc)
        return inc

    def _close(self, inc: dict, status: str, text: str, notify_kind: str | None) -> None:
        now = self.clock()
        inc["status"] = status
        inc["resolved_at"] = now
        inc["recovery_seconds"] = round(now - inc["detected_at"], 1)
        self._event(inc, f"{text} (after {inc['recovery_seconds']} s)")
        if notify_kind:
            self._notify(notify_kind, inc)

    def _escalate(self, inc: dict, reason: str) -> None:
        inc["status"] = "RECOVERY_FAILED"
        inc["escalation_reason"] = reason
        self._event(inc, f"automatic recovery stopped: {reason}; administrator notified")
        self._notify("manual_intervention", inc)

    # ------------------------------------------------------------------ main loop -------
    def tick(self) -> None:
        with self.lock:
            for site in self.sites.values():
                try:
                    self.check_site(site)
                except Exception:  # noqa: BLE001 - one bad site must not stop the others
                    log.exception("check failed", extra={"site": site.name})
            self.last_tick = self.clock()
            self.save()

    def busy(self) -> bool:
        """True while an incident is being worked on (the loop then checks more often)."""
        return any(i["status"] in ("RECOVERING", "DETECTED") and i["type"] != c.PROMETHEUS_ALERT
                   for i in self.incidents)

    def check_site(self, site) -> None:
        now = self.clock()
        st = self.state[site.name]
        st.ignored_pods = {k: v for k, v in st.ignored_pods.items() if now - v < 600}
        obs = c.observe(self.client, site, self.s.http_timeout)
        problems = c.classify(site, obs, st.prev, set(st.ignored_pods))
        if obs.ok_api:
            st.prev = obs
        st.last, st.problems, st.checked_at = obs, problems, now
        st.healthy = c.is_healthy(site, obs)
        present = {p.type: p for p in problems}
        st.counters = {t: st.counters.get(t, 0) + 1 for t in present}
        st.first_seen = {t: st.first_seen.get(t, now) for t in present}

        for inc in self._open_for(site.name):
            self._progress(inc, site, obs, present, st.healthy)

        # An incident that is still being worked on owns the site: symptoms that change while
        # it is handled (e.g. "crash loop" becomes "replicas unavailable" after its pods were
        # deleted) belong to it and must not open a second, competing incident.
        # The same applies while Kubernetes itself is repairing the site (e.g. a replacement
        # pod is still starting): its start-up is not a new failure.
        active = any(i["status"] in ("DETECTED", "RECOVERING") and i["type"] != c.PROMETHEUS_ALERT
                     for i in self._open_for(site.name))
        for ptype, problem in present.items():
            if any(i["key"] == ptype for i in self._open_for(site.name)):
                continue
            threshold = (1 if ptype in c.IMMEDIATE else
                         self.s.unavailable_threshold if ptype == c.REPLICAS_UNAVAILABLE else
                         self.s.failure_threshold)
            # Confirmed = seen in `threshold` consecutive checks AND for at least
            # (threshold - 1) normal poll intervals. The time condition matters because the
            # loop polls faster while an incident is open.
            if (st.counters[ptype] < threshold
                    or now - st.first_seen[ptype] < (threshold - 1) * self.s.poll_interval):
                continue          # could be temporary: wait for confirmation
            if active:
                continue
            self.open_incident(site, problem, obs, st.healthy)

    def open_incident(self, site, problem: c.Problem, obs, healthy: bool, source: str = "health check") -> dict:
        now = self.clock()
        inc = self._new_incident(site.name, site.namespace, problem, source, problem.type)
        self._event(inc, f"failure detected: {problem.description} ({problem.details})")
        self._notify("failure_detected", inc)

        occ = self.occurrences.setdefault((site.name, problem.type), deque())
        occ.append(now)
        while occ and now - occ[0] > self.s.flap_window:
            occ.popleft()
        if len(occ) >= self.s.flap_limit:
            self._escalate(inc, f"flapping: this failure occurred {len(occ)} times in "
                                f"{self.s.flap_window // 60} minutes")
            return inc

        if inc["auto_healed"]:
            inc["status"] = "RECOVERING"
            inc["verify_deadline"] = now + self.s.verify_timeout
            self._event(inc, "Kubernetes is repairing this automatically; verifying the site")
            self._progress(inc, site, obs, {problem.type: problem}, healthy)
            return inc

        inc["plan"] = act.plan_for(problem.type, site, self.s.allowed_actions)
        if not inc["plan"]:
            self._escalate(inc, "no approved automatic recovery action exists for this failure")
            return inc
        self._event(inc, "recovery plan: " + " -> ".join(inc["plan"]))
        self._attempt(inc, site, obs)
        return inc

    def _progress(self, inc: dict, site, obs, present: dict, healthy: bool) -> None:
        now = self.clock()
        if inc["type"] == c.PROMETHEUS_ALERT:
            return    # closed when Alertmanager reports the alert as resolved
        problem_present = inc["type"] in present

        if inc.get("auto_healed"):
            if healthy:
                self._close(inc, "RECOVERED", "verified healthy: recovered by Kubernetes", "restored")
            elif now > (inc["verify_deadline"] or now):
                # Kubernetes did not finish in time: close this report and let the normal
                # detection open a regular incident for whatever is still wrong.
                self._close(inc, "RESOLVED", f"Kubernetes did not fully restore the site within "
                                             f"{self.s.verify_timeout} s; normal failure handling takes over",
                            None)
            return

        if inc["status"] == "RECOVERY_FAILED":
            if healthy and not problem_present:
                self._close(inc, "RESOLVED", "component is healthy again", "restored")
            return

        if inc["status"] == "RECOVERING":
            attempt = inc["attempts"][-1]
            if healthy and not problem_present:
                attempt["result"] = "success"
                attempt["finished_at"] = now
                self._close(inc, "RECOVERED", f"recovery verified: {attempt['action']} succeeded",
                            "recovery_successful")
                return
            if now < inc["verify_deadline"]:
                return
            attempt["result"] = "failed"
            attempt["finished_at"] = now
            attempt["message"] += f"; still unhealthy after {self.s.verify_timeout} s"
            inc["status"] = "DETECTED"
            inc["next_action_at"] = now + self.s.action_cooldown
            self._event(inc, f"attempt {attempt['n']} ({attempt['action']}) did not restore health")
            self._notify("recovery_failed", inc)

        if inc["status"] == "DETECTED":
            if healthy and not problem_present:
                self._close(inc, "RESOLVED", "failure cleared", "restored")
                return
            others = [i for i in self._open_for(site.name) if i is not inc and i["status"] != "RECOVERY_FAILED"
                      and i["type"] != c.PROMETHEUS_ALERT and not i.get("auto_healed")]
            if not problem_present and (healthy or others):
                return            # nothing to do for this incident right now
            if now >= inc["next_action_at"]:
                self._attempt(inc, site, obs)

    def _attempt(self, inc: dict, site, obs) -> None:
        now = self.clock()
        n = len(inc["attempts"])
        if n >= self.s.max_attempts:
            self._escalate(inc, f"retry limit reached ({n}/{self.s.max_attempts} attempts failed)")
            return
        pos = inc.get("plan_pos", n)
        while pos < len(inc["plan"]):
            ok, why = act.applicable(inc["plan"][pos], site, obs)
            if ok:
                break
            self._event(inc, f"skipped {inc['plan'][pos]}: {why}")
            pos += 1
        inc["plan_pos"] = pos
        if pos >= len(inc["plan"]):
            self._escalate(inc, f"all approved actions tried or not applicable "
                                f"({', '.join(inc['plan'])}) without success")
            return
        recent = self.action_times[site.name]
        while recent and now - recent[0] > 3600:
            recent.popleft()
        if len(recent) >= self.s.max_actions_per_hour:
            self._escalate(inc, f"circuit breaker: {len(recent)} recovery actions on {site.name} "
                                f"in the last hour")
            return

        action = inc["plan"][pos]
        inc["plan_pos"] = pos + 1
        attempt = {"n": n + 1, "action": action, "description": act.DESCRIPTIONS[action],
                   "started_at": now, "finished_at": None, "result": "verifying", "message": ""}
        inc["attempts"].append(attempt)
        inc["status"] = "RECOVERING"
        recent.append(now)
        try:
            message, deleted = act.execute(action, self.client, site, obs, self.s.dry_run)
        except (ApiError, act.ActionError) as exc:
            attempt["result"] = "failed"
            attempt["finished_at"] = now
            attempt["message"] = f"action failed: {exc}"
            inc["status"] = "DETECTED"
            inc["next_action_at"] = now + self.s.action_cooldown
            self._event(inc, f"attempt {n + 1}: {action} failed to execute: {exc}")
            self._notify("recovery_failed", inc)
            return
        for pod in deleted:
            self.state[site.name].ignored_pods[pod] = now
        attempt["message"] = message
        inc["verify_deadline"] = now + self.s.verify_timeout
        self._event(inc, f"attempt {n + 1}/{self.s.max_attempts}: {message}")
        self._notify("recovery_initiated", inc)

    # ------------------------------------------------------------------ Alertmanager -----
    def receive_alerts(self, payload: dict) -> int:
        """Handle an Alertmanager webhook. Returns the number of alerts processed."""
        alerts = payload.get("alerts", []) if isinstance(payload, dict) else []
        with self.lock:
            for alert in alerts:
                labels = alert.get("labels", {}) or {}
                name = labels.get("alertname", "unknown")
                site = self.by_namespace.get(labels.get("namespace", ""))
                site_name = site.name if site else "platform"
                fingerprint = alert.get("fingerprint") or json.dumps(labels, sort_keys=True)
                firing = alert.get("status") == "firing"
                summary = (alert.get("annotations", {}) or {}).get("summary", name)
                if firing:
                    self.alerts[fingerprint] = {"alertname": name, "site": site_name,
                                                "severity": labels.get("severity", "warning"),
                                                "summary": summary, "since": alert.get("startsAt", "")}
                else:
                    self.alerts.pop(fingerprint, None)
                key = f"{c.PROMETHEUS_ALERT}:{name}"
                existing = [i for i in self._open_for(site_name)
                            if i["key"] == key or (labels.get("handled_by") == "controller-check")]
                if labels.get("handled_by") == "controller-check":
                    # A built-in check covers this alert: record it and check the site right away.
                    for inc in existing:
                        self._event(inc, f"Prometheus alert {name} {alert.get('status')}: {summary}")
                    continue
                if firing and not existing:
                    sev = labels.get("severity", "warning")
                    problem = c.Problem(c.PROMETHEUS_ALERT, sev if sev in ("critical", "warning") else "warning",
                                        f"Prometheus alert {name}: {summary}",
                                        labels.get("pod") or labels.get("job") or name,
                                        (alert.get("annotations", {}) or {}).get("description", ""))
                    inc = self._new_incident(site_name, labels.get("namespace", ""), problem,
                                             f"Prometheus/Alertmanager ({name})", key)
                    self._event(inc, f"alert received from Alertmanager: {summary}")
                    self._notify("failure_detected", inc)
                    self._event(inc, "notification only: no automatic action is configured for this alert")
                elif not firing:
                    for inc in existing:
                        self._close(inc, "RESOLVED", f"Prometheus alert {name} resolved", "restored")
            self.save()
        self.wake.set()
        return len(alerts)

    # ------------------------------------------------------------------ views ------------
    def site_status(self, site_name: str) -> str:
        open_incs = self._open_for(site_name)
        st = self.state.get(site_name)
        if any(i["status"] == "RECOVERY_FAILED" for i in open_incs):
            return "RECOVERY FAILED"
        if any(i["status"] == "RECOVERING" for i in open_incs):
            return "RECOVERING"
        if any(i["severity"] == "critical" for i in open_incs):
            return "CRITICAL"
        if open_incs or (st is not None and (st.problems or (st.last is not None and not st.healthy))):
            return "WARNING"
        return "HEALTHY"

    def snapshot(self) -> dict:
        order = ["HEALTHY", "WARNING", "RECOVERING", "CRITICAL", "RECOVERY FAILED"]
        with self.lock:
            sites = []
            for name, site in self.sites.items():
                st = self.state[name]
                o = st.last
                sites.append({
                    "name": name, "namespace": site.namespace, "managed_by": site.managed_by,
                    "status": self.site_status(name), "url": site.url,
                    "desired_replicas": site.desired_replicas,
                    "spec_replicas": o.spec_replicas if o else None,
                    "available_replicas": o.available_replicas if o else None,
                    "http_status": o.http_status if o else None,
                    "http_ok": o.http_ok if o else None,
                    "pods": [vars(p) for p in o.pods] if o else [],
                    "problems": [{"type": p.type, "severity": p.severity, "details": p.details,
                                  "confirmations": st.counters.get(p.type, 0)} for p in st.problems],
                    "checked_at": st.checked_at,
                })
            platform_status = self.site_status("platform") if self._open_for("platform") else "HEALTHY"
            overall = max([s["status"] for s in sites] + [platform_status], key=order.index)
            closed = [i for i in self.incidents if i["status"] in CLOSED]
            return {
                "project": self.s.project_name,
                "overall": overall,
                "platform_status": platform_status,
                "last_update": self.last_tick,
                "started_at": self.started_at,
                "poll_interval": self.s.poll_interval,
                "dry_run": self.s.dry_run,
                "email": self.notifier.status,
                "email_stats": dict(self.notifier.stats),
                "sites": sites,
                "active_alerts": list(self.alerts.values()),
                "open_incidents": [i for i in self.incidents if i["status"] in OPEN][::-1],
                "history": self.incidents[::-1][: self.s.history_limit],
                "totals": {
                    "incidents": len(self.incidents),
                    "open": len([i for i in self.incidents if i["status"] in OPEN]),
                    "recovered": len([i for i in closed if i["status"] == "RECOVERED"]),
                    "failed": len([i for i in self.incidents if i.get("escalation_reason")]),
                    "actions": sum(len(i["attempts"]) for i in self.incidents),
                    "successful_actions": sum(1 for i in self.incidents for a in i["attempts"]
                                              if a["result"] == "success"),
                    "failed_actions": sum(1 for i in self.incidents for a in i["attempts"]
                                          if a["result"] == "failed"),
                },
            }

    def metrics(self) -> str:
        snap = self.snapshot()
        code = {"HEALTHY": 0, "WARNING": 1, "RECOVERING": 2, "CRITICAL": 3, "RECOVERY FAILED": 4}
        lines = [
            "# HELP selfheal_site_status 0=healthy 1=warning 2=recovering 3=critical 4=recovery failed",
            "# TYPE selfheal_site_status gauge"]
        lines += [f'selfheal_site_status{{site="{s["name"]}"}} {code[s["status"]]}' for s in snap["sites"]]
        t = snap["totals"]
        lines += [
            "# TYPE selfheal_incidents_total counter", f"selfheal_incidents_total {t['incidents']}",
            "# TYPE selfheal_open_incidents gauge", f"selfheal_open_incidents {t['open']}",
            "# TYPE selfheal_recovery_actions_total counter",
            f'selfheal_recovery_actions_total{{result="success"}} {t["successful_actions"]}',
            f'selfheal_recovery_actions_total{{result="failed"}} {t["failed_actions"]}',
            "# TYPE selfheal_last_check_timestamp_seconds gauge",
            f"selfheal_last_check_timestamp_seconds {snap['last_update']}",
            "# TYPE selfheal_emails_total counter"]
        lines += [f'selfheal_emails_total{{result="{k}"}} {v}' for k, v in snap["email_stats"].items()]
        return "\n".join(lines) + "\n"

    def run_forever(self, stop: threading.Event) -> None:
        log.info("self-healing loop started", extra={"sites": list(self.sites), "dry_run": self.s.dry_run,
                                                     "email": self.notifier.status})
        while not stop.is_set():
            self.tick()
            interval = self.s.fast_poll_interval if self.busy() else self.s.poll_interval
            self.wake.wait(interval)
            self.wake.clear()
