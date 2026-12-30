"""Private child environment for a trusted NX installation. Never log its values."""
import os
from pathlib import Path
import sys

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


def _configured():
    if os.name != "nt":
        return None
    import winreg
    for hive, path in [(winreg.HKEY_CURRENT_USER, "Environment"),
                       (winreg.HKEY_LOCAL_MACHINE,
                        r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment")]:
        try:
            with winreg.OpenKey(hive, path) as handle:
                setting, kind = winreg.QueryValueEx(handle, "SPLM_LICENSE_SERVER")
            if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) and setting.strip():
                return winreg.ExpandEnvironmentStrings(setting) if kind == winreg.REG_EXPAND_SZ else setting
        except OSError:
            pass
    return None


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
    if "SPLM_LICENSE_SERVER" not in child:
        configured = _configured()
        if configured:
            child["SPLM_LICENSE_SERVER"] = configured
    temp = folder / "temp"
    temp.mkdir(mode=0o700)
    child.update(UGII_BASE_DIR=str(root), UGII_ROOT_DIR=str(root / "UGII") + os.sep,
                 TEMP=str(temp), TMP=str(temp))
    return child
