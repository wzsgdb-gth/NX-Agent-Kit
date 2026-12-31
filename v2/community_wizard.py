# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Interactive local adapter sharing. No enrollment, activation or automatic submission."""

from argparse import Namespace
from pathlib import Path
import sqlite3
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import local_adapters as adapters


def _choice(options, prompt, *, path=False):
    for i, option in enumerate(options, 1):
        print(f"  {i}. {option}")
    if len(options) == 1 and not path:
        return options[0]
    index = input(prompt + "（回车退出） ").strip()
    if index in {str(i) for i in range(1, len(options) + 1)}:
        return options[int(index) - 1]
    if path and index:
        return adapters.adapt._local_path(index)
    return None


def _share(args):
    return adapters.share_checked(*adapters.operation(args), args)


def _show_issue(draft):
    print("\nGitHub Issue 草稿 · wzsgdb-gth/NX-Agent-Kit")
    print(draft["title"], draft["body"], sep="\n")


def _issue(args, draft):
    _show_issue(draft)
    print("打开编辑页即会将以上内容发给 GitHub，并可能保存在浏览器历史中。")
    print("请在网页中补充实测和署名意愿后自行提交。提交后账号和正文公开。")
    if input("打开投稿编辑页？[y/N] ").strip().lower() != "y":
        print("未打开编辑页，未提交 Issue。")
        return 0
    current = draft if args.target else _share(args)
    adapters.open_draft(current, draft["preview_sha256"])
    print("已请求浏览器打开编辑页，未自动提交 Issue。")
    return 0


def _run():
    print("NX Agent Kit · 社区适配投稿\n先在本机预览，不会自动安装、启用或提交。")
    mode = input("1 仅分享配置   2 上传至自己的新公开仓库   回车退出\n请选择 ").strip()
    if mode not in ("1", "2"):
        return 0
    print("请选择 UG 安装目录。下列本机路径不进入投稿。")
    roots = adapters.adapt.discover()
    root = _choice(roots, "输入序号或本机绝对路径", path=True) if roots else None
    if not roots:
        root = adapters.adapt._local_path(input("未发现安装，请输入 UG 安装目录（回车退出） "))
    if root is None:
        return 0
    args = Namespace(root=root, command="status", repo=None, target=None, source=None,
                     publish=None, open=None)
    roles = []
    for role in sorted(adapters.adapt.REQUIRED):
        args.role = role
        if adapters.operation(args)["active"] is not None:
            roles.append(role)
    if not roles:
        print("没有已启用的适配。请按 v2/LOCAL_ADAPTERS.md 完成现场检查、实测和启用。")
        return 1
    print("已启用的适配角色")
    args.role = _choice(roles, "选择角色序号")
    if not args.role:
        return 0
    args.command = "share"
    print("正在复查当前 UG 只读 Journal、接口和最近的实测记录。")
    if mode == "1":
        return _issue(args, _share(args))

    print("仅限本人有权公开的独立 Git 仓库。需要 Git 和已登录 GitHub 的 gh。")
    repo = input("本地仓库绝对路径（回车退出） ").strip()
    if not repo:
        return 0
    args.repo = adapters.adapt._local_path(repo)
    if args.repo is None:
        print("需要本机绝对路径。")
        return 1
    args.target = input("新公开仓库，格式为 GitHub用户名/新仓库名（回车退出） ").strip()
    if not args.target:
        return 0
    result = _share(args)
    snapshot = result["snapshot"]
    print("\n", result["profile"], sep="")
    print("公开仓库 https://github.com/" + snapshot["target"])
    print("本机 HEAD", result["local_commit"])
    print("静态审查通过，未执行源码。快照摘要", result["audit"]["sha256"])
    print("即将公开以下文件的全部内容，包括注释、文档和许可")
    for row in snapshot["files"]:
        print(f"  {row['path']}  {row['size']} 字节  {row['sha256']}")
    print("请先逐一阅读这次提交的文件，排除敏感信息。静态检查不保证安全或授权。")
    print("仅推送一个新提交，不含旧历史及未提交更改。账号和快照将公开，可能被复制。")
    if input("确认公开请再次输入完整的 用户名/新仓库名（回车取消） ").strip() != args.target:
        print("已取消，未上传。")
        return 0
    args.publish = result["publish_sha256"]
    try:
        published = _share(args)
    except (OSError, RuntimeError, ValueError, sqlite3.Error, KeyboardInterrupt) as exc:
        if type(exc) is ValueError and str(exc).startswith("中断阶段："):
            print(str(exc))
        print("未确认发布结果，已停止。请先查看 GitHub，仓库可能已创建或已公开，请勿直接重试。")
        return 1
    print("已公开源码，此后关闭向导不会撤回上传。", published["source"])
    return _issue(args, published["draft"])


def main():
    try:
        return _run()
    except (KeyboardInterrupt, EOFError):
        print("\n已停止，不会继续提交。")
        return 0
    except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
        print("投稿流程已停止，未自动重试。")
        if isinstance(exc, ValueError) and not isinstance(exc, UnicodeError):
            print("检查提示", str(exc))
        print("请核对 Journal、适配记录、投稿限制或浏览器。说明见 v2/LOCAL_ADAPTERS.md。")
        return 1


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        print("NXAK community wizard ready (offline).")
    elif len(sys.argv) != 1 or not sys.stdin.isatty():
        sys.exit("Open the community wizard in an interactive terminal.")
    else:
        sys.exit(main())
