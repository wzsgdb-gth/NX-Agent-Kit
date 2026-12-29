---
name: gb-gps-tolerance
description: "从功能间隙和接触关系制定配合、基准、尺寸链和几何公差方案，复核公差带、引线指向及检验能力。"
---

# 尺寸与几何公差设计

作者与维护者 [TKSBG](https://github.com/TKSBG) · [GB Mechanical Skills](https://github.com/TKSBG/GB-Mechanical-Skills/tree/main/skills/gb-gps-tolerance)

## 功能预算
列装配失效模式、最小间隙或最大过盈、工作温度、受载变形和允许误差。孔减轴的最小直径间隙取孔下限减轴上限。换算成单侧预算再扣同向径向损失，避免重复除二。对共享尺寸先合并带符号系数。没有功能限值时报告范围与最坏组合，不给合格结论。

## 基准与公差带
按功能接触顺序核对约束自由度，再设计可复现的基准模拟。区分单个表面、中心要素、孔组及共用要求。检查形状项是否误引基准，方向和位置项是否缺必要参照。核实框格次序、带形状、直径符号、理论正确尺寸、受控长度和引线落点。材料要求、共同带或包容关系需要明确依据。
- 有直径 0.10 的圆柱位置带时，理想固定基准下的单侧半径为 0.05。一个截面中心合格仍要查其余截面及方向。
- 径向圆跳动按相应截面绕指定基准轴回转求变化量。总跳动要按受控全表面定义评定。内孔自身圆柱度独立核查。

给出目标、建议值及来源、最坏组合、测量方法、不可达处、待验证条件。可用 [DimSift 公差工具](https://github.com/TKSBG/DimSift/blob/main/docs/tolerance.md)复算。

## 检索线索

[本专题查阅清单](references/sources.md) · [专题检索](https://tksbg.github.io/GB-Mechanical-Skills/?q=gb-gps-tolerance) · 1182、17851、1800.1、1800.2、4249、1958。核对适用范围和项目日期后再选用。
