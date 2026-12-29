> 下列命令用于源码仓库。独立安装时使用[总入口](../SKILL.md)列出的命令。

# 给自己的同轴阶梯轴或轴套出图

[原始意图](https://github.com/TKSBG/GB-Mechanical-Skills/blob/main/examples/shaft/intent.json) · [独立建模脚本](https://github.com/TKSBG/GB-Mechanical-Skills/blob/main/examples/shaft/make_step.py) · [测试](https://github.com/TKSBG/GB-Mechanical-Skills/blob/main/tests/test_shaft.py)

**GA-01 是一根带环槽的通孔导向套。** 模型含 5 段外圆和一个通孔。建模脚本只写几何，图纸的 11 项独立控制和偏差从单独的 JSON 进入。出图前逐段对照实际 STEP 的圆柱面、肩面和投影边界。支持替换为符合下列条件的其他模型。

## 复现实例

在项目根目录和 Python 3.12 虚拟环境中运行。安装依赖后可离线执行。只打开可信模型，示例参数未经设计签发，不可直接加工。

```sh
python -m pip install ".[drawing]"
python examples/shaft/make_step.py out/guide.step
python -c "from pathlib import Path as P; from gbmech.shaft import generate; print(generate(P('out/guide.step'), P('examples/shaft/intent.json'), P('out/guide'))['dimension_count'])"
```

打开 `out/guide/drawing.svg`。上方是轴向控制，直孔标在左端，外圆在下方按区段依次引出。`drawing.dxf` 也保留带定义点的 DIMENSION，标签与局部呈现块可在普通 DXF 环境检查。`projection.json` 记录模型摘要、投影、控制 ID、端点、显示文本、尺寸比例、图元句柄和独立链区间。已有同名输出时选择其他目录。

## 适用模型与方向

- 单个有效实体，1 至 8 段完整的整周外圆。相邻阶梯有不同直径，连接处与端面都垂直于轴线。允许矩形环槽。直通孔全长等径，实心轴将 `bore` 设为 `null`。
- `axis` 从 `+X`、`-X`、`+Y`、`-Y`、`+Z`、`-Z` 选一项。选定方向指向主图纸面的右侧。首端是站 0，肩面依次编号，末端是站 N。改变方向需要同时调整外圆顺序和站号。
- 外圆键槽、偏孔、锥面、圆角、倒角、台阶内孔、分割的半柱面等不在此模式范围。转用普通几何投影并单独核查。不要删除真实特征来迎合生成器。
- 空心件按过轴线的 A–A 纵剖及第一角左视布置。实心轴用外观主视及左视。纸面按 A3 自动选比例。过于密集的尺寸、过小的槽或壁厚可能需另排或加详图。拒绝出图时保留源模型和需求，调整表达方案。

## 如何填写意图

| 字段 | 要求 |
|---|---|
| `schema`、`units` | 1、mm。尺寸和偏差使用 JSON 数值，最多四位小数 |
| `name`、`code`、`material` | 名称、图号版次、材料。图号使用英文字母、数字、空格或 `.-_/` |
| `outside` | 从站 0 至站 N 逐段列 `id`、`diameter`、`lower`、`upper`。槽底直径占一段 |
| `bore` | 同一格式的直孔尺寸，或 `null` |
| `axial` | 每项列 `id`、`from`、`to`、`length`、`lower`、`upper`。两站的名义距离为正，允许从右往左定位 |
| `notes` | 至多三条简短审查说明。没有已确认的材料、配合、检测条件时保留待核项 |

ID 为大写字母开头的 1–14 位大写英文、数字或下划线。偏差均相对名义尺寸，`lower` 和 `upper` 形成包含零的非零宽度区间。外圆直径、孔径和站间距离必须与 STEP **名义几何**一致，使用 0.000001 mm 数值容差处理转换差异。图样公差不能用来接纳差错模型。

### 怎样避免只给槽宽

GA-01 站坐标从左端起为 0、38、68、132、138、176 mm。L04 从右端站 5 量到槽右壁站 4，名义距离 38。L05 从站 4 量到站 3，槽宽 6。两项共同定位环槽。只留下 L05 会遗漏槽位。

N 段要求 N 条独立轴向尺寸，所有站连通且没有闭环。从站 2 到站 3 的长度由下列控制项推算。

```text
L01 − L02 − L03 − L04 − L05 = 176 − 38 − 30 − 38 − 6 = 64 mm
```

按独立极限组合，此段为 63.72～64.28 mm。程序沿每对相邻站之间的唯一路径传递偏差，避免重复计入共用项。在 `width_checks` 中查看各段上下界。额外参考尺寸不进入独立控制集。本模型没有装配验收限值，计算区间不代表功能合格。

## DXF 的复核边界

DXF 采用纸面毫米坐标。量取尺寸时将原始测量值乘所属标注的 DIMLFAC，尤其注意缩放出图。重开文件后核对尺寸呈现、剖切方向、中心线、槽底箭头、中文字体和实际打印比例。投影器主动检查几何与意图的一致性和 DXF 回读，无法保证任意 CAD 编辑后自动刷新自定义标注块。新件的几何公差、表面要求、毛坯与测量方案需另行设计。示例未创建厂商专属对象。

## English

Use the commands above to build a new hollow, stepped teaching part independently of its dimension plan. For your own STEP model, supply a matching intent file. The signed axis points right on paper. Stations are numbered in order from 0 to N. N independent lengths must form a tree on these stations. The JSON contains each adjacent interval's worst-case limits.

Supported geometry comprises one to eight complete coaxial cylindrical lands with square shoulders and an optional straight through bore. The program checks the physical geometry and the saved dimensions. Dimensions with a non-unit drawing scale use DIMLFAC. Inspect the layout, font and actual plotted result. No release or machine operation is performed.
