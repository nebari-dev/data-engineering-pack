---
title: Auth Flow
description: "How NebariApp routing, gateway auth, and app-native Keycloak OAuth fit together."
---

[NebariApp settings](/configuration/#nebariapp) control routing and gateway
authentication. Airflow controls its own login separately.

## Gateway Auth Flow

Marquez Web and Marquez API use `enforceAtGateway=true`. Envoy Gateway
redirects unauthenticated requests to Keycloak. After login, Keycloak
returns to `/oauth2/callback` on that hostname. Envoy establishes browser
session and forwards requests to Marquez.

## App-Native OAuth

With [SSO enabled](/installation/#auth-configuration), Airflow redirects users
to Keycloak and handles `/auth/oauth-authorized/keycloak`.
FAB maps group paths to Airflow roles at login.

With `provisionClient=true`, Nebari operator registers configured callback
and writes credentials to `<NebariApp name>-oidc-client`. With operator
provisioning, enabling both Airflow login flows requires separate clients
and callbacks.
See [Airflow Keycloak SSO](/airflow/#keycloak-sso).
