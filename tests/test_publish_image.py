import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/publish-ci-image.sh"
REPOSITORY = "ghcr.io/nebari-dev/data-engineering-pack/dagster"
TAGGED_IMAGE = f"{REPOSITORY}:sha-1234567"
DIGEST = "sha256:" + "a" * 64


class PublishImageTest(unittest.TestCase):
    def run_helper(self, *args, registry_digest=DIGEST):
        bash = shutil.which("bash")
        with tempfile.TemporaryDirectory() as directory:
            skopeo = Path(directory) / "skopeo"
            skopeo.write_text("""#!/bin/sh
if [ "$#" -ne 6 ] || [ "$*" != "inspect --no-creds --no-tags --format {{.Digest}} $TEST_IMAGE" ]; then
    printf '%s\n' "Unexpected Skopeo arguments: $*" >&2
    exit 1
fi
printf '%s\n' "$TEST_DIGEST"
""")
            skopeo.chmod(0o755)
            env = dict(
                os.environ, PATH=directory, TEST_IMAGE=f"docker://{TAGGED_IMAGE}",
                TEST_DIGEST=registry_digest, GHCR_IMAGE=REPOSITORY,
                GITHUB_SHA="1234567890abcdef1234567890abcdef12345678",
            )
            return subprocess.run(
                [bash, "-eo", "pipefail", "-c", 'source "$1"\nshift\n"$@"',
                 "publish-image-test", str(SCRIPT), *args],
                env=env, text=True, capture_output=True,
            )

    def test_returns_reference_for_matching_digest(self):
        result = self.run_helper("verify_published_image", TAGGED_IMAGE, DIGEST)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f"{REPOSITORY}@{DIGEST}\n")

    def test_rejects_mismatching_digest(self):
        result = self.run_helper(
            "verify_published_image", TAGGED_IMAGE, DIGEST, registry_digest="sha256:" + "b" * 64,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Digest mismatch", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_rejects_malformed_digest(self):
        result = self.run_helper(
            "verify_published_image", TAGGED_IMAGE, DIGEST, registry_digest="sha256:abc",
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Invalid digest", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_formats_default_and_prefixed_tags(self):
        for args, tag in (((), "sha-1234567"), (("ukeire-",), "ukeire-sha-1234567")):
            with self.subTest(tag=tag):
                result = self.run_helper("ghcr_ref", *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, f"{REPOSITORY}:{tag}\n")


if __name__ == "__main__":
    unittest.main()
