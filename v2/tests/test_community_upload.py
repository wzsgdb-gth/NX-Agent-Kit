import json
import unittest
import shutil
import tempfile
from unittest.mock import patch

import community_upload as upload


class Upload(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(patch("community_upload.tempfile.TemporaryDirectory"))
        temp.return_value.__enter__.return_value = "/temp/mock"
        self.files = {"adapter.py": b"def adapt(version): return {'version': version}",
                      "LICENSE": b"MIT"}
        self.target = "example/nx-adapter"
        self.sha = "a" * 40
        self.commands = []
        self.account = dict(login="example", id=1, type="User")
        self.repo = dict(id=2, full_name=self.target, private=False, fork=False,
                         default_branch="main", owner={"id": 1})
        self.remote = self.repo.copy()
        self.ref = {"object": {"sha": self.sha}}
        self.process = self.enterContext(patch("community_upload.subprocess.check_output",
                                               side_effect=self.fake))

    def fake(self, args, **kwargs):
        self.commands.append(args)
        if "ls-remote" in args:
            return getattr(self, "refs", b"")
        if args[0] == "git":
            return self.sha.encode() + b"\n"
        self.assertEqual(args[:4], ["gh", "api", "--hostname", "github.com"])
        responses = {"user": self.account, "user/repos": self.repo,
                     "repos/" + self.target: self.remote,
                     "repos/" + self.target + "/git/ref/heads/main": self.ref}
        if args[4] == "user/repos":
            self.assertEqual(json.loads(kwargs["input"]), dict(name="nx-adapter",
                                                              private=False, auto_init=False))
        return json.dumps(responses[args[4]]).encode()

    def confirm(self):
        preview = upload.prepare(self.files, self.target)
        return upload.upload(self.files, self.target, preview["digest"])

    def test_digest(self):
        result = upload.prepare(self.files, self.target)
        self.assertEqual(result["visibility"], "public")
        self.assertEqual(result, upload.prepare(dict(reversed(self.files.items())), self.target))
        self.assertNotIn("def adapt", str(result))
        with self.assertRaises(ValueError):
            upload.upload(self.files, "example/new", result["digest"])
        self.files["LICENSE"] = b"MIT updated"
        with self.assertRaises(ValueError):
            upload.upload(self.files, self.target, result["digest"])
        self.process.assert_not_called()

    def test_independent_only(self):
        for target in ("example/NX-Agent-Kit", "bad path", "example/example", "example/a.git",
                       "example/../test", "example/example.github.io"):
            with self.assertRaises(ValueError):
                upload.prepare(self.files, target)
        self.files["private.prt"] = b"model"
        with self.assertRaises(ValueError):
            self.confirm()
        self.process.assert_not_called()

    def test_success(self):
        self.assertEqual(self.confirm(), f"https://github.com/{self.target}/commit/{self.sha}")
        blobs = [call.kwargs["input"] for call in self.process.call_args_list
                 if "hash-object" in call.args[0]]
        self.assertCountEqual(blobs, list(self.files.values()))
        pushes = [cmd for cmd in self.commands if "push" in cmd]
        self.assertEqual(len(pushes), 1)
        self.assertIn("--force-with-lease=refs/heads/main:", pushes[0])
        self.assertIn(self.sha + ":refs/heads/main", pushes[0])
        self.assertIn("https://github.com/example/nx-adapter.git", pushes[0])
        self.assertFalse(any("issues" in str(cmd) for cmd in self.commands))

    def test_nonempty_target_never_pushed(self):
        self.refs = b"unexpected ref"
        with self.assertRaisesRegex(upload.PublicationError, "检查空仓库"):
            self.confirm()
        self.assertFalse(any("push" in cmd for cmd in self.commands))

    def test_wrong_account(self):
        self.account["login"] = "different"
        with self.assertRaises(RuntimeError):
            self.confirm()
        self.assertFalse(any("user/repos" in cmd for cmd in self.commands))

    def test_repository_mismatch(self):
        self.remote["id"] = 3
        with self.assertRaisesRegex(RuntimeError, "not confirmed"):
            self.confirm()
        self.assertFalse(any("push" in cmd for cmd in self.commands))

    def test_create_refused(self):
        self.repo = {"message": "already exists"}
        with self.assertRaisesRegex(RuntimeError, "already exist"):
            self.confirm()
        self.assertFalse(any("push" in cmd for cmd in self.commands))

    def test_remote_ref_mismatch(self):
        self.ref = {"object": {"sha": "1" * 40}}
        with self.assertRaisesRegex(RuntimeError, "not confirmed"):
            self.confirm()


@unittest.skipUnless(shutil.which("git"), "Git required")
class OfflineSnapshot(unittest.TestCase):
    def test_bare_commit_is_exact_and_history_free(self):
        files = {"src/adapter.py": b"BUILD = 1872\r\n", "LICENSE": b"Example"}
        with tempfile.TemporaryDirectory() as cwd:
            commit = upload._snapshot(cwd, files)
            def git(*args):
                return upload._run(cwd, ["git", *args])
            self.assertEqual(git("rev-list", "--count", commit).strip(), b"1")
            self.assertEqual(git("ls-tree", "-r", "--name-only", commit).decode().splitlines(),
                             sorted(files))
            for name, data in files.items():
                self.assertEqual(git("cat-file", "blob", commit + ":" + name), data)

    def test_local_publication_does_not_replace_branch(self):
        target = "sample/adapter-1872"
        files = {"adapter.py": b"BUILD = 1872", "LICENSE": b"Example"}
        user = {"id": 77, "login": "sample", "type": "User"}
        metadata = dict(owner=user, id=42, private=False, full_name=target,
                        default_branch="main", fork=False)
        run = upload._run
        with tempfile.TemporaryDirectory() as remote:
            run(remote, ["git", "init", "--bare", "--template=", "."])

            def head():
                return run(remote, ["git", "rev-parse", "refs/heads/main"]).decode().strip()

            def api(cwd, endpoint, body=None):
                if endpoint == "user":
                    return user
                if endpoint.endswith("/git/ref/heads/main"):
                    return {"object": {"sha": head()}}
                return metadata

            def offline(cwd, args, payload=b""):
                self.assertEqual(args[0], "git")
                if "ls-remote" in args:
                    args = ["git", "ls-remote", remote]
                if "push" in args:
                    self.assertEqual(args[-2], "https://github.com/" + target + ".git")
                    args = ["git", "push", args[-3], remote, args[-1]]
                return run(cwd, args, payload)

            with patch.object(upload, "_run", offline), patch.object(upload, "_api", api):
                def publish():
                    return upload.upload(files, target, upload.prepare(files, target)["digest"])
                url = publish()
                initial = head()
                self.assertEqual(url, "https://github.com/" + target + "/commit/" + initial)
                files["adapter.py"] = b"BUILD = 2612"
                with self.assertRaises(RuntimeError):
                    publish()
                self.assertEqual(head(), initial)
