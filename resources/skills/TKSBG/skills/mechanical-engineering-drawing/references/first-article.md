> 下列命令用于源码仓库。独立安装时使用[总入口](../SKILL.md)列出的命令。

# 首件记录回读 · First-article worksheet

工艺审查中的 [首检计划](process.md) 给出要检什么、在何处检。本工具据同一版 `process-review.json` 另生成可填写表，并在回收后分别检查固定要求、证据完整性和区间关系。每张表只对应一个工件、一种数据来源。程序只读原报告与交回表，不改图或签发。

## 从空表开始

在源码根目录或已安装软件的环境使用 Python 3.10 以上版本。首件模块只依赖标准库。已有工艺报告时，可从第二条命令开始，并按实际情况替换路径。

```sh
python -m gbmech process examples/spindle/plan.json --out out/process
python -m gbmech.first_article prepare out/process/process-review.json --out out/form
python -m gbmech.first_article check out/process/process-review.json out/form/first-article.csv --out out/blank-review
```

第三条命令特意检查空表，预期返回 1。查看 `out/blank-review/first-article-review.json`，30 个记录位均为 `pending`。C14 对应 11 个分别检查的表面。图上“其余”要求不能只录一次读数。

复制 `first-article.csv` 为 `returned.csv`，在副本中填写，另选输出目录复查。

```sh
python -m gbmech.first_article check out/process/process-review.json returned.csv --out out/returned-review
```

原有 `inspection.csv` 是工艺模块导出的简表。回读需要本工具专用的 `first-article.csv` 格式。输出同名文件已存在时会停止并保留原件。

## 如何填写

- 固定区从图号至检验方法共 13 列。图号、版次、报告摘要、位置、上下界、单位、工序、基准、行序等必须与同一工艺报告一致。请用 UTF-8 逗号分隔，导入电子表格时按文本保留固定区，避免数值和日期被自动改写。报告摘要校验文件一致性，不能证明来源真实或已经批准。
- 记录区依次填工件号、数据来源（`实测` 或 `模拟`）、测得值、扩展不确定度 U、不确定度依据、温度 °C、量具编号、校准依据、测点与条件、原始记录、检验员和检验日期（YYYY-MM-DD）。无依据处留空。不要拿预计值代填。
- 测得值和 U 使用固定区对应单位。尺寸和几何偏差以 mm 计，Ra 以 μm 计。U 须为正数。数字用半角小数点，两侧各最多 12 位，不能带单位、公式或科学计数法。标注测得值是否为经修正值、覆盖因子和依据，原始记录写可追溯编号。程序不会读取这些编号对应的文件或核验校准有效期。
- 按已确认的方法从完整测量记录得到单项结果。径向圆跳动须先复现基准轴，分截面取得整周示值变化量，保留原始序列。粗糙度须核对测头、方向、滤波和评定长度。一行填一个经核准的评定结果，不能用一个未经处理的采样点代表整面。

## 读取判定结果

以下为**教学用约定规则**。仅当合同、测量方法与实际不确定度模型适用时采用。假定测得值 y 的对称扩展区间为 [y − U, y + U]，几何偏差、圆跳动和 Ra 的物理下界截至零。软件没有自动生成不确定度预算，也没有为温度偏差作补偿。

| 状态 | 含义 |
|---|---|
| `within` | 扩展区间完全包含在闭合规格范围内，允许边界相等 |
| `outside` | 整个扩展区间落在规格范围外，二者没有交集 |
| `uncertain` | 区间涉及边界且未完全落入规格范围，需评审或补测 |
| `pending` | 缺读数或追溯字段。检查 `missing`，如果有数值和 U，仍可见 `interval_result` |

例如槽的右端定位要求为 35±0.05 mm。若模拟读数 35.048、U 为 0.004，区间为 35.044 至 35.052 mm，跨过上界 35.050，应记 `uncertain`。缺量具号时，该行状态为 `pending`，区间关系仍单列。

`counts` 统计各行状态，`process_holds` 和 `process_issues` 保留工艺待办与问题。退出码 0 只代表命令成功且未发现待处理的记录行，1 代表有待查行，2 代表输入或输出异常。已有工艺问题、抽样覆盖性和测量真实性仍需复核。模拟结果和实测结果都始终保留 `release: false`。教学图纸不可用于生产。

## English summary

Use `prepare` on a trusted process report to create a blank CSV. Fill a copy with one piece identifier, one data source (`实测` for measured or `模拟` for simulated), the evaluated result, positive expanded uncertainty in the row's unit, and the evidence fields. Run `check` against the same report. Protected columns and row order must match. An incomplete row remains pending even when numerical limits indicate a concern. The illustrative interval rule is conditional on a suitable measurement model. Exit 1 means review is needed. No output authorizes manufacture or acceptance.
