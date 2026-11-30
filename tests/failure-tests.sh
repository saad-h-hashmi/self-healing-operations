#!/usr/bin/env bash
# End-to-end failure tests against the LIVE lab cluster (test sites only).
# Each test: precondition (all sites healthy) -> inject one failure -> wait for the
# self-healing controller -> verify the site serves HTTP 200 again -> record the result.
#
# usage: tests/failure-tests.sh [test ...]      (default: all)
#   tests: pod-kill container-crash service-delete scale-down unhealthy deployment-delete email blocked
# Results: evidence/tests/<timestamp>/results.md and results.json
source "$(dirname "$0")/../scripts/lib.sh"
api_start

OUT="$REPO/evidence/tests/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$OUT"
RESULTS="$OUT/results.json"; echo '[]' > "$RESULTS"
SIM="$REPO/scripts/simulate-failure.sh"
PASS=0; FAIL=0; SKIP=0

record() {  # name objective result detect_s recover_s incident_id notes
  jq --arg n "$1" --arg o "$2" --arg r "$3" --arg d "$4" --arg t "$5" --arg i "$6" --arg x "$7" \
     '. + [{test:$n, objective:$o, result:$r, detection_seconds:$d, recovery_seconds:$t, incident:$i, notes:$x}]' \
     "$RESULTS" > "$RESULTS.tmp" && mv "$RESULTS.tmp" "$RESULTS"
  case $3 in PASS) PASS=$((PASS+1)); c_ok "  => PASS $1 ${7}";; SKIP) SKIP=$((SKIP+1)); c_warn "  => SKIP $1 ${7}";; *) FAIL=$((FAIL+1)); c_err "  => FAIL $1 ${7}";; esac
}

precondition() {  # all sites HEALTHY and no open site incidents (waits up to 3 min)
  local t0=$SECONDS
  while (( SECONDS - t0 < 180 )); do
    if api /api/status | jq -e '([.sites[].status] | all(. == "HEALTHY")) and ([.open_incidents[] | select(.site != "platform")] | length == 0)' >/dev/null; then
      return 0
    fi
    sleep 3
  done
  c_err "precondition failed: sites not healthy"; api /api/status | jq -c '[.sites[]|{name,status}]'; return 1
}

# run_test name site scenario expected_type expected_final_status objective
run_test() {
  local name=$1 site=$2 scenario=$3 type=$4 final=$5 objective=$6 seq t0 inc det rec http id
  say "TEST $name: $objective"
  precondition || { record "$name" "$objective" FAIL "" "" "" "precondition failed"; return; }
  seq=$(last_incident_seq); t0=$(date +%s.%N)
  if ! "$SIM" "$scenario" "$site" > "$OUT/$name.inject.log" 2>&1; then
    record "$name" "$objective" FAIL "" "" "" "failure injection failed: $(tail -1 "$OUT/$name.inject.log")"; return
  fi
  sed 's/^/    /' "$OUT/$name.inject.log"
  if ! inc=$(wait_incident "$seq" "$site" "$type" "$final" 420); then
    record "$name" "$objective" FAIL "" "" "" "no $type incident reached $final within 420 s"
    api /api/incidents | jq -c --argjson s "$seq" '[.[] | select((.id|split("-")[2]|tonumber) > $s) | {id,site,type,status}]' >> "$OUT/$name.debug.json"
    return
  fi
  id=$(jq -r .id <<<"$inc")
  echo "$inc" | jq . > "$OUT/$name.incident.json"
  det=$(jq -r --arg t0 "$t0" '(.detected_at - ($t0|tonumber)) * 10 | round / 10' <<<"$inc")
  rec=$(jq -r --arg t0 "$t0" '((.resolved_at // .updated_at) - ($t0|tonumber)) * 10 | round / 10' <<<"$inc")
  http=$(site_http "$site")
  local actions; actions=$(jq -r 'if .auto_healed then "Kubernetes (automatic)" else ([.attempts[] | "\(.action)=\(.result)"] | join(", ")) end' <<<"$inc")
  if [[ $final == RECOVERED && $http != 200 ]]; then
    record "$name" "$objective" FAIL "$det" "$rec" "$id" "incident $final but site HTTP $http"
  else
    record "$name" "$objective" PASS "$det" "$rec" "$id" "$type -> $(jq -r .status <<<"$inc"); actions: $actions; site HTTP $http"
  fi
}

test_email() {
  local objective="Email notification for a controlled incident"
  say "TEST email: $objective"
  if [[ $(api /api/status | jq -r .email) != configured ]]; then
    record email "$objective" SKIP "" "" "" "SMTP awaiting configuration (.env not filled in)"; return
  fi
  local before; before=$(api /api/status | jq .email_stats.sent)
  run_test email-incident site-b scale-down REPLICAS_SCALED_DOWN RECOVERED "Incident that produces emails"
  sleep 15
  local after failed; after=$(api /api/status | jq .email_stats.sent); failed=$(api /api/status | jq .email_stats.failed)
  if (( after > before )); then
    record email "$objective" PASS "" "" "" "$((after - before)) email(s) accepted by the SMTP server (failed: $failed). Delivery to the inbox must be confirmed by the recipient."
  else
    record email "$objective" FAIL "" "" "" "no email was accepted by the SMTP server (failed: $failed); see: kubectl -n self-healing logs deploy/selfheal-controller | grep email"
  fi
}

