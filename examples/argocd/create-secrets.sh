#!/usr/bin/env bash
set -euo pipefail

ns="${1:?Usage: bash create-secrets.sh <namespace>}"
postgres_password="$(openssl rand -hex 24)"
marquez_password="$(openssl rand -hex 24)"
fernet_key="$(openssl rand -base64 32 | tr '+/' '-_')"
api_secret_key="$(openssl rand -hex 32)"
jwt_secret="$(openssl rand -hex 32)"
redis_password="$(openssl rand -hex 16)"

kubectl -n "$ns" create secret generic data-eng-marquez-postgresql \
  --from-literal=postgres-password="$postgres_password" \
  --from-literal=password="$marquez_password"
kubectl -n "$ns" create secret generic data-eng-airflow-fernet-key \
  --from-literal=fernet-key="$fernet_key"
kubectl -n "$ns" create secret generic data-eng-airflow-api-secret-key \
  --from-literal=api-secret-key="$api_secret_key"
kubectl -n "$ns" create secret generic data-eng-airflow-jwt-secret \
  --from-literal=jwt-secret="$jwt_secret"
kubectl -n "$ns" create secret generic data-eng-airflow-redis \
  --from-literal=password="$redis_password"
kubectl -n "$ns" create secret generic data-eng-airflow-broker-url \
  --from-literal=connection="redis://:${redis_password}@data-eng-redis:6379/0"
