---
name: mechanical-engineering-drawing
description: "机械设计工程图总入口。用于 STEP/STP 实体投影、轴与套筒出图、剖视与局部布图、尺寸漏标、配合与尺寸链、几何公差及表面要求复核、DXF 回读、PDF 印前检查、独立读图、加工工艺与首件测量。可查 GB/T、JB/T 及手册题录。Use for mechanical drawings, GD&T, machining plans and first article inspection. Runs locally without CAD or MCP."
---

# 机械设计工程图

作者与维护者 [TKSBG](https://github.com/TKSBG) · [GB Mechanical Skills](https://github.com/TKSBG/GB-Mechanical-Skills/tree/main/skills/mechanical-engineering-drawing)

从用户要求的交付物倒推工作范围。只查公差时直接做计算与来源核对。收到整套出图任务时，依次完成模型核验、表达设计、设计要求、图纸复核、工艺和首检。每一步保留证据，未核准处写出影响与补证方法。

## 开始工作

1. 记录图号、版次、发图日、单位、材料状态、输入来源、目标软件和交付格式。模型只证明几何。把图样明示值、合同、计算、工艺假设、待确认项分栏。遇到冲突保留各方原值，暂停受影响的结论。
2. 从技能目录定位脚本，使用绝对路径或在下列命令中替换相对路径。输入只读，输出另选用户工作区中的新文件夹。按任务加载文档。若有完整案例，先用 `verify` 检查交接文件。
3. Python 3.12 推荐使用独立环境。检索、工艺、首件和 `calc` 仅需标准库。完整出图首次安装 [Python 依赖](scripts/requirements.txt)。无需连接 CAD、其他仓库或 MCP，也不接触机床。

```sh
python -m pip install -r scripts/requirements.txt
python scripts/draw.py demo --out work/spindle
python scripts/draw.py verify work/spindle
```

打开 `work/spindle/review.html`。教学件 DS-002/B 可追溯至原始图、模型与工艺输入。纯零件图为 `drawing.dxf` 和 `drawing.pdf`，圈号、工艺、坐标、检验卡分开交付。请勿将案例的材料、公差、粗糙度、圈号位置或工序直接移植到新件。

## 一　按输入选出图路径

| 输入 | 要做的事 |
|---|---|
| 未知单实体 | 运行 `python scripts/draw.py part part.stp --out work/proposal`。给出第一角法三视与中心剖视候选、几何证据、工艺建议和待审报告。此时没有公差与尺寸依据，禁止标为完工图。 |
| 同轴阶梯轴或轴套 | 从 [GA-01 意图](assets/shaft/intent.json)另建输入，逐段写外径、可选等径通孔、由哪一端面量到哪一台肩和上下偏差。按[支持范围](references/shaft.md)复核后用 `shaft`。 |
| 两版 STEP | `python scripts/draw.py compare old.step new.step` 对照摘要、包络、体积和圆柱面。先统一坐标与单位，描述量相同不能证明模型相同。 |
| 已有 DWG、DXF 或 PDF | 优先读原图和导出的同版文件，直接进入第三步。需要原生 DWG 对象时看[机械版核对清单](references/topics/gb-zwcad-review.md)。本包不写原生 DWG。 |
| 加工或检测任务 | 先锁定产品图版次，再进入第四步。缺失的几何、功能和检测依据逐项登记。 |

复现独立导向套样例，支持 1～8 段、轴向 ±X/Y/Z、矩形环槽、实心或直通孔。斜孔、复杂槽、台阶孔、锥面、倒角及圆角超出该参数化路径时保留原模型，另选通用投影或专门 CAD 出图。

```sh
python assets/shaft/make_step.py work/guide.step
python scripts/draw.py shaft work/guide.step --intent assets/shaft/intent.json --out work/guide
```

## 二　设计表达与公差

- 阅读[投影与剖切](references/topics/gb-step-projection.md)和[版面预检](references/methods/view-planning.md)。比较工作姿态与加工姿态，按形状特征和尺寸承载量选择最少充分视图。核对剖切线、箭头、字母、剖面线、保留侧可见边、虚线、中心线及投影对应。局部放大保留取区边界、索引和比例，优先最小可读倍率。需要断裂时按任务偏好选波浪线。一般表面要求靠近右下标题栏，按适用规则表达，避免额外解释与重复表格。区分项目偏好和标准条款。
- 执行[尺寸审查](references/topics/gb-dimension-audit.md)。每项特征按数量、形状、大小、定位、方向、终止条件、检验起算面登记。槽宽与槽位置分开。半径还要核对切点、受控弧与刀具可达性。孔系给原点、正向、坐标单位与镜像复算。先检查自由度，再查封闭重复和缺项。
- 按[公差](references/topics/gb-gps-tolerance.md)和[表面结构](references/topics/gb-surface-texture.md)分析功能、配合、基准顺序、作用对象、指引方向、公差带、形状与位置的关系、加工能力和测量不确定度。使用[计算清单](references/calculations.md)比较极限组合和方案。设计值须可追溯至功能和适用依据，避免从名义几何反推精度。
- 用 `python scripts/draw.py search "GB/T 1182" --kind standard` 或 `python scripts/draw.py search 成大先 --kind handbook`。按目标日期加 `--date YYYY-MM-DD`。先看[版本检索](references/topics/gb-reference-search.md)、[手册用法](references/topics/gb-handbook-guide.md)和[来源](references/sources.md)，回到官方记录核查替代、实施时间与适用范围。题录不代替条款或查表值。

## 三　回读与复审

```sh
python scripts/draw.py audit-dxf revised.dxf --projection work/guide/projection.json --out work/recheck
python scripts/draw.py inspect revised.pdf --out work/ink
python scripts/draw.py blind revised.pdf --out work/reader
```

[DXF 核对](references/dxf-review.md)比较图元、量取值、显示值、引出位置和要求清单。缺少同版参考时只能做有限检查。检查[打印图](references/methods/drawing-review.md)的每个干涉候选、漏字和比例。对照真实打印结果复查符号与文字。PDF 是同源 SVG 的矢量排版，原生 CAD 打印件需另行复核。

做[独立读图](references/topics/gb-blind-read.md)时，先确认 PDF 的文件属性、隐藏层和批注没有额外提示。只给全新无历史读者 `sheet.pdf`、`prompt.txt` 和 `readback.md`。封存读数后用[差异表](assets/preflight/discrepancies.zh.md)逐项对照原始设计。修订后再读。没有独立读者就记录待办，不把生成盲读包写成完成审图。

## 四　加工与首件

参照[路线](references/topics/gb-machining-route.md)、[装夹余量](references/topics/gb-setup-allowance.md)、[工件坐标](references/topics/gb-shop-coordinates.md)核对材料、毛坯、定位、夹紧、热处理、工序尺寸与过渡状态。建立工件原点、坐标轴及独立见证点。分别核查毛坯最小余量、换装误差和实测能力。工序尺寸不能覆盖产品设计要求。

按[工艺输入](references/process.md)准备 `plan.json`，源文件结构见 [完整示例](scripts/gbmech/sample/plan.json)。将同版模型、图样和要求记录与计划关联，复算来源摘要并逐项核实。六道状态图及[圈号图](references/balloons.md)有特定案例条件。新件务必另建特性和工艺映射。

```sh
python scripts/draw.py process plan.json --out work/process
python scripts/draw.py prepare work/process/process-review.json --out work/blank
python scripts/draw.py check work/process/process-review.json filled.csv --out work/measured
```

按[首件检验](references/topics/gb-first-article.md)和[实测表说明](references/first-article.md)复核整件、测点、量具、校准、结果与不确定度。另存填写副本。区分未测、区间在内、区间在外和不确定，严禁伪造实测或签发放行结论。

## 交接

给出文件链接、版次、已执行的检查、反例、限制和待核项。[总流程清单](references/topics/gb-mechanical-workflow.md)可用于复盘。`verify` 比对目录内容与随附摘要，只检查文件变化。退出码 2 表示输入或执行错误，`inspect` 的 3 表示扫描受限。1 表示对应检查有待查、缺测或文件变动。`demo`、`part`、`shaft` 与 `calc` 的 0 表示已运行，另读 PDF 扫描状态、DXF 提示、计算边界和待审记录。所有输出均须设计和工艺责任人复核。
