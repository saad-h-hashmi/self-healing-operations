"""Unit tests of configuration validation and email notifications."""
import json
import os
import tempfile
import time
import unittest

from selfheal.config import ConfigError, from_env
from selfheal.notifier import Notifier, render

from fakes import settings


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.sites = os.path.join(self.tmp.name, "sites.json")
        with open(self.sites, "w") as fh:
            json.dump([{"name": "site-a", "namespace": "site-a"}], fh)

    def test_defaults_without_smtp(self):
        s = from_env({"SITES_FILE": self.sites})
        self.assertFalse(s.smtp.configured)
        self.assertEqual(s.sites[0].url, "http://web.site-a.svc.cluster.local/")

    def test_valid_gmail_settings(self):
        s = from_env({"SITES_FILE": self.sites, "SMTP_HOST": "smtp.gmail.com", "SMTP_PORT": "587",
                      "SMTP_USERNAME": "me@example.com", "SMTP_PASSWORD": "abcd efgh ijkl mnop",
                      "ALERT_EMAIL_TO": "admin@example.com, second@example.com"})
        self.assertTrue(s.smtp.configured)
        self.assertEqual(s.smtp.sender, "me@example.com")
        self.assertEqual(len(s.smtp.recipients), 2)

    def test_password_never_in_repr(self):
        s = from_env({"SITES_FILE": self.sites, "SMTP_HOST": "h", "SMTP_USERNAME": "me@example.com",
                      "SMTP_PASSWORD": "TOPSECRET", "ALERT_EMAIL_TO": "a@example.com"})
        self.assertNotIn("TOPSECRET", repr(s.smtp))
        self.assertNotIn("TOPSECRET", repr(s))

    def test_invalid_values_are_all_reported(self):
        with self.assertRaises(ConfigError) as ctx:
            from_env({"SITES_FILE": self.sites, "POLL_INTERVAL": "fast", "SMTP_HOST": "h",
                      "SMTP_USERNAME": "u@example.com", "ALLOWED_ACTIONS": "scale_to_desired,delete_namespace"})
        msg = str(ctx.exception)
        for fragment in ("POLL_INTERVAL", "ALERT_EMAIL_TO", "SMTP_PASSWORD", "delete_namespace"):
            self.assertIn(fragment, msg)

    def test_missing_sites_file(self):
        with self.assertRaises(ConfigError):
            from_env({"SITES_FILE": "/nonexistent.json"})


def incident(**extra):
    now = time.time()
    inc = {"id": "INC-1", "site": "site-a", "namespace": "site-a", "component": "Deployment site-a/web",
           "type": "REPLICAS_UNAVAILABLE", "key": "REPLICAS_UNAVAILABLE", "severity": "warning",
           "description": "Fewer replicas are available than desired", "details": "available=1, desired=2",
           "source": "health check", "status": "RECOVERY_FAILED", "detected_at": now, "updated_at": now,
           "max_attempts": 3, "attempts": [{"n": 2, "action": "rollout_restart", "message": "started",
                                            "result": "failed"}], "timeline": [{"at": now, "event": "x"}]}
    inc.update(extra)
    return inc


class NotifierTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.s = settings(self.tmp.name)
        self.s.smtp.host, self.s.smtp.sender, self.s.smtp.recipients = "smtp.test", "a@x.org", ["b@x.org"]
        self.s.email_cooldown = 300
        self.sent = []

    def notifier(self):
        return Notifier(self.s, sender_fn=lambda *msg: self.sent.append(msg))

    def wait_sent(self, n):
        for _ in range(100):
            if len(self.sent) >= n:
                return
            time.sleep(0.02)

    def test_email_contains_every_required_field(self):
        subject, text, html_body = render("Project X", "manual_intervention", incident(), "site-a: CRITICAL")
        for field in ("Project X", "INC-1", "Date and time", "site-a", "Deployment site-a/web",
                      "REPLICAS_UNAVAILABLE", "WARNING", "available=1, desired=2", "rollout_restart",
                      "failed", "site-a: CRITICAL", "kubectl get events"):
            self.assertIn(field, text)
        self.assertIn("MANUAL INTERVENTION", subject)
        self.assertIn("<table", html_body)

    def test_html_is_escaped(self):
        _, _, html_body = render("P", "failure_detected", incident(details="<script>x</script>"), "h")
        self.assertNotIn("<script>", html_body)

    def test_duplicate_within_cooldown_is_suppressed(self):
        n = self.notifier()
        self.assertEqual(n.notify("failure_detected", incident(), "h"), "queued")
        self.assertTrue(n.notify("failure_detected", incident(id="INC-2"), "h").startswith("suppressed"))
        self.assertEqual(n.notify("failure_detected", incident(site="site-b"), "h"), "queued")
        self.wait_sent(2)
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(n.stats["suppressed"], 1)

    def test_same_incident_may_send_each_stage(self):
        n = self.notifier()
        for kind in ("failure_detected", "recovery_initiated", "recovery_failed", "recovery_failed"):
            self.assertEqual(n.notify(kind, incident(), "h"), "queued")

    def test_disabled_type_and_missing_smtp(self):
        self.s.notify_types = ["manual_intervention"]
        n = self.notifier()
        self.assertEqual(n.notify("failure_detected", incident(), "h"), "disabled")
        self.s.smtp.host = ""
        self.assertIn("not configured", n.notify("manual_intervention", incident(), "h"))


if __name__ == "__main__":
    unittest.main()
