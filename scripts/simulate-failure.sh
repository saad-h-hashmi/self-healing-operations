#!/usr/bin/env bash
# Introduce ONE controlled failure into a test site, for demonstrations and tests.
# Only the site-a / site-b / site-c namespaces of this project are ever touched.
#
# usage: scripts/simulate-failure.sh <scenario> [site]
#
#   pod-kill        delete one web pod                          (Kubernetes replaces it)
#   container-crash kill nginx inside one pod                   (Kubernetes restarts it)
#   unhealthy       make one pod fail its readiness check       (controller replaces the pod)
#   scale-down      scale the site to 0 replicas                (controller scales it back)
#   service-delete  delete the site's Service                   (controller re-applies it)
#   deployment-delete delete the site's Deployment              (controller re-creates it)
#   blocked         block pod creation with a ResourceQuota, then delete a pod
#                   (recovery CANNOT succeed: shows retry limits and the critical email)
#   unblock         remove the ResourceQuota created by "blocked"
source "$(dirname "$0")/lib.sh"

scenario=${1:-}
site=${2:-}
default_site() { case $scenario in blocked|unblock) echo site-c ;; service-delete|deployment-delete) echo site-a ;; scale-down) echo site-b ;; *) echo site-a ;; esac; }
site=${site:-$(default_site)}
[[ " ${SITES[*]} " == *" $site "* ]] || { c_err "unknown site: $site (use site-a, site-b or site-c)"; exit 2; }

case $scenario in
  pod-kill)
    pod=$(one_pod "$site"); say "Deleting $pod in $site"
    kubectl -n "$site" delete "$pod" --wait=false ;;
  container-crash)
    pod=$(one_pod "$site"); say "Killing the nginx process (PID 1) in $pod ($site)"
    kubectl -n "$site" exec "${pod#pod/}" -- sh -c 'kill 1' ;;
  unhealthy)
    pod=$(one_pod "$site"); say "Removing the web page from $pod ($site): readiness check will fail"
    kubectl -n "$site" exec "${pod#pod/}" -- sh -c 'rm -f /usr/share/nginx/html/index.html' ;;
  scale-down)
    say "Scaling $site/web to 0 replicas"
    kubectl -n "$site" scale deployment/web --replicas=0 ;;
  service-delete)
    [[ $site == site-c ]] && c_warn "note: site-c is managed by Terraform - the controller will escalate (no manifest to re-apply)"
    say "Deleting Service $site/web"
    kubectl -n "$site" delete service web ;;
  deployment-delete)
    [[ $site == site-c ]] && { c_err "site-c is managed by Terraform; use site-a or site-b"; exit 2; }
    say "Deleting Deployment $site/web"
    kubectl -n "$site" delete deployment web --wait=false ;;
  blocked)
    say "Creating ResourceQuota 'block-pods' in $site (no new pods allowed)"
    kubectl -n "$site" create quota block-pods --hard=pods=0 --dry-run=client -o yaml | kubectl apply -f -
    pod=$(one_pod "$site"); say "Deleting $pod: Kubernetes cannot replace it while the quota exists"
    kubectl -n "$site" delete "$pod" --wait=false
    c_warn "Remember to run: $0 unblock $site" ;;
  unblock)
    say "Removing ResourceQuota 'block-pods' from $site"
    kubectl -n "$site" delete quota block-pods --ignore-not-found ;;
  *)
    sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
say "Done. Watch the dashboard (make dashboard) or: make incidents"
