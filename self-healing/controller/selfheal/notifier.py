"""Email notifications over SMTP (e.g. Gmail with an App Password).

* Six notification types (see TYPES).
* Deduplication: the same (site, failure, notification type) is not emailed again within
  EMAIL_COOLDOWN seconds. Suppressed emails are counted on the incident.
* Emails are sent by a background thread, so a slow mail server never delays recovery.
* The SMTP password is never logged.
"""
from __future__ import annotations

import html
import logging
import queue
import smtplib
import ssl
import threading
import time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

log = logging.getLogger("selfheal.email")

TYPES = {
    "failure_detected": ("FAILURE DETECTED", "#b45309"),
    "recovery_initiated": ("RECOVERY INITIATED", "#1d4ed8"),
    "recovery_successful": ("RECOVERY SUCCESSFUL", "#15803d"),
    "recovery_failed": ("RECOVERY ATTEMPT FAILED", "#b91c1c"),
    "manual_intervention": ("CRITICAL - MANUAL INTERVENTION REQUIRED", "#7f1d1d"),
    "restored": ("COMPONENT RESTORED TO HEALTHY", "#15803d"),
}

RECOMMENDATIONS = {
    "NAMESPACE_MISSING": "Re-create the site: run the deployment playbook (make deploy). The controller is "
                         "not allowed to create namespaces.",
    "DEPLOYMENT_MISSING": "Check who deleted the Deployment (kubectl get events -n <ns>) and re-run make deploy.",
    "SERVICE_MISSING": "Re-run make deploy (site-c: terraform apply in terraform/).",
    "REPLICAS_SCALED_DOWN": "Check whether someone scaled the site on purpose; set the desired count in the "
                            "manifest if the change is intended.",
    "IMAGE_PULL_FAILURE": "Check the image name/tag and the node's internet or registry access "
                          "(kubectl describe pod -n <ns>).",
    "POD_CRASHLOOP": "Read the container logs (kubectl logs -n <ns> <pod> --previous) and fix the application "
                     "or its configuration.",
    "POD_NOT_READY": "Inspect the pod (kubectl describe pod) and the application's web content/configuration.",
    "REPLICAS_UNAVAILABLE": "Check events and quotas (kubectl get events,resourcequota -n <ns>) and node capacity "
                            "(kubectl describe nodes).",
    "SERVICE_NO_ENDPOINTS": "Compare the Service selector with the pod labels (kubectl get svc,pods -n <ns> "
                            "--show-labels).",
    "SITE_UNREACHABLE": "Check DNS, NetworkPolicies and the cluster network (kubectl run a test pod and curl "
                        "the Service).",
    "API_UNREACHABLE": "Check the Kubernetes control plane (kubectl get nodes; etcd health).",
    "PROMETHEUS_ALERT": "Open Prometheus (make prometheus) and investigate the alert.",
}


def render(project: str, kind: str, inc: dict, health: str) -> tuple[str, str, str]:
    """Return (subject, text body, html body) for an incident notification."""
    title, colour = TYPES[kind]
    attempts = inc.get("attempts", [])
    last = attempts[-1] if attempts else None
    if inc.get("auto_healed"):
        action = "None needed: Kubernetes repaired it automatically (container restart / pod replacement)"
        result = "Recovered by Kubernetes" if inc["status"] in ("RECOVERED", "RESOLVED") else "Verifying"
    elif last:
        action = f"Attempt {last['n']}/{inc.get('max_attempts', '?')}: {last['action']} - {last.get('message', '')}"
        result = last.get("result", "in progress")
    else:
        action = "None yet" if kind == "failure_detected" else "None (cannot be repaired automatically)"
        result = "-"
    failed = kind in ("recovery_failed", "manual_intervention")
    recommendation = (RECOMMENDATIONS.get(inc["type"], "Investigate the component manually.")
                      .replace("<ns>", inc.get("namespace", "")) if failed else "No action needed.")

    rows = [
        ("Project", project),
        ("Incident ID", inc["id"]),
        ("Notification", title),
        ("Date and time", time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime(inc["updated_at"]))),
        ("First detected", time.strftime("%Y-%m-%d %H:%M:%S %Z", time.localtime(inc["detected_at"]))),
        ("Affected site", inc["site"]),
        ("Affected component", inc["component"]),
        ("Failure", f"{inc['type']}: {inc['description']}"),
        ("Severity", inc["severity"].upper()),
        ("Detection details", f"{inc.get('details', '')} (source: {inc.get('source', 'health check')})"),
        ("Recovery action", action),
        ("Recovery result", result),
        ("Incident status", inc["status"]),
        ("Current health status", health),
        ("Recommended administrator action", recommendation),
    ]
    subject = f"[{inc['severity'].upper()}] {title}: {inc['site']} {inc['type']} ({inc['id']})"
    text = "\n".join(f"{k:33}: {v}" for k, v in rows)
    text += "\n\nTimeline:\n" + "\n".join(
        f"  {time.strftime('%H:%M:%S', time.localtime(t['at']))}  {t['event']}" for t in inc.get("timeline", []))
    cells = "".join(
        f"<tr><th style='text-align:left;padding:6px 10px;background:#f3f4f6;width:220px'>{html.escape(k)}</th>"
        f"<td style='padding:6px 10px'>{html.escape(str(v))}</td></tr>" for k, v in rows)
    html_body = (
        f"<div style='font-family:Arial,sans-serif;max-width:760px'>"
        f"<div style='background:{colour};color:#fff;padding:12px 16px;font-size:18px'>"
        f"{html.escape(title)}</div>"
        f"<table style='border-collapse:collapse;width:100%;border:1px solid #e5e7eb'>{cells}</table>"
        f"<p style='color:#6b7280;font-size:12px'>Sent automatically by the self-healing controller.</p></div>")
    return subject, text, html_body


