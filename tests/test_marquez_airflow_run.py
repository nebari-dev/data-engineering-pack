import importlib.util
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.error import HTTPError


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/check-marquez-airflow-run.py"
SPEC = importlib.util.spec_from_file_location("check_marquez_airflow_run", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class MarquezAirflowRunTest(unittest.TestCase):
    def check(self, runs):
        response = io.BytesIO(json.dumps({"runs": runs}).encode())
        with patch.object(MODULE.urllib.request, "urlopen", return_value=response) as urlopen:
            found = MODULE.has_completed_run("marquez", "data-platform", "smoke", "current")
        urlopen.assert_called_once_with(
            "http://marquez:80/api/v1/namespaces/data-platform/jobs/smoke/runs?limit=100",
            timeout=30,
        )
        return found

    def test_rejects_historical_and_incomplete_runs(self):
        self.assertFalse(self.check([
            {"state": "COMPLETED", "facets": {"airflowDagRun": {
                "dagRun": {"dag_id": "smoke", "run_id": "historical"}}}},
            {"state": "RUNNING", "facets": {"airflowDagRun": {
                "dagRun": {"dag_id": "smoke", "run_id": "current"}}}},
        ]))

    def test_accepts_current_completed_run(self):
        self.assertTrue(self.check([
            {"state": "COMPLETED", "facets": {"airflowDagRun": {
                "dagRun": {"dag_id": "smoke", "run_id": "current"}}}},
        ]))

    def test_waits_for_job_creation(self):
        error = HTTPError("http://marquez", 404, "Not Found", {}, None)
        with patch.object(MODULE.urllib.request, "urlopen", side_effect=error):
            self.assertFalse(MODULE.has_completed_run("marquez", "data-platform", "smoke", "current"))


if __name__ == "__main__":
    unittest.main()
