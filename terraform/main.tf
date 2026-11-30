terraform {
  required_providers {
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.0"
    }
  }
}

# Self-healing extension: the kubeconfig path is now a variable. The default is the
# original value, so the project still works unchanged on a host with native K3s.
variable "kubeconfig_path" {
  description = "Path to the kubeconfig of the target cluster"
  type        = string
  default     = "/etc/rancher/k3s/k3s.yaml"
}

variable "site_c_replicas" {
  description = "Desired number of web replicas in site-c (the self-healing controller restores this number)"
  type        = number
  default     = 2
}

provider "kubernetes" {
  config_path = var.kubeconfig_path
}

resource "kubernetes_namespace" "site_c" {
  metadata {
    name = "site-c"
    labels = {
      "selfheal.sna/managed" = "true"
    }
  }
}

# Self-healing extension: site-c gets the same web workload as site-a and site-b,
# managed by Terraform (site-a and site-b are managed by Ansible).
resource "kubernetes_deployment_v1" "site_c_web" {
  metadata {
    name      = "web"
    namespace = kubernetes_namespace.site_c.metadata[0].name
    labels    = { app = "web", site = "site-c" }
  }

  spec {
    replicas = var.site_c_replicas
    selector {
      match_labels = { app = "web" }
    }
    template {
      metadata {
        labels = { app = "web", site = "site-c" }
      }
      spec {
        container {
          name  = "nginx"
          image = "nginx:alpine"
          port {
            container_port = 80
          }
          readiness_probe {
            http_get {
              path = "/"
              port = 80
            }
            period_seconds    = 5
            failure_threshold = 2
          }
          liveness_probe {
            tcp_socket {
              port = 80
            }
            initial_delay_seconds = 5
            period_seconds        = 10
            failure_threshold     = 3
          }
          resources {
            requests = { cpu = "10m", memory = "16Mi" }
            limits   = { cpu = "200m", memory = "64Mi" }
          }
        }
      }
    }
  }

  # The self-healing controller may restart the rollout (it sets this annotation);
  # Terraform must not undo that on the next apply.
  lifecycle {
    ignore_changes = [spec[0].template[0].metadata[0].annotations]
  }
}

resource "kubernetes_service_v1" "site_c_web" {
  metadata {
    name      = "web"
    namespace = kubernetes_namespace.site_c.metadata[0].name
    labels    = { app = "web", site = "site-c" }
  }
  spec {
    selector = { app = "web" }
    port {
      name        = "http"
      port        = 80
      target_port = 80
    }
  }
}
