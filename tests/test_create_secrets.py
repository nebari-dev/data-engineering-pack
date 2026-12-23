import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'examples/argocd/create-secrets.sh'


class CreateSecretsTest(unittest.TestCase):
    def test_broker_uses_generated_redis_password(self):
        with tempfile.TemporaryDirectory() as tmp:
            kubectl = Path(tmp) / 'kubectl'
            kubectl.write_text('#!/bin/sh\necho "$*"\n')
            kubectl.chmod(0o755)
            result = subprocess.run(
                ['bash', str(SCRIPT), 'test-pack'],
                env={**os.environ, 'PATH': tmp + os.pathsep + os.environ['PATH']},
                text=True, capture_output=True, check=True,
            )

        secrets = {}
        for line in result.stdout.splitlines():
            args = line.split()
            self.assertEqual(args[:5], ['-n', 'test-pack', 'create', 'secret', 'generic'])
            secrets[args[5]] = dict(arg.removeprefix('--from-literal=').split('=', 1)
                                    for arg in args[6:])
        self.assertEqual(len(secrets), 6)
        password = secrets['data-eng-airflow-redis']['password']
        self.assertTrue(password)
        self.assertEqual(secrets['data-eng-airflow-broker-url']['connection'],
                         f'redis://:{password}@data-eng-redis:6379/0')


if __name__ == '__main__':
    unittest.main()
