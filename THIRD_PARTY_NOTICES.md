# 第三方来源与许可

- `third_party/nx12bridge/src/nx_mcp` 基于 [Matt-wzy/nx12-mcp-bridge](https://github.com/Matt-wzy/nx12-mcp-bridge)，包含截至 2026-12-08 的 Python 3.7 兼容、工具注册和桥接改动。随附[上游 GPL-3.0 许可文本](third_party/nx12bridge/LICENSE)及[上游 MIT 版权与许可声明](third_party/nx12bridge/LICENSES/Upstream-MIT.txt)。
- `src/compat/typing_extensions.py` 来源于 [Python typing_extensions 4.7.1](https://pypi.org/project/typing-extensions/4.7.1/)。随附 [Python Software Foundation 许可文本](src/compat/LICENSE.typing_extensions)。
- Python 运行依赖通过 pip 安装，其分发包自带各自的许可文件。

## 2026-12-13 自适应原型修改

在 nx12bridge/src/nx_mcp 下新增 adaptive.py 和 session_probe.py，修改 certified.py 的 MCP 注册和 nx_bridge.py 的会话探测。调整启动入口、配置示例、测试及说明。保留原许可声明。
## 2026-12-13 本地接口查询

下列两个 Python 文件按原始字节保留，仅调整所在目录。各自的 MIT 许可与版权声明和文件一同分发，精确来源与 SHA-256 见 [清单](third_party/api_sources.json)。

- [mingfeng6684/nxopen-mcp](https://github.com/mingfeng6684/nxopen-mcp/blob/7a9d7cc0e4f158a545c8e2c4953cf32f05df20d5/src/nxopen_mcp/indexer/parser.py) → third_party/nxopen_mcp/parser.py，见 [LICENSE](third_party/nxopen_mcp/LICENSE)。
- [EVOL233awa/nxopen-journal](https://github.com/EVOL233awa/nxopen-journal/blob/34b57f0cc012aa8dd6cb54264e607faecbeaa004/scripts/api_index.py) → third_party/nxopen_journal/api_index.py，见 [LICENSE](third_party/nxopen_journal/LICENSE)。

本地命令、SQLite 检索与测试为本次新增。未随包提供 Siemens XML、头文件、二进制或索引。
