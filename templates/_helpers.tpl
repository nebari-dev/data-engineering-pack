{{/*
Shared Helm helpers for the data engineering pack.

Keep resource names stable and DNS-safe because other rendered resources refer
to them by name. In particular, NebariApp objects point at Services created by
this chart and by the upstream Airflow subchart.
*/}}
{{- define "nebari-data-engineering-pack.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/*
Return the chart fullname using the standard Helm convention: avoid repeating
the chart name when the release name already contains it, and keep the final
name within the Kubernetes DNS label limit.
*/}}
{{- define "nebari-data-engineering-pack.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- $name := default .Chart.Name .Values.nameOverride -}}
{{- if contains $name .Release.Name -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{/* Label-safe chart/version value used by helm.sh/chart. */}}
{{- define "nebari-data-engineering-pack.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Common labels for resources owned directly by this chart. */}}
{{- define "nebari-data-engineering-pack.labels" -}}
helm.sh/chart: {{ include "nebari-data-engineering-pack.chart" . }}
app.kubernetes.io/name: {{ include "nebari-data-engineering-pack.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{/* Selector labels must stay stable across upgrades to avoid orphaning pods. */}}
{{- define "nebari-data-engineering-pack.selectorLabels" -}}
app.kubernetes.io/name: {{ include "nebari-data-engineering-pack.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{/* Marquez API Service name used by OpenLineage transport defaults. */}}
{{- define "nebari-data-engineering-pack.marquezServiceName" -}}
{{- printf "%s-marquez" (include "nebari-data-engineering-pack.fullname" .) -}}
{{- end -}}

{{/* Marquez Web Service name used by the Marquez NebariApp route. */}}
{{- define "nebari-data-engineering-pack.marquezWebServiceName" -}}
{{- printf "%s-marquez-web" (include "nebari-data-engineering-pack.fullname" .) -}}
{{- end -}}

{{/*
Name the chart-managed Marquez Postgres objects without colliding with the
Marquez API Service or exceeding StatefulSet-derived label limits. The common
case keeps the standard fullname for continuity; longer release names fall back
to a shorter release-scoped name that still preserves a database-specific suffix.
*/}}
{{- define "nebari-data-engineering-pack.marquezPostgresName" -}}
{{- $name := printf "%s-marquez-pg" (include "nebari-data-engineering-pack.fullname" .) -}}
{{- if gt (len $name) 52 -}}
{{- printf "%s-mqz-pg" (.Release.Name | trunc 55 | trimSuffix "-") | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- $name -}}
{{- end -}}
{{- end -}}

{{/*
Apache Airflow Helm chart 1.21.0 names the Airflow 3 API/UI Service
<release>-api-server. Keep templates/validate.yaml in sync with this pinned
dependency assumption so chart bumps fail fast unless this default is rechecked.
Allow an explicit override for chart/version drift or clusters that customize
the upstream Airflow service name.
*/}}
{{- define "nebari-data-engineering-pack.airflowServiceName" -}}
{{- if .Values.nebariapp.airflow.service.name -}}
{{- .Values.nebariapp.airflow.service.name -}}
{{- else -}}
{{- printf "%s-api-server" .Release.Name -}}
{{- end -}}
{{- end -}}

{{/* OIDC secret name provisioned by nebari-operator for the Airflow NebariApp. */}}
{{- define "nebari-data-engineering-pack.airflowOIDCSecretName" -}}
{{- printf "%s-airflow-oidc-client" (include "nebari-data-engineering-pack.fullname" .) -}}
{{- end -}}

{{/* ConfigMap mounted by the upstream Airflow chart as webserver_config.py. */}}
{{- define "nebari-data-engineering-pack.airflowApiServerConfigMapName" -}}
{{- tpl (.Values.airflow.apiServer.apiServerConfigConfigMapName | default (printf "%s-airflow-api-server-config" (include "nebari-data-engineering-pack.fullname" .))) . -}}
{{- end -}}

{{/*
Default the public Airflow hostname from the Nebari base domain, but fail render
early when neither an explicit hostname nor base domain is provided. This avoids
installing a NebariApp with a placeholder or broken host.
*/}}
{{- define "nebari-data-engineering-pack.airflowHostname" -}}
{{- if .Values.nebariapp.airflow.hostname -}}
{{- .Values.nebariapp.airflow.hostname -}}
{{- else -}}
{{- $base := required "set global.nebari.baseDomain or nebariapp.airflow.hostname" .Values.global.nebari.baseDomain -}}
{{- printf "airflow.%s" $base -}}
{{- end -}}
{{- end -}}

{{/*
Default Marquez Web to lineage.<baseDomain> so end users see the lineage product
rather than an implementation detail in the URL. Explicit hostnames still win.
*/}}
{{- define "nebari-data-engineering-pack.marquezHostname" -}}
{{- if .Values.nebariapp.marquez.hostname -}}
{{- .Values.nebariapp.marquez.hostname -}}
{{- else -}}
{{- $base := required "set global.nebari.baseDomain or nebariapp.marquez.hostname" .Values.global.nebari.baseDomain -}}
{{- printf "lineage.%s" $base -}}
{{- end -}}
{{- end -}}

{{/*
Default the public Marquez API hostname separately from the Web UI because the
NebariApp CRD routes all paths in one app to one backend Service.
*/}}
{{- define "nebari-data-engineering-pack.marquezAPIHostname" -}}
{{- if .Values.nebariapp.marquezApi.hostname -}}
{{- .Values.nebariapp.marquezApi.hostname -}}
{{- else -}}
{{- $base := required "set global.nebari.baseDomain or nebariapp.marquezApi.hostname" .Values.global.nebari.baseDomain -}}
{{- printf "api.lineage.%s" $base -}}
{{- end -}}
{{- end -}}

{{/* Server-side Marquez API proxy host consumed by Marquez Web. */}}
{{- define "nebari-data-engineering-pack.marquezAPIProxyHost" -}}
{{- if .Values.marquez.web.apiProxy.host -}}
{{- .Values.marquez.web.apiProxy.host -}}
{{- else -}}
{{- include "nebari-data-engineering-pack.marquezServiceName" . -}}
{{- end -}}
{{- end -}}

{{/* Server-side Marquez API proxy port consumed by Marquez Web. */}}
{{- define "nebari-data-engineering-pack.marquezAPIProxyPort" -}}
{{- if .Values.marquez.web.apiProxy.port -}}
{{- .Values.marquez.web.apiProxy.port -}}
{{- else -}}
{{- .Values.marquez.service.port -}}
{{- end -}}
{{- end -}}

{{/* Shared NebariApp spec body. */}}
{{- define "nebari-data-engineering-pack.nebariAppSpec" -}}
{{- $ctx := .ctx -}}
{{- $values := .values -}}
{{- $hostname := .hostname -}}
{{- $serviceName := .serviceName -}}
{{- $servicePort := .servicePort -}}
hostname: {{ $hostname }}
service:
  name: {{ $serviceName }}
  port: {{ $servicePort }}
{{- with $values.gateway }}
gateway: {{ . | quote }}
{{- end }}
{{- with $values.routing }}
routing:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{- with $values.auth }}
auth:
  enabled: {{ if hasKey . "enabled" }}{{ .enabled }}{{ else }}true{{ end }}
  provider: {{ .provider | default "keycloak" }}
  provisionClient: {{ if hasKey . "provisionClient" }}{{ .provisionClient }}{{ else }}true{{ end }}
  {{- if hasKey . "enforceAtGateway" }}
  enforceAtGateway: {{ .enforceAtGateway }}
  {{- end }}
  redirectURI: {{ .redirectURI | default "/oauth2/callback" }}
  {{- if or .clientSecretRef $.clientSecretRefDefault }}
  clientSecretRef: {{ (.clientSecretRef | default $.clientSecretRefDefault) | quote }}
  {{- end }}
  {{- with .issuerURL }}
  issuerURL: {{ . | quote }}
  {{- end }}
  {{- with .scopes }}
  scopes:
    {{- toYaml . | nindent 4 }}
  {{- end }}
  {{- with .groups }}
  groups:
    {{- toYaml . | nindent 4 }}
  {{- end }}
{{- end }}
{{- with $values.landingPage }}
landingPage:
  enabled: {{ if hasKey . "enabled" }}{{ .enabled }}{{ else }}false{{ end }}
  {{- with .displayName }}
  displayName: {{ . | quote }}
  {{- end }}
  {{- with .description }}
  description: {{ . | quote }}
  {{- end }}
  {{- with .icon }}
  icon: {{ . | quote }}
  {{- end }}
  {{- with .category }}
  category: {{ . | quote }}
  {{- end }}
  {{- with .priority }}
  priority: {{ . }}
  {{- end }}
  {{- with .healthCheck }}
  healthCheck:
    enabled: {{ if hasKey . "enabled" }}{{ .enabled }}{{ else }}false{{ end }}
    {{- with .path }}
    path: {{ . | quote }}
    {{- end }}
    {{- with .intervalSeconds }}
    intervalSeconds: {{ . }}
    {{- end }}
    {{- with .timeoutSeconds }}
    timeoutSeconds: {{ . }}
    {{- end }}
  {{- end }}
{{- end }}
{{- end -}}

{{/*
Airflow connection bootstrap can either reuse an externally managed Secret or
create a release-scoped Secret from values. Templates should call this helper so
both modes stay consistent.
*/}}
{{- define "nebari-data-engineering-pack.airflowConnectionsSecretName" -}}
{{- if .Values.airflow.connections.existingSecretName -}}
{{- .Values.airflow.connections.existingSecretName -}}
{{- else -}}
{{- printf "%s-airflow-connections" .Release.Name -}}
{{- end -}}
{{- end -}}

{{/*
Marquez database credentials come from one of two places:
- an external/managed database Secret in production profiles
- the chart-managed in-cluster Postgres Secret for demos and small installs
*/}}
{{- define "nebari-data-engineering-pack.marquezDBSecretName" -}}
{{- if .Values.marquez.externalDatabase.enabled -}}
{{- if .Values.marquez.externalDatabase.existingSecretName -}}
{{- .Values.marquez.externalDatabase.existingSecretName -}}
{{- else -}}
{{- printf "%s-marquez-external-db" .Release.Name -}}
{{- end -}}
{{- else -}}
{{- printf "%s-db" (include "nebari-data-engineering-pack.marquezServiceName" .) -}}
{{- end -}}
{{- end -}}

{{/* ServiceAccount helpers mirror Kubernetes defaults when creation is disabled. */}}
{{- define "nebari-data-engineering-pack.marquezAPIServiceAccountName" -}}
{{- if .Values.marquez.api.serviceAccount.create -}}
{{- default (include "nebari-data-engineering-pack.marquezServiceName" .) .Values.marquez.api.serviceAccount.name -}}
{{- else -}}
{{- default "default" .Values.marquez.api.serviceAccount.name -}}
{{- end -}}
{{- end -}}

{{- define "nebari-data-engineering-pack.marquezWebServiceAccountName" -}}
{{- if .Values.marquez.web.serviceAccount.create -}}
{{- default (include "nebari-data-engineering-pack.marquezWebServiceName" .) .Values.marquez.web.serviceAccount.name -}}
{{- else -}}
{{- default "default" .Values.marquez.web.serviceAccount.name -}}
{{- end -}}
{{- end -}}

{{- define "nebari-data-engineering-pack.marquezPostgresServiceAccountName" -}}
{{- if .Values.marquez.postgresql.serviceAccount.create -}}
{{- default (include "nebari-data-engineering-pack.marquezPostgresName" .) .Values.marquez.postgresql.serviceAccount.name -}}
{{- else -}}
{{- default "default" .Values.marquez.postgresql.serviceAccount.name -}}
{{- end -}}
{{- end -}}

{{/*
Render a container image from a values image block. When digest is provided, keep
the human-readable tag and append @sha256 so manifests are immutable while still
showing the intended upstream version.
*/}}
{{- define "nebari-data-engineering-pack.image" -}}
{{- $repository := required "image.repository is required" .repository -}}
{{- $tag := .tag | default "" -}}
{{- $digest := .digest | default "" -}}
{{- if $digest -}}
{{- if $tag -}}
{{- printf "%s:%s@%s" $repository $tag $digest -}}
{{- else -}}
{{- printf "%s@%s" $repository $digest -}}
{{- end -}}
{{- else -}}
{{- printf "%s:%s" $repository (required "image.tag is required when image.digest is not set" $tag) -}}
{{- end -}}
{{- end -}}

{{/*
Migration Jobs include the runId so GitOps tools create a fresh immutable Job
for each run, but Kubernetes also copies the Job name into labels that must fit
within 63 characters. Keep the runId suffix intact and truncate only the stable
base name when needed.
*/}}
{{- define "nebari-data-engineering-pack.marquezMigrationJobName" -}}
{{- $base := printf "%s-mig" (include "nebari-data-engineering-pack.marquezServiceName" .) -}}
{{- $runId := .Values.marquez.migrationJob.runId | default "" | trunc 20 | trimSuffix "-" -}}
{{- if $runId -}}
{{- $suffix := printf "-%s" $runId -}}
{{- $baseMax := int (sub 63 (len $suffix)) -}}
{{- printf "%s%s" ($base | trunc $baseMax | trimSuffix "-") $suffix | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- $base | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}
