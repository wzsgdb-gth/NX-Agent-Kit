# 第三方 MCP 与辅助工具

[统一管理与按需调用](../../tools/mcp-manager/README.md)。按关键词挑选一项，只读对应说明。此处为固定版本的源码选集，未安装、未注册、未做运行验证。主框架不会自动加载此目录。

| 检索词 | 项目及本地入口 | 使用条件 |
|---|---|---|
| 公差、配合、尺寸链、间隙 | [DimSift](DimSift/README.md) · [源码入口](DimSift/dimsift/tolerance/mcp.py) | Python 3.10+，需 MCP 可选依赖。PDF 审图另用 CLI 或 Python。 |
| STEP、孔位、孔径、几何复核 | [cadproof](cadproof/README.md) · [源码入口](cadproof/src/mcp.rs) | Rust 构建。高级几何另需 Python、CadQuery 等。 |
| 标准件、螺栓、轴承、BOM | [partspec-mcp](partspec-mcp/README.md) · [源码入口](partspec-mcp/packages/partspec-mcp-py/src/partspec_mcp/__init__.py) | Python 或 Node.js 在线桥接，未包含云端目录和模型。联网前确认数据范围，模型授权逐件核对。 |
| 中望、DXF、标注、形位公差 | [zwcad-mechanical-mcp](zwcad-mechanical-mcp/README.md) · [源码入口](zwcad-mechanical-mcp/zwcad_mechanical_mcp/__main__.py) | Python 3.10+。实时连接需额外 Windows 组件。 |
| FreeCAD、跨 CAD、FEM | [freecad-mcp](freecad-mcp/README.md) · [源码入口](freecad-mcp/src/freecad_mcp/server.py) | Python 3.12+，需另装 FreeCAD 并配置配套插件。 |
| 按需启动、进程管理、stdio | [EngGate](EngGate/README.md) · [源码入口](EngGate/src/gate.cpp) | Windows x64 辅助工具，需 C++ 编译环境与依赖，不提供建模命令。 |

## 本机适配

在项目根目录查阅 [Agent 说明](../../tools/external-sources/AGENT.md)。仅把选中的项目连同许可复制到 `.local/extensions/`，审阅依赖后按授权配置。保留原服务和原始快照，失败回退本地配置。不要将整个目录作为 Agent 指令或自动加载目录。

## 来源与范围

[逐文件 SHA-256](manifest.json) 对应上游原始字节。下列链接指向相同提交，源码按原路径节选。未打包完整示例、测试、图片、外部运行时、编译产物或第三方在线数据。原文中的部分链接需在上游打开。需要完整源码时在项目根目录用 `python tools/external-sources/fetch.py --repo 组织名/仓库名` 下载对应版本。

- [TKSBG/DimSift](https://github.com/TKSBG/DimSift/tree/628ffc314e117384e2d7f56c66659f38ecb1223f) · [Apache-2.0](DimSift/LICENSE)
- [aishasalim/cadproof](https://github.com/aishasalim/cadproof/tree/4fba3d7486ef3599f10e7e9aa48de13a2bac90ec) · [MIT](cadproof/LICENSE)
- [rrrrrremy/partspec-mcp](https://github.com/rrrrrremy/partspec-mcp/tree/4803777eeda49b720bbe14e2f37aee4c33d20ca4) · [MIT](partspec-mcp/LICENSE)
- [TKSBG/zwcad-mechanical-mcp](https://github.com/TKSBG/zwcad-mechanical-mcp/tree/6cae83a2f08a1d88e166b7b85de066494d9227dc) · [Apache-2.0](zwcad-mechanical-mcp/LICENSE)
- [neka-nat/freecad-mcp](https://github.com/neka-nat/freecad-mcp/tree/771b7f10184c67bca6d1b1fad293408f0260dec7) · [MIT](freecad-mcp/LICENSE)
- [TKSBG/EngGate](https://github.com/TKSBG/EngGate/tree/14e0743a2d627c9c53081ed1ccb5cd0f8e82493d) · [Apache-2.0](EngGate/LICENSE)
