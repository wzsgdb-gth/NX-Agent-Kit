# 让 Agent 在 Windows 上配置 NX-Agent-Kit

适用于有本机终端、文件和网络权限的 Agent。可复制[首页提示词](../README.md)。以下步骤由 Agent 执行，遇到需要用户选择的步骤时保留进度。无需上传模型、许可证、环境变量或完整客户端配置。

## 1. 取得项目并定位 UG

- 已打开项目就使用当前目录，保留本地修改。否则从[官方仓库 ZIP](https://github.com/wzsgdb-gth/NX-Agent-Kit/archive/refs/heads/main.zip) 下载并解压到新的、当前用户可写的目录。不要在临时目录安装，移动目录后需重新生成配置。
- 读取 AGENTS.md、.agents/skills/nx-local/SKILL.md 和 docs/SETUP.md，审阅 setup.ps1、python-web.ps1、configure.py、requirements.txt。按 setup.ps1 的路径规则查找 NXBIN 下的 ugraf.exe。多版本时列出路径和版本供选择。未找到时先询问安装目录。UG 本体和许可证由用户提供，不自动安装或调整。

## 2. 缺少外部 Python 时自动补装

项目到本地、完成脚本审阅后，第一步运行 `.\setup.ps1 -CheckOnly`。此步骤只检测 Python 和 NX，不下载、不创建环境。多版本 NX 需传入 -NX。按以下结果处理。

| 检测结果 | 下一步 |
|---|---|
| PYTHON=READY | 复用已有外部 64 位 CPython 3.10+，优先 3.12。直接进入第 3 步。 |
| PYTHON=INCOMPATIBLE | 找到了解释器但验证失败。检查位数、版本、venv 或指定 -PythonExe，不自动重复下载。 |
| PYTHON=NOT_FOUND | 检查是否有用户指定的自定义安装路径。确认没有 Python 且已获安装授权后，执行下方命令。 |

~~~powershell
.\setup.ps1 -InstallPython
~~~

该命令再次检查本机。仅缺失时通过 [WinGet](https://learn.microsoft.com/windows/package-manager/winget/install) 从 winget 源安装当前用户版 Python.Python.3.12 x64。遇到协议由用户确认。成功后自动复查并继续安装，直接使用输出目录进行第 3 步的自检，无需再跑安装脚本。

若找不到 WinGet 命令，安装器会下载 [Python 3.12.10 x64](https://www.python.org/downloads/release/python-31210/)，校验 SHA-256 和 Python Software Foundation 签名后安装。WinGet 已运行但失败或用户取消时停止，不自动重试。用户可从 [Python 官网](https://www.python.org/downloads/windows/) 手动安装后重新检查。已有兼容的 Python 时两种下载都会跳过。

## 3. 安装项目并自检

在项目根目录运行以下命令。多版本或环境未被自动发现时，按 [SETUP.md](SETUP.md) 给 setup.ps1 传入 -NX 和 -PythonExe。安装器在 .local 下隔离安装依赖，默认使用 PyPI，保留用户已有的可信企业源。

~~~powershell
.\setup.ps1
~~~

将脚本最后输出的实际目录赋给 $configDir，使用本次生成的配置进行双服务测试。只使用自己刚生成并核对过的配置，该测试会执行其中的命令。

~~~powershell
$file = Join-Path $configDir 'workbuddy.json'
$c = Get-Content -LiteralPath $file -Raw -Encoding UTF8 | ConvertFrom-Json
& $c.mcpServers.nx_runtime.command tests/check_services.py $file
~~~

预期 nx_api 和 nx_runtime 各有一行 PASS。失败时报告具体服务、错误和下一步。此测试不需要启动 UG。

## 4. 接入当前客户端

WorkBuddy 使用本次生成的 workbuddy.json 作为标准 stdio 配置参考，已记录配置合并和独立服务调用；完全退出并重启 WorkBuddy 后，原生会话调用仍待单独验证。按当前版本的自定义 MCP 功能添加 nx_api 和 nx_runtime，逐项保留 command、args、env。其他客户端参考 [配置表](SETUP.md)。不要导入旧版 mcp.json.example。

只修改已明确识别且获得授权的配置。修改前备份，保留其他服务和字段，完全相同则跳过，同名不同配置时先让用户选择。若只能手动添加，给出生成文件的完整路径并引导用户操作，不猜测配置文件位置。重载后在客户端实际调用 dev_environment，核对 NX 路径和 Build，检查是否能列出 nx_status。

## 5. 按用户任务选择验证方式

只配置环境时，先报告已完成的检查。尚未授权建模时不要主动创建文件。

- **后台新件**。按[运行指南](RUNTIME.md)提交独立任务并等待终态。此路径不要求连接当前窗口。把文件路径、实体数、重开结果和未完成检查分别列出。
- **当前工作部件**。使用下方实时桥流程。不能用后台任务成功代替当前窗口连接成功。

按 [运行指南](RUNTIME.md) 和 [环境同步步骤](SETUP.md) 核对工作区。首次连接时引导用户在专用 NX 会话中按 Alt+F8 播放 agent.py status 指示的桥接 Journal。不要重复加载或强退现有窗口。调用 nx_status 和 nx_toolbox，核对会话、工作部件或空白状态，不修改模型。

最后分别报告 Python 与依赖、双服务自检、客户端工具加载、UG 实时连接四项结果。每项注明通过、失败或待验证，并给出依据。仅在用户需要当前窗口时验证实时桥。后台任务单独报告结果，未请求的项目注明未执行。