test_blocked() {
  local objective="Blocked recovery: retry limit, no loop, critical notification"
  local name=blocked site=site-c seq inc id attempts writes1 writes2
  say "TEST $name: $objective"
  precondition || { record "$name" "$objective" FAIL "" "" "" "precondition failed"; return; }
  seq=$(last_incident_seq)
  if ! "$SIM" blocked "$site" > "$OUT/$name.inject.log" 2>&1; then
    "$SIM" unblock "$site" >/dev/null 2>&1 || true
    record "$name" "$objective" FAIL "" "" "" "failure injection failed: $(tail -1 "$OUT/$name.inject.log")"; return
  fi
  sed 's/^/    /' "$OUT/$name.inject.log"
  if ! inc=$(wait_incident "$seq" "$site" REPLICAS_UNAVAILABLE RECOVERY_FAILED 480); then
    "$SIM" unblock "$site" >/dev/null
    record "$name" "$objective" FAIL "" "" "" "incident did not reach RECOVERY_FAILED within 480 s"; return
  fi
  id=$(jq -r .id <<<"$inc"); attempts=$(jq '.attempts | length' <<<"$inc")
  writes1=$(api /api/status | jq .totals.actions)
  say "  escalated ($id, $attempts attempt(s)); waiting 90 s to prove no further recovery actions run"
  sleep 90
  writes2=$(api /api/status | jq .totals.actions)
  "$SIM" unblock "$site" | sed 's/^/    /'
  local final; final=$(wait_incident "$seq" "$site" REPLICAS_UNAVAILABLE RESOLVED 300 || true)
  [[ -n $final ]] && echo "$final" | jq . > "$OUT/$name.incident.json" || echo "$inc" | jq . > "$OUT/$name.incident.json"
  local notes; notes="attempts=$attempts (max $(jq .max_attempts <<<"$inc")); reason: $(jq -r .escalation_reason <<<"$inc"); actions during 90 s after escalation: $((writes2 - writes1)); manual_intervention notifications: $(jq '[.notifications[] | select(.kind=="manual_intervention")] | length' <<<"$inc"); after unblock: $([[ -n $final ]] && echo RESOLVED || echo 'not resolved within 300 s')"
  if (( attempts <= $(jq .max_attempts <<<"$inc") )) && (( writes2 == writes1 )) && [[ -n $final ]]; then
    record "$name" "$objective" PASS "" "" "$id" "$notes"
  else
    record "$name" "$objective" FAIL "" "" "$id" "$notes"
  fi
}

ALL=(pod-kill container-crash service-delete scale-down unhealthy deployment-delete email blocked)
TESTS=("${@:-${ALL[@]}}")
say "Running ${#TESTS[@]} failure test(s); results in ${OUT#$REPO/}"
for t in "${TESTS[@]}"; do
  case $t in
    pod-kill)          run_test T1-pod-kill site-a pod-kill POD_REPLACED RECOVERED "Application pod terminated" ;;
    container-crash)   run_test T1b-container-crash site-b container-crash CONTAINER_RESTARTED RECOVERED "Application container crashes" ;;
    service-delete)    run_test T2-service-failure site-a service-delete SERVICE_MISSING RECOVERED "Application service failure (Service deleted)" ;;
    scale-down)        run_test T3-replica-shortage site-b scale-down REPLICAS_SCALED_DOWN RECOVERED "Replica shortage (scaled to 0)" ;;
    unhealthy)         run_test T4-health-failure site-a unhealthy POD_NOT_READY RECOVERED "Application health check failure" ;;
    deployment-delete) run_test T4b-deployment-deleted site-b deployment-delete DEPLOYMENT_MISSING RECOVERED "Application workload deleted" ;;
    email)             test_email ;;
    blocked)           test_blocked ;;
    *) c_err "unknown test $t"; exit 2 ;;
  esac
done

{
  echo "# Failure test results ($(date '+%Y-%m-%d %H:%M %Z'))"
  echo
  echo "| Test | Objective | Result | Detected after (s) | Recovered after (s) | Incident | Details |"
  echo "|---|---|---|---|---|---|---|"
  jq -r '.[] | "| \(.test) | \(.objective) | **\(.result)** | \(.detection_seconds) | \(.recovery_seconds) | \(.incident) | \(.notes | gsub("\\|"; "/")) |"' "$RESULTS"
  echo
  echo "Times are measured from the moment the failure was injected. Passed: $PASS, failed: $FAIL, skipped: $SKIP."
} > "$OUT/results.md"
cat "$OUT/results.md"
(( FAIL == 0 ))
