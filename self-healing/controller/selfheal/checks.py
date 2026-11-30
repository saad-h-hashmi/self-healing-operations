"""Failure detection: observe a site, then classify what (if anything) is wrong with it.

`observe()` collects facts from the Kubernetes API and an HTTP request to the site.
`classify()` turns those facts into a list of Problems. Only the ROOT CAUSE is reported:
for example, when a deployment is scaled to 0 the site is also unreachable, but the
problem reported (and repaired) is "scaled down", not "unreachable".
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .k8s import ApiError, http_check

# --- failure types ---------------------------------------------------------------------
NAMESPACE_MISSING = "NAMESPACE_MISSING"
DEPLOYMENT_MISSING = "DEPLOYMENT_MISSING"
SERVICE_MISSING = "SERVICE_MISSING"
REPLICAS_SCALED_DOWN = "REPLICAS_SCALED_DOWN"
IMAGE_PULL_FAILURE = "IMAGE_PULL_FAILURE"
POD_CRASHLOOP = "POD_CRASHLOOP"
POD_NOT_READY = "POD_NOT_READY"
REPLICAS_UNAVAILABLE = "REPLICAS_UNAVAILABLE"
SERVICE_NO_ENDPOINTS = "SERVICE_NO_ENDPOINTS"
SITE_UNREACHABLE = "SITE_UNREACHABLE"
CONTAINER_RESTARTED = "CONTAINER_RESTARTED"   # repaired by Kubernetes itself (liveness / crash)
POD_REPLACED = "POD_REPLACED"                 # repaired by Kubernetes itself (Deployment controller)
API_UNREACHABLE = "API_UNREACHABLE"
PROMETHEUS_ALERT = "PROMETHEUS_ALERT"         # alert from Prometheus with no matching built-in check

# Human readable descriptions and severities
INFO = {
    NAMESPACE_MISSING: ("critical", "The site's namespace does not exist"),
    DEPLOYMENT_MISSING: ("critical", "The web Deployment of the site was deleted"),
    SERVICE_MISSING: ("critical", "The site's Service was deleted, so the site cannot be reached"),
    REPLICAS_SCALED_DOWN: ("warning", "The Deployment runs fewer replicas than the declared desired number"),
    IMAGE_PULL_FAILURE: ("critical", "A pod cannot pull its container image"),
    POD_CRASHLOOP: ("critical", "A container keeps crashing (CrashLoopBackOff)"),
    POD_NOT_READY: ("warning", "A pod is running but fails its readiness health check"),
    REPLICAS_UNAVAILABLE: ("warning", "Fewer replicas are available than desired"),
    SERVICE_NO_ENDPOINTS: ("critical", "The Service has no healthy endpoints"),
    SITE_UNREACHABLE: ("critical", "The site does not answer HTTP requests"),
    CONTAINER_RESTARTED: ("warning", "A container crashed or failed its liveness check and was restarted"),
    POD_REPLACED: ("warning", "A pod was terminated unexpectedly and replaced"),
    API_UNREACHABLE: ("critical", "The Kubernetes API could not be reached to check the site"),
    PROMETHEUS_ALERT: ("warning", "Prometheus raised an alert"),
}

# Failures that Kubernetes has already repaired by itself: we only verify and report.
AUTO_HEALED = {CONTAINER_RESTARTED, POD_REPLACED}
# Failures that should open an incident on the first observation (no confirmation needed).
IMMEDIATE = {CONTAINER_RESTARTED, POD_REPLACED}

WAITING_CRASH = {"CrashLoopBackOff", "RunContainerError", "CreateContainerError"}
WAITING_IMAGE = {"ImagePullBackOff", "ErrImagePull", "InvalidImageName"}


@dataclass
class PodInfo:
    name: str
    phase: str
    ready: bool
    restarts: int
    waiting_reason: str = ""
    template_hash: str = ""
    terminating: bool = False


@dataclass
class Observation:
    site: str
    ok_api: bool = True
    api_error: str = ""
    namespace_exists: bool = True
    deployment_exists: bool = True
    spec_replicas: int = 0
    available_replicas: int = 0
    ready_replicas: int = 0
    replica_failure: str = ""        # e.g. "exceeded quota" from the Deployment conditions
    pods: list = field(default_factory=list)
    service_exists: bool = True
    ready_endpoints: int = 0
    http_ok: bool = False
    http_status: int = 0
    http_error: str = ""


@dataclass
class Problem:
    type: str
    severity: str
    description: str
    component: str
    details: str = ""


def _pod_info(pod: dict) -> PodInfo:
    status = pod.get("status", {})
    meta = pod.get("metadata", {})
    statuses = status.get("containerStatuses", []) or []
    waiting = ""
    for cs in statuses:
        reason = (cs.get("state", {}).get("waiting") or {}).get("reason", "")
        if reason:
            waiting = reason
    ready = any(c.get("type") == "Ready" and c.get("status") == "True"
                for c in status.get("conditions", []) or [])
    return PodInfo(
        name=meta.get("name", "?"),
        phase=status.get("phase", "Unknown"),
        ready=ready,
        restarts=sum(int(cs.get("restartCount", 0)) for cs in statuses),
        waiting_reason=waiting,
        template_hash=meta.get("labels", {}).get("pod-template-hash", ""),
        terminating=bool(meta.get("deletionTimestamp")),
    )


def observe(client, site, http_timeout: float = 3.0) -> Observation:
    obs = Observation(site=site.name)
    try:
        if client.get_namespace(site.namespace) is None:
            obs.namespace_exists = False
            obs.deployment_exists = obs.service_exists = False
            return obs
        dep = client.get_deployment(site.namespace, site.deployment)
        if dep is None:
            obs.deployment_exists = False
        else:
            obs.spec_replicas = int(dep.get("spec", {}).get("replicas", 0) or 0)
            st = dep.get("status", {})
            obs.available_replicas = int(st.get("availableReplicas", 0) or 0)
            obs.ready_replicas = int(st.get("readyReplicas", 0) or 0)
            for cond in st.get("conditions", []) or []:
                if cond.get("type") == "ReplicaFailure" and cond.get("status") == "True":
                    obs.replica_failure = cond.get("message", cond.get("reason", ""))
            selector = dep.get("spec", {}).get("selector", {}).get("matchLabels", {}) or {"app": "web"}
            obs.pods = [_pod_info(p) for p in client.list_pods(site.namespace, selector)]
        svc = client.get_service(site.namespace, site.service)
        if svc is None:
            obs.service_exists = False
        else:
            for sl in client.list_endpoint_slices(site.namespace, site.service):
                for ep in sl.get("endpoints", []) or []:
                    if (ep.get("conditions") or {}).get("ready"):
                        obs.ready_endpoints += 1
    except ApiError as exc:
        obs.ok_api = False
        obs.api_error = str(exc)
        return obs
    obs.http_ok, obs.http_status, obs.http_error = http_check(site.url, http_timeout)
    return obs


def classify(site, obs: Observation, prev: Observation | None = None,
             ignore_pods: set | None = None) -> list:
    """Return the root-cause problems for this observation (empty list = healthy)."""
    ignore_pods = ignore_pods or set()
    comp_dep = f"Deployment {site.namespace}/{site.deployment}"
    comp_svc = f"Service {site.namespace}/{site.service}"

    def p(kind, component, details=""):
        sev, desc = INFO[kind]
        return Problem(kind, sev, desc, component, details)

    if not obs.ok_api:
        return [p(API_UNREACHABLE, "Kubernetes API", obs.api_error)]
    if not obs.namespace_exists:
        return [p(NAMESPACE_MISSING, f"Namespace {site.namespace}")]

    problems: list[Problem] = []
    if not obs.deployment_exists:
        problems.append(p(DEPLOYMENT_MISSING, comp_dep))
    if not obs.service_exists:
        problems.append(p(SERVICE_MISSING, comp_svc))
    if obs.deployment_exists and obs.spec_replicas < site.desired_replicas:
        problems.append(p(REPLICAS_SCALED_DOWN, comp_dep,
                          f"spec.replicas={obs.spec_replicas}, desired={site.desired_replicas}"))

    live = [pod for pod in obs.pods if not pod.terminating]
    image = [pod for pod in live if pod.waiting_reason in WAITING_IMAGE]
    crash = [pod for pod in live if pod.waiting_reason in WAITING_CRASH]
    not_ready = [pod for pod in live if pod.phase == "Running" and not pod.ready
                 and pod not in crash and pod.name not in ignore_pods]
    if image:
        problems.append(p(IMAGE_PULL_FAILURE, comp_dep, ", ".join(
            f"{x.name}: {x.waiting_reason}" for x in image)))
    if crash:
        problems.append(p(POD_CRASHLOOP, comp_dep, ", ".join(
            f"{x.name}: {x.waiting_reason} (restarts={x.restarts})" for x in crash)))
    if not_ready and not image and not crash:
        problems.append(p(POD_NOT_READY, comp_dep, ", ".join(
            f"{x.name} is Running but not Ready" for x in not_ready)))

    primary = bool(problems)
    if (obs.deployment_exists and not primary
            and obs.available_replicas < min(obs.spec_replicas, site.desired_replicas)):
        detail = f"available={obs.available_replicas}, desired={site.desired_replicas}"
        if obs.replica_failure:
            detail += f"; Kubernetes reports: {obs.replica_failure}"
        problems.append(p(REPLICAS_UNAVAILABLE, comp_dep, detail))

    # Secondary symptoms: only reported when nothing above explains them.
    if not problems:
        if obs.ready_endpoints == 0 and obs.ready_replicas > 0:
            problems.append(p(SERVICE_NO_ENDPOINTS, comp_svc,
                              f"{obs.ready_replicas} ready pod(s) but 0 ready endpoints (selector mismatch?)"))
        elif not obs.http_ok:
            problems.append(p(SITE_UNREACHABLE, comp_svc,
                              f"GET {site.url} -> {obs.http_error or obs.http_status}"))

    # Failures Kubernetes repaired on its own since the previous check.
    if prev is not None and prev.ok_api and not crash:
        before = {pod.name: pod for pod in prev.pods}
        restarted = [f"{pod.name}: restarts {before[pod.name].restarts} -> {pod.restarts}"
                     for pod in live if pod.name in before and pod.restarts > before[pod.name].restarts]
        if restarted:
            problems.append(p(CONTAINER_RESTARTED, comp_dep, "; ".join(restarted)))
        # A pod vanished and a NEW pod of the SAME version (pod-template-hash) appeared:
        # the Deployment controller replaced a killed pod. (A rollout creates pods of a new
        # version and a scale-down creates none, so neither is reported.)
        now_names = {pod.name for pod in obs.pods}
        new_pods = [pod for pod in live if pod.name not in before]
        new_hashes = {pod.template_hash for pod in new_pods}
        gone = [pod for pod in prev.pods if pod.name not in now_names and pod.name not in ignore_pods
                and pod.template_hash in new_hashes]
        if gone and obs.spec_replicas >= prev.spec_replicas:
            problems.append(p(POD_REPLACED, comp_dep,
                              f"terminated: {', '.join(x.name for x in gone)}; "
                              f"replacement: {', '.join(x.name for x in new_pods)}"))
    return problems


def is_healthy(site, obs: Observation) -> bool:
    """Strict health used to VERIFY recovery: everything as declared and the site answers."""
    return (obs.ok_api and obs.namespace_exists and obs.deployment_exists and obs.service_exists
            and obs.spec_replicas >= site.desired_replicas
            and obs.available_replicas >= site.desired_replicas
            and obs.ready_endpoints > 0 and obs.http_ok
            and not any(pod.waiting_reason for pod in obs.pods if not pod.terminating))
