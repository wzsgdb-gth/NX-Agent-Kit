# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
# Copyright (c) 2026 火条猴
"""Check the reviewed snapshot. Never infer permission for new paths."""
import ast
import json
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
NOTICES = ('LICENSE', 'LICENSE-GPL-3.0', 'THIRD_PARTY_NOTICES.md',
           'LICENSE-PERSONAL.md', 'LICENSE-SCOPE.json')


def require(value, message):
    if not value:
        raise SystemExit(message)


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT).decode('utf-8')


def check():
    scope = json.loads((ROOT / NOTICES[-1]).read_bytes())
    require(scope['license'] == 'LicenseRef-NXAK-Personal-1.1' and
            scope['holder'] == '火条猴' and scope['license'] in
            (ROOT / NOTICES[-2]).read_text('utf-8'), 'unexpected terms')
    # The archived V1 branch owns these trees. Third-party plugins are installed
    # outside the repository, even if a contributor attempts to track a snapshot.
    retired = git("ls-files", "-z", "--", "third_party", "src", "resources",
                  "agent.py", "configure.py", "setup.ps1", "tools/preview7/legacy_roller.py",
                  "tools/preview7/reference_probe.py", "tools/preview7/measure.json",
                  "tools/preview7/roller.json", "tools/preview7/sorting.json")
    require(not retired, "legacy implementation or external snapshot restored, review separately")
    tracked = set(git('ls-files', '-z', '--', 'tools', 'v2', 'community', '03-社区投稿.cmd').split('\0')[:-1])
    selected = scope['files']
    excluded = scope['unchanged']
    all_paths = selected + [p for group in excluded.values() for p in group]
    require(sorted(all_paths) == sorted(tracked), 'review unclassified or duplicate files: ' +
            repr(set(all_paths) ^ tracked))
    require(selected == sorted(selected), 'expected sorted paths')
    authors = set(git('log', '--no-merges', '--format=%an', '--', 'v2', 'tools').splitlines())
    require(authors <= {'火条猴', '点寒', 'wzsgdb-gth'}, 'review new contributors')
    for name in selected:
        file = ROOT / name
        require(file.is_file() and file.resolve() == file and
                not name.startswith('tools/hot-plugins/sample-') and
                name not in ('tools/preview7/measure.json', 'tools/preview7/roller.json',
                             'tools/preview7/sorting.json'), name)
        if file.suffix == '.py':
            for node in ast.walk(ast.parse(file.read_bytes())):
                mods = ([a.name for a in node.names] if isinstance(node, ast.Import)
                        else [node.module or ''] if isinstance(node, ast.ImportFrom) else [])
                for mod in mods:
                    require(mod.split('.')[0] not in {'nx_mcp', 'nx_bootstrap', 'legacy_roller',
                                                     'reference_probe'}, name + ': ' + mod)
    sys.path.insert(0, str(ROOT / 'v2'))
    import package_v2, core_bundle, plugin_bundle
    for module in (package_v2, core_bundle, plugin_bundle):
        files = set(module.FILES)
        require(set(NOTICES) <= files, module.__name__)
        require(not any(p.startswith(('src/', 'third_party/', 'resources/')) for p in files),
                'legacy implementation in ' + module.__name__)
        require(files <= tracked | set(NOTICES), str(files - tracked - set(NOTICES)))
        print(module.__name__, len(files), 'covered', len(files.intersection(selected)))
    for archive in sys.argv[1:]:
        with zipfile.ZipFile(archive) as z:
            for name in NOTICES:
                require(z.namelist().count(name) == 1 and
                        z.read(name).replace(b'\r\n', b'\n') ==
                        (ROOT / name).read_bytes().replace(b'\r\n', b'\n'), archive + ' ' + name)
    print('classified', len(tracked), 'covered', len(selected),
          'unchanged', {k: len(v) for k, v in excluded.items()})


if __name__ == '__main__':
    check()
