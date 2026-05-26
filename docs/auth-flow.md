# Auth And NebariApp Flow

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

Airflow is the exception in this pack: it defaults to
`enforceAtGateway=false` and `/auth/oauth-authorized/keycloak` because Airflow
uses app-native FAB OAuth for its own RBAC/session flow.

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

Some applications need their own OAuth integration for RBAC. In those cases, use
the operator-created OIDC Secret as input to the app and decide whether gateway
enforcement should also stay enabled.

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
