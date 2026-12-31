# NX-Agent-Kit V2

**07.71 开发版** 支持[图纸驱动的动态前台建模](v2/DRAWING771.md)。视觉 Agent 根据用户附图编排毫米尺寸和特征，专用 MCP 负责审阅、提交和查询。需在 UG 确认后才新建测试件。随包的原有 WorkBuddy 插件仍为 0.7.70，图纸服务须单独启动。

[Kart Master 前台分步演示](v2/KART770.md)已加入本地开发版。

本分支正在开发 **07.70 原生关联建模**。支持[原生轮毂、阶梯轴、轴承座与箱体](v2/NATIVE702.md)。新增[完全约束草图、关联轴承座、阵列镜像和已有零件副本修改](v2/NATIVE703.md)。见[改尺寸与生成系列零件](v2/PARAMETRIC.md)。下方公开下载仍为 Beta 3，不含开发版功能。

**V2 Beta 3 · 0.7.69**　[标准库核心](v2/CORE_BUNDLE.md)可以独立运行。[MCP 与 Skill 宿主](v2/PLUGINS.md)可单独安装或撤下。见[独立性核查](docs/CORE-INDEPENDENCE-0769.md)。

[可选扩展目录](docs/EXTERNAL-SKILLS.md) · 工业知识、机械设计 Skill、工程图识别和第三方 MCP。按需自行下载，基础建模无需安装。

> 本仓库采用分组件许可。当前主线的[清单内源码](LICENSE-SCOPE.json)适用[个人与小规模使用许可](LICENSE-PERSONAL.md)。旧版 Beta 1 仍按发布时的许可使用。

让本机 AI Agent 通过 MCP 连接 Siemens NX（UG）。先离线预览参数，再选择本机 NX 版本，用测试零件验证建模、保存与文件重开。**V2 Beta 是主线版本，V1 保留独立回退分支。**

