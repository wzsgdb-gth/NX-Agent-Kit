# WorkBuddy 本机插件 · v2.1.1 正式版（插件版本 0.7.76）

> [!WARNING]
> **仅限 WorkBuddy：建议优先使用后台建模。** 在本机实测中，通过实时桥在 UG 前台逐步建模很慢。日常新建零件建议在后台生成 PRT，再用 UG 打开检查。仅在需要现场演示或操作当前工作件时考虑前台建模。

**先选一种接入方式。** 要使用标准版草图草稿、离线预检和图纸工具，请按[标准版安装与排障](V2-STANDARD-0773.md)导入通用配置，后台服务为 `nxak2_background`。以下说明只适用于原生插件，服务名使用短横线。不要同时启用两套同名工具。

## 原生插件建模提示词

> 请仅使用 V2 插件的 nxak2-background 新建零件。先核对是否支持所需特征。若不支持，请说明限制并停止，不要自动切换到实时桥。完成后返回任务号、PRT 路径和校验结果。

**从 v2.1.0 升级**　两版的插件版本均为 0.7.76。本次更新安装引导，已有插件可继续使用。如需切换目录，请先备份配置，在新目录构建，并在客户端核对实际启动路径。保留[原安装包](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.1.0)和旧任务目录，方便回退。

## 本机构建

从 [v2.1.1 发布页](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.1.1) 下载 NX-Agent-Kit-v2.1.1.zip，核对同页 SHA256SUMS.txt 后，解压到全新的个人专用可写英文目录，如 D:\NXAK\v2.1.1\engine。运行 01-安装V2.cmd，按 N 跳过通用配置。保留根目录的 engine.zip，无需二次解压。插件不会自动安装外部技能或图纸服务。

在包含 01-安装V2.cmd 的目录打开 PowerShell。把 $nx 换成目标安装目录。下面的首次构建命令会在解压目录的上一级创建 background-home 和 plugin，执行前请确认该位置可写，且这两个目录尚不存在。保留旧任务目录以便查询。若提示找不到 background-home，请确认它与 engine 目录并列，且当前工作目录是 engine。

~~~powershell
$engine = (Get-Location).Path
$base = Split-Path $engine -Parent
$nx = 'D:\Program Files\Siemens\NX1872'
New-Item -ItemType Directory -Path "$base\background-home" -ErrorAction Stop
& .\v2\.venv\Scripts\python.exe -I -B .\tools\preview7\workbuddy_plugin770.py --package $engine --archive "$engine\engine.zip" --root $nx --out "$base\plugin"
~~~

1. 隔离自检中，API、运行时、后台、动态连接和建模指南分别列出 7、45、7、7、4 个工具。自检成功后仍需在客户端核对实际加载状态。输出的 nx-agent-kit-v2 目录与 ZIP 仅供当前电脑使用。通过所在版本 WorkBuddy 的本地插件注册流程添加该目录，再在「发现 → 我的」中启用。若当前版本没有本地注册入口，请使用主页的通用 MCP 配置。生成器不修改客户端，不会接管旧服务或授予权限。
2. 新建任务，指定 nxak2-api 调用 dev_environment，核对版本。用 nxak2-runtime 的 nx_toolbox 核对可见清单。未连接 Journal 时 offline 属于正常状态。若仍是旧清单，在空闲时从托盘退出 WorkBuddy 后重开。后台任务由 nxak2-background 独立管理，查询时保留同一服务及任务号。
3. 切换固定 UG 安装或移动引擎目录时，先等待已有任务结束，用新目录重新构建并核对版本。不要覆盖正在运行的插件或任务目录，不要上传生成的本地配置。

原生插件的任务位于 background-home 下。切换到通用配置前先核对任务目录。任务未找到时保留任务号，在原服务和目录查询，不要自动重提。

动态入口 nxak2-live 的任务恢复方法见 [Beta 3 使用说明](V2-BETA3.md)。固定后台入口与动态入口不可混用。

[English instructions](../README.en.md) · The optional plugin is generated locally after installation. Use a dedicated ASCII path, replace the example NX root and register the generated folder with your client. Do not distribute the generated files. The generic MCP profile is available independently.

动态入口 nxak2-live 先用 nxak_live_select 确认 PID、版本及 epoch。切换后重新选择目标并使用新 epoch，前台待审操作不会迁移。后台需确认 model_ready，用 nxak_model_submit 提交一次并保留任务号。前台只读检查用 nxak_live_connect，若返回 prepared，在对应 UG 中五分钟内用 Alt+F8 运行单次 Journal，核对授权后再连接。检查完用 nxak_live_release 释放。只读授权不允许写入。

[v2.0.0 回退包](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0) · [Beta 1 对应说明](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.1/docs/V2-WORKBUDDY.md) 仅供回退，旧插件不能与新引擎混用。
