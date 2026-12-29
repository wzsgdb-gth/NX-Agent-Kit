---
name: gb-zwcad-review
description: "用本机中望机械版命令目录和 DXF 实体复核剖切、尺寸、几何公差框、粗糙度、引线与打印图。"
---

# 中望机械版标注回读

作者与维护者 [TKSBG](https://github.com/TKSBG) · [GB Mechanical Skills](https://github.com/TKSBG/GB-Mechanical-Skills/tree/main/skills/gb-zwcad-review)

## 先认环境
记录 CAD 版本、机械模块、图框、单位、比例和目标副本。查询安装版命令表或本机 MCP。下表是 2025 中文机械版查找线索，跨版本先核对可用性和提示。不要执行未核实的宏。

| 任务 | 检索词 | 复查内容 |
|---|---|---|
| 剖切、详图 | ZWMSECTIONLINE、ZWMDETAIL | 剖切转折、方向字母、取区边界和比例关联 |
| 尺寸、引线 | ZWMHORIZONTALDIM、ZWMVERTICALDIM、ZWMRADIUSDIM、ZWMNOTE | 量取值、文字替代、半径圆心和指向位置 |
| 表面、基准、公差框 | ZWMSURFSYM、ZWMDATUMID、ZWMFCFRAME | 原生字段、基准顺序、受控面、符号读向 |
| 波浪断裂 | ZWMWAVILNESSLINE | 图线端点、截断范围和剖面边界 |

授权出图时在目标副本中使用可用的机械原生命令。重开保存件，比对 DWG 原生类型、DXF 证据与打印 PDF。命令可查、对象创建、重开一致分开记录。
[公开只读 MCP](https://github.com/TKSBG/zwcad-mechanical-mcp) 支持本地选定 DXF 的 `zwm_native_inspect`、`zwm_dimension_graph`、`zwm_gdt_review` 与 `zwm_compare`。检查视图范围和未解析警告。它不写 DWG。普通 DXF 的尺寸或线段不能标记为已验证的中望机械符号。

## 检索线索

[本专题查阅清单](references/sources.md) · [专题检索](https://tksbg.github.io/GB-Mechanical-Skills/?q=gb-zwcad-review) · 14665、4457.2、4457.4、4458.5。核对适用范围和项目日期后再选用。
