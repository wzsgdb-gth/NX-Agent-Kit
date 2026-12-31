"""Runner discovery using only disposable local directory layouts."""
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

if __package__:
    from . import runner_path
else:
    import runner_path


class RunnerPath(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve() / "NX test"
        self.root.mkdir()
        self.primary = self.root / "NXBIN/run_journal.exe"
        self.legacy = self.root / "UGII/run_journal.exe"
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("offline only")))

    def add_legacy(self):
        self.legacy.parent.mkdir()
        self.legacy.touch()

    def reject(self):
        with self.assertRaisesRegex(ValueError, "check_runner_path"):
            runner_path.select(self.root)

    def test_only_missing_entries_allow_fallback(self):
        self.reject()
        self.add_legacy()
        self.assertEqual(runner_path.select(self.root), self.legacy)
        self.primary.parent.mkdir()
        self.assertEqual(runner_path.select(self.root), self.legacy)
        self.primary.touch()
        self.assertEqual(runner_path.select(self.root), self.primary)

    def test_modern_layout(self):
        self.primary.parent.mkdir()
        self.primary.touch()
        self.assertEqual(runner_path.select(self.root), self.primary)

    def test_bad_folder_or_file_blocks_fallback(self):
        self.add_legacy()
        self.primary.parent.touch()
        self.reject()
        self.primary.parent.unlink()
        self.primary.mkdir(parents=True)
        self.reject()

    def test_inaccessible_primary_blocks_fallback(self):
        self.add_legacy()
        self.primary.parent.mkdir()
        original = Path.lstat

        def denied(path):
            if path == self.primary:
                raise PermissionError()
            return original(path)

        with patch.object(Path, "lstat", denied):
            self.reject()

    def test_reparse_points_are_never_followed(self):
        self.add_legacy()
        self.primary.parent.mkdir()
        self.primary.touch()
        original = Path.lstat
        for blocked in (self.root.parent, self.root, self.primary.parent, self.primary):
            def marked(path):
                info = original(path)
                if path == blocked:
                    return SimpleNamespace(st_mode=info.st_mode, st_nlink=info.st_nlink,
                                           st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
                return info

            with self.subTest(blocked=blocked), patch.object(Path, "lstat", marked):
                self.reject()

    def test_nonlocal_or_ambiguous_root(self):
        self.add_legacy()
        for root in (None, str(self.root), Path("NX"), Path("//server/share/NX"),
                     self.root / "unused" / "..", self.root / "folder:stream"):
            with self.subTest(root=root), self.assertRaises(ValueError):
                runner_path.select(root)
