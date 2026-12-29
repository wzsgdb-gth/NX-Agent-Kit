# 自然语言建模的可选外部资源

外部技能按需读取。普通建模跳过外部库。需要专业知识时在仓库根目录运行 `python resources/skills/lookup.py "关键词"`，最多返回 3 项。先选 1 项，用同一命令将关键词换成准确 ID，加 `--outline` 看标题、`--line 行号` 读片段。查题录用 `--standards`。不足时再补查，复用已读内容。禁止默认通读整个库或批量加载参考资料。

2026-12-16 核对上游说明及根许可，未安装或实测。默认用 NX-Agent-Kit 完成建模，只在任务需要时读取相应资源。

|用途|项目|使用边界|
|---|---|---|
|机械设计审查|[Codex Mechanical Engineering Skills](https://github.com/aa15107688191-collab/codex-mechanical-engineering-skills) · MIT|按任务选择审查清单，区分 CAD 平台|
|二维图与建模规划|[AutoCAD Skills](https://github.com/beiming183-cloud/AutoCAD-skills) · MIT|参考步骤，执行时改查 NXOpen|
|审查图纸遗漏和矛盾|[Engineering Drawing Checker](https://github.com/aa15107688191-collab/codex-mechanical-engineering-skills/blob/main/skills/engineering-drawing-checker/SKILL.md) · MIT|作为审图清单，不负责 OCR|
|机械图像分区和文字识别|[eDOCr2](https://github.com/asorkins/edocr2) · MIT|本机独立环境，模型权重另核许可|
|国内机械制图习惯|[GB/T Skill](https://github.com/beiming183-cloud/AutoCAD-skills/blob/main/skills/mechanical-drafting-gbt/SKILL.md) · MIT|仅参考制图规则，不照搬 AutoCAD 调用|
|孔轴配合|[ISO 286 Fits](https://github.com/chenzefeng09/iso-286-fits) · MIT|仅覆盖部分公差带及尺寸范围|
|紧固件参数|[cq_warehouse](https://github.com/gumyr/cq_warehouse) · Apache-2.0|参考规格，不直接在 NX 中执行 CadQuery|

给 Agent 的任务指令

> 读取图纸或自然语言需求，整理单位、基准、视图、尺寸、公差和未确定项。优先使用上游 Skill 的审查步骤，按需审阅并固定第三方版本，禁止自动运行陌生脚本。客户图纸留在本机。核对标准编号、版本与适用范围，关键尺寸冲突先询问。用 NXOpen 建模，保存新 PRT，重开测量，报告理论值、实测值、偏差和待确认项。不得把识别结果当作合规证明。

