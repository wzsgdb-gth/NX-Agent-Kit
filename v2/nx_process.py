"""Private child environment for a trusted NX installation. Never log its values."""
import os
from pathlib import Path
import sys
import subprocess
import tempfile


# Only these codes cross the worker boundary. Never return raw NX logs, paths
# or license server names. Read only a bounded tail from a delete-on-close file.
DIAGNOSTICS = {
    "license_server_unreachable": "check_local_license_service",
    "journal_contextvars_missing": "check_legacy_journal_version",
    "nxopen_missing": "check_selected_nxopen_binding",
    "managed_compile_error": "review_managed_api_compatibility",
    "runner_failed": "review_local_nx_diagnostics",
    "worker_exited_before_start": "check_external_python_and_job_home",
}


def _diagnose(raw):
    sample = raw.replace(b"\0", b"").lower()
    if b"cannot connect to license server" in sample:
        return "license_server_unreachable"
    if b"no module named" in sample:
        if b"contextvars" in sample:
            return "journal_contextvars_missing"
        if b"nxopen" in sample:
            return "nxopen_missing"
    if b"error cs" in sample:
        return "managed_compile_error"
    return "runner_failed"


def run_checked(args, **options):
    """Run exactly once with the caller's timeout. Retain only a diagnostic code."""
    with tempfile.TemporaryFile(mode="w+b", dir=options["cwd"]) as stream:
        options.update(stdout=stream, stderr=subprocess.STDOUT)
        try:
            return subprocess.run(args, **options)
        except subprocess.CalledProcessError as error:
            end = stream.seek(0, os.SEEK_END)
            stream.seek(max(0, end - 65536))
            error.nxak_diagnostic = _diagnose(stream.read(65536))
            raise

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/preview2"))
try:
    from runner_path import select as runner
finally:
    sys.path.pop(0)


def runner_available(root):
    try:
        runner(root)
        return True
    except ValueError:
        return False


INHERIT = frozenset("""
SYSTEMROOT WINDIR PATH PATHEXT COMSPEC SYSTEMDRIVE USERPROFILE HOMEDRIVE HOMEPATH
APPDATA LOCALAPPDATA PROGRAMDATA PROGRAMFILES PROGRAMFILES(X86) PROGRAMW6432
COMMONPROGRAMFILES COMMONPROGRAMFILES(X86) COMMONPROGRAMW6432 COMPUTERNAME
USERNAME USERDOMAIN PROCESSOR_ARCHITECTURE NUMBER_OF_PROCESSORS UGII_LANG
SPLM_LICENSE_SERVER UGS_LICENSE_SERVER LM_LICENSE_FILE
""".split())


def _configured(name="SPLM_LICENSE_SERVER"):
    if os.name != "nt":
        return None
    import winreg
    for hive, path in [(winreg.HKEY_CURRENT_USER, "Environment"),
                       (winreg.HKEY_LOCAL_MACHINE,
                        r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")]:
        try:
            with winreg.OpenKey(hive, path) as handle:
                setting, kind = winreg.QueryValueEx(handle, name)
            if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) and setting.strip():
                return winreg.ExpandEnvironmentStrings(setting) if kind == winreg.REG_EXPAND_SZ else setting
        except OSError:
            pass
    return None


def _use_windows_settings(root):
    if (os.name != "nt" or os.environ.get("NXAK_KEEP_PROCESS_LICENSE") == "1"
            or os.environ.get("UGII_BASE_DIR") or os.environ.get("UGII_ROOT_DIR")):
        return False
    base = _configured("UGII_BASE_DIR")
    return bool(base and Path(base.strip().strip('"')) == root)


def _job_path(root, inherited):
    """Prefer this installation; discard stale NX binary paths without probing network shares."""
    paths = [str(root / name) for name in ("NXBIN", "UGII") if (root / name).is_dir()]
    for entry in inherited.split(os.pathsep):
        value = entry.strip().strip('"').strip()
        if not value:
            continue
        # Compare components rather than installation names, which users can customize.
        parts = value.replace("\\", "/").casefold().split("/")
        if any(p.rstrip(" .") in ("nxbin", "ugii", "%ugii_root_dir%", "%ugii_base_dir%")
               for p in parts):
            continue
        paths.append(entry)
    return os.pathsep.join(paths)


def environment(root: Path, folder: Path):
    """Select NX paths per job. Temp files stay with the disposable part copy."""
    for path in (root, folder):
        if (not path.is_absolute() or path.drive.startswith(chr(92))
                or not path.is_dir() or path.resolve(strict=True) != path):
            raise ValueError("expected local directories")
    if folder.is_relative_to(root):
        raise ValueError("separate NX installation and job")
    child = {key.upper(): value for key, value in os.environ.items()
             if key.upper() in INHERIT and value.strip()}
    # A desktop agent can predate a new NX install. Refresh only for the
    # matching Windows installation, preserving an explicitly bound launch.
    current = child.get("SPLM_LICENSE_SERVER")
    if not current or _use_windows_settings(root):
        configured = _configured()
        if configured:
            child["SPLM_LICENSE_SERVER"] = configured
    child["PATH"] = _job_path(root, child.get("PATH", ""))
    temp = folder / "temp"
    temp.mkdir(mode=0o700)
    profile = temp / "profile"
    profile.mkdir(mode=0o700)
    child.update(UGII_USER_PROFILE_DIR=str(profile), UGII_BASE_DIR=str(root), UGII_ROOT_DIR=str(root / "UGII") + os.sep,
                 TEMP=str(temp), TMP=str(temp))
    return child
