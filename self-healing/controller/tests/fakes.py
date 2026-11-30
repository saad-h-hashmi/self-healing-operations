"""A fake Kubernetes cluster and clock for unit tests (no real cluster needed)."""
from __future__ import annotations

import copy
import itertools

from selfheal import k8s
from selfheal.config import Settings, Site, SmtpSettings

_names = itertools.count(1)


def manifest(ns: str, replicas: int = 2) -> list:
    return [
        {"apiVersion": "apps/v1", "kind": "Deployment",
         "metadata": {"name": "web", "namespace": ns}, "spec": {"replicas": replicas}},
        {"apiVersion": "v1", "kind": "Service", "metadata": {"name": "web", "namespace": ns}},
    ]


class FakeClock:
    def __init__(self, t: float = 1_800_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


class FakeCluster:
    """Models one namespace per site: a Deployment, its pods and a Service.

    `self.heals` controls whether the simulated Deployment controller creates missing pods
    (False simulates e.g. a ResourceQuota that blocks pod creation).
    """

    def __init__(self, namespaces):
        self.ns = {}
        self.calls = []
        self.http_broken = set()
        self.heals = True
        self.api_down = False
        self.forbidden = set()
        for name in namespaces:
            self.ns[name] = {"deployment": {"replicas": 2, "hash": "h1"}, "service": True, "pods": {}}
            self.reconcile(name)

    # --- simulation helpers ---------------------------------------------------------------
    def new_pod(self, ns, ready=True, waiting=""):
        name = f"web-h1-{next(_names):03d}"
        self.ns[ns]["pods"][name] = {"ready": ready, "waiting": waiting, "restarts": 0,
                                     "hash": self.ns[ns]["deployment"]["hash"]}
        return name

    def reconcile(self, ns):
        """What the real Deployment controller does: keep spec.replicas pods."""
        dep = self.ns[ns]["deployment"]
        if dep is None or not self.heals:
            return
        pods = self.ns[ns]["pods"]
        while len(pods) < dep["replicas"]:
            self.new_pod(ns)
        while len(pods) > dep["replicas"]:
            pods.pop(sorted(pods)[-1])

    def _check(self, op):
        if self.api_down:
            raise k8s.ApiError(0, "API server unreachable")
        if op in self.forbidden:
            raise k8s.ApiError(403, f"{op} is forbidden")
        self.calls.append(op)

    # --- KubeClient interface ---------------------------------------------------------------
    def get_namespace(self, ns):
        self._check("get")
        return {"metadata": {"name": ns}} if ns in self.ns else None

    def get_deployment(self, ns, name):
        self._check("get")
        dep = self.ns[ns]["deployment"]
        if dep is None:
            return None
        pods = self.ns[ns]["pods"].values()
        ready = sum(1 for p in pods if p["ready"] and not p["waiting"])
        status = {"availableReplicas": ready, "readyReplicas": ready}
        if not self.heals and len(self.ns[ns]["pods"]) < dep["replicas"]:
            status["conditions"] = [{"type": "ReplicaFailure", "status": "True",
                                     "message": 'pods "web-x" is forbidden: exceeded quota'}]
        return {"spec": {"replicas": dep["replicas"], "selector": {"matchLabels": {"app": "web"}}},
                "status": status}

    def list_pods(self, ns, selector):
        self._check("get")
        out = []
        for name, p in self.ns[ns]["pods"].items():
            cs = {"restartCount": p["restarts"], "state": {"waiting": {"reason": p["waiting"]}} if p["waiting"] else {}}
            out.append({"metadata": {"name": name, "labels": {"pod-template-hash": p["hash"]}},
                        "status": {"phase": "Running" if not p["waiting"] else "Pending",
                                   "conditions": [{"type": "Ready", "status": "True" if p["ready"] else "False"}],
                                   "containerStatuses": [cs]}})
        return out

    def get_service(self, ns, name):
        self._check("get")
        return {"metadata": {"name": name}} if self.ns[ns]["service"] else None

    def list_endpoint_slices(self, ns, service):
        self._check("get")
        if not self.ns[ns]["service"]:
            return []
        eps = [{"conditions": {"ready": True}} for p in self.ns[ns]["pods"].values()
               if p["ready"] and not p["waiting"]]
        return [{"endpoints": eps}]

    def scale_deployment(self, ns, name, replicas):
        self._check("scale")
        self.ns[ns]["deployment"]["replicas"] = replicas
        self.reconcile(ns)

    def restart_deployment(self, ns, name):
        self._check("restart")
        if self.heals:
            self.ns[ns]["pods"] = {}
            self.reconcile(ns)

    def delete_pod(self, ns, name):
        self._check("delete_pod")
        self.ns[ns]["pods"].pop(name, None)
        self.reconcile(ns)

    def apply(self, obj):
        self._check("apply")
        ns = obj["metadata"]["namespace"]
        if obj["kind"] == "Deployment":
            if self.ns[ns]["deployment"] is None:
                self.ns[ns]["deployment"] = {"replicas": obj["spec"]["replicas"], "hash": "h1"}
            self.ns[ns]["deployment"]["replicas"] = obj["spec"]["replicas"]
            self.reconcile(ns)
        elif obj["kind"] == "Service":
            self.ns[ns]["service"] = True


class FakeNotifier:
    def __init__(self):
        self.sent = []
        self.stats = {"sent": 0, "failed": 0, "suppressed": 0, "skipped": 0}
        self.status = "configured"

    def notify(self, kind, inc, health, force=False):
        self.sent.append((kind, inc["id"], inc["site"], inc["type"], copy.deepcopy(inc["status"])))
        return "queued"

    def kinds(self, site=None):
        return [k for k, _, s, _, _ in self.sent if site is None or s == site]


def settings(tmp_path: str, sites=("site-a", "site-b", "site-c"), **overrides) -> Settings:
    site_objs = []
    for name in sites:
        site_objs.append(Site(name=name, namespace=name, desired_replicas=2,
                              managed_by="terraform" if name == "site-c" else "ansible",
                              manifest=[] if name == "site-c" else manifest(name)))
    s = Settings(sites=site_objs, state_file=f"{tmp_path}/incidents.json", smtp=SmtpSettings())
    s.failure_threshold = 2
    s.unavailable_threshold = 3
    s.verify_timeout = 30
    s.action_cooldown = 10
    for key, value in overrides.items():
        setattr(s, key, value)
    return s
