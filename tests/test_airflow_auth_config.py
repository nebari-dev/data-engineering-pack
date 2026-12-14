import json
import os
import runpy
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


CONFIG = Path(__file__).resolve().parents[1] / "files/airflow/api_server_config.py"
CREDENTIALS = {
    "AIRFLOW_KEYCLOAK_ISSUER_URL": "https://keycloak.example.test/realms/nebari",
    "AIRFLOW_KEYCLOAK_CLIENT_ID": "airflow-client",
    "AIRFLOW_KEYCLOAK_CLIENT_SECRET": "test-client-secret",
}
ROLE_GROUPS = {
    "Admin": ["airflow-admin"],
    "Op": ["airflow-op"],
    "User": ["airflow-user"],
    "Viewer": ["airflow-viewer"],
}
SSO = {
    **CREDENTIALS,
    "AIRFLOW_KEYCLOAK_ENABLED": "true",
    "AIRFLOW_KEYCLOAK_ROLE_GROUPS": json.dumps(ROLE_GROUPS),
}


class FakeSecurityManager:
    """Stands in for FabAirflowSecurityManagerOverride with FAB's mapping logic."""

    def __init__(self, auth_roles_mapping, users=()):
        self.auth_roles_mapping = auth_roles_mapping
        self.users = {user.username: user for user in users}
        self.updated = []
        self.parent_logins = []

    def get_roles_from_keys(self, role_keys):
        keys = set(role_keys)
        return {
            role
            for key, roles in self.auth_roles_mapping.items()
            if key in keys
            for role in roles
        }

    def find_role(self, name):
        return name if name in ("Admin", "Op", "User", "Viewer", "Public") else None

    def find_user(self, username=None):
        return self.users.get(username)

    def update_user(self, user):
        self.updated.append(user.username)

    def auth_user_oauth(self, userinfo, rotate_session_id=True):
        self.parent_logins.append(userinfo["username"])
        return userinfo["username"]


def load_config(env):
    modules = {
        "flask_appbuilder.const": SimpleNamespace(AUTH_DB="db", AUTH_OAUTH="oauth"),
        "flask_appbuilder": SimpleNamespace(expose=lambda *routes: lambda method: method),
        "flask_appbuilder.security.views": SimpleNamespace(AuthOAuthView=object),
        "flask": SimpleNamespace(redirect=None, request=None),
        "airflow.providers.fab.auth_manager.security_manager.override": SimpleNamespace(
            FabAirflowSecurityManagerOverride=FakeSecurityManager
        ),
        "airflow.providers.fab.auth_manager.views.auth_oauth": SimpleNamespace(
            CustomAuthOAuthView=object
        ),
    }
    with patch.dict(os.environ, env, clear=True), patch.dict(sys.modules, modules):
        return runpy.run_path(str(CONFIG))


class AirflowAuthConfigTests(unittest.TestCase):
    def test_sso_disabled_uses_database_auth(self):
        for credentials in ({}, CREDENTIALS):
            with self.subTest(credentials_present=bool(credentials)):
                env = {**credentials, "AIRFLOW_KEYCLOAK_ENABLED": "false"}
                self.assertEqual(load_config(env)["AUTH_TYPE"], "db")

    def test_rejects_missing_or_invalid_sso_flag(self):
        for flag in (None, "", " \t", "yes", "0"):
            for credentials in ({}, CREDENTIALS):
                with self.subTest(flag=flag, credentials_present=bool(credentials)):
                    env = dict(credentials)
                    if flag is not None:
                        env["AIRFLOW_KEYCLOAK_ENABLED"] = flag
                    with self.assertRaisesRegex(RuntimeError, "AIRFLOW_KEYCLOAK_ENABLED"):
                        load_config(env)

    def test_sso_enabled_uses_oauth(self):
        self.assertEqual(load_config(SSO)["AUTH_TYPE"], "oauth")

    def test_sso_enabled_rejects_missing_credentials(self):
        with self.assertRaisesRegex(RuntimeError, "AIRFLOW_KEYCLOAK_CLIENT_SECRET"):
            load_config({"AIRFLOW_KEYCLOAK_ENABLED": "true"})
        for name in CREDENTIALS:
            with self.subTest(missing=name):
                env = {**CREDENTIALS, "AIRFLOW_KEYCLOAK_ENABLED": "true"}
                del env[name]
                with self.assertRaisesRegex(RuntimeError, name):
                    load_config(env)

    def test_sso_enabled_rejects_blank_credentials(self):
        for name in CREDENTIALS:
            for value in ("", " \t"):
                with self.subTest(blank=name, value=value):
                    env = {**CREDENTIALS, "AIRFLOW_KEYCLOAK_ENABLED": "true", name: value}
                    with self.assertRaisesRegex(RuntimeError, name):
                        load_config(env)


