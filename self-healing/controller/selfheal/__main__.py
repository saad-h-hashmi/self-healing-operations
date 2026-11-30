"""Command line entry point.

    python -m selfheal run               start the controller (default)
    python -m selfheal check-config      validate the configuration and print it (password masked)
    python -m selfheal check-once        run one health check of every site and print the result
    python -m selfheal send-test-email   send one test email now, to verify SMTP delivery
"""
from __future__ import annotations

import json
import logging
import os
import signal
import sys
import threading
import time

from . import __version__
from . import checks
from .config import ConfigError, from_env
from .engine import Engine
from .k8s import KubeClient
from .notifier import Notifier, render
from .server import make_server

STD_ATTRS = set(vars(logging.makeLogRecord({}))) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    """One JSON object per log line: easy to read with `kubectl logs` and to search."""

    def format(self, record):
        entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(record.created)),
                 "level": record.levelname, "logger": record.name, "msg": record.getMessage()}
        entry.update({k: v for k, v in vars(record).items() if k not in STD_ATTRS})
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def setup_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO").upper(), handlers=[handler])


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    command = argv[0] if argv else "run"
    setup_logging()
    log = logging.getLogger("selfheal")
    try:
        settings = from_env()
    except ConfigError as exc:
        log.error(str(exc))
        return 2

    if command == "check-config":
        print(f"selfheal {__version__}")
        print(f"sites: {[s.name for s in settings.sites]}")
        print(f"smtp: {settings.smtp!r}")
        print(f"allowed actions: {settings.allowed_actions}")
        print(f"poll={settings.poll_interval}s threshold={settings.failure_threshold} "
              f"attempts={settings.max_attempts} timeout={settings.verify_timeout}s "
              f"cooldown={settings.action_cooldown}s email_cooldown={settings.email_cooldown}s")
        return 0

    client = KubeClient(os.environ.get("K8S_API_URL") or None)

    if command == "check-once":
        for site in settings.sites:
            obs = checks.observe(client, site, settings.http_timeout)
            problems = checks.classify(site, obs)
            print(json.dumps({"site": site.name, "healthy": checks.is_healthy(site, obs),
                              "problems": [p.__dict__ for p in problems],
                              "available": obs.available_replicas, "http": obs.http_status}))
        return 0

    notifier = Notifier(settings)

    if command == "send-test-email":
        if not settings.smtp.configured:
            log.error("SMTP is not configured: set SMTP_HOST, ALERT_EMAIL_FROM and ALERT_EMAIL_TO in .env")
            return 2
        now = time.time()
        test = {"id": time.strftime("TEST-%Y%m%d-%H%M%S"), "site": "test", "namespace": "-",
                "component": "email delivery test", "type": "EMAIL_TEST", "severity": "info",
                "description": "Controlled test notification (no real failure)",
                "details": "sent with: python -m selfheal send-test-email", "source": "administrator",
                "status": "TEST", "detected_at": now, "updated_at": now, "attempts": [], "timeline": []}
        subject, text, html_body = render(settings.project_name, "failure_detected", test, "test")
        subject = subject.replace("FAILURE DETECTED", "TEST EMAIL")
        try:
            notifier.send_now(subject, text, html_body)
        except Exception as exc:  # noqa: BLE001 - show the SMTP error to the administrator
            log.error("test email FAILED", extra={"error": str(exc)})
            return 1
        log.info("test email sent", extra={"to": settings.smtp.recipients, "subject": subject})
        return 0

    if command != "run":
        print(__doc__)
        return 2

    engine = Engine(settings, client, notifier)
    server = make_server(engine, settings.listen_port)
    threading.Thread(target=server.serve_forever, name="http", daemon=True).start()
    stop = threading.Event()

    def shutdown(signum, _frame):
        log.info("shutting down", extra={"signal": signum})
        stop.set()
        engine.wake.set()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    log.info("controller started", extra={"version": __version__, "port": settings.listen_port,
                                          "smtp": repr(settings.smtp)})
    engine.run_forever(stop)
    server.shutdown()
    engine.save()
    return 0


if __name__ == "__main__":
    sys.exit(main())
