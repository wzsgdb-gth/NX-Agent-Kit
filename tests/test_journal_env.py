import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from src import journal_env


@skipUnless(os.name == "nt", "Windows NX runner")
class JournalEnvironmentTests(TestCase):
    def test_explicit_environment_wins(self):
        settings = {"SPLM_LICENSE_SERVER": "client-setting", "TEMP": "a", "TMP": "b"}
        with patch.dict(os.environ, settings, clear=True), \
                patch.object(journal_env, "_configured_license") as lookup:
            self.assertEqual(journal_env.journal_environment("."), settings)
            lookup.assert_not_called()

    def test_filtered_client_and_private_job_temp(self):
        with TemporaryDirectory() as job, patch.dict(os.environ, {}, clear=True), \
                patch.object(journal_env, "_configured_license", return_value="local-setting"):
            env = journal_env.journal_environment(job)
            self.assertEqual(env["SPLM_LICENSE_SERVER"], "local-setting")
            self.assertEqual(env["TEMP"], env["TMP"])
            self.assertEqual(Path(env["TEMP"]), Path(job).resolve() / "temp")
            self.assertTrue(Path(env["TMP"]).is_dir())
            self.assertFalse(os.environ)

    def test_no_license_is_not_invented(self):
        with patch.dict(os.environ, {"TMP": "provided"}, clear=True), \
                patch.object(journal_env, "_configured_license", return_value=None):
            env = journal_env.journal_environment(".")
            self.assertNotIn("SPLM_LICENSE_SERVER", env)
            self.assertEqual(env["TEMP"], "provided")
