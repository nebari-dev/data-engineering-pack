import os

from flask_appbuilder.const import AUTH_DB, AUTH_OAUTH

sso_enabled = os.getenv("AIRFLOW_KEYCLOAK_ENABLED", "").lower()
if sso_enabled not in ("true", "false"):
    raise RuntimeError("AIRFLOW_KEYCLOAK_ENABLED must be explicitly set to true or false")

issuer = os.getenv("AIRFLOW_KEYCLOAK_ISSUER_URL", "")
internal_issuer = os.getenv("AIRFLOW_KEYCLOAK_INTERNAL_ISSUER_URL", "") or issuer
client_id = os.getenv("AIRFLOW_KEYCLOAK_CLIENT_ID", "")
client_secret = os.getenv("AIRFLOW_KEYCLOAK_CLIENT_SECRET", "")

if sso_enabled == "true":
    missing = [
        name
        for name, value in {
            "AIRFLOW_KEYCLOAK_ISSUER_URL": issuer,
            "AIRFLOW_KEYCLOAK_CLIENT_ID": client_id,
            "AIRFLOW_KEYCLOAK_CLIENT_SECRET": client_secret,
        }.items()
        if not value.strip()
    ]
    if missing:
        raise RuntimeError(
            "Airflow Keycloak SSO requires nonempty credentials: " + ", ".join(missing)
        )
    AUTH_TYPE = AUTH_OAUTH
    AUTH_USER_REGISTRATION = True
    AUTH_USER_REGISTRATION_ROLE = os.getenv("AIRFLOW_AUTH_DEFAULT_ROLE", "Viewer")
    AUTH_ROLES_SYNC_AT_LOGIN = True
    AUTH_OAUTH_ROLE_KEYS = {"keycloak": "groups"}
    AUTH_ROLES_MAPPING = {
        "airflow-admin": ["Admin"],
        "airflow-op": ["Op"],
        "airflow-user": ["User"],
        "airflow-viewer": ["Viewer"],
    }
    OAUTH_PROVIDERS = [
        {
            "name": "keycloak",
            "icon": "fa-key",
            "token_key": "access_token",
            "remote_app": {
                "client_id": client_id,
                "client_secret": client_secret,
                "server_metadata_url": f"{internal_issuer}/.well-known/openid-configuration",
                "api_base_url": f"{internal_issuer}/protocol/",
                "request_token_url": None,
                "access_token_url": f"{internal_issuer}/protocol/openid-connect/token",
                "authorize_url": f"{issuer}/protocol/openid-connect/auth",
                "client_kwargs": {"scope": "openid email profile groups"},
            },
        }
    ]

    from flask import redirect, request
    from flask_appbuilder import expose
    from flask_appbuilder.security.views import AuthOAuthView

    class NebariKeycloakAuthOAuthView(AuthOAuthView):
        @expose("/login/")
        @expose("/login/<provider>")
        def login(self, provider=None):
            if provider is None and len(self.appbuilder.sm.oauth_providers) == 1:
                target = "/login/keycloak"
                if request.query_string:
                    target += "?" + request.query_string.decode("utf-8")
                return redirect(target)
            return super().login(provider)

    AUTH_VIEW = NebariKeycloakAuthOAuthView
else:
    AUTH_TYPE = AUTH_DB
