"""A very small Kubernetes API client (standard library only).

Inside the cluster it authenticates with the pod's ServiceAccount token. That account is
bound to a Role with only the permissions the allowlisted recovery actions need (see
self-healing/kubernetes/rbac.yaml). Outside the cluster (development), set K8S_API_URL to
a `kubectl proxy` address.
"""
from __future__ import annotations

import json
import os
import ssl
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

SA_DIR = "/var/run/secrets/kubernetes.io/serviceaccount"
FIELD_MANAGER = "selfheal-controller"


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


class KubeClient:
    def __init__(self, base_url: str | None = None, timeout: float = 10.0):
        self.timeout = timeout
        self.token = None
        self.ssl_ctx = None
        if base_url:
            self.base = base_url.rstrip("/")
        else:
            host = os.environ.get("KUBERNETES_SERVICE_HOST")
            port = os.environ.get("KUBERNETES_SERVICE_PORT", "443")
            if not host:
                raise RuntimeError("not running in a cluster: set K8S_API_URL (e.g. http://127.0.0.1:8001)")
            self.base = f"https://{host}:{port}"
            with open(f"{SA_DIR}/token", encoding="utf-8") as fh:
                self.token = fh.read().strip()
            self.ssl_ctx = ssl.create_default_context(cafile=f"{SA_DIR}/ca.crt")

    # --- low level ----------------------------------------------------------------------
    def request(self, method: str, path: str, body=None, content_type: str = "application/json"):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method)
        req.add_header("Accept", "application/json")
        if data is not None:
            req.add_header("Content-Type", content_type)
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=self.ssl_ctx) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            try:
                message = json.loads(exc.read()).get("message", exc.reason)
            except Exception:  # noqa: BLE001 - body is not JSON
                message = str(exc.reason)
            raise ApiError(exc.code, message) from None
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ApiError(0, f"API server unreachable: {exc}") from None

    def get_or_none(self, path: str):
        try:
            return self.request("GET", path)
        except ApiError as exc:
            if exc.status == 404:
                return None
            raise

    # --- reads --------------------------------------------------------------------------
    def get_namespace(self, ns):
        return self.get_or_none(f"/api/v1/namespaces/{ns}")

    def get_deployment(self, ns, name):
        return self.get_or_none(f"/apis/apps/v1/namespaces/{ns}/deployments/{name}")

    def get_service(self, ns, name):
        return self.get_or_none(f"/api/v1/namespaces/{ns}/services/{name}")

    def list_pods(self, ns, selector: dict):
        sel = urllib.parse.quote(",".join(f"{k}={v}" for k, v in selector.items()))
        return self.request("GET", f"/api/v1/namespaces/{ns}/pods?labelSelector={sel}").get("items", [])

    def list_endpoint_slices(self, ns, service):
        sel = urllib.parse.quote(f"kubernetes.io/service-name={service}")
        return self.request("GET", f"/apis/discovery.k8s.io/v1/namespaces/{ns}/endpointslices"
                                   f"?labelSelector={sel}").get("items", [])

    # --- writes (used only by the allowlisted actions in actions.py) ---------------------
    def scale_deployment(self, ns, name, replicas: int):
        return self.request("PATCH", f"/apis/apps/v1/namespaces/{ns}/deployments/{name}/scale",
                            {"spec": {"replicas": replicas}}, "application/merge-patch+json")

    def restart_deployment(self, ns, name):
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        body = {"spec": {"template": {"metadata": {"annotations": {
            "kubectl.kubernetes.io/restartedAt": stamp}}}}}
        return self.request("PATCH", f"/apis/apps/v1/namespaces/{ns}/deployments/{name}",
                            body, "application/strategic-merge-patch+json")

    def delete_pod(self, ns, name):
        return self.request("DELETE", f"/api/v1/namespaces/{ns}/pods/{name}")

    def apply(self, obj: dict):
        """Server-side apply of one Deployment or Service (creates it if missing)."""
        kind = obj.get("kind")
        ns = obj["metadata"]["namespace"]
        name = obj["metadata"]["name"]
        if kind == "Deployment":
            path = f"/apis/apps/v1/namespaces/{ns}/deployments/{name}"
        elif kind == "Service":
            path = f"/api/v1/namespaces/{ns}/services/{name}"
        else:
            raise ValueError(f"re-apply of kind {kind!r} is not allowed")
        query = urllib.parse.urlencode({"fieldManager": FIELD_MANAGER, "force": "true"})
        return self.request("PATCH", f"{path}?{query}", obj, "application/apply-patch+yaml")


def http_check(url: str, timeout: float) -> tuple[bool, int, str]:
    """Return (ok, status_code, error). ok means HTTP 2xx/3xx."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=timeout) as resp:
            return 200 <= resp.status < 400, resp.status, ""
    except urllib.error.HTTPError as exc:
        return False, exc.code, f"HTTP {exc.code}"
    except Exception as exc:  # noqa: BLE001 - any network error means "unreachable"
        return False, 0, str(getattr(exc, "reason", exc))
