# UG 可选扩展目录

## 从零件建模到 CNC 加工

标准版提供 AI 接入框架和零件建模工具。以铣削一块带孔板为例，先在 UG 中建模并核对孔位。要继续加工，还需按车间条件自行添加以下内容。

1. **用 Skill 写清工艺要求。** 例如毛坯、装夹方式、加工坐标系、刀具选择和工序顺序。可参考[建模 Skill](../v2/skills/nxak-modeling/SKILL.md)的写法，另建自己的 Skill。
2. **用 MCP 连接 CAM 工具。** 选用支持本机 UG 版本的 CAM 接口，配置许可、机床和刀具库。Skill 只能说明流程，实际刀路由 CAM 工具生成。
3. **按机床配置后处理器。** 核对控制系统、仿真和碰撞检查结果，由熟悉该机床的人员复核 NC 程序。零件几何检查不能代替加工验证。

可以先让 Agent 做一次只读检查：

> 列出本机可用的 UG 建模、CAM 刀路和后处理工具，区分已实测、仅检测到和缺失的能力。告诉我下一步需要补什么，不安装软件、不生成刀路或 NC 程序。

## 可选项目

**基础建模无需下载这里的项目。** 需要什么就点击对应的 GitHub 仓库名，查看上游 README，选择 Releases 中的版本或用 **Code → Download ZIP** 下载源码。下载源码不会自动安装或启用任何工具。

| 你要做的事 | 建议先看 |
|---|---|
| 读一张机械图 | 扫描件先看 eDOCr2，矢量 PDF 先看 DimSift，标注冲突再查审图清单 |
| 按图建可改尺寸的 UG 零件 | 先看 nx-skills 的建模步骤，再按本机 NXOpen 版本核对接口 |
| 查公差或紧固件 | 先看 iso-286-fits 或 cq_warehouse，记录标准版本和适用尺寸 |
| 核对导出的 STEP | 先看 Cadproof，另行重开 PRT 检查原生特征和关联 |

2026-12-31 核对了下列上游的 README 和根目录 LICENSE。许可列仅标记当日查到的根许可。模型权重、零件数据、标准文本和外部服务可能有各自的使用条件。未在 NX Agent Kit 中逐项安装或验证兼容性。

## 工业知识与标准件

| 上游仓库 | 类型 | 适用场景与限制 | 根许可 |
|---|---|---|---|
| [TKSBG/GB-Mechanical-Skills](https://github.com/TKSBG/GB-Mechanical-Skills) | 制图与工艺 | 国标制图、加工与首检参考。按图纸指定版本复核，不能替代正式标准。 | Apache-2.0 |
| [chenzefeng09/iso-286-fits](https://github.com/chenzefeng09/iso-286-fits) | 公差数据 | ISO 286 基孔制部分配合与极限偏差。先核对覆盖范围。 | MIT |
| [gumyr/cq_warehouse](https://github.com/gumyr/cq_warehouse) | 零件参数 | 紧固件及标准件建模参考。代码面向 CadQuery。 | Apache-2.0 |
| [rrrrrremy/partspec-mcp](https://github.com/rrrrrremy/partspec-mcp) | MCP 与 Skill | 检索 PartSpec 零件目录和 STEP 资源。接入前核对联网范围与零件来源。 | MIT |

## 机械设计与 UG 专业 Skill

| 上游仓库 | 类型 | 适用场景与限制 | 根许可 |
|---|---|---|---|
| [lyq5123/nx-skills](https://github.com/lyq5123/nx-skills) | UG 建模 | 参数化零件、Journal 与数值复核。上游标注 NX 2406，旧版需适配。 | MIT |
| [Annndy9527/mechanical-design-skills](https://github.com/Annndy9527/mechanical-design-skills) | 机械设计 | NX 零件与装配、AutoCAD 机械图修订。按软件选择步骤。 | MIT |
| [Tong-cloud3/nx-mechanical-engineering-skills](https://github.com/Tong-cloud3/nx-mechanical-engineering-skills) | 工程流程 | NX 有限元、刀轨问题排查和工艺卡。实际加工前由专业人员复核。 | MIT |
| [BaratiLab/mechanical-engineering-skills](https://github.com/BaratiLab/mechanical-engineering-skills) | 工程分析 | 按任务选用设计、分析、制造流程中的单项技能。 | MIT |
| [aa15107688191-collab/codex-mechanical-engineering-skills](https://github.com/aa15107688191-collab/codex-mechanical-engineering-skills) | 审图与设计复查 | 查找 engineering-drawing-checker 等清单。其他平台操作需转换为 NX 操作。 | MIT |
| [beiming183-cloud/AutoCAD-skills](https://github.com/beiming183-cloud/AutoCAD-skills) | 二维制图 | 查找 mechanical-drafting-gbt 等制图流程。AutoCAD 命令不直接用于 UG。 | MIT |

## 读图、识别与几何验证

| 上游仓库 | 类型 | 适用场景与限制 | 根许可 |
|---|---|---|---|
| [asorkins/edocr2](https://github.com/asorkins/edocr2) | OCR | 机械图像分区和文字提取。模型另配，人工复核小数点、孔径与公差符号。 | MIT |
| [TKSBG/DimSift](https://github.com/TKSBG/DimSift) | 矢量 PDF | 定位尺寸、公差和引线问题，扫描图先检查是否有矢量内容。 | Apache-2.0 |
| [aishasalim/cadproof](https://github.com/aishasalim/cadproof) | CLI 与 MCP | STEP 检查与参数化几何工具，不能验证 NX 特征树。 | MIT |

## 第三方 MCP 与自动化工具

| 上游仓库 | 类型 | 适用场景与限制 | 根许可 |
|---|---|---|---|
| [27painter/dsh-nx](https://github.com/27painter/dsh-nx) | NX 自动化 | NXOpen 建模和结果校验参考。核对版本、目标会话及写入权限。 | MIT |
| [TKSBG/zwcad-mechanical-mcp](https://github.com/TKSBG/zwcad-mechanical-mcp) | 中望机械 | DXF 图纸审查，按上游说明准备对应环境。 | Apache-2.0 |
| [neka-nat/freecad-mcp](https://github.com/neka-nat/freecad-mcp) | FreeCAD | 独立操作 FreeCAD。仅在需要该软件时选用。 | MIT |
| [TKSBG/EngGate](https://github.com/TKSBG/EngGate) | MCP 管理 | Windows 下按需管理多个 MCP 服务。已有管理方案可跳过。 | Apache-2.0 |

## 按需使用

1. **知识资料**　选中需要的章节或表格，记录来源、版本和适用条件。客户图纸保留在本地，先核对工具的数据流。
2. **Skill**　先读选中技能的 `SKILL.md`，检查它要用的脚本、依赖和权限。按所用客户端的说明安装。使用 V2 宿主时先核对格式，整份上游仓库不一定能直接导入。
3. **MCP**　单独准备依赖，先检查启动命令和文件访问范围。只启用需要的工具，在空白测试件验证版本、单位和结果。停用后确认入口消失。

需要接入 V2 时见 [插件宿主说明](../v2/PLUGINS.md)。如需改编，在本机单独目录操作，保留来源、版本、许可和修改记录。目录只提供链接，项目不会据此自动拉取或运行上游代码。

可以把下面这句话发给本机 Agent。

> 请按我的任务从目录挑选一个项目，说明适用版本、依赖、读写权限和限制。只给出上游链接和验证方案，等我自行下载。不要修改现有 UG 设置或运行第三方脚本。
