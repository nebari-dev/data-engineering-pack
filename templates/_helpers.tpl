{{/* Chart naming helpers */}}
{{- define "nebari-data-engineering-pack.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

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

{{- define "nebari-data-engineering-pack.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "nebari-data-engineering-pack.labels" -}}
helm.sh/chart: {{ include "nebari-data-engineering-pack.chart" . }}
app.kubernetes.io/name: {{ include "nebari-data-engineering-pack.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{- define "nebari-data-engineering-pack.selectorLabels" -}}
app.kubernetes.io/name: {{ include "nebari-data-engineering-pack.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "nebari-data-engineering-pack.marquezServiceName" -}}
{{- printf "%s-marquez" (include "nebari-data-engineering-pack.fullname" .) -}}
{{- end -}}

{{- define "nebari-data-engineering-pack.marquezWebServiceName" -}}
{{- printf "%s-marquez-web" (include "nebari-data-engineering-pack.fullname" .) -}}
{{- end -}}

{{- define "nebari-data-engineering-pack.marquezPostgresName" -}}
{{- printf "%s-marquez-pg" (include "nebari-data-engineering-pack.fullname" .) | trunc 52 | trimSuffix "-" -}}
{{- end -}}

{{- define "nebari-data-engineering-pack.airflowServiceName" -}}
{{- if .Values.nebariapp.airflow.service.name -}}
{{- .Values.nebariapp.airflow.service.name -}}
{{- else -}}
{{- printf "%s-api-server" .Release.Name -}}
{{- end -}}
{{- end -}}

{{- define "nebari-data-engineering-pack.airflowHostname" -}}
{{- if .Values.nebariapp.airflow.hostname -}}
{{- .Values.nebariapp.airflow.hostname -}}
{{- else -}}
{{- $base := required "set global.nebari.baseDomain or nebariapp.airflow.hostname" .Values.global.nebari.baseDomain -}}
{{- printf "airflow.%s" $base -}}
{{- end -}}
{{- end -}}

{{- define "nebari-data-engineering-pack.marquezHostname" -}}
{{- if .Values.nebariapp.marquez.hostname -}}
{{- .Values.nebariapp.marquez.hostname -}}
{{- else -}}
{{- $base := required "set global.nebari.baseDomain or nebariapp.marquez.hostname" .Values.global.nebari.baseDomain -}}
{{- printf "lineage.%s" $base -}}
{{- end -}}
{{- end -}}

{{- define "nebari-data-engineering-pack.airflowConnectionsSecretName" -}}
{{- if .Values.airflow.connections.existingSecretName -}}
{{- .Values.airflow.connections.existingSecretName -}}
{{- else -}}
{{- printf "%s-airflow-connections" .Release.Name -}}
{{- end -}}
{{- end -}}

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
