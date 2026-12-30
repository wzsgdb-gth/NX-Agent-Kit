"""Offline checks for the per-item batch gate. No dependency on a real NX session."""
import copy
import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import batch_audit as audit
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import batch_audit as audit


if __package__:
    from . import cylinder_fixture as fixture
else:
    import cylinder_fixture as fixture


class BatchAudit(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.folder = Path(folder).resolve()
        self.raw = Path(__file__).resolve().with_name("flange.json").read_bytes()
        self.request = self.folder / "request.json"
        self.receipt = self.folder / "receipt.json"
        self.model = self.folder / "model.prt"
        self.request.write_bytes(self.raw)
        self.model.write_bytes(b"fixture flange")
        self.reply = dict(protocol="nxak.build/1", engine="background", status="verified",
                          request_id=json.loads(self.raw)["request_id"], retry_allowed=False,
                          changes=["job_directory","model.prt"], error=None, recovery="none",
                          request_sha256=hashlib.sha256(self.raw).hexdigest(),
                          model_sha256=hashlib.sha256(self.model.read_bytes()).hexdigest(),
                          measured=dict(units="mm", solid_count=1, face_count=8, cylinders=fixture.cylinders(),
                                        bounds=[-40,-40,0,40,40,10], volume_mm3=13110*math.pi))
        self.write(self.reply)
        for name in ("build", "reopen", "launch"):
            self.enterContext(patch.object(audit.build, name, side_effect=AssertionError("audit only")))

    def write(self, data):
        self.receipt.write_text(json.dumps(data), encoding="utf8")

    def reject(self, reply=None):
        with self.assertRaises(ValueError):
            audit.verify_item(self.folder,self.raw,self.reply if reply is None else reply)

    def test_complete_without_saved(self):
        before = {p:p.read_bytes() for p in self.folder.iterdir()}
        self.assertIsNone(audit.verify_item(self.folder,self.raw,self.reply))
        self.assertEqual(before,{p:p.read_bytes() for p in self.folder.iterdir()})

    def test_every_field_required(self):
        for name in self.reply:
            with self.subTest(field=name):
                data = self.reply.copy()
                del data[name]
                self.write(data)
                self.reject(data)

    def test_wrong_values_even_if_both_receipts_agree(self):
        for key, value in dict(protocol="other", engine="foreground", status="uncertain",
                               request_id="other", retry_allowed=0, changes=[], error="error",
                               recovery="retry", request_sha256="0"*64, model_sha256="1"*64,
                               extra=1).items():
            with self.subTest(field=key):
                data = {**self.reply,key:value}
                self.write(data)
                self.reject(data)

    def test_bad_geometry(self):
        for key, value in dict(units="in", solid_count=True, face_count=7,
                               bounds=[-40,-40,0,40,40,11], volume_mm3=100, extra=1).items():
            with self.subTest(field=key):
                data = copy.deepcopy(self.reply)
                data["measured"][key] = value
                self.write(data)
                self.reject(data)

    def test_individually_valid_but_different(self):
        data = copy.deepcopy(self.reply)
        data["measured"]["bounds"][0] += .0001
        self.write(data)
        self.reject()

    def test_duplicate_fields_and_bad_json(self):
        original = self.receipt.read_bytes()
        for raw in (b'{"status":"verified",'+original[1:], b"null", b"{}"+b" "*16384,
                    original.replace(b'"measured": {', b'"measured": {"units":"mm",')):
            self.receipt.write_bytes(raw)
            self.reject()
        self.write(self.reply)
        self.raw = b'{"preview":true,'+self.raw.lstrip()[1:]
        self.request.write_bytes(self.raw)
        self.reply["request_sha256"] = hashlib.sha256(self.raw).hexdigest()
        self.write(self.reply)
        self.reject()

    def test_prt_changed(self):
        self.model.write_bytes(b"other shape")
        self.reject()

    def test_request_changed(self):
        self.request.write_bytes(self.raw+b" ")
        self.reject()

    def test_not_regular_files(self):
        for path in (self.request,self.model,self.receipt):
            raw = path.read_bytes()
            path.unlink()
            self.reject()
            path.mkdir()
            self.reject()
            path.rmdir()
            path.write_bytes(raw)


if __name__ == "__main__":
    unittest.main()
