#!/usr/bin/env bash
# Send one test email through the controller's SMTP settings (from .env) to check delivery.
source "$(dirname "$0")/lib.sh"
say "Sending a test email from the self-healing controller"
kubectl -n "$NS" exec deploy/selfheal-controller -- python -m selfheal send-test-email
c_ok "Sent. Check the inbox (and the spam folder) of ALERT_EMAIL_TO."
