# NX-Agent-Kit V2

> **0.7.73 开发分支** · [标准版安装、扩展选择与排障](docs/V2-STANDARD-0773.md) · [V1/V2 能力复审](docs/V2-AUDIT-0773.md)。下方下载和提示词仍对应已发布的 Beta 5。

**让 AI Agent 在 Siemens NX（UG）里建模。** 通过 MCP 连接本机 NX，在前台看零件逐步成形，或在后台生成并校验 PRT 文件。

**[一键安装提示词](#一键安装提示词)** · **[下载 Windows 版 · Beta 5 · 0.7.72](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-beta.5/NX-Agent-Kit-v2.0.0-beta.5.zip)** · [快速安装](#第一次使用) · [图纸建模](v2/DRAWING771.md) · [实测范围](#beta-验证范围) · [English](README.en.md)

> [!WARNING]
> **仅限 WorkBuddy：建议优先使用后台建模。** 在本机实测中，通过实时桥在 UG 前台逐步建模很慢。日常新建零件建议在后台生成 PRT，再用 UG 打开检查。仅在需要现场演示或操作当前工作件时考虑前台建模。

![NX 中的卡丁车造型零件，左侧模型历史记录显示拉伸、圆柱、合并和减去等特征](https://raw.githubusercontent.com/wzsgdb-gth/NX-Agent-Kit/main/docs/showcase/kart-nx.png)

**前台建模实录 · 卡丁车造型零件**

左侧特征树记录了车身拉伸、轮毂成形和开孔等操作。这个示例按工程图分步构建，座舱局部尺寸采用估算，M30 螺纹简化为光孔。加工前仍需对照原图复核尺寸和公差。

| 你想做什么 | 从这里开始 |
| --- | --- |
| 先验证安装 | [用一块测试件验证](#用一块测试件验证)，检查体积、文件摘要和重开结果 |
| 让 Agent 看图建模 | 单独配置[图纸服务](v2/DRAWING771.md)，在 UG 内审阅计划并确认执行 |
| 扩展专业能力 | 浏览[社区扩展目录](community/README.md)、[可选 Skill 与知识库](docs/EXTERNAL-SKILLS.md)，了解[插件隔离范围](v2/PLUGINS.md) |

## 一键安装提示词

点击下方代码块右上角的复制按钮，把整段发给能操作本机的 Agent（如 Codex、WorkBuddy）。多版本选择和客户端授权可能需要你确认。也可以[手动安装](#第一次使用)。

~~~text
请在我的 Windows 电脑上安装 NX-Agent-Kit V2，并接入当前 Agent 的 MCP 客户端。
从 https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.5
下载 NX-Agent-Kit-v2.0.0-beta.5.zip 和 SHA256SUMS.txt。核对 SHA-256，
不匹配就停止。完整解压到新的固定、可写、纯英文目录，保留旧版和已有配置。
阅读 00-使用说明.txt 和 README.md，审阅安装脚本。复用带 Tcl/Tk 的 Python 3.12，
缺少时先告诉我。在解压目录运行 .\01-安装V2.cmd --no-pause，失败就停止并报告。
进入 v2 目录，运行 .\.venv\Scripts\python.exe -I -B auto_setup69.py --menu
生成并验证精简 MCP 配置。多个 UG 版本让我选，未找到 UG 就报告，不猜路径。
核对 Selected UG 和 Profile，备份当前客户端配置，仅合并新生成的 V2 服务。
如有同名冲突先问我。无法直接导入时，告诉我配置路径和剩余步骤。
分别报告安装自检、UG 版本、MCP 握手、客户端实际调用结果。未验证项明确标出。
不要启动或修改 UG，不改许可，不建模，不运行 V1 安装脚本。
~~~

## 第一次使用

[SHA256SUMS.txt](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-beta.5/SHA256SUMS.txt) · [回退到 Beta 4](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.4)

准备 Windows x64、Python 3.12（含 Tcl/Tk，建议安装 py 启动器）及可用的 Python 依赖源。真实建模还需要相应 UG 安装和许可。使用支持本机 stdio MCP 的客户端。

1. 下载上方安装包，核对 SHA-256 后完整解压到全新本机可写英文目录，例如 `D:\NXAK\Beta5`。保留旧目录、配置和零件备份。
2. 双击 **01-安装V2.cmd**。它会在 v2/.venv 安装依赖并自检。按 **Y** 生成精简 MCP 配置，多版共存时按编号选择。按 **N** 可只安装。无 UG 时可用 v2/Start-V2.cmd 选 6 离线预览。
3. 打开屏幕上 **Profile** 指向的配置，核对目标版本和路径，按客户端要求合并服务并新建会话。不要覆盖已有配置。移动目录或切换安装后，用 v2/Start-V2.cmd 选 8 重新生成。需要复查时运行 **02-检查V2.cmd**。

**可选功能**　基础建模无需 Git、GitHub CLI 或社区插件。纯计算 MCP 在 Windows 上由独立宿主隔离，无法创建沙箱时停止启动。完成本机测试并启用适配后，可双击 **03-社区投稿.cmd**。仅分享配置无需 GitHub CLI。公开源码需安装 Git 和 [GitHub CLI](https://cli.github.com/)，完成 gh auth login，预览后再次输入仓库全名确认。投稿不会自动安装或合并代码。

## 选用建模方式

- **图纸前台建模**　按[图纸服务说明](v2/DRAWING771.md)单独配置。视觉 Agent 读图，提交前检查尺寸链、孔位和材料冲突。UG 内确认后只新建未保存件。可识别的失败在撤销核验后允许等价重试，每步一次、每件最多三次。状态不明时停止并人工复核。
- **参数化与后台任务**　见[改尺寸](v2/PARAMETRIC.md)、[原生特征](v2/NATIVE702.md)、[约束、阵列和副本编辑](v2/NATIVE703.md)。按目标版本保存和复查。不要将支持的特征示例等同于任意图纸自动转换。
- **可选组件**　[WorkBuddy 插件](docs/V2-WORKBUDDY.md)和[插件宿主](v2/PLUGINS.md)单独配置。精简配置与 WorkBuddy 插件均不自动注册图纸服务。另见[核心范围](docs/CORE-INDEPENDENCE-0769.md)。

> 本仓库采用分组件许可。当前主线的[清单内源码](LICENSE-SCOPE.json)适用[个人与小规模使用许可](LICENSE-PERSONAL.md)。旧版 Beta 1 仍按发布时的许可使用。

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

## 社区共建

[自愿分享 UG 适配](v2/LOCAL_ADAPTERS.md) · [提交 MCP、Skill 或知识库](https://github.com/wzsgdb-gth/NX-Agent-Kit/issues/new?template=community-extension.md) · [贡献者名单](CONTRIBUTORS.md) · [开发指南](CONTRIBUTING.md)

## 回退到 V1

如需恢复 [Beta 1](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.1)，请先等任务结束，停用 Beta 5 连接器，再从单独目录恢复旧引擎及配套配置。不要混用两版插件和引擎。

先等待任务结束并保存工作，停用 V2 的 NX 连接器，恢复原 V1 客户端配置。若需重装，请将 [V1 安装包](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v1-archive/NX-Agent-Kit-V1.zip) 解压到单独目录，按 [legacy/v1 分支指南](https://github.com/wzsgdb-gth/NX-Agent-Kit/tree/legacy/v1) 操作。公共归档不含个人配置。回退配置不会撤销已保存的零件修改。

## 许可与来源

V1 及其衍生部分沿用[原基线](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/BASELINE.md)的 [GPL-3.0](LICENSE-GPL-3.0)。[MIT 文本](LICENSE)中的版权声明为 Copyright (c) 2026 火条猴，仅适用于权利人以 MIT 授权的部分。各组件来源、作者与许可见[第三方声明](THIRD_PARTY_NOTICES.md)。本项目不提供 Siemens NX、许可、开发文档或模型推理服务。

**自研组件（源码可见，限制再分发）**　范围见[逐文件清单](LICENSE-SCOPE.json)与[审计说明](docs/LICENSE-AUDIT.md)。仅明确标注 `LicenseRef-NXAK-Personal-1.1` 的独立组件适用[个人与小规模使用许可](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/LICENSE-PERSONAL.md)。个人收费接单免费。同一组织及关联方合计不超过 10 名实际使用者可免费用于内部业务。超过 10 人须事先取得火条猴的书面授权，是否收费由火条猴决定。无论人数或是否收费，使用受限代码开发其他产品、对外分发或提供软件服务均须事先取得书面授权。既有 GPL、MIT、第三方组件和已发布版本的许可不变。
