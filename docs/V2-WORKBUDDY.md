# WorkBuddy 本机插件 0.7.70 · 开发版

本分支请运行 py -3.12 -I -B tools/preview7/build_candidate.py dist 并解压新生成的开发包。已发布的 [Beta 3 Windows 安装包](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-beta.3/NX-Agent-Kit-v2.0.0-beta.3.zip) 请用[对应版本说明](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.3/docs/V2-WORKBUDDY.md)。开发包解压到新的纯英文目录。运行 01-安装V2.cmd 和 02-检查V2.cmd。请保留根目录的 engine.zip，无需二次解压。已发布的 Beta 2 请按[对应安装说明](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/docs/V2-WORKBUDDY.md)操作。

在包含 01-安装V2.cmd 的目录打开 PowerShell。把 $nx 换成目标安装目录。首次创建专用任务目录，输出目录 plugin 必须尚不存在。

~~~powershell
$engine = (Get-Location).Path
$base = Split-Path $engine -Parent
$nx = 'D:\Program Files\Siemens\NX1872'
New-Item -ItemType Directory -Path "$base\background-home" -ErrorAction Stop
& .\v2\.venv\Scripts\python.exe -I -B .\tools\preview7\workbuddy_plugin770.py --package $engine --archive "$engine\engine.zip" --root $nx --out "$base\plugin"
~~~

1. 成功时 API、运行时、后台、动态连接器应分别报告 7、45、7、7 个工具。输出的 nx-agent-kit-v2 目录与 ZIP 仅供当前电脑使用。通过所在版本 WorkBuddy 的本地插件注册流程添加该目录，再在「发现 → 我的」中启用。若当前版本没有本地注册入口，请使用主页的通用 MCP 配置。生成器不修改客户端，不会接管旧服务或授予权限。
2. 新建任务，指定 nxak2-api 调用 dev_environment，核对版本。用 nxak2-runtime 的 nx_toolbox 核对可见清单。未连接 Journal 时 offline 属于正常状态。若仍是旧清单，在空闲时从托盘退出 WorkBuddy 后重开。后台任务由 nxak2-background 独立管理，查询时保留同一服务及任务号。
3. 切换固定 UG 安装或移动引擎目录时，先等待已有任务结束，用新目录重新构建并核对版本。不要覆盖正在运行的插件或任务目录，不要上传生成的本地配置。

动态入口 nxak2-live 的任务恢复方法见 [Beta 3 使用说明](V2-BETA3.md)。固定后台入口与动态入口不可混用。

[English instructions](../README.en.md) · The optional plugin is generated locally after installation. Use a dedicated ASCII path, replace the example NX root and register the generated folder with your client. Do not distribute the generated files. The generic MCP profile is available independently.

动态入口 nxak2-live 先用 nxak_live_select 确认 PID、版本及 epoch。切换后重新选择目标并使用新 epoch，前台待审操作不会迁移。后台需确认 model_ready，用 nxak_model_submit 提交一次并保留任务号。前台只读检查用 nxak_live_connect，若返回 prepared，在对应 UG 中五分钟内用 Alt+F8 运行单次 Journal，核对授权后再连接。检查完用 nxak_live_release 释放。只读授权不允许写入。

[Beta 1 对应说明](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.1/docs/V2-WORKBUDDY.md) 仅供回退，旧插件不能与新引擎混用。
