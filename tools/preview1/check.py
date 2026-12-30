"""Local Preview 1. Use only the pinned, approved RC2 installation."""
from pathlib import Path
import sys

RC2 = "b18616fe98a236712bdb52b280d2860449c8b0205a231a38b4ef89183dc59cf8"


def main():
    print("NXAK V2 · 试用版 01 · 本机环境体检")
    lab = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import core_versions
    base = core_versions.active_root(lab / "store")
    if base.parent.name != RC2:
        raise ValueError("版本不符")
    sys.path.insert(0, str(base))
    import adapt
    root = Path(sys.argv[1]) if len(sys.argv) == 2 else None
    candidates = adapt.discover(root)
    info = adapt.report(root)
    print("已核验 RC2 文件。Python", info["python"], "  MCP", info["mcp"] or "未安装")
    if len(candidates) != 1 or info["selection"] != "unique":
        print("无法确定唯一的 NX 安装目录，请把安装根目录拖到启动文件上。")
        return 2
    nx = candidates[0]
    details = info["installations"][0]
    print("NX 安装目录", nx)
    files = {"NX 主程序": any((nx / d / "ugraf.exe").is_file() for d in ("NXBIN", "UGII")),
             "后台执行器": details["runner"], "XML 接口资料": details["xml"],
             "HXX 头文件": details["hxx"]}
    for key, found in files.items():
        print("  ", key, " 已找到" if found else " 未找到")
    print("仅检查本机文件，未验证许可、连接或建模。接口资料为可选项。")
    if not (files["NX 主程序"] and files["后台执行器"] and info["mcp"]):
        print("基础文件不全，请核对安装路径与外部运行环境。")
        return 1
    print("基础文件检查通过。")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("检查中止，请核对 RC2 选中状态、安装完整性和运行环境。", type(exc).__name__)
        sys.exit(2)