class AirflowRoleMappingTests(unittest.TestCase):
    def manager(self, env=None, users=()):
        config = load_config({**SSO, **(env or {})})
        return config, config["SECURITY_MANAGER_CLASS"](config["AUTH_ROLES_MAPPING"], users)

    def test_maps_full_group_paths(self):
        config = load_config({
            **SSO,
            "AIRFLOW_KEYCLOAK_ROLE_GROUPS": json.dumps({
                "Admin": ["airflow-admin", "/platform/ops/"],
                "Op": ["/platform/ops"],
                "Viewer": ["  ", "/airflow-viewer"],
            }),
        })
        self.assertEqual(config["AUTH_ROLES_MAPPING"], {
            "/airflow-admin": ["Admin"],
            "/platform/ops": ["Admin", "Op"],
            "/airflow-viewer": ["Viewer"],
        })

    def test_group_claims_grant_roles_by_exact_path(self):
        _, sm = self.manager()
        for groups, roles in (
            (["/airflow-admin"], ["Admin"]),
            (["/airflow-viewer", "/airflow-op"], ["Op", "Viewer"]),
            (["airflow-admin"], []),
            (["/airflow-admin/contractors"], []),
            (["/team/airflow-admin"], []),
            ([], []),
        ):
            with self.subTest(groups=groups):
                userinfo = {"username": "ada", "role_keys": groups}
                self.assertEqual(sorted(sm._oauth_calculate_user_roles(userinfo)), roles)

    def test_registration_grants_no_role_by_default(self):
        config, sm = self.manager()
        self.assertEqual(config["AUTH_USER_REGISTRATION_ROLE"], "Public")
        self.assertEqual(sm._oauth_calculate_user_roles({"username": "ada", "role_keys": []}), [])

    def test_default_role_is_added_to_every_user(self):
        _, sm = self.manager({"AIRFLOW_AUTH_DEFAULT_ROLE": "Viewer"})
        for groups, roles in (([], ["Viewer"]), (["/airflow-op"], ["Op", "Viewer"])):
            with self.subTest(groups=groups):
                userinfo = {"username": "ada", "role_keys": groups}
                self.assertEqual(sorted(sm._oauth_calculate_user_roles(userinfo)), roles)

    def test_user_with_permitted_group_signs_in(self):
        _, sm = self.manager()
        userinfo = {"username": "ada", "role_keys": ["/airflow-user"]}
        self.assertEqual(sm.auth_user_oauth(userinfo), "ada")
        self.assertEqual(sm.parent_logins, ["ada"])

    def test_user_without_permitted_group_is_denied(self):
        _, sm = self.manager()
        self.assertIsNone(sm.auth_user_oauth({"username": "eve", "role_keys": ["/other"]}))
        self.assertEqual(sm.parent_logins, [])
        self.assertEqual(sm.updated, [])

    def test_denied_login_revokes_existing_roles(self):
        user = SimpleNamespace(username="ada", roles=["Admin"])
        _, sm = self.manager(users=[user])
        self.assertIsNone(sm.auth_user_oauth({"username": "ada", "role_keys": []}))
        self.assertEqual(user.roles, [])
        self.assertEqual(sm.updated, ["ada"])

    def test_requires_role_groups_or_default_role(self):
        for value in (None, "", "{}", '{"Admin": []}'):
            with self.subTest(role_groups=value):
                env = {**CREDENTIALS, "AIRFLOW_KEYCLOAK_ENABLED": "true"}
                if value is not None:
                    env["AIRFLOW_KEYCLOAK_ROLE_GROUPS"] = value
                with self.assertRaisesRegex(RuntimeError, "roleGroups or defaultRole"):
                    load_config(env)
        env = {**CREDENTIALS, "AIRFLOW_KEYCLOAK_ENABLED": "true", "AIRFLOW_AUTH_DEFAULT_ROLE": "Viewer"}
        self.assertEqual(load_config(env)["AUTH_ROLES_MAPPING"], {})

    def test_rejects_malformed_role_groups(self):
        for value in ("not json", "[]", '{"Admin": "airflow-admin"}'):
            with self.subTest(role_groups=value):
                with self.assertRaisesRegex(RuntimeError, "AIRFLOW_KEYCLOAK_ROLE_GROUPS"):
                    load_config({**SSO, "AIRFLOW_KEYCLOAK_ROLE_GROUPS": value})


if __name__ == "__main__":
    unittest.main()