class Notifier:
    def __init__(self, settings, sender_fn=None):
        self.s = settings
        self.smtp = settings.smtp
        self._last_sent: dict = {}
        self._lock = threading.Lock()
        self._queue: queue.Queue = queue.Queue()
        self._send = sender_fn or self._smtp_send
        self.stats = {"sent": 0, "failed": 0, "suppressed": 0, "skipped": 0}
        threading.Thread(target=self._worker, name="email", daemon=True).start()

    @property
    def status(self) -> str:
        return "configured" if self.smtp.configured else "awaiting configuration"

    def notify(self, kind: str, inc: dict, health: str, force: bool = False) -> str:
        """Queue a notification. Returns what happened: queued / suppressed / disabled / not configured."""
        if kind not in self.s.notify_types:
            return "disabled"
        key = (inc["site"], inc.get("key", inc["type"]), kind)
        now = time.time()
        with self._lock:
            last = self._last_sent.get(key)
            if not force and last is not None and now - last < self.s.email_cooldown \
                    and inc["id"] != self._last_sent.get(key + ("id",)):
                self.stats["suppressed"] += 1
                return "suppressed (duplicate within cooldown)"
            self._last_sent[key] = now
            self._last_sent[key + ("id",)] = inc["id"]
        if not self.smtp.configured:
            self.stats["skipped"] += 1
            log.warning("email not sent: SMTP awaiting configuration", extra={"incident": inc["id"], "kind": kind})
            return "not sent (SMTP not configured)"
        subject, text, html_body = render(self.s.project_name, kind, inc, health)
        self._queue.put((subject, text, html_body, inc["id"], kind))
        return "queued"

    def send_now(self, subject: str, text: str, html_body: str) -> None:
        """Send synchronously (used by the 'send-test-email' command). Raises on failure."""
        self._send(subject, text, html_body)

    def _worker(self) -> None:
        while True:
            subject, text, html_body, inc_id, kind = self._queue.get()
            for attempt in range(1, 4):
                try:
                    self._send(subject, text, html_body)
                    self.stats["sent"] += 1
                    log.info("email sent", extra={"incident": inc_id, "kind": kind,
                                                  "recipients": len(self.smtp.recipients)})
                    break
                except Exception as exc:  # noqa: BLE001 - report and retry
                    log.error("email failed", extra={"incident": inc_id, "kind": kind,
                                                     "attempt": attempt, "error": str(exc)})
                    time.sleep(5 * attempt)
            else:
                self.stats["failed"] += 1

    def _smtp_send(self, subject: str, text: str, html_body: str) -> None:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.smtp.sender
        msg["To"] = ", ".join(self.smtp.recipients)
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain="selfheal.local")
        msg.set_content(text)
        msg.add_alternative(html_body, subtype="html")
        ctx = ssl.create_default_context()
        if self.smtp.use_ssl:
            server = smtplib.SMTP_SSL(self.smtp.host, self.smtp.port, timeout=self.smtp.timeout, context=ctx)
        else:
            server = smtplib.SMTP(self.smtp.host, self.smtp.port, timeout=self.smtp.timeout)
        with server:
            if self.smtp.use_tls and not self.smtp.use_ssl:
                server.starttls(context=ctx)
            if self.smtp.username:
                server.login(self.smtp.username, self.smtp.password)
            server.send_message(msg)
