# Multi-site platform + Self-Healing Operations: common commands.  Run `make help`.
#
# By default the lab settings are used (K3s cluster of ~/multi-site-ha-platform, no sudo).
# On a host with native K3s, run the original way:  make deploy LAB_VARS=
LAB_VARS ?= -e @ansible/vars/msha-lab.yml
export KUBECONFIG ?= $(HOME)/multi-site-ha-platform/build/kubeconfig
ANSIBLE := ansible-playbook -i ansible/inventory.ini $(LAB_VARS)

.DEFAULT_GOAL := help
.PHONY: help deploy self-healing status incidents dashboard prometheus alertmanager logs \
        test test-unit test-failures simulate test-email check-config clean

help: ## Show this help
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-15s %s\n", $$1, $$2}'

deploy: ## Deploy everything: site-a, site-b (Ansible), site-c (Terraform), self-healing stack
	@df -B1M --output=avail / | awk 'NR==2 && $$1 < 1500 {print "WARNING: only " $$1 " MB free disk; Kubernetes evicts pods below ~1 GB"}'
	$(ANSIBLE) ansible/deploy.yml

self-healing: ## Deploy/update only the self-healing stack (controller, Prometheus, Alertmanager)
	$(ANSIBLE) ansible/self-healing.yml

status: ## One-screen status of the sites and the controller
	@scripts/status.sh

incidents: ## Incident history (latest 15)
	@scripts/status.sh incidents

dashboard: ## Open the dashboard on http://127.0.0.1:8090 (also reachable from Windows)
	@scripts/dashboard.sh

prometheus: ## Open Prometheus on http://127.0.0.1:9091
	kubectl -n self-healing port-forward --address 0.0.0.0 svc/prometheus 9091:9090

alertmanager: ## Open Alertmanager on http://127.0.0.1:9093
	kubectl -n self-healing port-forward --address 0.0.0.0 svc/alertmanager 9093:9093

logs: ## Follow the controller's structured log
	kubectl -n self-healing logs -f deploy/selfheal-controller

simulate: ## Inject one failure: make simulate SCENARIO=scale-down [SITE=site-b]  (list: make simulate)
	@scripts/simulate-failure.sh $(SCENARIO) $(SITE)

test-email: ## Send a test email (needs .env, then make self-healing)
	@scripts/send-test-email.sh

check-config: ## Validate the controller configuration (password masked)
	kubectl -n self-healing exec deploy/selfheal-controller -- python -m selfheal check-config

test: test-unit ## Unit tests (no cluster needed)

test-unit: ## Unit tests of the controller logic
	cd self-healing/controller && PYTHONPATH=.:tests python3 -m unittest discover -s tests -v

test-failures: ## Live failure tests T1-T6 on the test sites (~15 min); results in evidence/tests/
	tests/failure-tests.sh

clean: ## Remove this project's namespaces from the cluster (asks first; old project untouched)
	@read -p "Delete namespaces site-a site-b site-c self-healing? [y/N] " a && [ "$$a" = y ]
	kubectl delete namespace site-a site-b self-healing --ignore-not-found
	cd terraform && terraform init -input=false >/dev/null && terraform destroy -auto-approve -var=kubeconfig_path=$(KUBECONFIG)
	kubectl delete clusterrole,clusterrolebinding selfheal-controller-namespaces selfheal-prometheus --ignore-not-found