**[下载 Windows V2 Beta 3](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-beta.3/NX-Agent-Kit-v2.0.0-beta.3.zip)** · [发布说明](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.3) · [English](README.en.md) · [V1 回退](#回退到-v1) · [Beta 2](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.2)

**单机推荐**　完成安装和检查后，打开 v2/Start-V2.cmd 选 **8**。仅发现一套 UG 时自动选择，多套时按编号选。生成 13 项工具的精简配置，核对后自行导入。试用[六种组合零件](v2/COMPOUND.md)前请先离线预览。详见[安装、任务恢复与验收范围](docs/V2-BETA3.md)。

## 第一次使用

解压前请将下列命令的结果与 [SHA256SUMS.txt](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-beta.3/SHA256SUMS.txt) 核对。一致后解压到全新的本机纯英文可写目录，例如 D:\NXAK\beta3\engine

~~~powershell
Get-FileHash .\NX-Agent-Kit-v2.0.0-beta.3.zip -Algorithm SHA256
~~~

准备 Windows x64、带 Python Launcher 和 Tcl/Tk 的外部 Python 3.12，以及可用的 Python 依赖源。实际建模还需要已安装的 NX 和相应许可。连接 Agent 时，客户端须支持本地 stdio MCP。

1. 将 `NX-Agent-Kit-v2.0.0-beta.3.zip` 完整解压到新的、长期保留的可写目录。已有 V1 的用户请保留原目录、客户端配置和零件备份。
2. 双击 **`01-安装V2.cmd`**，在 `v2/.venv` 安装依赖。完成后运行 **`02-检查V2.cmd`**。如果未安装 NX，可先做下一步的离线预览。
3. 打开 **`v2/Start-V2.cmd`**，选 **6** 进入管理器，点击「一键预览四件套」。应看到四孔板、轮廓拉伸件、回转套筒和扇形拉伸件的参数与理论体积。预览不会生成 PRT，也不会占用 NX 许可。
4. 已安装 NX 时，在管理器选择含 `NXBIN` 或 `UGII` 的根目录。点击「检查环境」和「验证 MCP 服务」，通过后「新建独立配置」。将生成的 JSON 导入单独的测试客户端配置，保留其他服务。发现多套 NX 时请明确选版。
5. 需要后台建模时，重新打开启动菜单，选 **7** 生成包含后台服务的独立候选配置，按提示选择目标安装并检查 `nxak-profile.json`。同一测试环境只启用一套 NX 配置。提交任务会尝试启动独立 NX 进程并占用许可。

安装脚本会准备 WorkBuddy 所需的 Python 依赖。插件注册、客户端配置导入和 NX 内授权需要另行完成。配置含本机路径，移动目录或更换 NX 后请重新生成。

[初次体验](v2/FIRST_RUN.md) · [桌面管理器](v2/MANAGER.md) · [多版本选择](v2/PROFILE_CANDIDATE.md) · [前台授权流程](v2/EXECUTION_MODES.md) · [插件开发](v2/PLUGIN_SDK.md)

[WorkBuddy 本机插件生成与验证](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.3/docs/V2-WORKBUDDY.md)

## 用一块测试件验证

导入后台配置后，可以向 Agent 发送下面的任务。请先确认使用的是 V2 后台服务。

> 只提交一次 20 × 12 × 5 mm 的长方体建模任务。记下任务号，用同一服务查询状态和结果，报告体积、文件相对路径和完整性。若状态不明，停止并保留任务号，不要重新提交。

预期体积为 **1,200 mm³**。确认任务完成和文件摘要匹配后，再用 NX 重开 PRT 核对实体与尺寸。需要操作前台工作件时，请先在可丢弃的毫米制测试件中连接相应的 V2 Journal，核对版本、工作件与授权范围。

## Beta 验证范围

| 范围 | 已验证的内容与限制 |
|---|---|
| 版本选择 | 同一台 Windows 电脑实测 NX 1872.1500 与 Designcenter 2612.1700。选择会绑定安装标识。切换前台窗口不会自动改绑。 |
| 零件建模 | 两个版本均在隔离进程中测试多边形拉伸、旋转管件、单面开口长方体抽壳、七槽带轮与冲突回滚。测试包括 PRT 保存、重开和 STEP 导出。 |
| 工具范围 | keyed_pulley 支持键槽和可选轴向减重孔，array_plate 支持阵列倒角孔板，vpulley 仍生成毛坯。前台写入仍需单独审阅。 |
| 客户端 | NX Agent Kit 0.7.68 在 WorkBuddy 新增 nxak2-live。已实测从 1872 切换至 2612，旧引用随切换失效。通用包不携带个人配置。 |

详见[开发与实测记录](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/docs/V2-DEVELOPMENT-PLAN.md)。[反馈问题](https://github.com/wzsgdb-gth/NX-Agent-Kit/issues)时请附 NX Build、客户端版本、复现步骤和脱敏后的错误。不要上传本机配置、许可信息、客户模型或专有 NX 文档。使用云端 Agent 时，提示词和工具输出可能离开本机。

## 回退到 V1

如需恢复 [Beta 1](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.1)，请先等任务结束，停用 Beta 3 连接器，再从单独目录恢复旧引擎及配套配置。不要混用两版插件和引擎。

先等待任务结束并保存工作，停用 V2 的 NX 连接器，恢复原 V1 客户端配置。若需重装，请将 [V1 安装包](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v1-archive/NX-Agent-Kit-V1.zip) 解压到单独目录，按 [legacy/v1 分支指南](https://github.com/wzsgdb-gth/NX-Agent-Kit/tree/legacy/v1) 操作。公共归档不含个人配置。回退配置不会撤销已保存的零件修改。

## 许可与来源

V1 及其衍生部分沿用[原基线](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/BASELINE.md)的 [GPL-3.0](LICENSE-GPL-3.0)。[MIT 文本](LICENSE)中的版权声明为 Copyright (c) 2026 火条猴，仅适用于权利人以 MIT 授权的部分。各组件来源、作者与许可见[第三方声明](THIRD_PARTY_NOTICES.md)。本项目不提供 Siemens NX、许可、开发文档或模型推理服务。

**自研组件（源码可见，限制再分发）**　范围见[逐文件清单](LICENSE-SCOPE.json)与[审计说明](docs/LICENSE-AUDIT.md)。仅明确标注 `LicenseRef-NXAK-Personal-1.1` 的独立组件适用[个人与小规模使用许可](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/LICENSE-PERSONAL.md)。个人收费接单免费。同一组织及关联方合计不超过 10 名实际使用者可免费用于内部业务。超过 10 人须事先取得火条猴的书面授权，是否收费由火条猴决定。无论人数或是否收费，使用受限代码开发其他产品、对外分发或提供软件服务均须事先取得书面授权。既有 GPL、MIT、第三方组件和已发布版本的许可不变。
