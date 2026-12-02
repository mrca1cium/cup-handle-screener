"""Verify the real runner's post-batch contract with fake Git and no HTTP."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import requests
from screener import data


class TransportClassificationTests(unittest.TestCase):
    def test_connection_reset_and_timeout_are_transient(self):
        for error in (requests.ConnectionError("reset"), requests.Timeout("timeout")):
            with self.subTest(error=type(error).__name__), patch.dict(os.environ, STASHGAMMA_API_KEY="offline"), \
                 patch.object(data.SESSION, "get", side_effect=error):
                with self.assertRaises(data.StashGammaTransientError):
                    data._stashgamma("ABC", "2y")

    def test_tls_and_auth_failures_are_not_transient(self):
        with patch.dict(os.environ, STASHGAMMA_API_KEY="offline"), \
             patch.object(data.SESSION, "get", side_effect=requests.exceptions.SSLError("certificate")):
            with self.assertRaises(data.StashGammaError) as raised:
                data._stashgamma("ABC", "2y")
            self.assertNotIsInstance(raised.exception, data.StashGammaTransientError)
        for code in (401, 403):
            with self.subTest(code=code), patch.dict(os.environ, STASHGAMMA_API_KEY="offline"), \
                 patch.object(data.SESSION, "get", return_value=Mock(status_code=code)):
                with self.assertRaises(data.StashGammaError) as raised:
                    data._stashgamma("ABC", "2y")
                self.assertNotIsInstance(raised.exception, data.StashGammaTransientError)

    def test_server_failure_preserves_twelve_data_cost(self):
        response = Mock(status_code=503, headers={"api-credits-request": "1"})
        with patch.dict(os.environ, TWELVEDATA_API_KEY="offline"), \
             patch.object(data.SESSION, "get", return_value=response):
            with self.assertRaises(data.TwelveDataTransientError):
                data._twelvedata("ABC")
        self.assertEqual(data.get_twelvedata_credit_state()[0], 1)


class RunnerContractTests(unittest.TestCase):
    def test_complete_partial_and_unsafe_exit_paths(self):
        source = (Path(__file__).resolve().parents[1] / "scripts/run_stashgamma_batch.sh").read_text()
        body = source[source.index("# Only mark the scheduled slot handled"):]
        body = body.replace("/usr/bin/git", "fake_git")
        prefix = '''set -euo pipefail
fake_git() {
 echo "$*" >> "$ROOT/git-calls"
 case "$1" in
 diff) return 1 ;;
 rev-parse) echo unchanged ;;
 esac
 return 0
}
'''
        for status in (0, 1, 2):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "scripts").mkdir()
                (root / "scripts/build_website_from_cache.py").write_text(
                    "from pathlib import Path\nPath('build-complete').touch()\n")
                env = dict(os.environ, ROOT=str(root), PYTHON=sys.executable,
                           STATE_FILE=str(root / "schedule.json"), SCHEDULE_SLOT="fixture",
                           STATUS=str(status))
                result = subprocess.run(["bash", "-c", prefix + body], env=env,
                                        cwd=root, capture_output=True, text=True)
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertEqual((root / "build-complete").exists(), status != 2)
                self.assertEqual((root / "schedule.json").exists(), status != 2)
                calls = (root / "git-calls").read_text() if (root / "git-calls").exists() else ""
                self.assertEqual("push origin main" in calls, status != 2)
