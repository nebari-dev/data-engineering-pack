{{- define "nebari-data-engineering-pack.airflowOpenLineageTransport" -}}
{{- $transport := .Values.openlineage.transport -}}
{{- $url := $transport.url | default (printf "http://%s-marquez:80" .Release.Name) -}}
{"type":"http","url":"{{ $url }}","endpoint":"{{ $transport.endpoint }}"}
{{- end -}}

{{- define "nebari-data-engineering-pack.airflowExtraEnv" -}}
{{- $packages := .Values.pipPackages -}}
{{- if $packages.installAtRuntime }}
{{- $constraints := required "airflow.pipPackages.constraints is required when airflow.pipPackages.installAtRuntime=true" ($packages.constraints | default "" | trim) -}}
{{- $reqs := $packages.base | default (list) -}}
{{- range $profile := ($packages.enabledProfiles | default (list)) }}
{{- $reqs = concat $reqs (index $packages.profiles $profile | default (list)) -}}
{{- end }}
- name: _PIP_ADDITIONAL_REQUIREMENTS
  value: 'apache-airflow=={{ .Values.airflowVersion }} --constraint {{ $constraints }} {{ join " " (uniq $reqs) }}'
{{- end }}
{{- $sso := .Values.keycloakWebSSO }}
- name: AIRFLOW_KEYCLOAK_ENABLED
  value: "{{ $sso.enabled }}"
{{- if and $sso.enabled $sso.oidcClientSecretName }}
{{- $secretName := tpl $sso.oidcClientSecretName . }}
- name: AIRFLOW_KEYCLOAK_CLIENT_ID
  valueFrom:
    secretKeyRef:
      name: "{{ $secretName }}"
      key: client-id
      optional: true
- name: AIRFLOW_KEYCLOAK_CLIENT_SECRET
  valueFrom:
    secretKeyRef:
      name: "{{ $secretName }}"
      key: client-secret
      optional: true
- name: AIRFLOW_KEYCLOAK_ISSUER_URL
  valueFrom:
    secretKeyRef:
      name: "{{ $secretName }}"
      key: issuer-url
      optional: true
- name: AIRFLOW_AUTH_DEFAULT_ROLE
  value: "{{ $sso.defaultRole }}"
- name: AIRFLOW_KEYCLOAK_ROLE_GROUPS
  value: {{ $sso.roleGroups | default dict | toJson | quote }}
- name: AIRFLOW_KEYCLOAK_INTERNAL_ISSUER_URL
  value: "{{ $sso.internalIssuerURL }}"
{{- end }}
{{- end -}}

{{- define "nebari-data-engineering-pack.airflowConnectionsSecretName" -}}
{{- .Values.connections.existingSecretName | default (printf "%s-airflow-connections" .Release.Name) -}}
{{- end -}}

{{- define "nebari-data-engineering-pack.airflowExtraEnvFrom" -}}
{{- if and .Values.connections.enabled (or .Values.connections.existingSecretName .Values.connections.entries) }}
- secretRef:
    name: "{{ include "nebari-data-engineering-pack.airflowConnectionsSecretName" . }}"
{{- end }}
{{- end -}}
