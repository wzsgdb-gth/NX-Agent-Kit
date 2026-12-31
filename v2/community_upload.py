"""Publish reviewed adapter bytes from a fresh, history-free Git repository."""

import hashlib
import json
import os
import re
import subprocess
import tempfile

from community_review import review


def prepare(files, target):
    """Preview exactly what would be made public. No Git or GitHub access."""
    if not isinstance(target, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}", target
    ):
        raise ValueError("target must be GitHub owner/new-repository")
    owner, repo = target.lower().split("/")
    if (repo in {"nx-agent-kit", owner} or repo.endswith((".git", ".github.io", "."))
            or ".." in repo):
        raise ValueError("choose a new independent repository")
    if type(files) is not dict or not all(
        type(k) is str and type(v) is bytes for k, v in files.items()
    ):
        raise ValueError("expected adapter file bytes")
    files = files.copy()
    audit = review(files)
    rows = []
    for path, data in sorted(files.items()):
        if any(c in path for c in "\t\r\n\0\\") or any(
            not part or part.startswith(".") for part in path.split("/")
        ):
            raise ValueError("invalid snapshot path")
        rows.append(dict(path=path, size=len(data), sha256=hashlib.sha256(data).hexdigest()))
    result = dict(target=target, files=rows, visibility="public",
                  policy=audit["policy"], review_sha256=audit["sha256"])
    result["digest"] = hashlib.sha256(json.dumps(result, sort_keys=True).encode()).hexdigest()
    return result


def _run(cwd, args, payload=b""):
    # Keep OS, home, and executable lookup settings, not the source Git environment.
    env = {k: v for k, v in os.environ.items()
           if k.upper() in {"SYSTEMROOT", "WINDIR", "HOME", "USERPROFILE", "HOMEDRIVE",
                            "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PATH", "PATHEXT",
                            "TMP", "TEMP", "TMPDIR", "LANG", "XDG_CONFIG_HOME",
                            "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR"}}
    env.update(
        GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1", GH_HOST="github.com",
        GIT_CEILING_DIRECTORIES=os.path.dirname(cwd), GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0",
        GIT_AUTHOR_NAME="NX adapter contributor", GIT_AUTHOR_EMAIL="adapter@example.invalid",
        GIT_COMMITTER_NAME="NX adapter contributor",
        GIT_COMMITTER_EMAIL="adapter@example.invalid",
    )
    try:
        return subprocess.check_output(args, cwd=cwd, env=env, input=payload,
                                       stderr=subprocess.DEVNULL, timeout=90)
    except (subprocess.SubprocessError, OSError):
        raise RuntimeError("check Git, GitHub CLI sign-in and connectivity") from None


def _api(cwd, endpoint, body=None):
    args = ["gh", "api", "--hostname", "github.com", endpoint]
    if body is not None:
        args += ["--method", "POST", "--input", "-"]
    try:
        result = json.loads(_run(cwd, args, json.dumps(body).encode() if body else b""))
    except (ValueError, UnicodeError):
        raise RuntimeError("invalid response from GitHub") from None
    if not isinstance(result, dict):
        raise RuntimeError("unexpected response from GitHub")
    return result


def _oid(raw):
    if not re.fullmatch(rb"[a-f0-9]{40}", raw.strip()):
        raise RuntimeError("unexpected Git object ID")
    return raw.strip().decode("ascii")


def _snapshot(cwd, files):
    # No checkout, source directory, Git hooks, filters, symlinks or executable bits.
    _run(cwd, ["git", "init", "--template=", "--object-format=sha1", "."])
    index = bytearray()
    for path, content in sorted(files.items()):
        oid = _oid(_run(cwd, ["git", "hash-object", "-w", "--stdin"], content))
        index.extend(f"100644 {oid}\t{path}\0".encode("utf-8"))
    _run(cwd, ["git", "update-index", "-z", "--index-info"], bytes(index))
    tree = _oid(_run(cwd, ["git", "write-tree"]))
    return _oid(_run(cwd, ["git", "commit-tree", tree, "-m", "Publish NX adapter snapshot"]))


class PublicationError(RuntimeError):
    """Expose a fixed stage only. Never relay command output to a public draft."""

    def __init__(self, stage):
        self.stage = stage
        super().__init__(f"{stage}: publication not confirmed; repository may already exist "
                         "or contain the snapshot. Check GitHub manually before retrying.")


def upload(files, target, digest):
    """Publish one explicitly approved snapshot, never reuse a repository."""
    if type(files) is not dict:
        raise ValueError("expected adapter file bytes")
    files = files.copy()
    if prepare(files, target)["digest"] != digest:
        raise ValueError("review the public snapshot and target again")
    owner, repo = target.split("/")
    with tempfile.TemporaryDirectory(prefix="nxak-share-") as cwd:
        commit = _snapshot(cwd, files)
        user = _api(cwd, "user")
        if (user.get("login") != owner or user.get("type") != "User"
                or type(user.get("id")) is not int):
            raise RuntimeError("target must match the signed-in GitHub login exactly")
        stage = "创建仓库"
        try:
            created = _api(cwd, "user/repos", dict(name=repo, private=False, auto_init=False))
            stage = "核对远端身份"
            repo_id = created.get("id")
            branch = created.get("default_branch")
            if type(repo_id) is not int or not isinstance(branch, str) or not re.fullmatch(
                r"[A-Za-z0-9_-]{1,100}", branch
            ):
                raise RuntimeError("unexpected repository identity")
            url = f"https://github.com/{target}"
            for info in (created, _api(cwd, f"repos/{target}")):
                if (info.get("id") != repo_id or info.get("full_name") != target
                        or info.get("private") is not False or info.get("fork") is not False
                        or info.get("default_branch") != branch
                        or not isinstance(info.get("owner"), dict)
                        or info["owner"].get("id") != user["id"]):
                    raise RuntimeError("wrong repository or owner")
            ref = f"refs/heads/{branch}"
            # An empty lease only allows creation of a ref that does not yet exist.
            git = ["git", "-c", "http.version=HTTP/1.1"]
            if os.name == "nt":
                git += ["-c", "http.sslBackend=openssl"]
            git += ["-c", "credential.helper=!gh auth git-credential",
                    "-c", "http.followRedirects=false"]
            stage = "检查空仓库"
            if _run(cwd, git + ["ls-remote", url + ".git"]).strip():
                raise RuntimeError("unexpected existing refs")
            stage = "推送快照"
            _run(cwd, git + ["push", f"--force-with-lease={ref}:", url + ".git", f"{commit}:{ref}"])
            stage = "验证远端提交"
            if _api(cwd, f"repos/{target}/git/ref/heads/{branch}").get("object", {}).get("sha") != commit:
                raise RuntimeError("remote commit was not confirmed")
        except (RuntimeError, AttributeError):
            raise PublicationError(stage) from None
    return f"{url}/commit/{commit}"
