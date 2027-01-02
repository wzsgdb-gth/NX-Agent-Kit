# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Advisory, bounded host diagnostics. Never execute, approve or persist a Journal.

Call names are search hints. No alias or syntactic heuristic here is a security
boundary. Keep execution admission independent of all fields in this response.
"""

import ast
from bisect import bisect_right
from io import StringIO
import re
import sys
import tokenize
import warnings


_MAX_BYTES = 65536
_MAX_ITEMS = 16384
_MODULES = {
    "filesystem": "io pathlib tempfile shutil glob zipfile tarfile shelve",
    "network": "socket ssl http urllib urllib3 ftplib smtplib requests aiohttp asyncio",
    "process": "subprocess multiprocessing pty",
    "native": "ctypes cffi clr win32api",
    "dynamic_code": "runpy importlib marshal pickle dill builtins",
    "system": "sys os winreg signal",
}
_IMPORTS = {k: group for group, names in _MODULES.items() for k in names.split()}
_PY_CALLS = {
    "filesystem": "open read_text read_bytes write_text write_bytes unlink rmdir mkdir rename",
    "dynamic_code": "exec eval compile __import__ exec_module",
    "reflection": "getattr setattr delattr vars locals globals",
    "process": "system popen Popen startfile fork spawnv execv exit _exit",
    "network": "urlopen create_connection",
    "environment": "getenv putenv",
    "native": "CDLL WinDLL",
}
_BUILTINS = {k: group for group, names in _PY_CALLS.items() for k in names.split()}
_ADDED = {"contextvars": 7, "dataclasses": 7, "zoneinfo": 9, "graphlib": 9, "tomllib": 11}
_CS = {
    "filesystem": "File FileStream Directory DirectoryInfo StreamReader StreamWriter FileInfo",
    "network": "HttpClient HttpWebRequest WebClient TcpClient UdpClient Socket WebRequest",
    "process": "Process ProcessStartInfo",
    "native": "unsafe extern DllImport DllImportAttribute LibraryImport Marshal InteropServices",
    "dynamic_code": "Assembly AppDomain CSharpCodeProvider Roslyn CSharpScript Activator",
    "reflection": "Reflection GetType GetMethod Invoke",
    "environment": "Environment Registry",
}
_CS_HINTS = {k: group for group, names in _CS.items() for k in names.split()}
_MUTATIONS = {"Save", "SaveAs", "Close", "CloseAll", "OpenDisplay", "NewDisplay",
              "OpenBaseDisplay", "SetWork", "DeleteObject", "UndoToMark", "Execute", "Commit", "CommitFeature",
              "DoUpdate", "SetDisplay", "OpenActiveDisplay", "DeleteObjects", "SaveAll"}
_API = re.compile(r"(?:Ask|Create|Get|Set|Open|New|Save|Commit|Delete|Find|Add|Build|"
                  r"Update|Destroy|Make|Close|Load|Apply|Do|Execute|Undo)[A-Za-z0-9_]{0,80}$")
_SENSITIVE = re.compile(r"password|token|secret|credential|apikey|api_key|cookie", re.I)


def _append(report, key, item, limit):
    if len(report[key]) < limit:
        report[key].append(item)
    else:
        report["truncated"] = True


def _hint(report, code, position):
    row = dict(code=code, line=position[0], column=position[1])
    if row not in report["findings"]:
        _append(report, "findings", row, 64)


def _call(report, name, pos, candidate):
    if candidate and name in _MUTATIONS:
        _hint(report, "nx_session_effect", pos)
    if candidate and _API.fullmatch(name) and not _SENSITIVE.search(name):
        if name not in report["api_queries"]:
            _append(report, "api_queries", name, 24)
    elif name not in _BUILTINS and name not in _CS_HINTS:
        name = "<unresolved>"
    _append(report, "calls", dict(name=name, line=pos[0], column=pos[1]), 80)


class _Limit(Exception):
    pass


def _check_tokens(text):
    # Avoid passing extremely deep expression chains to the host AST parser.
    logical = 0
    for i, tok in enumerate(tokenize.generate_tokens(StringIO(text).readline)):
        logical = 0 if tok.type == tokenize.NEWLINE else logical + 1
        if logical > 512 or i >= _MAX_ITEMS:
            raise _Limit


def _parts(expr):
    path = []
    while isinstance(expr, ast.Attribute) and len(path) < 32:
        path.append(expr.attr)
        expr = expr.value
    if isinstance(expr, ast.Name):
        path.append(expr.id)
    return path[::-1]


def _python(report, text, minor):
    _check_tokens(text)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            tree = ast.parse(text, feature_version=(3, minor))
        except (ValueError, AssertionError):
            report["status"] = "unsupported_target"
            return
    report["syntax"] = "ast_parsed"
    lines = text.split("\n")
    aliases = {}
    nodes = []
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt) or isinstance(node, (ast.Call, ast.Attribute)):
            nodes.append(node)
            if len(nodes) > _MAX_ITEMS:
                raise _Limit
    for node in sorted(nodes, key=lambda n: (n.lineno, n.col_offset)):
        column = len(lines[node.lineno-1].encode()[:node.col_offset].decode("utf8", "ignore")) + 1
        pos = (node.lineno, column)
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                path = alias.name.split(".")
                if isinstance(node, ast.ImportFrom):
                    path = (node.module or "").split(".") + path
                elif not alias.asname:
                    path = path[:1]
                aliases[alias.asname or alias.name.split(".")[0]] = path
                root = path[0]
                if root in _IMPORTS:
                    _hint(report, _IMPORTS[root], pos)
                if (minor < _ADDED.get(root, 0)
                        or (minor < 7 and path == ["__future__", "annotations"])):
                    _hint(report, "stdlib_newer_than_target", pos)
                if alias.name == "*":
                    _hint(report, "wildcard_import", pos)
        elif isinstance(node, ast.Assign) and isinstance(node.value, (ast.Name, ast.Attribute)):
            parts = _parts(node.value)
            if parts:
                path = aliases.get(parts[0], parts[:1]) + parts[1:]
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        aliases[target.id] = path[:32]
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                _hint(report, "reflection", pos)
            if node.attr == "environ":
                _hint(report, "environment", pos)
        elif isinstance(node, ast.While) and isinstance(node.test, ast.Constant) and node.test.value:
            _hint(report, "unbounded_loop_hint", pos)
        elif isinstance(node, ast.Call):
            path = _parts(node.func)
            if not path:
                _hint(report, "indirect_call", pos)
                _call(report, "", pos, False)
                continue
            path = aliases.get(path[0], path[:1]) + path[1:]
            name = path[-1]
            category = _BUILTINS.get(name) or _IMPORTS.get(path[0])
            if category:
                _hint(report, category, pos)
            _call(report, name, pos, not category and (len(path) > 1 or isinstance(node.func, ast.Attribute)))


# A deliberately small lexer, not a compiler. Do not expose identifiers inside
# strings or after constructs whose lexical boundaries we cannot determine.
_LEX = re.compile(
    r'//[^\n]*|/\*.*?(?:\*/|\Z)|\$@?"|@\$"|"{3,}|@"(?:""|[^"])*"|'
    r'"(?:\\.|[^"\\\n])*"|' + r"'(?:\\.|[^'\\\n])*'|"
    r'@?[a-zA-Z_]\w*|[^\s]', re.DOTALL
)


def _csharp(report, text):
    starts = [0] + [m.end() for m in re.finditer("\n", text)]
    receiver = previous = last = ""
    last_pos = (1, 1)
    for i, match in enumerate(_LEX.finditer(text)):
        if i >= _MAX_ITEMS:
            raise _Limit
        word = match.group()
        line = bisect_right(starts, match.start())
        pos = (line, match.start() - starts[line-1] + 1)
        if word.startswith(("//", "/*")):
            continue
        if word.startswith(('$"', '$@"', '@$"', '"""')) or word in ('"', "'", "\\"):
            report["truncated"] = True
            _hint(report, "csharp_uninspected_syntax", pos)
            break
        if word.startswith(('"', '@"', "'")):
            last = previous = ""
            continue
        word = word.lstrip("@")
        if word == "(" and re.fullmatch(r"\w+", last) and last not in (
                "if", "while", "foreach", "for", "using", "switch", "catch", "lock", "typeof", "nameof"):
            _call(report, last, last_pos, previous == "." and receiver not in _CS_HINTS)
        if word in _CS_HINTS:
            _hint(report, _CS_HINTS[word], pos)
        if last == "#" and word in ("load", "r"):
            _hint(report, "external_reference", pos)
        receiver, previous, last, last_pos = previous, last, word, pos


