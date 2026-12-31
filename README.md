<div align="center">

# NX-Agent-Kit

**让 AI Agent 接入你正在用的 Siemens NX（UG）**

NX-Agent-Kit 是一个开源机械设计框架。用自然语言提出零件需求，让本机 Agent 查找对应版本的 NXOpen 接口、调用 UG 建模，再用实际尺寸核对结果。

**V1 历史记录** · 已在 NX 1872 实测后台建模与 PRT 重开核验 · [查看验证范围](docs/RELEASE.md)

[![CI](https://github.com/wzsgdb-gth/NX-Agent-Kit/actions/workflows/ci.yml/badge.svg)](https://github.com/wzsgdb-gth/NX-Agent-Kit/actions/workflows/ci.yml)
[![Windows x64](https://img.shields.io/badge/Platform-Windows%20x64-0078D6?logo=windows&logoColor=white)](#快速开始)
[![V1 Python 3.10+](https://img.shields.io/badge/V1_Python-3.10%2B%20(No%20Build)-3776AB?logo=python&logoColor=white)](#技术路线)
[![MCP Dual Server](https://img.shields.io/badge/MCP-nx__api%20%2B%20nx__runtime-6E56CF)](#技术路线)
[![NX 1872 基础建模实测](https://img.shields.io/badge/NX%201872-Block%20tested-009999)](docs/RELEASE.md)
[![License: GPL-3.0](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](LICENSE-GPL-3.0)

[English](README.en.md) · [快速开始](#快速开始) · [核心优势](#核心优势) · [能做什么](#能做什么) · [技术路线](#技术路线) · [外部扩展与本机改编](#外部扩展与本机改编) · [实测状态](#当前实测状态) · [常见问题](#常见问题) · [贡献适配](CONTRIBUTING.md)

</div>

## [V2 公开预览 2 · 07.54](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-preview.2)

[下载 Windows 完整包](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-preview.2/NXAK-07.54-V2.zip) · [试用指南](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-preview.2/v2/FIRST_RUN.md) · [校验文件](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-preview.2/SHA256SUMS.txt) · [反馈问题](https://github.com/wzsgdb-gth/NX-Agent-Kit/issues)

让本机 AI Agent 通过 MCP 使用 Siemens NX（UG）。V2 提供独立核心、可选插件宿主和后台建模。已在 Windows 上用 NX 1872.1500 与 Designcenter 2612.1700 测试创建长方体、保存并重开 PRT、导出 STEP 和测量样件。

1. 准备 Windows、外部 Python 3.12（带 py 启动器和 Tcl/Tk）。完整解压 ZIP 到可写目录。
2. 打开 `v2/Start-V2.cmd`，选 **2** 创建环境并安装依赖。需要联网或本地依赖源。
3. 重新打开选 **6**，点击「一键预览四件套」。未安装 NX 也能核对参数和理论体积。生成实际零件需要本机 NX 和有效许可。

**试用范围**　请用独立客户端配置和测试件副本。尚未完成生产验收，不能保证 V1 工具全部兼容。2612 官方 MCP 已验证连接和工具发现，实际模型读取仍待验证。已有 V1 可继续使用，无需覆盖安装。

---

## V1 使用说明与历史演示

<p align="center">
  <img src="docs/showcase/nx-workpiece.png" alt="UG NX 1872 中的法兰套筒与建模特征树" width="92%">
</p>
<p align="center">
  <em>UG NX 1872 实机建模展示：带阶梯内孔与周向孔阵列的法兰套筒及完整特征树（首次快速验证请使用下方长方体示例）。</em>
</p>

---

## 为什么是 NX-Agent-Kit

如果你还在用 NX 1872，想让 AI 操作 UG，首先要解决一个问题：**怎么让 Agent 和当前的 UG 通信？**

旧版 UG 已经提供了 NXOpen 二次开发接口。NX-Agent-Kit 用 Python 和本地 MCP 服务把这些接口接给 Agent。以 NX 1872 为例，你可以保留现有版本，先试一个能用尺寸验收的小任务。

> 帮我新建一块 100 × 60 × 20 mm 的毛坯，保存为 PRT。重新打开文件，告诉我有几个实体，实际长、宽、高是多少。

这项任务在 NX 1872 上的[实测结果](docs/RELEASE.md)是 **1 个实体，外形尺寸 100 × 60 × 20 mm**。换成其他版本或复杂特征时，先让 Agent 检查本机接口和可用工具，再用测试件验证。

### 已经有官方 MCP，为什么还要用这个项目？

西门子在 [Designcenter 2612 发布说明](https://blogs.sw.siemens.com/designcenter/designcenter-2612-release-design-without-limits/) 中介绍了官方 MCP。NX-Agent-Kit 面向希望沿用现有 NX 安装、自己管理工程知识与扩展工具的用户。当前通过本地 Python 和 NXOpen 工作，无需官方 MCP，也尚未接入官方服务器。

### 核心优势

| 你想做什么 | 从哪里开始 |
|---|---|
| 接入现有 UG，创建或检查零件 | **核心框架**提供接口检索和建模执行。后台任务适合独立新件，实时桥可以访问当前打开的工作部件。 |
| 让 Agent 按自己的工程规范工作 | **Skills 与本地知识库**可按任务检索。比如检查孔位漏标时，只读尺寸审查步骤，再关联你自己的检验要求。 |
| 增加公差计算、STEP 复核等能力 | **第三方 MCP** 通过本机管理器按需调用。可自行选择、替换或停用扩展，也可以让 Agent 在独立副本中适配。 |

**核心框架保持不变，专业知识和外部工具由你决定。** 仓库收录了 [55 份外部技能正文和 165 条资料题录](resources/skills/README.md)，以及 [5 个 MCP 项目和 1 个辅助工具的源码选集](resources/mcp/README.md)。这些资源默认不加载，第三方工具需另行配置。

> 运行环境为 Windows x64、已安装并获得许可的 Siemens NX，以及能执行本机命令并支持 MCP 的 Agent，例如 WorkBuddy、Codex、Claude Code 或 Cursor。

---

## 快速开始

首次使用建议选择 **Windows x64 + 外部 CPython 3.12 x64 + 已获许可的 NX 1872**。其他 Python 3.10+ 版本须通过依赖检查。核心服务、NX 内置解释器和可选的第三方管理器各用各的环境，勿将依赖混装。安装核心服务即可试做长方体，无需提前下载或启用扩展。

### 1. 把这段话直接发给你的 Agent

~~~text
请帮我配置 https://github.com/wzsgdb-gth/NX-Agent-Kit 。
优先用已打开的仓库，否则下载 main 到新的固定目录。
先阅读 AGENTS.md 和 docs/AGENT-SETUP.md，审阅安装脚本并检查本机环境。
有兼容的 Python 就复用，确认缺失时允许从官方来源为当前用户安装。
允许安装项目依赖、备份并合并 nx_api 和 nx_runtime，保留其他服务。
如有多个 UG 版本请让我选择。不要修改 UG 或许可证。
请分别报告环境、双服务自检、客户端调用和当前 UG 窗口连接状态。
~~~

首次安装需要联网。安装器为 WorkBuddy、Codex、Claude Code、Cursor **生成配置文件**。请让 Agent 备份并合并到实际客户端，或按[客户端接入步骤](docs/AGENT-SETUP.md)手动导入。WorkBuddy 修改 `mcp.json` 后需要完全退出再启动。

**怎样确认接通了？** 双服务自检的两行 PASS 仅证明服务能启动。重载客户端后，在新对话里调用 `dev_environment` 核对 NX 路径与 Build，再检查是否能列出 `nx_status`。如果只做后台新件，此时无需连接当前 UG 窗口。

<details>
<summary>不想让 Agent 自动安装？点此查看手动双击安装或只检环境</summary>

1. [下载 main 分支 ZIP](https://github.com/wzsgdb-gth/NX-Agent-Kit/archive/refs/heads/main.zip)，完整解压到固定的可写目录。
2. 双击 `02-仅检查环境.cmd`：只读检查本机 Python 和 UG，不下载、不改动环境。
3. 双击 `01-双击安装.cmd`：自动配置隔离依赖、生成配置并执行双服务自检。
4. 遇到问题请查看 [中文排查说明](00-使用说明.txt) 或 [手动安装指南](docs/SETUP.md)。

</details>

### 2. 验证第一次后台建模（无需打开 UG 窗口）

先用一个能直接核对尺寸的独立新件确认链路跑通：

> 请用 `nx_background_submit` 新建 100 × 60 × 20 mm 的长方体，等待任务完成。给我 PRT 路径、重开后的实体数和包围盒。如果中断，先检查任务状态与产物，不要重复创建。

预期输出：**1 个实体**，重开后包围盒为 **100 × 60 × 20 mm**。任务结束前请保持 MCP 会话开启。若中断，先按任务编号查看状态及已有产物。

内置 `nx_background_submit` 只接收长、宽、高（毫米）。复杂新件需要另写并审阅独立 Journal，或在当前窗口使用可用的特征工具。

### 3. 需要操作当前 UG 窗口时，再加载实时桥

如果要检查或修改正在编辑、尚未保存的零件：
1. 按 [环境同步步骤](docs/SETUP.md) 同步工作区环境；
2. 在专用 UG 窗口按 **Alt+F8**，运行 `agent.py status` 指向的 `setimer_host.py`；
3. 让 Agent 调用 `nx_status` 和 `nx_toolbox` 核对当前工作部件与可用工具，再执行修改。

---

## 能做什么

下表是可交给 Agent 的任务示例。**后台长方体已实测**，其他任务需按当前会话、模块许可和工具状态确认。

| 场景 | 可以直接发给 Agent 的需求 | 执行方式与边界 |
|---|---|---|
| **检查当前模型** | 列出当前工作部件的实体、尺寸和体积，先不要改动。 | 实时桥读取当前会话，按可用工具测量 |
| **独立创建零件** | 后台创建一块 150 × 80 × 12 mm 的毛坯，保存后重开检查。 | 后台 Journal 任务，无需提前打开 UG 窗口 |
| **特征建模** | 在测试底板上做四个通孔，孔径 8 mm，孔心距相邻两边各 12 mm。 | 先确认定位面与可用特征工具，缺少接口时先报告限制 |
| **批量长方体** | 读取 CSV 中的长、宽、高，每行生成一个独立 PRT，列出失败行。 | 由 Agent 解析 CSV，逐行提交独立任务；后台接口不直接读取表格 |
| **导出交付** | 保存新副本并导出 STEP，确认文件写完后给我路径。 | 校验保存状态与导出产物，不只依赖命令返回 |
| **自主扩展工具** | 查本机倒角 API，在独立扩展副本中编写并验证适配器。 | 核对本机 Python 接口，在测试件上验证，保留原始框架 |

### 工具箱覆盖范围

[工具目录](docs/tools.json) 已收录 **126 项工具声明**。运行时调用 `nx_toolbox` 会按当前 UG 会话和工作部件动态筛选可用工具，并说明隐藏原因：

| 类别 | 代表工具 |
|---|---|
| 连接与文件 | `nx_status`、`nx_toolbox`、`nx_create_part`、`nx_open_part`、`nx_save_part`、`nx_export_step` |
| 草图与特征 | `nx_create_sketch`、`nx_sketch_rectangle`、`nx_extrude`、`nx_revolve`、`nx_hole` |
| 编辑与复用 | `nx_chamfer`、`nx_edge_blend`、`nx_boolean`、`nx_linear_pattern`、`nx_mirror_body` |
| 几何检查 | `nx_list_bodies`、`nx_list_faces`、`nx_check_body`、`nx_measure_distance` |
| 后台任务 | `nx_background_submit`、`nx_background_status`、`nx_background_result` |

> 脚本与批处理入口默认关闭；工程图与运动仿真条目需结合本机模块许可单独验证。

---

## 技术路线

实线表示核心框架的调用路径，虚线表示 Agent 按需使用的扩展。创建基础零件时，无需启动第三方服务。

```mermaid
flowchart TB
    A(["本机 AI Agent"]):::agent
    A -. 按需检索 .-> S["Skills 与知识库<br/>制图 · 公差 · 工艺"]:::skill
    A --> C["核心框架<br/>内置双 MCP 服务"]:::core
    A -. 按需调用 .-> M["第三方 MCP 管理器<br/>工具白名单 · 单次调用"]:::ext
    C --> D["nx_api<br/>查本机 NXOpen 接口"]:::core
    C --> R["nx_runtime<br/>按任务选择执行方式"]:::core
    R --> B["后台 Journal<br/>独立新件"]:::core
    R --> W["实时桥接<br/>当前工作部件"]:::core
    B --> N["Siemens NX · NXOpen"]:::agent
    W --> N
    N --> V["按任务核验结果"]:::result
    classDef agent fill:#153353,color:#ffffff,stroke:#153353
    classDef core fill:#eaf3ff,color:#153353,stroke:#5683b5
    classDef skill fill:#f1ecff,color:#492c78,stroke:#9875ca
    classDef ext fill:#fff3db,color:#724509,stroke:#ca9038
    classDef result fill:#e2f6ec,color:#14513d,stroke:#439578
```

**核心框架怎样连接 UG？** 外部 Python 运行两个 MCP 服务。`nx_api` 检索本机 NXOpen 文档，`nx_runtime` 调度可用工具。后台 Journal 通过 `run_journal.exe` 执行，访问当前工作部件则需要在对应的 NX 窗口加载 `setimer_host.py`。两条路径都由 NX 内置 Python 调用 NXOpen。后台任务无法读取当前窗口中尚未保存的改动。

**专业知识什么时候加载？** 内置的 [nx-local](.agents/skills/nx-local/SKILL.md)、[nx-mechanical](.agents/skills/nx-mechanical/SKILL.md) 和 [nx-journal](.agents/skills/nx-journal/SKILL.md) 分别指导环境配置、机械建模和经验复用。遇到专业问题时，[检索脚本](resources/skills/README.md) 先返回最多 3 个候选，再按章节读取需要的内容。

**外部工具怎样调用？** 有终端权限的 Agent 通过[统一管理器](tools/mcp-manager/README.md) 搜索本地清单，只向选中的服务查询白名单工具。需要时再读取单个工具的参数，命令结束后关闭连接。依赖连续会话的工具需另行评估。

[架构与代码入口](docs/architecture.md) · [本机适配规范](AGENTS.md) · [两种建模路径](docs/RUNTIME.md)

---

## 当前实测状态

本项目处于 **开发预览阶段**，坚持只把真机验证过的结果标为已验证（详见 [验证记录](docs/RELEASE.md)）：

| 能力模块 | 状态 | 说明 |
|---|---|---|
| Python 隔离环境与自动配置 | ✅ 已验证 | Windows x64 + 已有 Python 3.12 实测通过；官网安装包已过摘要与签名校验 |
| 本机 NXOpen 接口检索 (`nx_api`) | ✅ 已实现 | 支持按本机安装目录检索 .NET 声明与 C++ 类名线索 |
| MCP 双服务 (`nx_api` + `nx_runtime`) | ✅ 已验证 | stdio 握手、工具发现与 10 项自动化测试全部通过 |
| 后台真实建模 + PRT 重开验证 | ✅ 已验证 | 已在 **NX 1872** 实测生成长方体，重开核验实体数与包围盒一致 |
| Agent 独立副本适配与回退机制 | ✅ 已实现 | `init / verify / activate / rollback` 及模拟回归通过 |
| 126 项工具声明 | 🟡 部分实测 | 已收录完整目录，实际可用性由 `nx_toolbox` 按当前会话动态探测 |
| WorkBuddy 配置与调用 | 🟡 部分验证 | 已合并配置，并使用配置中的服务完成后台建模。重启 WorkBuddy 后的原生 MCP 会话调用仍待单独验证。 |
| 无 Python 全新 Windows 部署 | ⏳ 待实测 | WinGet 与官网备用安装流程待干净系统端到端验证 |
| 更多 NX 版本兼容性 | ⏳ 欢迎共测 | 期待 NX 12 / 1926 / 2007 / 2206 / 2306 等版本用户提交 [兼容反馈](CONTRIBUTING.md) |

---

## 本地经验复用（Journal 学习）

使用 `agent.py doctor` 检查环境，`learn` 静态分析录制的 Python Journal，`history` 查询任务历史，`export-adapter` 导出适配器候选；`nx_api` 同时提供 `dev_api_detail`、`dev_api_related`、`dev_api_examples`、`dev_api_errors` 辅助排错。录制内容不会自动执行，详见 [Journal 学习指南](docs/LEARNING.md)。

## 外部扩展与本机改编

例如，要检查底板上的孔有没有标清位置，可以先搜“孔位漏标”，读取 `gb-dimension-audit` 的检查步骤。若还要回读中望机械版 DXF，再评估对应的外部工具。仅查审图规范时，无需启动 CAD 服务。

```mermaid
flowchart TD
    A["明确任务与验收尺寸"] --> B{"现有工具够用吗？"}
    B -->|够用| C["在测试件上调用"]
    B -->|缺少能力| D["查本机接口与扩展目录"]
    D --> E{"能用独立扩展完成吗？"}
    E -->|能| F["在本地副本适配<br/>按授权启用"]
    E -->|不能| G["记录缺少的接口<br/>保留核心框架"]
    F --> C
    C --> H{"核验结果符合预期吗？"}
    H -->|通过| I["保留配置与实测记录"]
    H -->|失败| J["检查副作用并恢复配置<br/>不自动重放写操作"]
    classDef good fill:#e2f6ec,color:#14513d,stroke:#439578
    classDef stop fill:#fff3db,color:#724509,stroke:#ca9038
    class I good
    class G,J stop
```

这是推荐的本机适配流程，由用户和 Agent 决定何时执行。**外部扩展**只改 `.local/extensions/` 副本及已授权配置。**框架维护**才涉及 `.local/variants/` 的 `init / verify / activate / rollback`，普通扩展任务不得借此改动核心。配置回退无法撤销已写入零件的修改。

### 如何控制上下文和进程开销

- 普通建模跳过外部资料库。查询专业问题时先看候选和章节，单次正文片段最多 30 行、1,800 字符。
- 管理器搜索不启动后端。按服务查询时每页最多 5 个工具名，按名称读取参数，长结果返回 1,200 字符预览与本地路径。旧的直连配置需要手动迁移，否则客户端仍可能加载全部工具。
- 以上是输出上限，实际 Token 用量取决于客户端和任务，尚无统一节省比例。

改编内容放在 `.local/extensions/` 的独立副本中，按客户端要求加载。已有知识库可以直接引用本地路径，无需搬迁或上传。

[按任务检索](resources/skills/README.md#按需检索离线) · [浏览本地 Skills 和知识资料](resources/skills/README.md) · 5 个上游项目、55 份技能正文、165 条标准与手册题录。下载本仓库即可离线查阅。未收录的配套脚本、第三方软件和依赖按需获取。**默认不加载，未验证与 NX 的兼容性。**

### 机械工程 Skills（含本地专业知识库）

| 项目 | 可借鉴的内容 |
|---|---|
| [GB-Mechanical-Skills](https://github.com/TKSBG/GB-Mechanical-Skills) | 国标查阅指引、尺寸漏标检查、公差配合与首件检验 |
| [Mechanical Design Skills](https://github.com/Annndy9527/mechanical-design-skills) | NX 原生特征、装配约束与改参验证 |
| [NX Mechanical Engineering Skills](https://github.com/Tong-cloud3/nx-mechanical-engineering-skills) | NX 12 的 CAM 刀轨与 CAE 排错经验，需按本机版本复核 |
| [NX Skills](https://github.com/lyq5123/nx-skills) | NX 2406 参数化 Journal 与几何验证流程 |
| [BaratiLab Mechanical Engineering Skills](https://github.com/BaratiLab/mechanical-engineering-skills) | 计算设计、晶格结构与增材制造 |

### 第三方 MCP 工具与辅助服务

[统一管理第三方 MCP](tools/mcp-manager/README.md) · 在终端按需搜索和调用，避免将全部外部工具说明放入对话。已有直连服务需要单独迁移。

[按任务查找本地 MCP 源码](resources/mcp/README.md) · 已收录 5 个 MCP 服务或连接器及 1 个进程管理工具的源码选集，默认不安装、不启动。需要完整上游项目时再使用下载脚本。

| 项目 | 用途与依赖 |
|---|---|
| [DimSift](https://github.com/TKSBG/DimSift) | MCP 计算公差与尺寸链，PDF 审图另用 CLI 或 Python API |
| [Cadproof](https://github.com/aishasalim/cadproof) | 回读 STEP，复核板件孔数、孔径和孔位 |
| [PartSpec MCP](https://github.com/rrrrrremy/partspec-mcp) | 在线检索标准件与 STEP 模型，逐件核对模型许可 |
| [ZWCAD Mechanical MCP](https://github.com/TKSBG/zwcad-mechanical-mcp) | 只读检查中望机械版导出的 DXF 标注 |
| [FreeCAD MCP](https://github.com/neka-nat/freecad-mcp) | 连接本机 FreeCAD，需另配 FreeCAD 端组件 |
| [EngGate](https://github.com/TKSBG/EngGate) | Windows x64 下按需启动本地 stdio MCP 服务 |

### 仅下载上游源码（可选）

在仓库根目录运行以下命令，按需任选一行。脚本只下载 [清单](tools/external-sources/sources.json) 指定提交的源码 ZIP 到 `.local/external-sources/`，不解压、不安装、不执行。已缓存的归档会跳过。下载失败后可重跑；如缓存损坏，请先移走对应 ZIP。

~~~powershell
python tools/external-sources/fetch.py --list
python tools/external-sources/fetch.py --repo TKSBG/DimSift
python tools/external-sources/fetch.py --all
~~~

### 复制给本机 Agent 的改编提示词

~~~text
请在我的电脑上为 NX-Agent-Kit 整理和适配选定的扩展。只改 .local/extensions/ 下的扩展副本、获准的 .local/mcp-manager/servers.json 和客户端配置，不改底层框架或其副本。
仓库地址：[粘贴上方一个 GitHub 链接]
目标功能：[例如检查轴套工程图是否遗漏孔位尺寸]

先读 NX-Agent-Kit 的 AGENTS.md 和 docs/EXTERNAL-SKILLS.md，检查本机 NX 版本、Python 和 Agent 配置。
先读 tools/external-sources/AGENT.md。MCP 只查 resources/mcp/README.md 中匹配任务的项目；Skill 用 python resources/skills/lookup.py "任务关键词" 选出相关技能，只读需要的章节。缺少脚本时查 .local/external-sources/，按需只下载指定项目。记录来源和提交号，核对许可、依赖与脚本，保留署名及许可声明。
如果是 Skill，只改编目标功能需要的内容，按需关联本地知识库并记录资料来源。涉及 NX 操作时，查本机 NXOpen 文档并验证实际接口。
如果是第三方 MCP，按 tools/mcp-manager/README.md 隔离配置到本机清单，默认不向客户端逐个注册。涉及外传数据、付费或提权时先问我。
不要修改 NX 安装目录、原始项目代码或生产零件，不要推送到远程仓库。
用样例或测试副本验证目标功能，列出实际结果、未验证项、使用示例和撤销步骤。遇到不兼容时主动排查，在独立副本中修复并按授权复测，失败时恢复配置并说明原因。
~~~

<details>
<summary>可选外部资源：机械读图、国标制图、ISO 公差与标准件（7 项外部项目，未随仓安装）</summary>

基础建模无需下表外部项目；遇到工程图审查、扫描图识别、公差配合或标准件选型时，可按 [Agent 选用规则](docs/EXTERNAL-SKILLS.md) 引导 Agent 组合使用。以下为外部开源链接，**未随本仓库安装，也未验证与 NX 的直接互操作性**：

| 任务 | 开源项目 / Skill | 使用方式 |
|---|---|---|
| 机械设计复核 | [Codex Mechanical Engineering Skills](https://github.com/aa15107688191-collab/codex-mechanical-engineering-skills) · MIT | 检查载荷路径、装配空间、可制造性与遗漏条件 |
| 审核工程图 | [Engineering Drawing Checker](https://github.com/aa15107688191-collab/codex-mechanical-engineering-skills/blob/main/skills/engineering-drawing-checker/SKILL.md) · MIT | 对照各视图核查尺寸链、基准、公差与矛盾标注 |
| 识别扫描图纸 | [eDOCr2](https://github.com/asorkins/edocr2) · MIT | 在本地隔离环境提取图纸文字与尺寸候选，需人工回看确认 |
| 二维图建模规划 | [AutoCAD Skills](https://github.com/beiming183-cloud/AutoCAD-skills) · MIT | 借鉴图层、视图与零件拆解流程，执行时重新检索 NXOpen |
| 国内机械制图 | [Mechanical Drafting GB/T](https://github.com/beiming183-cloud/AutoCAD-skills/blob/main/skills/mechanical-drafting-gbt/SKILL.md) · MIT | 辅助核对图幅、线型、投影与标注习惯 |
| 孔轴配合 | [ISO 286 Fits](https://github.com/chenzefeng09/iso-286-fits) · MIT | 按公称尺寸与配合代号查询支持范围内的极限偏差 |
| 标准紧固件 | [cq_warehouse](https://github.com/gumyr/cq_warehouse) · Apache-2.0 | 参考螺栓/螺母规格参数，再用 NXOpen 重建实体 |

</details>

---

## 常见问题

**NX 12 或其他版本能直接用吗？** 当前主线有 NX 1872 后台长方体的实测记录。其他版本先核对安装目录、完整 Build、Runner、NXOpen 文档及许可。检索到 .NET 或 C++ 声明不保证 Python 存在相同调用。工具隐藏时先看 `nx_toolbox` 的原因。

**必须使用 WorkBuddy、会编程或有独显吗？** 可换用能访问本机终端和 MCP 的 Agent。首次尝试可复制上方提示词。自定义代码仍需审阅。框架没有单独的独显要求，NX 和本地模型的硬件需求另计。使用本地模型时，客户端也要具备工具调用能力。

**每次都要按 Alt+F8 吗？** 后台任务不用。新开的交互会话要访问当前部件时，在目标窗口加载一次实时桥，不要重复运行。后台成功不代表当前窗口已经连通。遇到 `NX_BRIDGE_UNAVAILABLE` 先查[运行指南](docs/RUNTIME.md)。

**能自动出图、分析异常或做 CAM、CAE 吗？** 可从特征和几何检查、装配干涉、出图、加工工序或仿真入手做二次开发，具体取决于版本、接口、许可和工程规则。仓库内的排错资料不等于可用的求解器或完整刀路流程。工程图部分入口在 Python 桥中不可用，见[已知限制](docs/architecture.md)。没有验证可直接用于生产的全自动加工流程。

**费用和数据怎么处理？** 自备 NX 许可和 Agent。模型、在线标准件服务等可能另行收费。NX 建模和本地索引在本机运行，云端 Agent 可能接收提示词、工具输出或文件内容。处理客户资料前确认服务的数据范围，优先使用脱敏样件。仅关闭外部 MCP 不代表模型离线。

**怎么更新、停用或恢复？** 先备份自己的扩展、客户端配置和零件。新目录升级后重新生成配置，逐项迁移扩展。停用外部服务时把本机清单的 `enabled` 设为 `false`。移除项目时只删除客户端中本项目的服务项，或核对后恢复备份。待任务结束、保存工作并关闭相关会话后再清理项目目录，不要卸载共享 Python 或 NX。

## 共测与后续方向

优先收集更多 NX Build、客户端原生调用和复杂特征的实测结果，再根据可复现的问题完善适配。官方 MCP 协同仍在评估，暂无发布承诺。

[反馈兼容性](https://github.com/wzsgdb-gth/NX-Agent-Kit/issues/new?template=compatibility.yml) · [贡献测试案例或独立扩展](CONTRIBUTING.md)

## 使用边界与文档导航

- **测试件优先**：首次运行请使用可丢弃的测试零件，不要覆盖唯一生产文件。
- **隐私与许可**：本仓库不提供大模型推理服务或 Siemens NX 许可证，索引与执行均在本机完成。使用云端 Agent 时，请避免上传客户图纸、许可证信息或整套开发文档。
- **更多文档**：[Agent 配置指南](docs/AGENT-SETUP.md) · [手动安装](docs/SETUP.md) · [运行指南](docs/RUNTIME.md) · [适配机制](docs/adaptive.md) · [API 检索](docs/api-reuse.md) · [项目 Skill](.agents/skills/nx-local/SKILL.md) · [验证记录](docs/RELEASE.md)

## 许可与来源

完整项目沿用 [原基线](BASELINE.md) 的 [GPL-3.0](LICENSE-GPL-3.0) 协议。仓库初始化时的 [MIT 文本](LICENSE) 仅适用于权利人以 MIT 授权的独立部分，不覆盖整个工具箱或第三方代码。各组件来源与许可见 [第三方声明](THIRD_PARTY_NOTICES.md)。Siemens NX 与开发文档由用户自行提供。
