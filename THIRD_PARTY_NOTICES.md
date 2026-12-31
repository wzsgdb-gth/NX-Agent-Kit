# 第三方来源与许可

> 07.69.0 的标准库核心和可选宿主不随附下列旧实现与第三方资源快照。以下历史声明及对应版本链接保留供来源核查。另装扩展须检查各自授权。

- `third_party/nx12bridge/src/nx_mcp` 基于 [Matt-wzy/nx12-mcp-bridge](https://github.com/Matt-wzy/nx12-mcp-bridge)，包含截至 2026-12-08 的 Python 3.7 兼容、工具注册和桥接改动。随附[上游 GPL-3.0 许可文本](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/third_party/nx12bridge/LICENSE)及[上游 MIT 版权与许可声明](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/third_party/nx12bridge/LICENSES/Upstream-MIT.txt)。
- `src/compat/typing_extensions.py` 来源于 [Python typing_extensions 4.7.1](https://pypi.org/project/typing-extensions/4.7.1/)。随附 [Python Software Foundation 许可文本](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/src/compat/LICENSE.typing_extensions)。
- Python 运行依赖通过 pip 安装，其分发包自带各自的许可文件。

## 2026-12-13 自适应原型修改

在 nx12bridge/src/nx_mcp 下新增 adaptive.py 和 session_probe.py，修改 certified.py 的 MCP 注册和 nx_bridge.py 的会话探测。调整启动入口、配置示例、测试及说明。保留原许可声明。
## 2026-12-13 本地接口查询

下列两个 Python 文件按原始字节保留，仅调整所在目录。各自的 MIT 许可与版权声明和文件一同分发，精确来源与 SHA-256 见 [清单](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/third_party/api_sources.json)。

- [mingfeng6684/nxopen-mcp](https://github.com/mingfeng6684/nxopen-mcp/blob/7a9d7cc0e4f158a545c8e2c4953cf32f05df20d5/src/nxopen_mcp/indexer/parser.py) → third_party/nxopen_mcp/parser.py，见 [LICENSE](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/third_party/nxopen_mcp/LICENSE)。
- [EVOL233awa/nxopen-journal](https://github.com/EVOL233awa/nxopen-journal/blob/34b57f0cc012aa8dd6cb54264e607faecbeaa004/scripts/api_index.py) → third_party/nxopen_journal/api_index.py，见 [LICENSE](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/third_party/nxopen_journal/LICENSE)。

本地命令、SQLite 检索与测试为本次新增。未随包提供 Siemens XML、头文件、二进制或索引。


## 机械工程 Skills 文本快照

[逐项来源与许可证](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/skills/README.md) · [固定版本与文件摘要](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/skills/manifest.json)。以下节选保留上游原文及各自许可，未收录可执行脚本或标准全文。

- [TKSBG/GB-Mechanical-Skills](https://github.com/TKSBG/GB-Mechanical-Skills/tree/0640af9880508a0df8fd7edfce21d4aa3ac0330d) · [Apache-2.0](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/skills/TKSBG/LICENSE) · [NOTICE](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/skills/TKSBG/NOTICE)
- [Annndy9527/mechanical-design-skills](https://github.com/Annndy9527/mechanical-design-skills/tree/8c0eacc3e57e7f733ffb537ded4a348ae27fd8b9) · [MIT](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/skills/Annndy9527/LICENSE)
- [Tong-cloud3/nx-mechanical-engineering-skills](https://github.com/Tong-cloud3/nx-mechanical-engineering-skills/tree/d36f45395831be388a1861b230b5bf2c8997aa72) · [MIT](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/skills/Tong-cloud3/LICENSE)
- [lyq5123/nx-skills](https://github.com/lyq5123/nx-skills/tree/4f8d8771ecdc2b6b2964cc96ddc33550d9efe056) · [MIT](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/skills/lyq5123/LICENSE)
- [BaratiLab/mechanical-engineering-skills](https://github.com/BaratiLab/mechanical-engineering-skills/tree/119b1a946e2ea43784f5d045057b59757a1a7dd1) · [MIT](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/skills/BaratiLab/LICENSE)


## MCP 与辅助工具源码选集

[本地目录](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/mcp/README.md) · [固定版本与文件摘要](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/mcp/manifest.json)。文件按各上游许可原样节选。EngGate 的 [依赖声明](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/mcp/EngGate/third-party/README.md) 随附。未包含 PartSpec 在线模型和外部应用程序。

- [TKSBG/DimSift](https://github.com/TKSBG/DimSift/tree/628ffc314e117384e2d7f56c66659f38ecb1223f) · [Apache-2.0](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/mcp/DimSift/LICENSE)
- [aishasalim/cadproof](https://github.com/aishasalim/cadproof/tree/4fba3d7486ef3599f10e7e9aa48de13a2bac90ec) · [MIT](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/mcp/cadproof/LICENSE)
- [rrrrrremy/partspec-mcp](https://github.com/rrrrrremy/partspec-mcp/tree/4803777eeda49b720bbe14e2f37aee4c33d20ca4) · [MIT](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/mcp/partspec-mcp/LICENSE)
- [TKSBG/zwcad-mechanical-mcp](https://github.com/TKSBG/zwcad-mechanical-mcp/tree/6cae83a2f08a1d88e166b7b85de066494d9227dc) · [Apache-2.0](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/mcp/zwcad-mechanical-mcp/LICENSE)
- [neka-nat/freecad-mcp](https://github.com/neka-nat/freecad-mcp/tree/771b7f10184c67bca6d1b1fad293408f0260dec7) · [MIT](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/mcp/freecad-mcp/LICENSE)
- [TKSBG/EngGate](https://github.com/TKSBG/EngGate/tree/14e0743a2d627c9c53081ed1ccb5cd0f8e82493d) · [Apache-2.0](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/mcp/EngGate/LICENSE)
