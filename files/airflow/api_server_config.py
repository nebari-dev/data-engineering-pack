import json
import logging
import os

from flask_appbuilder.const import AUTH_DB, AUTH_OAUTH


def group_path(group):
    """Return a Keycloak group as a full path. A bare name is a top-level group."""
    segments = [segment for segment in str(group).strip().split("/") if segment]
    return "/" + "/".join(segments) if segments else ""


def roles_mapping(role_groups):
    """Map each full group path to the Airflow roles it grants."""
    mapping = {}
    for role, groups in role_groups.items():
        for group in groups:
            path = group_path(group)
            if path and role not in mapping.setdefault(path, []):
                mapping[path].append(role)
    return mapping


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
    try:
        role_groups = json.loads(os.getenv("AIRFLOW_KEYCLOAK_ROLE_GROUPS", "") or "{}")
    except ValueError as err:
        raise RuntimeError("AIRFLOW_KEYCLOAK_ROLE_GROUPS must be a JSON object") from err
    if not isinstance(role_groups, dict) or not all(
        isinstance(groups, list) for groups in role_groups.values()
    ):
        raise RuntimeError("AIRFLOW_KEYCLOAK_ROLE_GROUPS must map Airflow roles to lists of groups")
    default_role = os.getenv("AIRFLOW_AUTH_DEFAULT_ROLE", "").strip()

    AUTH_TYPE = AUTH_OAUTH
    AUTH_USER_REGISTRATION = True
    # Unused by the security manager below. Public has no permissions, so
    # stock FAB behavior would also grant nothing to users without groups.
    AUTH_USER_REGISTRATION_ROLE = default_role or "Public"
    AUTH_ROLES_SYNC_AT_LOGIN = True
    AUTH_OAUTH_ROLE_KEYS = {"keycloak": "groups"}
    # The operator emits full group paths ("/airflow-admin"). Matching is exact.
    AUTH_ROLES_MAPPING = roles_mapping(role_groups)
    if not AUTH_ROLES_MAPPING and not default_role:
        raise RuntimeError(
            "Airflow Keycloak SSO requires keycloakWebSSO.roleGroups or defaultRole, "
            "otherwise no user can sign in"
        )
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

    from airflow.providers.fab.auth_manager.security_manager.override import (
        FabAirflowSecurityManagerOverride,
    )
    from airflow.providers.fab.auth_manager.views.auth_oauth import CustomAuthOAuthView

    log = logging.getLogger(__name__)

    class NebariAuthOAuthView(CustomAuthOAuthView):
        invalid_login_message = (
            "Your account has no Airflow access. "
            "Ask an administrator to add you to an Airflow group in Keycloak."
        )

    class NebariSecurityManager(FabAirflowSecurityManagerOverride):
        """Grant Airflow roles only from mapped Keycloak groups and defaultRole."""

        authoauthview = NebariAuthOAuthView

        def _oauth_calculate_user_roles(self, userinfo):
            roles = set(self.get_roles_from_keys(userinfo.get("role_keys", [])))
            if default_role:
                role = self.find_role(default_role)
                if role:
                    roles.add(role)
            return list(roles)

        def auth_user_oauth(self, userinfo, rotate_session_id=True):
            if self._oauth_calculate_user_roles(userinfo):
                return super().auth_user_oauth(userinfo, rotate_session_id)
            # Deny the login, and revoke roles kept from an earlier login so
            # existing sessions of a user removed from all groups lose access.
            username = userinfo.get("username") or userinfo.get("email")
            user = self.find_user(username=username) if username else None
            if user and user.roles:
                user.roles = []
                self.update_user(user)
            log.warning("Denied Airflow login for %r: no Keycloak group grants a role", username)
            return None

    SECURITY_MANAGER_CLASS = NebariSecurityManager
else:
    AUTH_TYPE = AUTH_DB
