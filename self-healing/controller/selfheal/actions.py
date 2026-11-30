"""The ALLOWLIST of recovery actions, and which actions are tried for which failure.

These four functions are the only changes the controller can make to the cluster.
Kubernetes RBAC (rbac.yaml) enforces the same limits: even if this code had a bug, the
controller could not delete Deployments, Services, volumes, namespaces or data.
"""
from __future__ import annotations

from . import checks as c

# Recovery plan per failure type: the actions are tried in this order, one per attempt.
# An empty plan means "cannot be repaired automatically: notify the administrator".
PLANS = {
    c.DEPLOYMENT_MISSING: ["reapply_manifest"],
    c.SERVICE_MISSING: ["reapply_manifest"],
    c.REPLICAS_SCALED_DOWN: ["scale_to_desired", "reapply_manifest"],
    c.IMAGE_PULL_FAILURE: ["reapply_manifest", "rollout_restart"],
    c.POD_CRASHLOOP: ["delete_unhealthy_pods", "rollout_restart", "reapply_manifest"],
    c.POD_NOT_READY: ["delete_unhealthy_pods", "rollout_restart", "reapply_manifest"],
    c.REPLICAS_UNAVAILABLE: ["delete_unhealthy_pods", "rollout_restart", "reapply_manifest"],
    c.SERVICE_NO_ENDPOINTS: ["reapply_manifest", "rollout_restart"],
    c.SITE_UNREACHABLE: ["reapply_manifest", "rollout_restart"],
    c.NAMESPACE_MISSING: [],      # creating namespaces is deliberately NOT allowed
    c.API_UNREACHABLE: [],        # nothing safe to do from inside the cluster
    c.PROMETHEUS_ALERT: [],       # notification only
}

DESCRIPTIONS = {
    "scale_to_desired": "Scale the Deployment back to its desired replica count",
    "delete_unhealthy_pods": "Delete the unhealthy pod(s) so the Deployment creates fresh ones",
    "rollout_restart": "Rolling restart of the Deployment (new pods, zero downtime)",
    "reapply_manifest": "Re-apply the declared Deployment and Service from the project manifests",
}


class ActionError(Exception):
    pass


def plan_for(problem_type: str, site, allowed: list) -> list:
    """Actions to try for this failure on this site, filtered by the allowlist."""
    plan = [a for a in PLANS.get(problem_type, []) if a in allowed]
    if not site.manifest:   # e.g. site-c is managed by Terraform: no manifest to re-apply
        plan = [a for a in plan if a != "reapply_manifest"]
    return plan


def applicable(action: str, site, obs) -> tuple[bool, str]:
    """Can this action do anything useful right now? Inapplicable actions are skipped
    (they do not use up one of the limited recovery attempts)."""
    if action in ("scale_to_desired", "rollout_restart") and not obs.deployment_exists:
        return False, "the Deployment does not exist"
    if action == "delete_unhealthy_pods" and not [
            p for p in obs.pods if not p.terminating and (p.waiting_reason or not p.ready)]:
        return False, "there are no unhealthy pods"
    if action == "reapply_manifest" and not site.manifest:
        return False, "no manifest is available for this site"
    return True, ""


def execute(action: str, client, site, obs, dry_run: bool = False) -> tuple[str, set]:
    """Run one allowlisted action. Returns (message, names of pods the action deleted)."""
    if action not in DESCRIPTIONS:
        raise ActionError(f"action {action!r} is not in the allowlist")
    if dry_run:
        return f"DRY RUN: would {DESCRIPTIONS[action].lower()}", set()

    ns, dep = site.namespace, site.deployment
    if action == "scale_to_desired":
        client.scale_deployment(ns, dep, site.desired_replicas)
        return f"scaled {ns}/{dep} from {obs.spec_replicas} to {site.desired_replicas} replicas", set()

    if action == "delete_unhealthy_pods":
        bad = [p for p in obs.pods if not p.terminating and (p.waiting_reason or not p.ready)]
        if not bad:
            raise ActionError("no unhealthy pods to delete")
        # Only unhealthy pods are deleted; healthy pods are never touched.
        for pod in bad:
            client.delete_pod(ns, pod.name)
        return f"deleted unhealthy pod(s): {', '.join(p.name for p in bad)}", {p.name for p in bad}

    if action == "rollout_restart":
        if not obs.deployment_exists:
            raise ActionError("deployment does not exist")
        client.restart_deployment(ns, dep)
        return f"rolling restart of {ns}/{dep} started", set()

    if action == "reapply_manifest":
        if not site.manifest:
            raise ActionError("no manifest available for this site")
        applied = []
        for obj in site.manifest:
            if obj.get("kind") not in ("Deployment", "Service"):
                continue
            client.apply(obj)
            applied.append(f"{obj['kind']}/{obj['metadata']['name']}")
        return f"re-applied {', '.join(applied)} in {ns} from the declared manifest", set()

    raise ActionError(f"unhandled action {action!r}")
