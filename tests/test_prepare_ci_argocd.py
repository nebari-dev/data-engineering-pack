import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/prepare-ci-argocd.sh'
EXAMPLE = ROOT / 'examples/argocd/application.yaml'


def to_json(path):
    return json.loads(subprocess.run(
        ['yq', '-o=json', '.', str(path)], check=True, text=True, capture_output=True,
    ).stdout)


class PrepareCiArgocdTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which('yq'), 'yq is required')
    def test_application_differs_from_example_only_for_the_cluster(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'application.yaml'
            subprocess.run(
                ['bash', str(SCRIPT), str(output)], check=True,
                env={**os.environ, 'SKIP_CLUSTER': 'true', 'NAMESPACE': 'test-pack',
                     'NEBARI_BASE_DOMAIN': 'nebari.local',
                     'REPO_URL': 'https://github.com/example/fork.git'},
            )
            rendered = to_json(output)
            example = to_json(EXAMPLE)
            values = json.loads(subprocess.run(
                ['yq', '-o=json', '.'], check=True, text=True, capture_output=True,
                input=rendered['spec']['source']['helm'].pop('values'),
            ).stdout)
            example_values = json.loads(subprocess.run(
                ['yq', '-o=json', '.'], check=True, text=True, capture_output=True,
                input=example['spec']['source']['helm'].pop('values'),
            ).stdout)

        self.assertEqual(values['global']['nebari']['baseDomain'], 'nebari.local')
        values['global']['nebari']['baseDomain'] = example_values['global']['nebari']['baseDomain']
        self.assertEqual(values, example_values)

        self.assertEqual(rendered['spec']['destination']['namespace'], 'test-pack')
        example['spec']['destination']['namespace'] = 'test-pack'
        source = rendered['spec']['source']
        self.assertEqual(source['repoURL'], 'https://github.com/example/fork.git')
        self.assertEqual(source['helm']['valueFiles'],
                         ['values-nebari.yaml', 'values-nebari-ca.yaml', 'values-argocd.yaml'])
        source['repoURL'] = example['spec']['source']['repoURL']
        source['helm']['valueFiles'] = example['spec']['source']['helm']['valueFiles']
        self.assertEqual(rendered, example)

    def test_missing_inputs_print_usage(self):
        result = subprocess.run(
            ['bash', str(SCRIPT)], text=True, capture_output=True,
            env={**os.environ, 'SKIP_CLUSTER': 'true'},
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn('Usage:', result.stderr)


if __name__ == '__main__':
    unittest.main()
