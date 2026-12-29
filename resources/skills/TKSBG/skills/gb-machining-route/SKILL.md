---
name: gb-machining-route
description: "规划车铣磨、制孔、线切割、热处理和光整顺序，制定工艺路线、工序简图和转序条件。"
---

# 毛坯与加工路线

作者与维护者 [TKSBG](https://github.com/TKSBG) · [GB Mechanical Skills](https://github.com/TKSBG/GB-Mechanical-Skills/tree/main/skills/gb-machining-route)

## 比较路线
先问哪些面是功能面、尺寸链中的连接面和最终检测基准。按材料形态、批量、交货状态和可用设备比较路线，保留变形风险、基准传递次数、刀具净空、检测可达性和待试切条件。
- 轴套检验内孔与外圆的功能关系。若以内孔定轴，比较先制孔再定位精车与预留精整后复找正。核查通孔偏斜、内胀夹具、薄壁回弹及槽后支承。
- 板件考虑对称去料和松夹复测。孔组从同一可复现的零面找正。先区分长圆槽与盲腔，再确认进退刀路线。
- 线切割先验能否穿丝、落料如何支承、拐角可达性及表层要求。盲底槽另比较铣削、成形电加工。磨削需确认砂轮越程和退刀区。
- 热处理由材料、性能与供货约束驱动。把变形和氧化损失计入后续留量，工艺条件待工艺人员与试件验证。

## 每道工序
交付接收状态、定位/夹紧、工步、完工状态、保护面、测量方法、转序条件。简图只显示该时点已有特征，本序区域突出。粗状态和未定尺寸明确标作示意。未确定机床、刀具、材料状态和设备能力时保留切削用量待定。
运行 `python -m gbmech process plan.json --out cards` 从经核对的计划生成卡片。参考[可重跑的计划](https://github.com/TKSBG/GB-Mechanical-Skills/blob/main/examples/spindle/plan.json)。

## 检索线索

[本专题查阅清单](references/sources.md) · [专题检索](https://tksbg.github.io/GB-Mechanical-Skills/?q=gb-machining-route) · 24737.4、24737.5、24738、9165.2、19361。核对适用范围和项目日期后再选用。
