# Shared helpers for the scripts and tests (source this file).
# KUBECONFIG defaults to the lab cluster of the previous project; override it if needed.
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export KUBECONFIG="${KUBECONFIG:-$HOME/multi-site-ha-platform/build/kubeconfig}"
NS=self-healing
API_PORT="${API_PORT:-18090}"
SITES=(site-a site-b site-c)

c_ok()   { printf '\033[32m%s\033[0m\n' "$*"; }
c_warn() { printf '\033[33m%s\033[0m\n' "$*"; }
c_err()  { printf '\033[31m%s\033[0m\n' "$*" >&2; }
say()    { printf '\033[1m[%s] %s\033[0m\n' "$(date +%T)" "$*"; }

# Open a port-forward to the controller API (closed automatically when the script exits).
api_start() {
  if curl -sf -m2 "http://127.0.0.1:${API_PORT}/healthz" >/dev/null 2>&1; then return; fi
  kubectl -n "$NS" port-forward svc/selfheal-controller "${API_PORT}:8080" >/dev/null 2>&1 &
  API_PF=$!
  trap 'kill ${API_PF:-} 2>/dev/null || true' EXIT
  for _ in $(seq 1 30); do
    curl -sf -m2 "http://127.0.0.1:${API_PORT}/healthz" >/dev/null 2>&1 && return
    sleep 0.5
  done
  c_err "cannot reach the self-healing controller (is it deployed? make deploy)"; exit 1
}
api() { curl -sf -m10 "http://127.0.0.1:${API_PORT}$1"; }

# Highest incident sequence number so far (to find incidents opened after a point in time).
last_incident_seq() { api /api/incidents | jq '[.[].id | split("-")[2] | tonumber] | max // 0'; }

# Wait until an incident newer than $1 (sequence) for site $2 (optionally of type $3) reaches
# one of the statuses in $4 (regex). Prints the incident JSON. Times out after $5 seconds.
wait_incident() {
  local after=$1 site=$2 type=${3:-} statuses=$4 timeout=${5:-300} t0=$SECONDS inc
  while (( SECONDS - t0 < timeout )); do
    inc=$(api /api/incidents | jq -c --argjson after "$after" --arg site "$site" --arg type "$type" --arg st "$statuses" '
      [.[] | select((.id | split("-")[2] | tonumber) > $after and .site == $site
                    and ($type == "" or .type == $type) and (.status | test($st)))] | last // empty')
    if [[ -n "$inc" ]]; then echo "$inc"; return 0; fi
    sleep 2
  done
  return 1
}

site_http() {   # HTTP status of a site, requested from inside the cluster (blackbox exporter)
  kubectl -n "$NS" exec deploy/blackbox -- wget -q -S -O /dev/null -T 3 "http://web.$1.svc.cluster.local/" 2>&1 \
    | awk '/HTTP\//{print $2; exit}' || echo 000
}

one_pod() {     # name of one running, ready web pod of a site (as pod/<name>)
  local name
  name=$(kubectl -n "$1" get pods -l app=web --field-selector=status.phase=Running \
           -o jsonpath='{range .items[?(@.status.containerStatuses[0].ready==true)]}{.metadata.name}{"\n"}{end}')
  name=${name%%$'\n'*}
  [[ -n $name ]] || { c_err "no ready web pod in $1"; return 1; }
  echo "pod/$name"
}
