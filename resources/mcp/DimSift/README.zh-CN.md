# DimSift · 机械工程图审查与公差分析

[TKSBG](https://github.com/TKSBG/DimSift) 和 DimSift 贡献者 · [项目与许可](AUTHORS.md) · [引用](CITATION.cff)

**图上的线究竟压到了数字，还是刚好从字缝里穿过？** DimSift 在本机逐页检查 CAD 导出的矢量 PDF，把压线和叠字标在图上。点选一项就能放大到对应的尺寸、偏差或技术说明。

[**布图与剖切原理**](docs/view-planning.md) · [**找出法兰套的四处干扰**](https://tksbg.github.io/DimSift/?lang=zh#flange/before) · [**试算装配间隙**](https://tksbg.github.io/DimSift/tolerance.html?lang=zh#fit) · [**下载 Windows 离线包、源码和技能**](https://github.com/TKSBG/DimSift/releases/latest) · [English](README.md)

[![点击体验四套中望机械版 A3 工程图的原图审查与修订复查](docs/assets/dimsift.gif)](https://tksbg.github.io/DimSift/?lang=zh#flange/before)

**轮廓相隔 44 mm，为什么还会挤图？** 把尺寸和引线占用的空间算进去，预留区已经重叠了 8 mm。[跟着两套布图做一次复查](docs/view-planning.md)，再用双孔连杆的 STEP 找回只画截交线会漏掉的两条锪孔底边。

| 想完成的工作 | 入口 |
|---|---|
| 检查自己的多页 PDF，留存原图位置和复查证据 | [本机安装与命令](#检查自己的图) |
| 看真实的 STEP、剖视图和工艺卡，练习识别误读风险 | [四套中望机械版教学图](#四套图纸能读出什么) |
| 找出造成干涉的尺寸组合，比较分配方案和配选约束 | [八个公差工具](#从名义间隙追到最坏组合) |
| 复核布图、剖切、盲读、加工余量和换装方向 | [五个独立技能](#五个可独立安装的技能) |
| 从三维模型开始出图，再把尺寸追溯到工序和首件记录 | [机械设计工程图总 Skill](https://github.com/TKSBG/GB-Mechanical-Skills) |

## 四套图纸能读出什么

打开[交互案例](https://tksbg.github.io/DimSift/?lang=zh#flange/before)，关掉「标记」先自己找，再点问题清单放大。切换「修订复查」看 B 版，确认纠正干扰后原要求仍然看得见。选择另一个零件会保留当前视图。

| 零件与三维预览 | 读图挑战 | A 版 → B 版命中数 | 原始资料 |
|---|---|---:|---|
| [DS-001 阶梯法兰套](https://tksbg.github.io/DimSift/?lang=zh#flange/model) | 分布圆直径能否确定八孔对基准 A 的位置度要求？ | [4](examples/flange/before.pdf) → [0](examples/flange/after.pdf) | [STEP](examples/flange/flange.step) · [图卡](examples/flange/workshop.pdf) |
| [DS-002 空心阶梯轴](https://tksbg.github.io/DimSift/?lang=zh#spindle/model) | 35 量到槽的哪面？槽左侧轴段有多长？ | [4](examples/spindle/before.pdf) → [0](examples/spindle/after.pdf) | [STEP](examples/spindle/spindle.step) · [图卡](examples/spindle/workshop.pdf) |
| [DS-003 槽孔定位板](https://tksbg.github.io/DimSift/?lang=zh#plate/model) | 长圆槽标了 30，为什么总长是 46？ | [3](examples/plate/before.pdf) → [0](examples/plate/after.pdf) | [STEP](examples/plate/plate.step) · [图卡](examples/plate/workshop.pdf) |
| [DS-004 双孔连杆](https://tksbg.github.io/DimSift/?lang=zh#link/model) | 哪个直孔配大锪孔？两处深度从哪面起算？ | [4](examples/link/before.pdf) → [0](examples/link/after.pdf) | [STEP](examples/link/link.step) · [图卡](examples/link/workshop.pdf) |

A 版有意加入干扰。四张图共检出 **15 对相交对象**，一条线同时碰到直径和独立偏差时会计两次。B 版四张图合计零命中。这个结果只说明两类图面碰撞的检查情况。

<details>
<summary>展开查看法兰套的四处干扰，以及修图后仍需确认的要求</summary>

[原图记录](examples/flange/before.json)中，三条细线分别压住 22±0.05、Φ146±0.05 和 Φ52H7。通孔和锪孔的两行说明彼此重叠。以 22±0.05 为例，水平线在纸面 Y = 261.3 mm，宽 0.25 mm。在随包 480 dpi 检查记录中，线与字形共享 313 个深色像素。

[修订图记录](examples/flange/after.json)里这四项已清除。[独立读图](docs/blind-review.md)仍发现一个验收问题。图上规定了 Φ146±0.05 的分布圆直径，八个孔相对 A 的位置度公差框仍未给出。需要结合装配功能、基准及检验方法确认。

[另外三套读图记录](docs/case-review.md)对照了槽壁、圆弧中心、锪孔方向和隐含尺寸。所有零件均为教学案例，配有空白工艺与首件检验表。

</details>

离线体验可解压源码包，双击 [demo.html](demo.html) 和 [tolerance.html](tolerance.html)。演示无需 Python，仅三维预览需要 WebGL 2。网页展示预先准备的样图，自己的图纸在本机检查。

## 检查自己的图

**Windows 离线包**　准备 64 位 CPython 3.12，完整解压 Windows 包至可写目录。运行 `install.cmd`，再把一份可信的 PDF 拖到 `review.cmd`。直接双击会检查内置法兰套 A 版。每次运行都在 `reports` 下新建目录并打开中文报告，详见[安装与卸载说明](packaging/windows/START.txt)。

**源码安装**　Python 3.10 及以上，在独立虚拟环境中进入仓库根目录。以下命令分别检查原图和修订图。第一张图预期返回 `1`，第二张返回 `0`。

```sh
python -m pip install .
dimsift inspect examples/flange/before.pdf --lang zh --html review.html --json review.json
dimsift inspect examples/flange/after.pdf --lang zh --html revised.html --json revised.json
```

双击 `review.html`，在中英文之间切换、选择页码、隐藏标记或点击放大。换成自己的 PDF 时，路径含空格请加引号。`--html` 和 `--json` 均可省略。默认保留已有报告，只有明确替换时才加 `--force`。如果命令不在 PATH 上，用 `python -m dimsift inspect`。

| 退出码 | 复查动作 |
|---:|---|
| 0 | 在已覆盖内容中未检出压线或叠字。继续检查要求是否完整。 |
| 1 | 有共享墨迹的对象对。逐项核实它们是否影响读图。 |
| 2 | 输入、参数或输出异常。排查错误后重新生成。 |
| 3 | 覆盖受限。即使已有命中，也要检查每页警告。 |

## 压线检测的原理

1. **读取对象。** [检查引擎](dimsift/engine.py)用 PDFium 定位文字对象及逐字边界，读取矢量描边，把嵌套对象的变换合成到纸面坐标。曲线分段近似，考虑缩放或剪切后的线宽。
2. **筛选可能相交的位置。** 先看文字框和路径范围，再判断线段能否穿过按半线宽扩大的字形框。两段文字先核对各自的字符框。这样可以把需要精查的区域压缩到局部。
3. **核实笔画。** 在只读打开的文档副本中分别显示两个对象，按同一像素网格渲染成灰度图。两者在同一位置的灰度均小于 196，才计为共享像素。默认 480 dpi，可用 `--dpi` 调至 180～1600。结果会受分辨率、字体和导出方式影响。
4. **保留证据。** [交互报告](dimsift/report.py)嵌入图页预览。JSON 记录输入 SHA-256、图页、文字框、路径、方向、相交像素和估算面积。`near_glyph`、`in_text_gap` 单列靠近字形或穿过字间空隙的路径。统计文字重叠时只计 `cross_text_pairs` 中 `ink_pixels > 0` 的对象对。

报告以**纸张左下角为原点，单位 mm**。标记坐标指向文字框中心，零件尺寸请读标注。要进一步核对原始字形框与线段，可在 Python 中使用 `inspect_pdf(path, full=True)`，示例见下方。

<details>
<summary>用 Python 提取每页的文字、线段和警告</summary>

```python
from dimsift.engine import inspect_pdf

report = inspect_pdf("examples/flange/before.pdf", full=True)
for page, result in enumerate(report["pages"], 1):
    print(page, len(result["text"]), len(result["vectors"]), result["warnings"])
```

单个 HTML 的内嵌预览受 48 MB 上限约束。超限可拆分 PDF，或仅导出 JSON。

</details>

**覆盖边界**　建议导出可检索文字和矢量描边。扫描图、转曲文字、纯填充图元、批注和表单字段可能漏检。旋转页会跳过墨迹核实。程序分离对象后比较，白色遮罩、透明、裁剪和绘制顺序可能让最终图面与检测结果不同。始终回看原图。检查过程无需 CAD、云服务或大模型。报告含原图信息，按图纸保密等级管理。

## 从名义间隙追到最坏组合

[装配试算](https://tksbg.github.io/DimSift/tolerance.html?lang=zh#fit)中，壳体 30、嵌件 22、垫片 7.90，名义间隙为 0.10 mm。壳体取下限，另外两件取上限，就会出现 **29.95 − 22.02 − 7.95 = −0.02 mm** 的干涉。目标间隙为 0.02～0.18 mm。

| 用同一组数据回答三个问题 | 计算范围，mm | 结论成立的条件 |
|---|---:|---|
| [独立极限叠加](examples/tolerance/stack.json) | −0.02～0.22 | 公差带内的尺寸可自由组合 |
| [按权重分配公差](examples/tolerance/allocate.json) | 0.02～0.18 | 壳体改为 ±0.04，垫片改为 ±0.02，恰好压在目标两端 |
| [保留原公差，增加配选约束](examples/tolerance/witness.json) | 0.03～0.17 | 实际执行 7.98 ≤ 壳体 − 嵌件 ≤ 8.02 的配选规则 |

再试[阶梯轴尺寸链](https://tksbg.github.io/DimSift/tolerance.html?lang=zh#spindle)。由右端面定位槽右壁，凸肩右壁到槽左壁的距离为 206 − 86 − 24 − 7 − 35 = **54 mm**。独立极限叠加为 **53.70～54.30 mm**。只把总长公差改为 ±0.05，范围变成 53.75～54.25 mm。图上没有给出该段的装配限值，因此只报告范围。

浏览器本地计算四套零件尺寸链和装配练习。导出 `stack.json` 后可交给命令行复算。公差模块只需 Python 标准库，输入由你明确提供。线性比较采用有理数运算。

```sh
python -m dimsift.tolerance --list
python -m dimsift.tolerance examples/tolerance/stack.json --pretty
python -m dimsift.tolerance examples/tolerance/allocate.json --pretty
python -m dimsift.tolerance examples/tolerance/witness.json --pretty
```

[八种算法与十份输入](docs/tolerance.md)还包括以下五项。公差命令成功完成计算时返回 0，超限、不可行和待判要看结果字段。输入有误时返回 2。所有算例保留 `release: false`。

| 工具 | 如何检查 |
|---|---|
| [fit](examples/tolerance/fit.json) | 由孔轴极限直径算间隙。最小直径间隙与位置度直径各折半，再扣其他径向误差。 |
| [measurement](examples/tolerance/measurement.json) | 把读数 ± 扩展不确定度与规格区间比较，部分重合时保留待判。 |
| [capability](examples/tolerance/capability.json) | 用总体样本标准差计算 Pp、Ppk。Cp、Cpk 另需组内标准差与明确的统计假设。 |
| [datum](examples/tolerance/datum.json) | 由接触法向和力臂构造约束矩阵，按基准顺序求秩。示例依次消除 3、2、1 个自由度。 |
| [gdt](examples/tolerance/gdt.json) | 核对位置度直径符号、基准顺序和轴线采样偏差。另可试[平行度共用带](examples/tolerance/parallelism.json)与[平面度采样](examples/tolerance/flatness.json)。 |

**MCP**　用 `python -m pip install ".[mcp]"` 安装可选依赖。配置 stdio 客户端运行该环境的 Python，参数为 `["-m", "dimsift.tolerance.mcp"]`。工具名加 `tolerance_` 前缀，例如 `tolerance_stack`。计算时传入示例请求的 `data` 对象，调用参数见下方。八个工具只接收内联数值模型，PDF 检查使用 CLI 或 Python 接口。

```json
{"data":{"variables":{"depth":[12.1,12.2],"height":[12,12.05]},"terms":{"depth":1,"height":-1}}}
```

## 五个可独立安装的技能

从 [skills](skills) 选择完整子目录，复制到智能体技能目录，例如 `~/.codex/skills/`。遇到同名先比较版本，保留各自的模板和脚本，重新打开会话。图面检查需要环境中可调用 `dimsift`。向智能体提供图纸前，先核对宿主的数据处理规则。

| Skill | 可以这样发起审查 |
|---|---|
| [drawing-review](skills/drawing-review/SKILL.md) | 对照两版 PDF，逐项确认未解决、新出现和消失的干扰，特别核对原来的偏差有没有一起被删掉。 |
| [blind-drawing-review](skills/blind-drawing-review/SKILL.md) | 只给独立读者可见图页和[盲读表](skills/blind-drawing-review/assets/blind-read.zh.md)。封存判断后再对照模型，填写[差异表](skills/blind-drawing-review/assets/discrepancies.zh.md)。 |
| [view-planning](skills/view-planning/SKILL.md) | 比较第一角或第三角布图，检查视图对正、详图索引、预留包络及尺寸清单。提取单实体 STEP 的截交线和保留侧投影。 |
| [tolerance-review](skills/tolerance-review/SKILL.md) | 找到最坏组合，逐一说明公差分配、基准约束与测量假设。 |
| [machining-review](skills/machining-review/SKILL.md) | 对照[工序与首件核对表](skills/machining-review/assets/worksheet.md)，检查余量、工件换装坐标与每项要求的检验安排。 |

<details>
<summary>运行布图、余量、换装和 STEP 剖切脚本</summary>

```sh
python skills/view-planning/scripts/plan_views.py skills/view-planning/assets/proposals.json
python skills/machining-review/scripts/allowance.py skills/machining-review/assets/allowance-fail.csv
python skills/machining-review/scripts/setup.py skills/machining-review/assets/setup.json
```

第一条会指出拥挤方案漏标孔径，并推荐 `aligned`。第二条有意返回 1，外径特征 B1 最小单边余量只有 (32.60 − 32.00) ÷ 2 − 0.05 = **0.25 mm**，比要求少 0.05 mm。第三条用五个对应点核对刚性变换和方向。

```sh
python -m pip install ".[geometry]"
python skills/view-planning/scripts/section_hlr.py examples/spindle/spindle.step --origin 0 0 0 --normal 0 -1 0 --right 1 0 0 --out section.json
python -m tools.verify_flange
python -m tools.verify_cases --self-test
```

Open CASCADE 将截平面交线、保留侧可见边和隐藏边分开输出，便于查找剖切面后方遗漏的孔底与台肩。[法兰套核对](docs/geometry.md)逐张比对端视 21 个圆与 B-B 剖视 27 段轮廓。[另外三件的自测](docs/case-geometry.md)还会在内存中移孔、删线、翻转半圆，共检验 16 组故意引入的差异。两个核对程序依赖示例的视图位置、线宽和比例。自有零件请按自己的图纸定义比较基准。

</details>

## 配套项目

[机械设计工程图总技能](https://github.com/TKSBG/GB-Mechanical-Skills)连接 STEP 投影、DXF、图样、工艺与首检。[中望机械版 MCP](https://github.com/TKSBG/zwcad-mechanical-mcp)只读解析支持的 DXF 原生标注。[EngGate](https://github.com/TKSBG/EngGate)在 Windows 上按需启停 stdio MCP 后端。DimSift 可单独使用。

**示例仅供教学。** 图面清晰、抽样计算或模型核对均不能证明要求完整、符合特定标准或具备加工放行条件。

[测试与贡献](CONTRIBUTING.md) · [Apache-2.0](LICENSE) · 独立项目，与中望软件无隶属关系。
