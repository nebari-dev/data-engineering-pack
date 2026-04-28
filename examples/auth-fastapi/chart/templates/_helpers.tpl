{{/*
Helper templates for the auth-fastapi example chart.

This example demonstrates a NebariApp-protected service that can also inspect
identity information from gateway-issued OIDC cookies. The helpers keep naming
and labels conventional so the auth-specific templates can stay focused on the
application behavior.
*/}}
{{- define "my-pack.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a DNS-safe fullname. If the release name already contains the chart name,
reuse the release name so installs like "auth-fastapi" do not become
"auth-fastapi-auth-fastapi".
*/}}
{{- define "my-pack.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
Label-safe chart/version value used by helm.sh/chart.
*/}}
{{- define "my-pack.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels for resources managed by this example chart.
*/}}
{{- define "my-pack.labels" -}}
helm.sh/chart: {{ include "my-pack.chart" . }}
{{ include "my-pack.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Selector labels must stay stable because Deployments, Services, and NebariApp
service references depend on them staying aligned.
*/}}
{{- define "my-pack.selectorLabels" -}}
app.kubernetes.io/name: {{ include "my-pack.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}
