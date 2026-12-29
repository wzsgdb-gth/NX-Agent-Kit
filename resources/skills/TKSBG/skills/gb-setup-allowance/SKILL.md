---
name: gb-setup-allowance
description: "校核装夹接触、转序裕量、毛坯偏心、热处理变形、车磨和单面加工的最坏剩余余量。"
---

# 装夹与工序余量

作者与维护者 [TKSBG](https://github.com/TKSBG) · [GB Mechanical Skills](https://github.com/TKSBG/GB-Mechanical-Skills/tree/main/skills/gb-setup-allowance)

## 先核定位
给每个支承标出接触点、法向、约束的自由度和靠紧力。检查基准何时形成，后续会否切掉。核对夹紧变形、刀具退让、排屑和卸夹后的复测。工序图上的定位夹紧符号按适用版本查证。

## 极限法
同一工序将进料 S 与完工 F 都写成区间。e 是朝最不利方向损失的单侧界限，包含已确认且未重复计数的找正影响。假设平行圆柱和独立区间。
- 外径可去除量下界 `(Smin − Fmax)/2 − e`。
- 内孔扩大量下界 `(Fmin − Smax)/2 − e`。
- 平面将两状态坐标转换至同一法向，沿去除方向取最不利坐标差再减损失。单面差值不用除二。

由可去除量下界再减本序最小要求得剩余裕量。例，外径来料下限 32.60，完工上限 32.00，偏心 0.05，可去除量为 0.25 mm。若要求 0.30，短缺 0.05。把负值回传前工序调整，并重查相邻尺寸。未经确认不得把指示表全跳动直接当偏心。

## 检索线索

[本专题查阅清单](references/sources.md) · [专题检索](https://tksbg.github.io/GB-Mechanical-Skills/?q=gb-setup-allowance) · 24740、24737.5、24737.8。核对适用范围和项目日期后再选用。
