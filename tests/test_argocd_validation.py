import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/validate-local-argocd.sh'
REVISION = '1' * 40
TOKEN = 'validation-operation'

# Execute complete helper with local command doubles. No cluster or network access.
COMMAND = '''
import json
import os
from pathlib import Path
import sys

name = Path(sys.argv[0]).name
args = sys.argv[1:]
if name == 'git':
    print(os.environ['TEST_REVISION'])
elif name == 'node':
    print(os.environ['TEST_TOKEN'])
elif name == 'curl':
    print('302')
elif name == 'kubectl':
    if 'apply' in args:
        sys.stdin.read()
    elif 'patch' in args:
        patch = json.loads(args[args.index('-p') + 1])
        assert patch['status']['operationState'] is None
        assert patch['metadata']['resourceVersion'] == '123'
        operation = patch['operation']
        assert operation['initiatedBy']['username'] == os.environ['TEST_TOKEN']
        assert operation['sync']['revision'] == os.environ['TEST_REVISION']
        assert operation['sync']['syncStrategy'] == {'hook': {}}
    elif 'get' in args and 'application' in args:
        query = args[-1]
        if 'metadata.resourceVersion' in query:
            print('123||Succeeded')
        elif 'operation.initiatedBy.username' in query:
            path = Path('polls')
            index = int(path.read_text()) if path.exists() else 0
            states = json.loads(os.environ['TEST_STATES'])
            print(states[min(index, len(states) - 1)])
            path.write_text(str(index + 1))
        else:
            print('Controlled hook failure')
'''


class ArgoValidationTest(unittest.TestCase):
    def run_validation(self, states):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            binaries = root / 'bin'
            binaries.mkdir()
            for name in ('kubectl', 'git', 'node', 'curl', 'sleep'):
                path = binaries / name
                path.write_text(f'#!{sys.executable}\n' + COMMAND)
                path.chmod(0o755)
            scripts = root / 'scripts'
            scripts.mkdir()
            for name in ('emit-openlineage-smoke.sh', 'validate-nebari-browser.cjs'):
                path = scripts / name
                path.write_text('#!/bin/sh\nexit 0\n')
                path.chmod(0o755)
            env = dict(os.environ, PATH=str(binaries) + os.pathsep + os.environ['PATH'],
                       NEBARI_BASE_DOMAIN='test.invalid', REPO_URL='unused',
                       TARGET_REVISION=REVISION, KEEP_ARGOCD_APP='true', TIMEOUT_SECONDS='10',
                       TEST_REVISION=REVISION, TEST_TOKEN=TOKEN, TEST_STATES=json.dumps(states))
            result = subprocess.run([shutil.which('bash'), str(SCRIPT)], cwd=root, env=env,
                                    capture_output=True, text=True, timeout=5)
            return result, int((root / 'polls').read_text())

    def test_requires_matching_completed_operation_and_revision(self):
        ready = [TOKEN, 'Succeeded', 'Synced', 'Healthy', REVISION, REVISION, '']
        states = []
        for index, value in ((0, 'previous-operation'), (4, '2' * 40),
                             (5, '2' * 40), (6, '{"sync":{}}')):
            stale = ready.copy()
            stale[index] = value
            states.append('|'.join(stale))
        states.append('|'.join(ready))
        result, polls = self.run_validation(states)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(polls, len(states))
        self.assertIn('ArgoCD validation completed successfully', result.stdout)

    def test_matching_failure_stops_validation(self):
        for phase in ('Failed', 'Error'):
            with self.subTest(phase=phase):
                state = '|'.join([TOKEN, phase, 'Synced', 'Healthy', REVISION, REVISION, ''])
                result, polls = self.run_validation([state])
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(polls, 1)
                self.assertIn(f'Argo synchronization {phase}', result.stderr)
                self.assertNotIn('ArgoCD validation completed successfully', result.stdout)


if __name__ == '__main__':
    unittest.main()
