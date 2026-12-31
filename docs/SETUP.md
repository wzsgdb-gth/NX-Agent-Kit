# 从解压到第一次调用

## 1 发现与安装

使用 Agent 自动配置时请从[专用指南](AGENT-SETUP.md)开始。以下为手动流程。在仓库根目录审阅脚本与依赖后，先执行 `.\setup.ps1 -CheckOnly`。

- `READY` 表示找到兼容的解释器，可执行下面的安装命令。
- `NOT_FOUND` 时先核对自定义路径。确认缺失且允许下载时，改用 `.\setup.ps1 -InstallPython`，它会继续完成配置。
- `INCOMPATIBLE` 时检查已有版本和 venv，或传入 `-PythonExe`。

~~~powershell
.\setup.ps1
~~~

安装器优先读取 UGII_BASE_DIR，再检查卸载注册表和 C、D 盘 Siemens 常见路径。多个版本或未找到时，由用户指定包含 NXBIN 的目录。例如：

~~~powershell
.\setup.ps1 -NX 'E:\Siemens\NX版本目录'
~~~

安装器从项目旧虚拟环境、PATH、py 启动器和常见安装目录选择外部 64 位 CPython，优先 3.12。其他 3.10 及以上的 Python 3 版本仅作为候选。按次版本在 .local/venvs 下创建独立环境，要求 venv、pip、依赖安装和导入成功。缺少合适环境时报告原因。手动指定示例为 .\setup.ps1 -PythonExe "C:\Python311\python.exe"。不替换系统 Python 或 NX 自带解释器。

公开版使用轻量检索，提供 .NET 声明和 C++ 类名线索。Python 版本须以依赖安装及本机验证为准。

### Python 环境分工

- 核心服务用安装器生成的虚拟环境，遵循 [requirements.txt](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/requirements.txt)。
- NX 自带 Python 在 NX 内执行 Journal，勿向其中安装外部服务依赖。
- [可选的外部 MCP 管理器](../tools/mcp-manager/README.md) 使用独立虚拟环境及不同版本的 MCP SDK。仅查看清单时不必安装它。各后端依赖另行隔离。

## 2 接入客户端



从脚本最后输出的 .local/nx-…-Build 目录读取以下文件。安装器只生成配置。请 Agent 合并两项服务，先备份原文件，同名冲突先说明，不覆盖其他服务。按客户端版本和项目可信设置确认加载。

|客户端|生成内容|建议项目位置|
|---|---|---|
|WorkBuddy|workbuddy.json 的 mcpServers|配置合并已有记录，完全重启后须在原生会话核对调用|
|Codex|codex.toml 两段及 env 子表|.codex/config.toml|
|Claude Code|claude.json 的 mcpServers|.mcp.json|
|Cursor|cursor.json 的 mcpServers|.cursor/mcp.json|

重载客户端或新开会话，检查 nx_api 和 nx_runtime。无需同时加载旧 mcp.json.example 或 agent.py init 生成的单服务配置。若客户端不识别 Skill，直接要求读取仓库内 SKILL.md。切换安装、升级或移动目录后重新生成。不同 NX 版本不要同时共用活动桥。

## 3 同步终端与 NX 环境

将下方占位符换为刚生成的目录。MCP 配置不会自动改变其他进程的环境。新终端重复执行此段。

~~~powershell
$configDir = '.local\<生成的目录名>'
# 以下以 WorkBuddy 为例，Cursor 或 Claude Code 可换用对应 JSON。
$c = Get-Content "$configDir\workbuddy.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$python = $c.mcpServers.nx_runtime.command
$c.mcpServers.nx_runtime.env.psobject.Properties | ForEach-Object { Set-Item "Env:$($_.Name)" $_.Value }

& $python agent.py status
& $python agent.py catalog base
& $python agent.py probe base
~~~

## 4 初始化 API

调用 dev_environment({})，核对根目录、Build、Runner 和 selected_id。将 selected_id 填入 dev_api_index 的 installation_id，首次扫描 NXBIN/Managed/NXOpen*.xml 和可用的 UGOPEN/NXOpen。再调用 dev_api_search，参数示意如下。

~~~json
{"installation_id":"<selected_id>","query":"CreateExtrudeBuilder","limit":12}
~~~

首次建库可能耗时。未加载 MCP 时可用以下独立 CLI 排查，CLI 使用 .local/api 缓存，与服务的版本目录分开。

~~~powershell
& $python agent.py api CreateExtrudeBuilder
& $python agent.py api CreateChamferBuilder --headers
~~~

找不到 XML 时检查安装选项，缺少 HXX 时可先查 XML。按完整名称、类名或方法子串搜索，保留原始重载，必要时回查本机源文件。DLL 文件名只提示版本，用只读 Journal 输出 sys.version 核实。此后按 RUNTIME.md 选择执行路径。
