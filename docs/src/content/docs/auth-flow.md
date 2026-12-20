---
title: Auth Flow
description: "How NebariApp routing, gateway auth, and app-native Keycloak OAuth fit together."
---

The chart uses NebariApp resources for user-facing endpoints. For each enabled
endpoint, nebari-operator reconciles route, TLS, Launchpad metadata, and
optional Keycloak auth.

Important values:

- `nebariapp.enabled`
- `nebariapp.<component>.enabled`
- `nebariapp.<component>.hostname`
- `nebariapp.<component>.auth`

Default auth behavior:

- `provider: keycloak`
- `provisionClient: true`
- `enforceAtGateway: true` for gateway-protected apps
- `redirectURI: /oauth2/callback` for gateway-protected apps
- scopes: `openid`, `profile`, `email`, `groups`

Airflow is the exception in this pack: it uses
`/auth/oauth-authorized/keycloak`, and `enforceAtGateway` follows
`airflow.keycloakWebSSO.enabled` unless set explicitly. With Airflow's
app-native FAB OAuth on (as in `values-nebari.yaml`), the gateway does not
enforce login and Airflow runs the Keycloak flow for its own RBAC/session.
With it off (the chart default), the gateway enforces login in front of
Airflow's local database login.

When `provisionClient=true`, nebari-operator creates a Keycloak client and a
Secret named `<nebariapp-name>-oidc-client` with:

- `client-id`
- `client-secret`
- `issuer-url` when available

When `enforceAtGateway=true`, Envoy Gateway enforces login before traffic reaches
the backend Service.

## Gateway Auth Flow

1. User opens the component hostname.
2. Envoy Gateway checks for valid OIDC session cookies.
3. If no valid session exists, the user is redirected to Keycloak.
4. Keycloak authenticates the user and redirects back to the component hostname.
5. Envoy Gateway stores session tokens in cookies and forwards traffic to the backend Service.

Applications can read the `IdToken-*` cookie when they need basic identity
claims. Applications that need their own RBAC should use app-native OAuth.

## App-Native OAuth

Applications with native OAuth can use operator credentials when provisioned
client registers their callback. Airflow uses `/auth/oauth-authorized/keycloak`.
With operator provisioning enabled, combining Airflow OAuth with gateway
authentication requires distinct callbacks and separately provisioned Airflow
client and Secret. See
[Airflow Keycloak SSO](/airflow/#keycloak-sso) for configuration and ownership.

Gateway-only auth:

```yaml
auth:
  enabled: true
  provider: keycloak
  provisionClient: true
  enforceAtGateway: true
```

App-native auth without gateway enforcement:

```yaml
auth:
  enabled: true
  provider: keycloak
  provisionClient: true
  enforceAtGateway: false
```

Typical environment wiring:

```yaml
extraEnvRaw:
  - name: OAUTH_CLIENT_ID
    valueFrom:
      secretKeyRef:
        name: <nebariapp-name>-oidc-client
        key: client-id
  - name: OAUTH_CLIENT_SECRET
    valueFrom:
      secretKeyRef:
        name: <nebariapp-name>-oidc-client
        key: client-secret
  - name: OAUTH_ISSUER_URL
    valueFrom:
      secretKeyRef:
        name: <nebariapp-name>-oidc-client
        key: issuer-url
        optional: true
```

Use chart-specific raw environment fields, such as `extraEnvRaw`, when the
upstream chart requires `valueFrom.secretKeyRef` syntax.
