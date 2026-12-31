# NX Agent Kit · 本地适配开发预览版

> 本文保留 V1 本地适配流程。新安装请先看 [V2 Beta 主页](README.md)。需要原版时请使用 [V1 归档](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v1-archive)。

用具备终端和文件编辑权限的编程 Agent 打开本目录，发送下面这句话。

> 请阅读 AGENTS.md，按我的 NX 环境创建独立适配副本，执行自检并配置本地启动入口。只用测试零件验收，报告未验证项和回退方法。

下载不会触发程序。框架不提供推理服务。使用者自行选择本地或云端 Agent 并承担用量。云模型可能接收 Agent 读取的内容。需要 Windows、已授权的 NX、外部 Python 3.12 和可用依赖源。

- [工具 API](docs/tools.json) 收录 126 条声明，实际可用性取决于会话。
- [Agent 工作流程](AGENTS.md) 说明如何探测、修改、验证和回退。
- [底层机制](docs/adaptive.md) 与 [基线说明](BASELINE.md) 供开发者参考。正式启动以 .local/mcp.json 为准，直接运行基线入口会绕过版本选择。每个副本有独立工作区。

回退时在仓库根目录运行以下命令，重载 MCP 并在新的 NX 会话播放输出的 Journal。代码回退无法撤销建模操作。

~~~powershell
.\.venv\Scripts\python.exe agent.py rollback
~~~

2026-12-13 使用已有 Python 3.12 环境测试离线探测、API 导出、副本生成、四项模拟测试、模拟桥切换、启动、修改后拒绝激活和回退。未验证全新安装、真实跨版本建模和第三方 Agent 自主修复效果。测试记录不提供安全隔离。请勿公开 .local、配置和模型。

沿用 [GPLv3](LICENSE-GPL-3.0) 和 [第三方声明](THIRD_PARTY_NOTICES.md)。
## 本地 API 查询预览

在仓库根目录用外部 Python 运行 python agent.py api CreateExtrudeBuilder。在这里查看[源码出处、例子和验证范围](docs/api-reuse.md)。这个命令供有终端权限的 Agent 使用，不增加 MCP 工具数。
