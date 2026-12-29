# 机械工程 Skills 与本地知识资料

### 按需检索（离线）

从仓库根目录运行。普通建模无需查询。按当前任务只选一项，只有信息不足时再查第二项或补读依赖资料。

~~~powershell
python resources/skills/lookup.py "孔位漏标"
python resources/skills/lookup.py gb-dimension-audit --outline
python resources/skills/lookup.py gb-dimension-audit --line 1
python resources/skills/lookup.py "GB/T 24734.1-2009" --standards
~~~

关键词检索只读取 [主题索引](topics.tsv)，最多返回 3 个候选，不读取技能正文。按 ID 查询章节时仅打开对应文件，标题输出最多 1400 字符；指定起始行时最多返回 30 行、1800 字符，截断时请按需检查原文。题录模式单独查询本地标准与手册索引，实际使用前核对版本。匹配基于关键词，未命中请缩短词组或换同义词。没有命令行时在主题索引里查找关键词。不要将整个资源目录注册为自动加载技能。

这里保存上游原文快照，供阅读与本机改编。没有自动加载，也未在 NX 中测试。部分上游指令指向未收录的脚本、示例、模板或模型。不要直接执行文中的命令。

按任务选择一个条目，将需要的资料复制到项目根目录下的 `.local/extensions/`，保留相关 LICENSE、NOTICE 和来源。若要用到脚本，按 [下载说明](../../README.md#仅下载上游源码可选) 取得对应版本，在本机审阅并适配。标准与手册仅提供题录、指引，不含授权正文。

每个目录保留原始相对路径。[清单](manifest.json) 记录逐文件 SHA-256 与上游提交。

## 机械制图与国标检索

[TKSBG/GB-Mechanical-Skills](https://github.com/TKSBG/GB-Mechanical-Skills/tree/0640af9880508a0df8fd7edfce21d4aa3ac0330d) · [许可证](TKSBG/LICENSE) · 14 项

[标准与手册题录](TKSBG/catalog/sources.json) · [来源声明](TKSBG/NOTICE)

- [gb-blind-read](TKSBG/skills/gb-blind-read/SKILL.md)
- [gb-dimension-audit](TKSBG/skills/gb-dimension-audit/SKILL.md)
- [gb-first-article](TKSBG/skills/gb-first-article/SKILL.md)
- [gb-gps-tolerance](TKSBG/skills/gb-gps-tolerance/SKILL.md)
- [gb-handbook-guide](TKSBG/skills/gb-handbook-guide/SKILL.md)
- [gb-machining-route](TKSBG/skills/gb-machining-route/SKILL.md)
- [gb-mechanical-workflow](TKSBG/skills/gb-mechanical-workflow/SKILL.md)
- [gb-reference-search](TKSBG/skills/gb-reference-search/SKILL.md)
- [gb-setup-allowance](TKSBG/skills/gb-setup-allowance/SKILL.md)
- [gb-shop-coordinates](TKSBG/skills/gb-shop-coordinates/SKILL.md)
- [gb-step-projection](TKSBG/skills/gb-step-projection/SKILL.md)
- [gb-surface-texture](TKSBG/skills/gb-surface-texture/SKILL.md)
- [gb-zwcad-review](TKSBG/skills/gb-zwcad-review/SKILL.md)
- [mechanical-engineering-drawing](TKSBG/skills/mechanical-engineering-drawing/SKILL.md)

## UG 建模与 CAD 出图

[Annndy9527/mechanical-design-skills](https://github.com/Annndy9527/mechanical-design-skills/tree/8c0eacc3e57e7f733ffb537ded4a348ae27fd8b9) · [许可证](Annndy9527/LICENSE) · 2 项

- [cad](Annndy9527/skills/cad/SKILL.md)
- [ug](Annndy9527/skills/ug/SKILL.md)

## NX 加工、仿真与报告

[Tong-cloud3/nx-mechanical-engineering-skills](https://github.com/Tong-cloud3/nx-mechanical-engineering-skills/tree/d36f45395831be388a1861b230b5bf2c8997aa72) · [许可证](Tong-cloud3/LICENSE) · 4 项

- [artifact-template-machining-cards](Tong-cloud3/skills/artifact-template-machining-cards/SKILL.md)
- [engineering-report-docx](Tong-cloud3/skills/engineering-report-docx/SKILL.md)
- [nx-cae](Tong-cloud3/skills/nx-cae/SKILL.md)
- [nx-cam-recovery](Tong-cloud3/skills/nx-cam-recovery/SKILL.md)

## 参数化建模与界面操作

[lyq5123/nx-skills](https://github.com/lyq5123/nx-skills/tree/4f8d8771ecdc2b6b2964cc96ddc33550d9efe056) · [许可证](lyq5123/LICENSE) · 2 项

- [nx-gui](lyq5123/skills/nx-gui/SKILL.md)
- [nx-model](lyq5123/skills/nx-model/SKILL.md)

## 机械工程计算与设计

[BaratiLab/mechanical-engineering-skills](https://github.com/BaratiLab/mechanical-engineering-skills/tree/119b1a946e2ea43784f5d045057b59757a1a7dd1) · [许可证](BaratiLab/LICENSE) · 33 项

- [agentscad-fdm-dfam](BaratiLab/skills/agentscad-fdm-dfam/SKILL.md)
- [am-alloy-screening](BaratiLab/skills/am-alloy-screening/SKILL.md)
- [am-literature-rag](BaratiLab/skills/am-literature-rag/SKILL.md)
- [cadsmith-text-to-cad](BaratiLab/skills/cadsmith-text-to-cad/SKILL.md)
- [cfd-simulation-setup](BaratiLab/skills/cfd-simulation-setup/SKILL.md)
- [design-review-package](BaratiLab/skills/design-review-package/SKILL.md)
- [dfm-review](BaratiLab/skills/dfm-review/SKILL.md)
- [drawing-gdt-review](BaratiLab/skills/drawing-gdt-review/SKILL.md)
- [engineering-calc-report](BaratiLab/skills/engineering-calc-report/SKILL.md)
- [equation-discovery](BaratiLab/skills/equation-discovery/SKILL.md)
- [image2gcode](BaratiLab/skills/image2gcode/SKILL.md)
- [lattice-inverse-design](BaratiLab/skills/lattice-inverse-design/SKILL.md)
- [linkage-synthesis](BaratiLab/skills/linkage-synthesis/SKILL.md)
- [llm-3d-print-monitor](BaratiLab/skills/llm-3d-print-monitor/SKILL.md)
- [llm-mechanical-designer](BaratiLab/skills/llm-mechanical-designer/SKILL.md)
- [lpbf-defect-prediction](BaratiLab/skills/lpbf-defect-prediction/SKILL.md)
- [lpbf-superres](BaratiLab/skills/lpbf-superres/SKILL.md)
- [machine-element-sizing](BaratiLab/skills/machine-element-sizing/SKILL.md)
- [material-selection](BaratiLab/skills/material-selection/SKILL.md)
- [mechanical-teardown](BaratiLab/skills/mechanical-teardown/SKILL.md)
- [mechanics-visuals](BaratiLab/skills/mechanics-visuals/SKILL.md)
- [meltpool-geometry](BaratiLab/skills/meltpool-geometry/SKILL.md)
- [parametric-part-cad](BaratiLab/skills/parametric-part-cad/SKILL.md)
- [query2cad-freecad](BaratiLab/skills/query2cad-freecad/SKILL.md)
- [quick-fea](BaratiLab/skills/quick-fea/SKILL.md)
- [rocketsmith](BaratiLab/skills/rocketsmith/SKILL.md)
- [sketch-to-cad](BaratiLab/skills/sketch-to-cad/SKILL.md)
- [sls-process-optimization](BaratiLab/skills/sls-process-optimization/SKILL.md)
- [stress-field-surrogate](BaratiLab/skills/stress-field-surrogate/SKILL.md)
- [thermal-fluids-calc](BaratiLab/skills/thermal-fluids-calc/SKILL.md)
- [thermal-porosity](BaratiLab/skills/thermal-porosity/SKILL.md)
- [tolerance-stackup](BaratiLab/skills/tolerance-stackup/SKILL.md)
- [worked-problem-generator](BaratiLab/skills/worked-problem-generator/SKILL.md)
