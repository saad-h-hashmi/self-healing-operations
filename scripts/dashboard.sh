#!/usr/bin/env bash
# Open the Self-Healing Operations Dashboard.
# It listens on all interfaces so it can also be opened from the Windows host:
#   http://<VM IP>:8090   (e.g. http://192.168.30.128:8090)     Stop with Ctrl+C.
source "$(dirname "$0")/lib.sh"
PORT=${PORT:-8090}
# address of the interface that leads to the outside (not a Docker bridge)
ip=$(ip route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "src") print $(i + 1)}')
say "Dashboard: http://127.0.0.1:${PORT}   (from Windows: http://${ip}:${PORT})   Ctrl+C to stop"
exec kubectl -n "$NS" port-forward --address 0.0.0.0 svc/selfheal-controller "${PORT}:8080"
