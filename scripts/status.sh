#!/usr/bin/env bash
# One-screen status of the sites and the self-healing controller.
#   scripts/status.sh            sites + open incidents
#   scripts/status.sh incidents  incident history (latest 15)
source "$(dirname "$0")/lib.sh"
api_start
if [[ ${1:-} == incidents ]]; then
  api /api/incidents | jq -r '.[:15][]
    | (if .auto_healed then "Kubernetes (automatic)"
       elif (.attempts | length) > 0 then ([.attempts[] | "\(.action)=\(.result)"] | join(", "))
       else "none" end) as $actions
    | "\(.id)  \(.site)  \(.type)  \(.status)  \(.recovery_seconds // "-")s  actions: \($actions)"'
  exit 0
fi
api /api/status | jq -r '
  "Overall: \(.overall)    email: \(.email)    last check: \(.last_update | strftime("%H:%M:%S")) UTC",
  "",
  (.sites[] | "  \(.name)  \(.status)  replicas \(.available_replicas)/\(.desired_replicas)  HTTP \(.http_status)  \(if .problems|length>0 then "problems: " + ([.problems[].type]|join(",")) else "" end)"),
  "",
  "Open incidents: \(.open_incidents | length)",
  (.open_incidents[] | "  \(.id) \(.site) \(.type) \(.status)"),
  "Totals: \(.totals)"'
