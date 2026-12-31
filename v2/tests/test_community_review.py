import unittest

from community_review import review


BASE = {"adapter.py": b"def adapt(version): return {'version': version}", "LICENSE": b"MIT"}


class ReviewTests(unittest.TestCase):
    def test_portable_snapshot(self):
        files = {**BASE, "src/map.py": b"BUILD = 1872", "README.md": "适配说明".encode()}
        result = review(files)
        self.assertEqual(result, review(dict(reversed(list(files.items())))))
        self.assertEqual(result["python_files"], 2)
        self.assertEqual(result["file_count"], 4)
        self.assertFalse(result["execution_verified"])
        self.assertEqual(len(result["sha256"]), 64)
        for changed in ({**files, "LICENSE": b"MIT\n"}, {**files, "extra.md": b""}):
            self.assertNotEqual(review(changed)["sha256"], result["sha256"])

    def test_review_never_runs_calculations(self):
        self.assertFalse(review({**BASE, "data.py": b"VALUE = 1 / 0"})["execution_verified"])

    def test_reject_out_of_scope_python(self):
        for source in ("import NXOpen", "import os", "f()", "def f(): return x.value",
                       "a[0] = 7", "@decorator\ndef transform(x): return x", "return 1",
                       "a = [n for n in numbers]", "x = b'data'", "def bad("):
            with self.subTest(source=source), self.assertRaises(ValueError):
                review({**BASE, "src/extra.py": source.encode()})

    def test_path_policy(self):
        for path in ("../bad.py", "C:/src/a.py", "/bad.py", "x//a.py", "x./a.py",
                     "sub\\x.py", ".git/config.md", ".github/workflows/a.md",
                     "x.prt", "NUL.py", "ADAPTER.py", "adapter.py/nested.py", "x\x00.md"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                review({**BASE, path: b"X = 1"})

    def test_private_data_redacted(self):
        for text in ("password: private_example", "https://private_example@localhost",
                     "private_example@example.com", r"C:\Users\private_example",
                     "private_example\u202e", "private_example\n# API_KEY = ''"):
            with self.assertRaises(ValueError) as caught:
                review({**BASE, "doc.md": text.encode()})
            self.assertNotIn("private_example", str(caught.exception))
        with self.assertRaises(ValueError):
            review({**BASE, "data.py": br"x = 'token\x3dprivate_example'"})

    def test_limits(self):
        for files in (None, {}, {"README.md": b""}, {"x.py": b"ELEVEN=11"},
                      {**BASE, "LICENSE": b" "}, {**BASE, "doc.md": b"\xff"},
                      {**BASE, "doc.md": b"1" * 131073}, {**BASE, "doc.md": "no"},
                      {**BASE, **{f"{n}.md": b"" for n in range(63)}},
                      {**BASE, **{f"{n}.md": b"1" * 131072 for n in range(8)}}):
            with self.assertRaises(ValueError):
                review(files)
