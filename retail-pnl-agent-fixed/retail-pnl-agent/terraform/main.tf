variable "project_id" { type = string }
variable "region" { default = "us-central1" }

provider "google" {
  project = var.project_id
  region  = var.region
}

resource "google_project_service" "apis" {
  for_each = toset(["bigquery.googleapis.com", "aiplatform.googleapis.com", "run.googleapis.com",
    "pubsub.googleapis.com", "dataflow.googleapis.com", "composer.googleapis.com",
    "artifactregistry.googleapis.com", "cloudbuild.googleapis.com", "discoveryengine.googleapis.com",
    "iap.googleapis.com"])
  service            = each.key
  disable_on_destroy = false
}

resource "google_bigquery_dataset" "ds" {
  for_each   = toset(["retail_raw", "retail_gold", "retail_ml"])
  dataset_id = each.key
  location   = "US"
  depends_on = [google_project_service.apis]
}

resource "google_pubsub_topic" "pos" { name = "pos-events" }
resource "google_pubsub_subscription" "pos" {
  name  = "pos-events-sub"
  topic = google_pubsub_topic.pos.id
}

resource "google_artifact_registry_repository" "retail" {
  repository_id = "retail"
  format        = "DOCKER"
  location      = var.region
}

resource "google_storage_bucket" "landing" {
  name                        = "${var.project_id}-retail-landing"
  location                    = "US"
  uniform_bucket_level_access = true
}

# Least-privilege identity for the agent: read-only on gold, run queries, call Vertex AI
resource "google_service_account" "agent" {
  account_id   = "store-agent-sa"
  display_name = "Store agent (Cloud Run)"
}
resource "google_bigquery_dataset_iam_member" "agent_read_gold" {
  dataset_id = google_bigquery_dataset.ds["retail_gold"].dataset_id
  role       = "roles/bigquery.dataViewer"
  member     = "serviceAccount:${google_service_account.agent.email}"
}
resource "google_project_iam_member" "agent_roles" {
  for_each = toset(["roles/bigquery.jobUser", "roles/aiplatform.user", "roles/discoveryengine.viewer"])
  project  = var.project_id
  role     = each.key
  member   = "serviceAccount:${google_service_account.agent.email}"
}
