"""Generate a single-use NX Journal for one verified local read-only bridge."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adapt_local
import agent_store
import bridge_cache
import bridge_connect68
import bridge_doctor
import bridge_registrations
import bridge_slots
from resident import candidates


def _encoded(path):
    return base64.b64encode(str(path).encode("utf8")).decode("ascii")


def _source(route, dll, digest, claim):
    # Only validated numbers, a digest and Base64 literals enter VB source.
    # Windows ticks use epoch 0001-01-01; keep the launch window short.
    pid = int(route["process"]["pid"])
    ticks = int(route["process"]["started"])
    expiry = 621355968000000000 + time.time_ns() // 100 + 3000000000
    return f"""Option Strict On
Imports System
Imports System.IO
Imports NXOpen

Module NxakReadOnlyLaunch
    Private Function Decode(ByVal data As String) As String
        Return System.Text.Encoding.UTF8.GetString(Convert.FromBase64String(data))
    End Function

    Private Sub CheckLocal(ByVal name As String)
        Do While Not String.IsNullOrEmpty(name)
            If (File.GetAttributes(name) And FileAttributes.ReparsePoint) <> 0 Then Throw New IOException("Redirected NXAK path")
            name = Path.GetDirectoryName(name)
        Loop
    End Sub

    Public Sub Main()
        Dim proc As System.Diagnostics.Process = System.Diagnostics.Process.GetCurrentProcess()
        If proc.Id <> {pid} OrElse proc.StartTime.ToUniversalTime().Ticks <> {ticks}L Then Throw New InvalidOperationException("NX session changed")
        If Not String.Equals(proc.MainModule.FileName, Decode("{_encoded(route['installation']['executable'])}"), StringComparison.OrdinalIgnoreCase) Then Throw New InvalidOperationException("Wrong NX installation")
        If DateTime.UtcNow.Ticks > {expiry}L Then Throw New InvalidOperationException("NXAK launch expired")
        Dim dll As String = Decode("{_encoded(dll)}")
        Dim claim As String = Decode("{_encoded(claim)}")
        CheckLocal(dll)
        CheckLocal(Path.GetDirectoryName(claim))
        Using stream As New FileStream(dll, FileMode.Open, FileAccess.Read, FileShare.Read)
            Using sha As System.Security.Cryptography.SHA256 = System.Security.Cryptography.SHA256.Create()
                Dim actual As String = BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").ToLowerInvariant()
                If actual <> "{digest}" Then Throw New IOException("NXAK DLL changed")
            End Using
            Using once As New FileStream(claim, FileMode.CreateNew, FileAccess.Write, FileShare.None)
                Dim inputs As Object() = New Object() {{New String() {{}}}}
                NXOpen.Session.GetSession().Execute(dll, "NxakReadOnly", "Main", inputs)
            End Using
        End Using
    End Sub
End Module
""".encode("ascii")


def attach(roots, ready):
    """Internal API for bridge_connect68.run output only. Never expose report input to MCP."""
    if (ready["status"] != "prepared" or ready["channel"] != "readonly"
            or ready["connected"] is not False or ready["execution_authorized"] is not False):
        raise ValueError("expected an unconnected read-only preparation")
    pid = ready["process"]["pid"]
    opts = dict(pid=pid, fingerprint=ready["installation"]["fingerprint"])
    route, rows = adapt_local.resolve("readonly", roots, **opts)
    if any(route[k] != ready[k] for k in ("installation", "process", "binding", "build_key")):
        raise ValueError("target changed")
    base = agent_store.resolve(Path(ready["original_store"]), rows, create=False)
    slot = Path(ready["store"])
    digest = ready["artifact"]["dll_sha256"]
    root = Path(route["installation"]["root"])

    def verify():
        if (bridge_slots.read(slot, route) != digest or slot.parent != base
                or bridge_registrations.snapshot(root, pid)):
            raise ValueError("bridge changed or already active")
        checked = bridge_cache.inspect(route, slot, digest)
        if checked["dll"] != ready["artifact"]["dll"]:
            raise ValueError("unexpected bridge artifact")
        return checked

    checked = verify()
    folder = Path(tempfile.mkdtemp(prefix="launch-", dir=base))
    stamp = candidates._local(folder)[:2]
    journal = folder / "NxakReadOnly.vb"
    source = _source(route, checked["dll"], digest, folder / "used")
    if (adapt_local.resolve("readonly", roots, **opts) != (route, rows)
            or verify() != checked or candidates._local(folder)[:2] != stamp):
        raise ValueError("rescan changed session")
    with journal.open("xb") as stream:
        stream.write(source)
    if (candidates._local(folder)[:2] != stamp or journal.resolve(strict=True) != journal
            or journal.stat().st_nlink != 1 or journal.read_bytes() != source):
        raise ValueError("unexpected journal")
    return dict(ready, journal=str(journal), journal_sha256=hashlib.sha256(source).hexdigest(),
                launch_window_seconds=300, next_action="run_journal_once_and_confirm_in_nx_then_verify")


def prepare(roots, *, pid=None, fingerprint=None, started=None, store=None):
    result = bridge_connect68.run(roots, pid=pid, fingerprint=fingerprint, started=started, store=store)
    return attach(roots, result) if result["status"] == "prepared" else result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--root", dest="roots", type=Path, action="append", default=[])
    parser.add_argument("--pid", type=int)
    parser.add_argument("--fingerprint")
    parser.add_argument("--started")
    parser.add_argument("--store", type=Path)
    try:
        result = prepare(**vars(parser.parse_args()))
    except bridge_doctor.ERRORS:
        result = dict(status="rejected", connected=False, next_action="inspect_session_and_bridge_cache")
    print(json.dumps(result, allow_nan=False))
    sys.exit(0 if result["status"] in ("prepared", "readonly_verified") else 2)
