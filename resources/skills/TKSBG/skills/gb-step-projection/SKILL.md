---
name: gb-step-projection
description: "从 STEP 实体规划第一角视图、真实剖切与局部放大。排查轴套缺线、剖面误填和视图投影方向。"
---

# STEP 投影和剖切

作者与维护者 [TKSBG](https://github.com/TKSBG) · [GB Mechanical Skills](https://github.com/TKSBG/GB-Mechanical-Skills/tree/main/skills/gb-step-projection)

## 从几何决定视图
先量模型三个跨度、主轴方向与孔向。轴套比较外观加端视、轴向全剖加端视两案。板件先从加工面观察孔槽分布。写明去掉某一视图会丢失的特征。检查投影法，第一角的左视通常布置在主视右边，异位视图单独索引。

## 图线核对
- 保存切平面原点、朝向观察者的法向和图纸向右向量。剖切平面交线给出材料边界。对保留侧再做消隐，排查盲孔底、槽后缘、倒角和相交孔中仍可见的轮廓。断面图只表达截切形状时另行说明。
- 对每个闭环判材料或孔腔。检验剖面线方向和间距、中心线延伸、剖切线转折、箭头及两端字母。母图局部圈选与详图断裂边界分别复核。
- 按纸面毫米计算图框、尺寸栈、引线、标题栏和技术要求占位。详图在满足可读性的最小合适比例下靠近来源，标绝对比例。波浪断裂线可按项目约定采用。重排后以打印尺寸核对交叉和遮挡。

## 工具
安装[配套项目](https://github.com/TKSBG/GB-Mechanical-Skills)的 drawing 依赖，使用 `python -m gbmech part model.step --out review`。自动投影是草稿，按结构另核切面、视向、缺线、图幅和语义标注。

## 检索线索

[本专题查阅清单](references/sources.md) · [专题检索](https://tksbg.github.io/GB-Mechanical-Skills/?q=gb-step-projection) · 14689、14690、14692、4458.1、4458.6、17453。核对适用范围和项目日期后再选用。
