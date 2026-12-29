---
name: gb-reference-search
description: "按标准号、中文关键词、发布日期与实施日查询机械制图、GPS 和工艺依据，识别待实施及废止版本。"
---

# 国标版本检索

作者与维护者 [TKSBG](https://github.com/TKSBG) · [GB Mechanical Skills](https://github.com/TKSBG/GB-Mechanical-Skills/tree/main/skills/gb-reference-search)

## 查什么
从任务拆出检索词。标注粗糙度要同时查表示法、参数定义和评定方法。夹具定位符号和工艺流程符号分两组。先按编号族找候选，再核对名称、范围与对象。合同指定版本须单列。

## 使用随包索引
进入本技能目录运行 `python scripts/search.py 粗糙度 --date 2026-12-23` 或 `python scripts/search.py "GB/T 1182" --json`。在整仓可用 `python -m gbmech search 1182`。索引保存建档状态。已到计划实施日只触发复核，不能从日历推断新版已经取代某个旧版。

## 回官方记录
打开每项的详情链接，并在[国家标准平台](https://std.samr.gov.cn/)用无年份编号回查国家标准和行业标准的替代关系、修改单、延期和相关计划。复审意见为修订时，仍需确认原版何时作废。发布日期与实施日期分列。未能联网时保留快照日期与未决提示。

按“图样问题、标准和版本、实施日、当前证据、范围是否相符、待查条文”输出。对照原文后才引用条号、符号细节或限值。项目习惯另列。

## 检索线索

[本专题查阅清单](references/sources.md) · [专题检索](https://tksbg.github.io/GB-Mechanical-Skills/?q=gb-reference-search) · 131、48124.1、1182、24738。核对适用范围和项目日期后再选用。
