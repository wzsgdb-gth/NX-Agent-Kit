> 下列命令用于源码仓库。独立安装时使用[总入口](../SKILL.md)列出的命令。

# 从环槽的定位尺寸到首件记录

先看[空心阶梯轴 B 版](https://github.com/TKSBG/GB-Mechanical-Skills/blob/main/examples/spindle/after.pdf)。槽宽 7 mm 只给出两壁间距。要回答「槽开在哪里」，还需要从右端面到槽右壁的 35 mm。这个要求在检验清单中编号 C05。它出现在 OP40 的本序项目、OP50 的终检项目和首件记录中。删去任意一处再生成，就能看到审核如何拦下一张表面完整的卡片。

## 本地运行

从仓库根目录执行。工艺模块只需 Python 3.10 以上版本及其标准库。每次使用新的输出目录。

```sh
python -c "from pathlib import Path as P; from gbmech.process import generate; report = generate(P('examples/spindle/plan.json'), P('out-process')); print(report['files'])"
python -m unittest discover -s tests -p test_process.py -v
```

打开 `out-process/process.html`。样例按 A4 横向、100% 比例排版，打印时关闭浏览器自带页眉页脚。自定义说明较长时须重新检查分页。

| 文件 | 用途 |
|---|---|
| `process.html` | 离线查看或打印工艺路线、状态图、各工序、翻面坐标、余量、首检和待核记录 |
| `stages.svg` | 选配的六道车削工序示意。每行左侧为接收状态，右侧为转序状态 |
| `operations.csv` | 追查每项特征由哪道工序完成、在哪些工序复查 |
| `coordinates.csv` | 比较同一轴段用两端复零所得的 Z 坐标，追溯尺寸链 |
| `allowances.csv` | 复核假设的上序尺寸、基准转移损失及单边余量下界 |
| `inspection.csv` | 按检查位置填写首件实测值、仪器、原始记录与复核。导出时实测栏为空 |
| `process-review.json` | 保存来源指纹、特性归属、坐标极限、余量、已发现的缺口和待补证条件 |

## 为什么这样排工序

1. **OP00 来料与工艺条件**。图纸只给出 45 钢。供货状态、热处理和毛坯由合同、材料证明及实际方案决定。图中实心圆料是一个候选方案。
2. **OP10 粗车与制孔**。先释放大部分待去除材料。粗孔偏斜会影响后续精整，先检查剩余壁厚与可修正量。
3. **OP20 精整通孔**。两端轴颈的径向圆跳动都依赖直孔轴线 A。松夹后复测孔形，确认能够稳定复现基准。孔自身的圆柱度单独评定。
4. **OP30 外形精整**。借助经验证的定位件模拟 A，建立左右端面 L、R。L、R 只是工序标记。此时槽位仍保留材料。
5. **OP40 环槽**。从 R 确定右壁，再按槽宽定位左壁。检验需分别记录位置、宽度和槽底直径。
6. **OP50 首件**。去毛刺、清理后在规定状态下复测。两端圆跳动分开记录，各截面保留整周数据。C14 的其余 Ra 要求展开至 11 个表面。连同其他项目，共留出 30 个记录位。

状态图用夸大的中间轮廓表达先后关系。绿色表示本序加工区，橙圈是复测举例。轮廓不可量取尺寸。所有页面均为教学评审材料。

## 手算两个关键结果

**换端面复零**　沿图面从左向右取站位 s，总长为 L。以左端为原点且 Z 正向朝左，得到 Z左 = −s。以右端为原点且 Z 正向朝右，得到 Z右 = s − L。槽左壁 s = 164、右壁 s = 171，故 Z右 分别为 −42 和 −35 mm。X 列使用外圆直径。工件坐标尚未换算为设备坐标。

**极限叠加**　右台阶宽为 206 − 86 − 24 − 35 − 7 = 54 mm。独立组成环按最坏组合取值，结果为 53.70～54.30 mm。计算槽宽时，两壁坐标共用总长和 35 这两个组成环。先合并同一项的正负系数，再取极限，结果仍为 6.95～7.05 mm。推算的 54 不应擅自变成新的验收特性。

**反例**　把[工艺输入](https://github.com/TKSBG/GB-Mechanical-Skills/blob/main/examples/spindle/plan.json)复制到同一文件夹，改用新文件名和输出目录。将 D01 的 `interval` 改为 `[48.4, 48.8]`。按外圆终态最大直径 48.00 和假设单边损失 0.05，保证余量只有 (48.4 − 48.00) ÷ 2 − 0.05 = 0.15 mm，低于示例要求 0.20 mm。报告 `issues` 会出现 0.05 mm 缺口。以上工序尺寸、损失和需求均为试算假设。

## 为另一件零件建立输入

先独立读图并锁定同版本来源，再编辑计划。命名和字段可对照[原始检验清单](https://github.com/TKSBG/GB-Mechanical-Skills/blob/main/examples/spindle/workshop.json)与[工艺输入](https://github.com/TKSBG/GB-Mechanical-Skills/blob/main/examples/spindle/plan.json)。

- `sources` 使用同级目录的 PDF、STEP、UTF-8 JSON 文件名和各自原始字节的 SHA-256。保存 `drawing`、`revision` 和 `units`，单位为 mm。`source` 指向工程图文件名。`measurements` 保持为 `null`。哈希发生变化时先确认版次与差异。
- `map_checks` 的每行由编号、名称和要求组成，按 01、02 顺序建立 D01、D02。`inspection` 每行由名称、要求、原读图说明组成，依次建立 C01、C02。`controls` 为每项声明类别与检测方法。`instances` 将一项粗糙度要求拆为具体检查位置。
- 当前解析范围为外圆 `od`、内孔 `bore`、轴向长度 `length`、圆柱度 `cylindricity`、平面度 `flatness`、圆跳动 `runout` 和 `Ra` 粗糙度 `roughness`。长度只接受有明确名义值的对称写法如 `35 ±0.05`。直径也可用 `47.98–48.00`。形状误差用单值，圆跳动示例用 `0.02 对 A`，粗糙度用 `Ra 1.6`。输入更复杂的几何规范前需先扩展解析器与测试。
- `references` 逐个登记定位或测量依据、来源特性和取用方法。工序按 `operations` 数组顺序执行检查。`uses` 只能取此前建立的依据。`establish` 只能在其关联特性完成之后或同序登记。`creates` 表示本序首次完成该最终要求，`recheck` 必须有前序完成记录。最后一道工序必须复查全部特性。
- `axis` 用于单一直通孔、各区段有独立外径要求的回转件。`stations` 每行依次给出站名、由带符号特性编号组成的轴向表达式、独立核对的 s 和 Z右 名义坐标。`nominal_mm.steps` 对应从左到右的外径。其余件可设 `axis` 为 `null`，同时移除 `stages`，仅生成通用工艺和检验表。六状态图只适合此类有一处环槽、该处左侧直径不小于右侧直径的示例。不可用它替代其他零件的工序简图。
- `allowances` 每项给出上序来源、目标特性、上序尺寸区间、单边损失上界、最小需求和依据。外圆、内孔输入直径。单面长度须共用固定零面，并写明 `direction` 为 `increase` 或 `decrease`。没有可辩护的假设时用空数组，把补证动作记在 `holds` 中。
- `holds` 至少覆盖毛坯、热处理、装夹、加工能力和检验。新添的控制要求须同时纳入独立检验清单。若文件版本、来源、特征归属、基准顺序或位置见证不一致，生成器拒绝导出。余量缺口保留在报告中供评审。`release` 始终为 `false`。

**能力边界**　工艺模块从已确认的设计输入和人工选择的工艺计划生成表单。它只对照所给证据，不能从 STEP 自行得出尺寸公差、工艺优先级、切削参数或测量结论。设计人员仍需核对模型与图纸的一致性、特征清单的完整性、工装和刀具可达性，并通过现场能力验证。没有生产放行或设备控制功能。

## English quick guide

Run the two commands above from the repository root with Python 3.10+. The process module uses only the standard library. Open `process.html` for the Chinese review packet. The six-state illustration shows how the groove first appears in OP40. The blank inspection form covers 20 characteristics and 30 recording positions. C05 controls the distance from the right face to the right groove wall. The derived 54 mm land has a worst-case range of 53.70–54.30 mm.

The input is an explicit, engineer-authored plan with file hashes and a separate requirements inventory. The tool checks ownership, datum sequence, station witnesses, stock assumptions and final inspection coverage. Unsupported or inconsistent evidence fails before report generation. A negative allowance margin appears under `issues`. Keep `release` false. These examples do not authorize machining.
