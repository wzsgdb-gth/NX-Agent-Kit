"""Build a private environment for a local NX journal. Never serialize this mapping."""
import os
from pathlib import Path


def _configured_license():
    """Read only the standard Windows setting, respecting user precedence."""
    import winreg
    for hive, key in (
        (winreg.HKEY_CURRENT_USER, "Environment"),
        (winreg.HKEY_LOCAL_MACHINE,
         r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
    ):
        try:
            with winreg.OpenKey(hive, key) as handle:
                value, kind = winreg.QueryValueEx(handle, "SPLM_LICENSE_SERVER")
            if kind == winreg.REG_EXPAND_SZ:
                value = winreg.ExpandEnvironmentStrings(value)
            if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) and value.strip():
                return value
        except OSError:
            continue
    return None


def journal_environment(job):
    env = os.environ.copy()
    if os.name != "nt":
        return env
    if not env.get("SPLM_LICENSE_SERVER"):
        setting = _configured_license()
        if setting:
            env["SPLM_LICENSE_SERVER"] = setting

    # A minimal MCP client may omit both variables. Avoid shared global temp paths.
    if not env.get("TEMP") or not env.get("TMP"):
        temp = env.get("TEMP") or env.get("TMP")
        if not temp:
            folder = Path(job).resolve() / "temp"
            folder.mkdir(exist_ok=True)
            temp = str(folder)
        for key in ("TEMP", "TMP"):
            if not env.get(key):
                env[key] = temp
    return env
