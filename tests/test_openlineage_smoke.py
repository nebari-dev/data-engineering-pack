import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid


ROOT = Path(__file__).resolve().parents[1]

# Execute the Python sent to kubectl without a cluster or network access.
POD_RUNNER = """
import io
import json
import sys
from unittest.mock import patch

args = sys.argv[1:]
assert args[:8] == [
    '-n', 'smoke-test', 'exec', '-i', 'deploy/test-release-api-server',
    '-c', 'api-server', '--',
], args
assert args[8:10] == ['python', '-'], args
sys.argv = args[9:]
requests = []

def urlopen(request, timeout):
    requests.append(request)
    response = io.BytesIO(b'{"id": {"name": "smoke-job"}}')
    response.status = 200
    return response

with patch('urllib.request.urlopen', side_effect=urlopen):
    exec(compile(sys.stdin.read(), '<pod-script>', 'exec'))

assert len(requests) == 2, requests
assert requests[0].method == 'POST'
assert requests[0].full_url == 'http://test-release-marquez:80/api/v1/lineage'
assert requests[1].endswith('/namespaces/nebari-pack-smoke/jobs/nebari_pack_smoke')
print(json.dumps(json.loads(requests[0].data)))
"""


class OpenLineageSmokeTest(unittest.TestCase):
    def run_smoke(self, run_id=None):
        env = {key: value for key, value in os.environ.items()
               if not key.startswith('OPENLINEAGE_')}
        env.pop('MARQUEZ_SERVICE', None)
        env.update(
            NAMESPACE='smoke-test', RELEASE_NAME='test-release',
            TEST_PYTHON=sys.executable, TEST_POD_RUNNER=POD_RUNNER,
            TEST_SMOKE_SCRIPT=str(ROOT / 'scripts/emit-openlineage-smoke.sh'),
        )
        if run_id is not None:
            env['OPENLINEAGE_RUN_ID'] = run_id
        # Only date is available on the host: no cat, uuidgen, or host Python.
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, 'date').symlink_to(shutil.which('date'))
            env['PATH'] = directory
            result = subprocess.run(
                [shutil.which('bash'), '-c', '''
kubectl() { "$TEST_PYTHON" -c "$TEST_POD_RUNNER" "$@"; }
source "$TEST_SMOKE_SCRIPT"
'''], env=env, text=True, capture_output=True, check=True,
            )
        self.assertEqual(result.stderr, '')
        summary, event = map(json.loads, result.stdout.splitlines())
        self.assertEqual(summary['status'], 'ok')
        self.assertEqual(summary['runId'], event['run']['runId'])
        self.assertEqual(event['eventType'], 'COMPLETE')
        self.assertEqual(event['job']['name'], 'nebari_pack_smoke')
        return event['run']['runId']

    def test_generates_uuid_without_host_uuid_tools(self):
        first = self.run_smoke()
        self.assertEqual(uuid.UUID(first).version, 4)
        self.assertNotEqual(first, self.run_smoke())

    def test_preserves_explicit_run_id(self):
        run_id = 'ceab06fb-1f21-492e-a239-caa8e1bb9c71'
        self.assertEqual(self.run_smoke(run_id), run_id)

    def test_empty_override_generates_uuid(self):
        self.assertEqual(uuid.UUID(self.run_smoke('')).version, 4)


if __name__ == '__main__':
    unittest.main()
