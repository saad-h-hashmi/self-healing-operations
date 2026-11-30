"""Unit tests of detection, recovery, retries, cooldowns and loop protection (fake cluster)."""
import tempfile
import unittest
from unittest import mock

from selfheal import checks
from selfheal.engine import Engine

from fakes import FakeClock, FakeCluster, FakeNotifier, settings


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cluster = FakeCluster(["site-a", "site-b", "site-c"])
        self.clock = FakeClock()
        self.notifier = FakeNotifier()
        patcher = mock.patch.object(checks, "http_check", side_effect=self._http)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def _http(self, url, timeout):
        ns = url.split(".")[1]
        state = self.cluster.ns.get(ns)
        ready = state and state["service"] and any(p["ready"] and not p["waiting"] for p in state["pods"].values())
        if ready and ns not in self.cluster.http_broken:
            return True, 200, ""
        return False, 0, "connection refused"

    def engine(self, **overrides):
        return Engine(settings(self.tmp.name, **overrides), self.cluster, self.notifier, clock=self.clock)

    def run_ticks(self, engine, n, step=5):
        for _ in range(n):
            engine.tick()
            self.clock.advance(step)

    def incidents(self, engine, site=None):
        return [i for i in engine.incidents if site is None or i["site"] == site]

    # --- healthy and transient --------------------------------------------------------------
    def test_healthy_cluster_opens_no_incident(self):
        e = self.engine()
        self.run_ticks(e, 5)
        self.assertEqual(e.incidents, [])
        self.assertEqual(e.snapshot()["overall"], "HEALTHY")

    def test_transient_failure_below_threshold_is_ignored(self):
        e = self.engine()
        e.tick()
        self.cluster.http_broken.add("site-a")
        e.tick()                                  # 1 failed check (threshold is 2)
        self.cluster.http_broken.clear()
        self.run_ticks(e, 3)
        self.assertEqual(e.incidents, [])

    # --- successful recoveries ----------------------------------------------------------------
    def test_replica_shortage_is_restored(self):
        e = self.engine()
        e.tick()
        self.cluster.ns["site-b"]["deployment"]["replicas"] = 0
        self.cluster.reconcile("site-b")
        self.run_ticks(e, 4)
        (inc,) = self.incidents(e, "site-b")
        self.assertEqual(inc["type"], checks.REPLICAS_SCALED_DOWN)   # root cause, not "unreachable"
        self.assertEqual(inc["status"], "RECOVERED")
        self.assertEqual([a["action"] for a in inc["attempts"]], ["scale_to_desired"])
        self.assertEqual(self.cluster.ns["site-b"]["deployment"]["replicas"], 2)
        self.assertEqual(self.notifier.kinds("site-b"),
                         ["failure_detected", "recovery_initiated", "recovery_successful"])

    def test_unready_pod_is_replaced(self):
        e = self.engine()
        e.tick()
        pod = sorted(self.cluster.ns["site-a"]["pods"])[0]
        self.cluster.ns["site-a"]["pods"][pod]["ready"] = False
        self.run_ticks(e, 4)
        (inc,) = self.incidents(e, "site-a")
        self.assertEqual(inc["type"], checks.POD_NOT_READY)
        self.assertEqual(inc["status"], "RECOVERED")
        self.assertNotIn(pod, self.cluster.ns["site-a"]["pods"])
        # the replacement pod created by our own action must not raise a second incident
        self.run_ticks(e, 3)
        self.assertEqual(len(self.incidents(e, "site-a")), 1)

    def test_deleted_service_is_reapplied(self):
        e = self.engine()
        e.tick()
        self.cluster.ns["site-a"]["service"] = False
        self.run_ticks(e, 4)
        (inc,) = self.incidents(e, "site-a")
        self.assertEqual(inc["type"], checks.SERVICE_MISSING)
        self.assertEqual(inc["status"], "RECOVERED")
        self.assertTrue(self.cluster.ns["site-a"]["service"])

    def test_deleted_deployment_is_recreated(self):
        e = self.engine()
        e.tick()
        self.cluster.ns["site-b"]["deployment"] = None
        self.cluster.ns["site-b"]["pods"] = {}
        self.run_ticks(e, 4)
        inc = self.incidents(e, "site-b")[0]
        self.assertEqual(inc["type"], checks.DEPLOYMENT_MISSING)
        self.assertEqual(inc["status"], "RECOVERED")

    def test_crashloop_tries_next_action_after_failed_attempt(self):
        e = self.engine()
        e.tick()
        for p in self.cluster.ns["site-a"]["pods"].values():
            p["waiting"] = "CrashLoopBackOff"
        self.cluster.heals = False   # deleting pods does not help at first
        self.run_ticks(e, 3)
        inc = self.incidents(e, "site-a")[0]
        self.assertEqual(inc["type"], checks.POD_CRASHLOOP)
        self.assertEqual(inc["attempts"][0]["action"], "delete_unhealthy_pods")
        self.cluster.heals = True    # the next action (rollout restart) creates healthy pods
        self.run_ticks(e, 12)
        self.assertEqual(inc["status"], "RECOVERED")
        self.assertEqual([a["result"] for a in inc["attempts"]], ["failed", "success"])
        self.assertIn("recovery_failed", self.notifier.kinds("site-a"))

    # --- Kubernetes repairs it by itself ---------------------------------------------------------
    def test_container_restart_is_reported_not_duplicated(self):
        e = self.engine()
        e.tick()
        pod = sorted(self.cluster.ns["site-a"]["pods"])[0]
        self.cluster.ns["site-a"]["pods"][pod]["restarts"] = 1
        self.run_ticks(e, 2)
        (inc,) = self.incidents(e, "site-a")
        self.assertEqual(inc["type"], checks.CONTAINER_RESTARTED)
        self.assertEqual(inc["status"], "RECOVERED")
        self.assertEqual(inc["attempts"], [])            # no controller action
        self.assertEqual(self.notifier.kinds("site-a"), ["failure_detected", "restored"])

    def test_pod_replaced_by_kubernetes_is_reported(self):
        e = self.engine()
        e.tick()
        pod = sorted(self.cluster.ns["site-b"]["pods"])[0]
        self.cluster.delete_pod("site-b", pod)
        self.run_ticks(e, 2)
        (inc,) = self.incidents(e, "site-b")
        self.assertEqual(inc["type"], checks.POD_REPLACED)
        self.assertEqual(inc["status"], "RECOVERED")
        self.assertNotIn("delete_pod", self.cluster.calls[-5:])

    def test_slow_replacement_pod_is_not_treated_as_a_new_failure(self):
        """Regression (live test 30 Nov): the controller deleted a replacement pod that was
        still starting, because fast polling confirmed 'replicas unavailable' too early."""
        e = self.engine()
        e.tick()
        before = set(self.cluster.ns["site-a"]["pods"])
        self.cluster.delete_pod("site-a", sorted(before)[0])          # the test kills a pod
        (new,) = set(self.cluster.ns["site-a"]["pods"]) - before
        self.cluster.ns["site-a"]["pods"][new]["ready"] = False      # replacement still starting
        for _ in range(8):                                            # 8 fast checks (24 s)
            e.tick()
            self.clock.advance(3)
        self.cluster.ns["site-a"]["pods"][new]["ready"] = True
        self.run_ticks(e, 2)
        incs = self.incidents(e, "site-a")
        self.assertEqual([i["type"] for i in incs], [checks.POD_REPLACED])
        self.assertEqual(incs[0]["status"], "RECOVERED")
        self.assertEqual(self.cluster.calls.count("delete_pod"), 1)   # only the test's own delete

    def test_kubernetes_recovery_timeout_hands_over(self):
        e = self.engine()
        e.tick()
        pod = sorted(self.cluster.ns["site-b"]["pods"])[0]
        self.cluster.heals = False
        self.cluster.ns["site-b"]["pods"].pop(pod)
        self.cluster.heals = True
        self.cluster.new_pod("site-b", ready=False)                   # replacement never becomes ready
        self.run_ticks(e, 30)
        types = [i["type"] for i in self.incidents(e, "site-b")]
        self.assertEqual(types[0], checks.POD_REPLACED)
        self.assertEqual(self.incidents(e, "site-b")[0]["status"], "RESOLVED")
        self.assertIn(checks.POD_NOT_READY, types)                    # normal handling took over
        self.assertEqual(self.incidents(e, "site-b")[-1]["status"], "RECOVERED")

    # --- failed recovery, retries and loop protection ---------------------------------------------
    def test_blocked_recovery_escalates_and_stops(self):
        e = self.engine()
        e.tick()
        self.cluster.heals = False                 # e.g. a ResourceQuota blocks new pods
        pod = sorted(self.cluster.ns["site-c"]["pods"])[0]
        self.cluster.ns["site-c"]["pods"].pop(pod)
        self.run_ticks(e, 40)
        (inc,) = [i for i in self.incidents(e, "site-c") if i["type"] == checks.REPLICAS_UNAVAILABLE]
        self.assertEqual(inc["status"], "RECOVERY_FAILED")
        self.assertIn("exceeded quota", inc["details"])
        self.assertLessEqual(len(inc["attempts"]), e.s.max_attempts)
        self.assertNotIn("reapply_manifest", inc["plan"])          # site-c is managed by Terraform
        # "delete unhealthy pods" cannot help (no pod exists to delete): skipped, not counted
        self.assertEqual([a["action"] for a in inc["attempts"]], ["rollout_restart"])
        self.assertTrue(any("skipped delete_unhealthy_pods" in t["event"] for t in inc["timeline"]))
        actions_before = len(self.cluster.calls)
        writes = [c for c in self.cluster.calls if c != "get"]
        self.run_ticks(e, 40)                                       # no infinite loop: no more actions
        self.assertEqual([c for c in self.cluster.calls if c != "get"], writes)
        self.assertGreater(len(self.cluster.calls), actions_before)  # but it keeps monitoring
        self.assertEqual(self.notifier.kinds("site-c").count("manual_intervention"), 1)
        # administrator fixes the quota -> component restored notification
        self.cluster.heals = True
        self.cluster.reconcile("site-c")
        self.run_ticks(e, 2)
        self.assertEqual(inc["status"], "RESOLVED")
        self.assertEqual(self.notifier.kinds("site-c")[-1], "restored")

    def test_retry_limit(self):
        e = self.engine(max_attempts=1)
        e.tick()
        self.cluster.heals = False
        for p in self.cluster.ns["site-a"]["pods"].values():
            p["waiting"] = "CrashLoopBackOff"
        self.run_ticks(e, 30)
        inc = self.incidents(e, "site-a")[0]
        self.assertEqual(len(inc["attempts"]), 1)
        self.assertEqual(inc["status"], "RECOVERY_FAILED")
        self.assertIn("retry limit", inc["escalation_reason"])

    def test_circuit_breaker_limits_actions_per_hour(self):
        e = self.engine(max_actions_per_hour=1)
        e.tick()
        self.cluster.ns["site-a"]["deployment"]["replicas"] = 1
        self.cluster.reconcile("site-a")
        self.run_ticks(e, 4)
        self.cluster.ns["site-a"]["service"] = False
        self.run_ticks(e, 4)
        second = [i for i in self.incidents(e, "site-a") if i["type"] == checks.SERVICE_MISSING][0]
        self.assertEqual(second["status"], "RECOVERY_FAILED")
        self.assertIn("circuit breaker", second["escalation_reason"])

    def test_flapping_failure_stops_auto_recovery(self):
        e = self.engine(flap_limit=2)
        e.tick()
        for _ in range(2):
            self.cluster.ns["site-b"]["deployment"]["replicas"] = 1
            self.cluster.reconcile("site-b")
            self.run_ticks(e, 6)
        last = self.incidents(e, "site-b")[-1]
        self.assertEqual(last["status"], "RECOVERY_FAILED")
        self.assertIn("flapping", last["escalation_reason"])

    def test_no_plan_means_manual_intervention(self):
        e = self.engine()
        e.tick()
        self.cluster.ns["site-c"]["service"] = False     # Terraform-managed: no manifest to re-apply
        self.run_ticks(e, 3)
        inc = self.incidents(e, "site-c")[0]
        self.assertEqual(inc["status"], "RECOVERY_FAILED")
        self.assertEqual(inc["attempts"], [])
        self.assertIn("manual_intervention", self.notifier.kinds("site-c"))

    def test_forbidden_action_counts_as_failed_attempt(self):
        e = self.engine()
        e.tick()
        self.cluster.forbidden.add("scale")
        self.cluster.ns["site-a"]["deployment"]["replicas"] = 1
        self.cluster.reconcile("site-a")
        self.run_ticks(e, 10)
        inc = self.incidents(e, "site-a")[0]
        self.assertEqual(inc["attempts"][0]["result"], "failed")
        self.assertIn("403", inc["attempts"][0]["message"])
        self.assertEqual(inc["attempts"][1]["action"], "reapply_manifest")
        self.assertEqual(inc["status"], "RECOVERED")

    def test_api_unreachable_is_escalated_without_actions(self):
        e = self.engine()
        e.tick()
        self.cluster.api_down = True
        self.run_ticks(e, 3)
        self.assertTrue(all(i["type"] == checks.API_UNREACHABLE and i["status"] == "RECOVERY_FAILED"
                            for i in e.incidents))

    # --- configuration and safety ---------------------------------------------------------------
    def test_allowlist_is_respected(self):
        e = self.engine(allowed_actions=["reapply_manifest"])
        e.tick()
        self.cluster.ns["site-a"]["deployment"]["replicas"] = 1
        self.cluster.reconcile("site-a")
        self.run_ticks(e, 4)
        inc = self.incidents(e, "site-a")[0]
        self.assertEqual(inc["plan"], ["reapply_manifest"])
        self.assertNotIn("scale", self.cluster.calls)

    def test_dry_run_changes_nothing(self):
        e = self.engine(dry_run=True)
        e.tick()
        self.cluster.ns["site-a"]["deployment"]["replicas"] = 1
        self.cluster.reconcile("site-a")
        self.run_ticks(e, 4)
        self.assertEqual([c for c in self.cluster.calls if c != "get"], [])
        self.assertIn("DRY RUN", self.incidents(e, "site-a")[0]["attempts"][0]["message"])

    def test_history_survives_restart_and_keeps_attempt_count(self):
        e = self.engine()
        e.tick()
        self.cluster.heals = False
        for p in self.cluster.ns["site-a"]["pods"].values():
            p["waiting"] = "CrashLoopBackOff"
        self.run_ticks(e, 3)
        attempts = len(self.incidents(e, "site-a")[0]["attempts"])
        self.assertGreaterEqual(attempts, 1)
        e2 = self.engine()                                         # controller pod restarted
        inc = self.incidents(e2, "site-a")[0]
        self.assertEqual(len(inc["attempts"]), attempts)
        self.assertEqual(inc["status"], "DETECTED")
        self.assertEqual(e2.seq, e.seq)

    # --- Alertmanager ------------------------------------------------------------------------
    def test_alert_without_builtin_check_creates_notification_incident(self):
        e = self.engine()
        e.tick()
        alert = {"status": "firing", "fingerprint": "f1",
                 "labels": {"alertname": "SiteMemoryHigh", "namespace": "site-a", "severity": "warning"},
                 "annotations": {"summary": "memory above 90% of limit"}}
        e.receive_alerts({"alerts": [alert]})
        e.receive_alerts({"alerts": [alert]})                      # repeated webhook: no duplicate
        incs = self.incidents(e, "site-a")
        self.assertEqual(len(incs), 1)
        self.assertEqual(incs[0]["type"], checks.PROMETHEUS_ALERT)
        self.assertEqual(e.snapshot()["sites"][0]["status"], "WARNING")
        alert["status"] = "resolved"
        e.receive_alerts({"alerts": [alert]})
        self.assertEqual(incs[0]["status"], "RESOLVED")

    def test_alert_handled_by_builtin_check_only_wakes_the_loop(self):
        e = self.engine()
        e.tick()
        e.receive_alerts({"alerts": [{"status": "firing", "labels": {
            "alertname": "SiteHttpDown", "namespace": "site-b", "handled_by": "controller-check"}}]})
        self.assertEqual(e.incidents, [])
        self.assertTrue(e.wake.is_set())


if __name__ == "__main__":
    unittest.main()
