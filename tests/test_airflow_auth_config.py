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


def load_config(env):
    modules = {
        "flask_appbuilder.const": SimpleNamespace(AUTH_DB="db", AUTH_OAUTH="oauth"),
        "flask_appbuilder": SimpleNamespace(expose=lambda *routes: lambda method: method),
        "flask_appbuilder.security.views": SimpleNamespace(AuthOAuthView=object),
        "flask": SimpleNamespace(redirect=None, request=None),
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
        env = {**CREDENTIALS, "AIRFLOW_KEYCLOAK_ENABLED": "true"}
        self.assertEqual(load_config(env)["AUTH_TYPE"], "oauth")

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


if __name__ == "__main__":
    unittest.main()
