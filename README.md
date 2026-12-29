<div align="center">

# NX-Agent-Kit

**让 AI Agent 自主学习并适配你电脑上的 Siemens NX（UG）**

一个基于 Python 与本地 MCP 的开源机械设计 Agent 框架：用自然语言提出零件需求，Agent 自动检测本机环境、检索对应版本的 NXOpen 接口、执行建模并重开验证。

[![CI](https://github.com/wzsgdb-gth/NX-Agent-Kit/actions/workflows/ci.yml/badge.svg)](https://github.com/wzsgdb-gth/NX-Agent-Kit/actions/workflows/ci.yml)
[![Windows x64](https://img.shields.io/badge/Platform-Windows%20x64-0078D6?logo=windows&logoColor=white)](#快速开始)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B%20(No%20Build)-3776AB?logo=python&logoColor=white)](#技术路线)
[![MCP Dual Server](https://img.shields.io/badge/MCP-nx__api%20%2B%20nx__runtime-6E56CF)](#技术路线)
[![Verified NX 1872](https://img.shields.io/badge/Verified-NX%201872-009999)](docs/RELEASE.md)
[![License: GPL-3.0](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](LICENSE-GPL-3.0)

[English](README.en.md) · [快速开始](#快速开始) · [核心优势](#核心优势) · [能做什么](#能做什么) · [技术路线](#技术路线) · [外部扩展与本机改编](#外部扩展与本机改编) · [实测状态](#当前实测状态) · [贡献适配](CONTRIBUTING.md)

</div>

<p align="center">
  <img src="docs/showcase/nx-workpiece.png" alt="UG NX 1872 中的法兰套筒与建模特征树" width="92%">
</p>
<p align="center">
  <em>UG NX 1872 实机建模展示：带阶梯内孔与周向孔阵列的法兰套筒及完整特征树（首次快速验证请使用下方长方体示例）。</em>
</p>

---

## 为什么是 NX-Agent-Kit

NX-Agent-Kit 的开发初衷，是通过 MCP 服务与 NX Open 通信桥接，为尚未原生支持 MCP 的旧版本 Siemens NX（UG）提供 AI Agent 接入能力，让用户无需升级现有 NX 版本，也能探索 AI 驱动的机械设计与自动化工作流。

传统的 UG 二次开发插件往往绑定固定版本、需要 C++/C# 编译环境，换一台电脑或换一个 NX 版本就难以运行。**NX-Agent-Kit 采用纯 Python + 本机自适配架构，无需编译插件**，让用户把“版本差异适配”交给本机 AI Agent 完成：

### 核心优势

| 优势 | 说明 |
|---|---|
| **自主部署** | 一句话交给 Agent，自动检测本机 Python 与 UG 安装路径，按需补装依赖并生成 MCP 配置。 |
| **本机适配** | 直接检索你电脑上所装 UG 版本的 NXOpen 文档与接口，不靠猜测版本号写死调用。 |
| **自主修复** | 遇到不同版本的 Builder 或参数差异时，允许 Agent 在独立副本中修改代码、跑测试验证并随时回退。 |
| **双路径建模** | 独立新件与批量出件走后台 `run_journal.exe`（无需开窗口）；编辑当前打开的零件走 Python 实时桥。 |
| **结果验证** | 不只看命令是否返回成功，而是把保存的 `.prt` 交给 NX 重新打开，实测实体数、包围盒与几何状态。 |

> 适用于 **Windows x64**，需要本机已安装并获得许可的 Siemens NX（UG），以及支持本机命令和 MCP 的 AI Agent（如 WorkBuddy、Codex、Claude Code、Cursor）。

---

## 快速开始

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

首次安装需要联网。安装器支持生成 **WorkBuddy、Codex、Claude Code、Cursor** 的标准 stdio 配置，Agent 按客户端权限自动备份并合并（**WorkBuddy 修改 `mcp.json` 后需完全重启客户端加载新服务**，详情见 [客户端接入步骤](docs/AGENT-SETUP.md)）。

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

预期输出：**1 个实体**，重开后包围盒为 **100 × 60 × 20 mm**。

### 3. 需要操作当前 UG 窗口时，再加载实时桥

如果要检查或修改正在编辑、尚未保存的零件：
1. 按 [运行指南](docs/RUNTIME.md) 同步工作区环境；
2. 在专用 UG 窗口按 **Alt+F8**，运行 `agent.py status` 指向的 `setimer_host.py`；
3. 让 Agent 调用 `nx_status` 和 `nx_toolbox` 核对当前工作部件与可用工具，再执行修改。

---

## 能做什么

| 场景 | 可以直接发给 Agent 的需求 | 执行方式与边界 |
|---|---|---|
| **检查当前模型** | 列出当前工作部件的实体、尺寸和体积，先不要改动。 | 实时桥读取当前会话，按可用工具测量 |
| **独立创建零件** | 后台创建一块 150 × 80 × 12 mm 的毛坯，保存后重开检查。 | 后台 Journal 任务，无需提前打开 UG 窗口 |
| **特征建模** | 在测试底板上做四个通孔，孔径 8 mm，孔心距相邻两边各 12 mm。 | 先确认定位面与可用特征工具，缺失接口由本机副本适配 |
| **批量出件** | 读取 CSV 中的长、宽、高，每行生成一个独立 PRT，列出失败行。 | Agent 编排独立后台任务，逐件保存并记录验证结果 |
| **导出交付** | 保存新副本并导出 STEP，确认文件写完后给我路径。 | 校验保存状态与导出产物，不只依赖命令返回 |
| **自主扩展工具** | 查本机倒角 API，找出当前工具不可用的原因，在独立副本中修复并验证。 | `nx_api` 检索文档 → 副本修改 → 自动化复测，支持一键回退 |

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

```mermaid
flowchart TD
    A["用户自然语言需求"] --> B["本机 AI Agent (WorkBuddy / Codex / Claude / Cursor)"]

    subgraph SK["Skill 专业指导层 · 大脑（工程规范与作业指导）"]
        S1["nx-local · 环境配置、路由与重开核验规范"]
        S2["nx-mechanical · 轴 / 法兰 / 底板建模与几何检查规范"]
        S3["nx-journal · 录制学习与本地经验复用"]
        S4["可选外部 Skills · 机械读图 / 国标制图 / ISO 公差 / 标准件"]
    end

    SK -.->|提供机械工程规范与决策依据| B

    B --> C["检测本机 Python 与 UG 环境 (setup.ps1 / agent.py doctor)"]
    C --> D["自动配置隔离环境与双 MCP 服务"]
    D --> E["nx_api · 眼睛（探测环境与检索本机 NXOpen 接口）"]
    D --> F["nx_runtime · 手（动态工具发现与建模调度）"]
    E --> G["Agent 自主分析与路径决策"]
    F --> G
    G -->|独立新件 / 批量出件| H["后台独立建模 (run_journal.exe)"]
    G -->|当前打开的工作部件| I["当前 UG 窗口实时桥 (setimer_host.py)"]
    H --> J["NXOpen 执行"]
    I --> J
    J --> K["重开零件 · 几何检查与文件验证"]
    K -->|验证通过| L["交付 PRT / STEP 及实测记录"]
    K -->|接口或版本差异| M["在独立副本修改代码并复测"]
    M --> G
```

- **Skill 专业指导层（大脑）**：内置 [nx-local](.agents/skills/nx-local/SKILL.md)、[nx-mechanical](.agents/skills/nx-mechanical/SKILL.md)、[nx-journal](.agents/skills/nx-journal/SKILL.md) 三个项目 Skill，并可按需挂载外部机械读图/国标制图/ISO 公差/标准件 Skill，指导 Agent 按工程规范建模、防坑与验收。
- **双 MCP 服务（眼睛 + 手）**：外部 Python 运行 `nx_api`（查本机接口）和 `nx_runtime`（调建模工具）；**NX 内置 Python** 执行实际几何代码。
- **版本适配留在本地**：遇到某版本接口差异时，Agent 通过 `agent.py init / verify / activate / rollback` 在 `.local/variants/` 独立副本中修改并验证，不污染主线，也不改动 UG 安装目录。
- 详见 [架构与代码入口](docs/architecture.md) · [本机适配规范](AGENTS.md) · [两种建模路径](docs/RUNTIME.md)。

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
| WorkBuddy 端到端部署与建模 | 🟡 基本验证 | 已验证 `workbuddy.json` 合并至 `~/.workbuddy/mcp.json`、双服务自检及 NX 1872 后台建模重开验证；修改配置后需重启 WorkBuddy 加载原生 MCP 会话 |
| 无 Python 全新 Windows 部署 | ⏳ 待实测 | WinGet 与官网备用安装流程待干净系统端到端验证 |
| 更多 NX 版本兼容性 | ⏳ 欢迎共测 | 期待 NX 12 / 1926 / 2007 / 2206 / 2306 等版本用户提交 [兼容反馈](CONTRIBUTING.md) |

---

## 进阶能力：本地经验复用与机械工程生态

### 本地经验复用（Journal 学习）

使用 `agent.py doctor` 检查环境，`learn` 静态分析录制的 Python Journal，`history` 查询任务历史，`export-adapter` 导出适配器候选；`nx_api` 同时提供 `dev_api_detail`、`dev_api_related`、`dev_api_examples`、`dev_api_errors` 辅助排错。录制内容不会自动执行，详见 [Journal 学习指南](docs/LEARNING.md)。

## 外部扩展与本机改编

项目按三类管理，用户可以自行调整后两类，也可以交给本机 Agent 整理和排错。

| 类别 | 内容与调整范围 |
|---|---|
| 核心框架 | 内置 MCP 服务、NX 通信桥、接口契约和权限检查。适配扩展时保持不变。 |
| Skills（含本地专业知识库） | 按任务组织操作流程、专业经验和参考资料。例如，公差配合 Skill 写明选型步骤，并引用本机的公差表。 |
| 第三方 MCP 工具 | 按需接入、配置、替换或停用外部服务，例如尺寸链计算、STEP 检查和标准件检索。 |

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
请在我的电脑上为 NX-Agent-Kit 整理和适配选定的扩展。只改 .local/extensions/ 下的扩展副本和已授权的客户端配置，不改底层框架或其副本。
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

## 使用边界与文档导航

- **测试件优先**：首次运行请使用可丢弃的测试零件，不要覆盖唯一生产文件。
- **隐私与许可**：本仓库不提供大模型推理服务或 Siemens NX 许可证，索引与执行均在本机完成。使用云端 Agent 时，请避免上传客户图纸、许可证信息或整套开发文档。
- **更多文档**：[Agent 配置指南](docs/AGENT-SETUP.md) · [手动安装](docs/SETUP.md) · [运行指南](docs/RUNTIME.md) · [适配机制](docs/adaptive.md) · [API 检索](docs/api-reuse.md) · [项目 Skill](.agents/skills/nx-local/SKILL.md) · [验证记录](docs/RELEASE.md)

## 许可与来源

完整项目沿用 [原基线](BASELINE.md) 的 [GPL-3.0](LICENSE-GPL-3.0) 协议。仓库初始化时的 [MIT 文本](LICENSE) 仅适用于权利人以 MIT 授权的独立部分，不覆盖整个工具箱或第三方代码。各组件来源与许可见 [第三方声明](THIRD_PARTY_NOTICES.md)。Siemens NX 与开发文档由用户自行提供。