def review(language, source, *, python_version=None):
    """Return static diagnostics; positions are 1-based. Arguments and source are omitted."""
    if type(language) is not str or language not in ("python", "csharp"):
        raise ValueError("expected python or csharp")
    if type(source) is not str or not source:
        raise ValueError("expected Journal text")
    target = None
    if python_version is not None:
        if (language != "python" or type(python_version) is not str
                or not re.fullmatch(r"3\.(?:[0-9]|[1-9][0-9])(?:\.[0-9]{1,5})?", python_version)):
            raise ValueError("expected a Python 3.x version for Python input")
        minor = int(python_version.split(".")[1])
    else:
        minor = sys.version_info.minor
    if language == "python":
        target = "3." + str(minor)
    report = dict(scope="static_only", language=language, target_python=target,
                  syntax="not_checked", findings=[], calls=[], api_queries=[], truncated=False,
                  execution_authorized=False, execution_verified=False, compiled=False,
                  nx_started=False, next_action="inspect_findings_and_verify_local_api",
                  analysis="python_ast_best_effort" if target else "csharp_lexical_hints_only")
    try:
        if len(source) > _MAX_BYTES or len(source.encode("utf-8")) > _MAX_BYTES:
            raise _Limit
        if not source.strip() or "\0" in source:
            raise ValueError("invalid Journal text")
        text = source.replace("\r\n", "\n").replace("\r", "\n")
        if text.count("\n") > 4096 or any(len(line) > 4096 for line in text.split("\n")):
            raise _Limit
        if language == "python":
            if not 6 <= minor <= sys.version_info.minor:
                return dict(report, status="unsupported_target")
            _python(report, text, minor)
            if "status" in report:
                return report
        else:
            _csharp(report, text)
    except UnicodeError:
        raise ValueError("invalid Journal text") from None
    except (SyntaxError, tokenize.TokenError) as exc:
        if isinstance(exc, SyntaxError):
            pos = (exc.lineno or 1, max(1, exc.offset or 1))
        else:
            line, column = exc.args[1]
            pos = (line, column + 1)
        _hint(report, "invalid_syntax", pos)
        return dict(report, status="syntax_error", syntax="invalid")
    except (_Limit, RecursionError, OverflowError):
        return dict(report, status="limit_exceeded", truncated=True)
    return dict(report, status="findings" if report["findings"] else "no_findings")
