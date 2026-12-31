# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import io
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import community_wizard as wizard


class CommunityWizard(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve() / "中文 目录"
        self.repo = self.base / "源码"
        self.target = "example/nx-adapter"
        self.source = f"https://github.com/{self.target}/commit/" + "a" * 40
        self.build = "1872.1500.0.0"
        self.files = {"LICENSE": b"Example", "adapter.py": b"BUILD = 1872"}
        self.enterContext(patch("community_wizard.adapters.adapt.discover", return_value=[self.base]))
        self.query = self.enterContext(patch("community_wizard.adapters.operation", side_effect=self.probe))
        self.read = self.enterContext(patch("community_wizard.adapters.read_snapshot",
                                           return_value=("a" * 40, self.files)))
        self.upload = self.enterContext(patch("community_upload.upload", return_value=self.source))
        self.browser = self.enterContext(patch("local_adapters.webbrowser.open", return_value=True))
        self.send = ["2", "1", f'"{self.repo}"', self.target]

    def probe(self, args):
        if args.command == "status":
            return {"active": 1 if args.role == "model" else None}
        self.assertEqual(args.command, "share")
        self.assertEqual(args.role, "model")
        return {"installations": [{"build": self.build}]}, {"role": args.role, "guide": False}

    def invoke(self, inputs, expected=0):
        buf = io.StringIO()
        with redirect_stdout(buf), patch("builtins.input", side_effect=inputs):
            self.assertEqual(wizard.main(), expected)
        return buf.getvalue()

    def test_open_once_only_after_confirmation(self):
        text = self.invoke(["1", "1", "y"])
        self.assertIn(self.build, text)
        self.upload.assert_not_called()
        self.read.assert_not_called()
        self.browser.assert_called_once()
        url = self.browser.call_args.args[0]
        self.assertTrue(url.startswith("https://github.com/wzsgdb-gth/NX-Agent-Kit/issues/new?"))
        self.assertNotIn(str(self.base), url)

    def test_default_cancel_at_every_step(self):
        self.invoke([""])
        self.query.assert_not_called()
        self.invoke(["1", ""])
        self.invoke(["1", "1", ""])
        self.invoke([*self.send, ""])
        self.invoke([*self.send, "Y"])
        self.invoke([*self.send, "example/something-else"])
        self.invoke([EOFError()])
        self.upload.assert_not_called()
        self.browser.assert_not_called()

    def test_new_public_repo_does_not_imply_open(self):
        text = self.invoke([*self.send, self.target, ""])
        self.assertIn("adapter.py", text)
        self.assertIn(self.source, text)
        self.assertIn("不会撤回", text)
        self.assertEqual(self.read.call_args.args[0], self.repo)
        self.upload.assert_called_once()
        self.browser.assert_not_called()

    def test_upload_and_open_separately(self):
        self.invoke([*self.send, self.target, "Y"])
        self.upload.assert_called_once()
        self.browser.assert_called_once()

    def test_failure_never_retries(self):
        self.upload.side_effect = RuntimeError("private details")
        text = self.invoke([*self.send, self.target], 1)
        self.assertNotIn("private details", text)
        self.assertIn("请勿直接重试", text)
        self.upload.assert_called_once()
        self.browser.assert_not_called()

    def test_changed_review(self):
        self.read.side_effect = [("a" * 40, self.files), ("b" * 40, self.files)]
        self.invoke([*self.send, self.target], 1)
        self.upload.assert_not_called()
        self.browser.assert_not_called()

    def test_changed_profile(self):
        def changed(args):
            value = self.probe(args)
            if args.command == "share":
                self.build = "2612.1700.0.0"
            return value
        self.query.side_effect = changed
        self.invoke(["1", "1", "Y"], 1)
        self.browser.assert_not_called()

    def test_missing_activation(self):
        self.query.side_effect = lambda args: {"active": None}
        self.assertIn("LOCAL_ADAPTERS.md", self.invoke(["1", "1"], 1))
        self.read.assert_not_called()
        self.upload.assert_not_called()
        self.browser.assert_not_called()
