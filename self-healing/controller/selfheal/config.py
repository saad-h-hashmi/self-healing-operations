"""Configuration: read from environment variables and a JSON sites file, then validated.

Secrets (the SMTP password) are only ever read from the environment, which Kubernetes
fills from a Secret created from the git-ignored .env file. They are never logged.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field


class ConfigError(Exception):
    """Raised when the configuration is invalid. The message lists every problem found."""


@dataclass
class Site:
    name: str                       # e.g. "site-a"
    namespace: str                  # Kubernetes namespace
    deployment: str = "web"
    service: str = "web"
    desired_replicas: int = 2
    url: str = ""                   # health-check URL, default http://<service>.<namespace>.svc.cluster.local/
    managed_by: str = "ansible"     # "ansible" or "terraform" (informational, shown on the dashboard)
    manifest: list = field(default_factory=list)  # desired Deployment/Service objects (JSON) for re-apply

    def __post_init__(self) -> None:
        if not self.url:
            self.url = f"http://{self.service}.{self.namespace}.svc.cluster.local/"


@dataclass
class SmtpSettings:
    host: str = ""
    port: int = 587
    username: str = ""
    password: str = ""
    sender: str = ""
    recipients: list = field(default_factory=list)
    use_tls: bool = True            # STARTTLS (port 587)
    use_ssl: bool = False           # implicit TLS (port 465)
    timeout: int = 20

    @property
    def configured(self) -> bool:
        return bool(self.host and self.sender and self.recipients)

    def __repr__(self) -> str:      # never print the password
        return (f"SmtpSettings(host={self.host!r}, port={self.port}, username={self.username!r}, "
                f"password={'***' if self.password else ''!r}, sender={self.sender!r}, "
                f"recipients={self.recipients!r}, use_tls={self.use_tls}, use_ssl={self.use_ssl})")


@dataclass
class Settings:
    project_name: str = "SNA Multi-Site Platform: Self-Healing Operations"
    poll_interval: int = 10          # seconds between health checks
    fast_poll_interval: int = 3      # used while an incident is being recovered
    failure_threshold: int = 2       # consecutive failed checks before an incident is opened
    unavailable_threshold: int = 4   # same, for "replicas unavailable" (pods may just be starting)
    max_attempts: int = 3            # recovery attempts per incident
    action_cooldown: int = 15        # seconds to wait between two recovery attempts
    verify_timeout: int = 60         # seconds an action has to make the site healthy
    max_actions_per_hour: int = 12   # per site: circuit breaker against recovery loops
    flap_limit: int = 4              # same failure this many times ...
    flap_window: int = 1800          # ... within this many seconds = flapping, stop auto-recovery
    email_cooldown: int = 300        # same email (site, failure, type) not repeated within this time
    history_limit: int = 200         # incidents kept in the history file
    http_timeout: float = 3.0
    allowed_actions: list = field(default_factory=lambda: [
        "scale_to_desired", "delete_unhealthy_pods", "rollout_restart", "reapply_manifest"])
    notify_types: list = field(default_factory=lambda: [
        "failure_detected", "recovery_initiated", "recovery_successful",
        "recovery_failed", "manual_intervention", "restored"])
    dry_run: bool = False            # True: decide and log actions, but do not execute them
    state_file: str = "/data/incidents.json"
    listen_port: int = 8080
    sites: list = field(default_factory=list)
    smtp: SmtpSettings = field(default_factory=SmtpSettings)


KNOWN_ACTIONS = {"scale_to_desired", "delete_unhealthy_pods", "rollout_restart", "reapply_manifest"}
KNOWN_NOTIFY_TYPES = {"failure_detected", "recovery_initiated", "recovery_successful",
                      "recovery_failed", "manual_intervention", "restored"}


def _bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _list(value: str) -> list:
    return [v.strip() for v in value.replace(";", ",").split(",") if v.strip()]


def load_sites(path: str) -> list:
    with open(path, encoding="utf-8") as fh:
        raw = json.load(fh)
    return [Site(**item) for item in raw]


def from_env(env: dict | None = None) -> Settings:
    """Build Settings from environment variables. Raises ConfigError listing all problems."""
    env = dict(os.environ if env is None else env)
    s = Settings()
    errors: list[str] = []

    ints = {
        "POLL_INTERVAL": "poll_interval", "FAST_POLL_INTERVAL": "fast_poll_interval",
        "FAILURE_THRESHOLD": "failure_threshold", "UNAVAILABLE_THRESHOLD": "unavailable_threshold",
        "MAX_RECOVERY_ATTEMPTS": "max_attempts", "RECOVERY_COOLDOWN": "action_cooldown",
        "RECOVERY_TIMEOUT": "verify_timeout", "MAX_ACTIONS_PER_HOUR": "max_actions_per_hour",
        "FLAP_LIMIT": "flap_limit", "FLAP_WINDOW": "flap_window",
        "EMAIL_COOLDOWN": "email_cooldown", "HISTORY_LIMIT": "history_limit", "LISTEN_PORT": "listen_port",
    }
    for key, attr in ints.items():
        if env.get(key, "").strip():
            try:
                value = int(env[key])
                if value < (0 if key == "EMAIL_COOLDOWN" else 1):
                    raise ValueError
                setattr(s, attr, value)
            except ValueError:
                errors.append(f"{key} must be a positive integer (got {env[key]!r})")

    if env.get("PROJECT_NAME"):
        s.project_name = env["PROJECT_NAME"]
    if env.get("STATE_FILE"):
        s.state_file = env["STATE_FILE"]
    s.dry_run = _bool(env.get("DRY_RUN", "false"))

    if env.get("ALLOWED_ACTIONS", "").strip():
        actions = _list(env["ALLOWED_ACTIONS"])
        unknown = set(actions) - KNOWN_ACTIONS
        if unknown:
            errors.append(f"ALLOWED_ACTIONS contains unknown actions: {sorted(unknown)} "
                          f"(allowed: {sorted(KNOWN_ACTIONS)})")
        s.allowed_actions = [a for a in actions if a in KNOWN_ACTIONS]
    if env.get("NOTIFY_TYPES", "").strip():
        types = _list(env["NOTIFY_TYPES"])
        unknown = set(types) - KNOWN_NOTIFY_TYPES
        if unknown:
            errors.append(f"NOTIFY_TYPES contains unknown types: {sorted(unknown)}")
        s.notify_types = [t for t in types if t in KNOWN_NOTIFY_TYPES]

    # --- SMTP -------------------------------------------------------------------------
    smtp = s.smtp
    smtp.host = env.get("SMTP_HOST", "").strip()
    smtp.username = env.get("SMTP_USERNAME", "").strip()
    smtp.password = env.get("SMTP_PASSWORD", "")
    smtp.sender = env.get("ALERT_EMAIL_FROM", "").strip() or smtp.username
    smtp.recipients = _list(env.get("ALERT_EMAIL_TO", ""))
    smtp.use_tls = _bool(env.get("SMTP_USE_TLS", "true"))
    smtp.use_ssl = _bool(env.get("SMTP_USE_SSL", "false"))
    if env.get("SMTP_PORT", "").strip():
        try:
            smtp.port = int(env["SMTP_PORT"])
        except ValueError:
            errors.append(f"SMTP_PORT must be a number (got {env['SMTP_PORT']!r})")
    if smtp.host and not smtp.recipients:
        errors.append("SMTP_HOST is set but ALERT_EMAIL_TO is empty")
    if smtp.host and not smtp.sender:
        errors.append("SMTP_HOST is set but neither ALERT_EMAIL_FROM nor SMTP_USERNAME is set")
    if smtp.username and not smtp.password:
        errors.append("SMTP_USERNAME is set but SMTP_PASSWORD is empty")
    if smtp.use_tls and smtp.use_ssl:
        errors.append("SMTP_USE_TLS and SMTP_USE_SSL cannot both be true")
    for addr in smtp.recipients + ([smtp.sender] if smtp.sender else []):
        if "@" not in addr:
            errors.append(f"not an email address: {addr!r}")

    # --- Sites ------------------------------------------------------------------------
    sites_file = env.get("SITES_FILE", "/config/sites.json")
    try:
        s.sites = load_sites(sites_file)
    except FileNotFoundError:
        errors.append(f"sites file not found: {sites_file}")
    except (json.JSONDecodeError, TypeError) as exc:
        errors.append(f"sites file {sites_file} is invalid: {exc}")
    if not errors and not s.sites:
        errors.append("no sites configured")
    names = [site.name for site in s.sites]
    if len(names) != len(set(names)):
        errors.append("duplicate site names in sites file")

    if errors:
        raise ConfigError("invalid configuration:\n  - " + "\n  - ".join(errors))
    return s
