#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
helm repo add apache-airflow https://airflow.apache.org --force-update
helm repo add bitnami https://charts.bitnami.com/bitnami --force-update
helm dependency build charts/marquez
helm dependency build .
