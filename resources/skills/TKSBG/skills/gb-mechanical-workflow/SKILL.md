---
name: gb-mechanical-workflow
description: "从 STEP 或 STP 单件模型规划投影、标注、工艺和首检交付。用于需要一套相互追溯的工程文件时。"
---

# 从三维模型到首件

作者与维护者 [TKSBG](https://github.com/TKSBG) · [GB Mechanical Skills](https://github.com/TKSBG/GB-Mechanical-Skills/tree/main/skills/gb-mechanical-workflow)

## 先认清输入
把图号、版次、单位、材料状态、模型摘要、投影法和发图日期写入工作记录。比较模型与图样，几何或基准冲突时保留两边证据。没有配合件、性能指标或检测条件的地方列成待确认项。给每条要求标记来源，如模型几何、图样、合同、计算或拟议工艺。

## 按证据传递
1. 通过实体检查提取包络、面组、轴线、孔与槽。给特征编号，分开记录大小、数量、位置起算面和方向。孔位、槽位与退刀端的终止条件各占一项。
2. 比较工作姿态与加工姿态。出主视与必要端视或剖视，保留母图索引。用剖切交线封闭材料区域，叠加保留侧的消隐轮廓。复核轴线和虚线，再安排尺寸、基准、几何公差与表面符号。
3. 用功能链验证关键配合与极限。对照检具与测头入口。按供货状态规划毛坯、装夹、粗精分离、热处理和换装复测。每道工序列接收面、形成面和下一工序的余量。
4. 从工序状态派生工序简图和坐标。终检按单项特性给出方法和空白读数。另请无上下文读者只凭打印图还原特征，封存后对照，再改图复读。
5. 同一版次交付投影、产品图、路线、工序卡、坐标、检验计划、审查记录。列出执行过的命令、未核对项与更改影响。未经实测不得填入合格结论。

## 直接运行
从[配套项目](https://github.com/TKSBG/GB-Mechanical-Skills)安装 `python -m pip install ".[drawing]"`，在新目录运行 `python -m gbmech demo --out review` 复现教学件。换件使用 `python -m gbmech part part.step --out part-review`。新件先给几何和候选工艺，补齐设计证据后再执行 `python -m gbmech process my-plan.json --out process-review`。单独复制本技能可用于人工或智能体规划，运行几何程序另需配套项目。

## 检索线索

[本专题查阅清单](references/sources.md) · [专题检索](https://tksbg.github.io/GB-Mechanical-Skills/?q=gb-mechanical-workflow) · 14692、4458.6、24737.5、24738、18779.1。核对适用范围和项目日期后再选用。
