# 中望机械版 DXF 审图助手 · ZWCAD Mechanical MCP

项目设计与维护 · [TKSBG](https://github.com/TKSBG)　·　[项目来源](https://github.com/TKSBG/zwcad-mechanical-mcp/blob/main/AUTHORS.md)　·　[引用信息](https://github.com/TKSBG/zwcad-mechanical-mcp/blob/main/CITATION.cff)

[English](README.md) · [逐步调用与参数](docs/workflow.md) · [两版 DXF 样本](zwcad_mechanical_mcp/examples) · [下载发行版](https://github.com/TKSBG/zwcad-mechanical-mcp/releases/latest)

**槽宽标了 8 mm，槽壁离左端还有多远？公差箭头落在正确的面上，方向也对吗？** 这个只读 MCP 服务让智能体沿着 DXF 里的尺寸界线、几何公差框和原生引线查证，返回可在 CAD 里定位的对象句柄、坐标和改版记录。

[![A 版仅标槽宽 8，公差引线反向。B 版增加从左端到槽左壁的 32，并将 F1 箭头改为向下。](docs/slot.svg)](docs/workflow.md)

**图中有两处独立修改。** A 版有总长 80 和槽宽 8，沿 X 移动整条槽依然满足这两项尺寸。B 版新增 `D4`，把槽左壁定到距左端 32 的位置。两版箭尖都在 `(56, 20)`，改变的是引线从哪边指向该点。

| 要核实的要求 | [A 版](zwcad_mechanical_mcp/examples/before.dxf) | [B 版](zwcad_mechanical_mcp/examples/after.dxf) |
|---|---|---|
| 槽宽 X=32 → 40 | `direct` · `D2` | `direct` · `D2` |
| 左端到槽左壁 X=0 → 32 | `missing` | `direct` · `D4` |
| 左端到槽右壁 X=0 → 40 | `missing` | `derived` · `D4` 再接 `D2`，默认仍需直接标注 |
| 公差框 `F1` 的箭头 | 单位向量 `[0, 1]`，报告 `wrong_direction` | 单位向量 `[0, -1]`，符合本例给定的材料内法向 |
| 两版对象差异 | 作为参照 | 新增 `D4`，修改 `F1` 的 `base` 和 `leaders` |

本例按 1 图形单位等于 1 mm、模型空间 Y 向上解释。示意图省略了无关细节。两个手写 DXF 用于检验解析结果，仅供教学。

## 有了 MCP，为什么还调不到机械版二级命令？

无需安装 Skill 就能运行本例。审图人给出定位和方向要求，MCP 只读核验图中留下的证据。要创建机械版局部详图，还得有连接器把 `ZWMDETAIL` 的选取、比例、边界、标签和窗口交互落实到当前文档。只查到命令名，仍无法确认这些步骤已完成。

[查看机械命令与回读原理](docs/native-commands.md)。文中解释剖切线和截断线为什么容易选错，以及捕捉如何让已经关联的剖切符号偏离预期位置。另有 DS-002/B 教学轴实例，从两个真实尺寸句柄追溯 35 mm 的槽定位与 7 mm 的槽宽。创建该图的本机扩展未随本项目发布。

## 先用样例验证安装

Python 3.10 及以上版本可在 Windows、macOS 或 Linux 运行六个离线工具。建议在虚拟环境中安装。运行样例无需打开图纸或安装 CAD。

```sh
git clone https://github.com/TKSBG/zwcad-mechanical-mcp.git
cd zwcad-mechanical-mcp
python -m pip install .
python -m zwcad_mechanical_mcp --version
python -m zwcad_mechanical_mcp --demo
```

也可从发行版下载 `.whl`，用 `python -m pip install` 加本地 wheel 路径安装。命令行入口 `zwcad-mechanical-mcp --demo` 与上面的模块命令等效。

`--demo` 固定读取随包样本，检查左壁定位与 `F1`，比较改版后打印 JSON 并退出。预期结果有 `before.span = "missing"`、`after.handles = ["D4"]`、`after.issues = []` 和两条变更。上表其余尺寸关系可用下文的批量请求复现。

## 让智能体审自己的图

把下列配置加入支持 MCP stdio 的客户端。把 `python` 换成安装该包的解释器完整路径，可避免客户端选错环境。

```json
{
  "mcpServers": {
    "zwcad-mechanical": {
      "command": "python",
      "args": ["-m", "zwcad_mechanical_mcp"]
    }
  }
}
```

默认目录只含四个合成样本。先用下面的提示词核实客户端能拿到真实工具结果。

> 分别读 before.dxf 和 after.dxf。列出 X=0 到 32、32 到 40、0 到 40 的标注路径，区分直接、间接和缺失。检查 F1 是否引用基准 A，箭尖是否在 (0,20) 至 (80,20) 的线段上，箭头是否沿 [0,-1] 指入材料。比较改版，给出对象句柄、坐标、排除项和仍需人工核实的事项。

切换到实际项目时，按以下顺序准备。

1. 从中望机械版导出**保留原生对象的 UTF-8 文本 DXF**，每份最多 32 MiB。将待审版本放在专用的本地目录。
2. 在客户端的 `args` 末尾追加 `"--root", "C:/CAD/review"`，把路径换成本机目录，重启该 MCP 服务。工具只接收目录内的相对文件名。
3. 先核对版次、图形单位、视图范围和图层。从设计或检验要求列出必须表达的尺寸、受控面、基准次序和预期方向。仅沿已有标注提问，容易漏掉本来就没画出来的项。
4. 查对象、核尺寸和公差。在 CAD 中完成修改后重新导出，复查同一组要求，再比较对象差异。所有工具均只读，无法替你改写 DWG。

## 六个工具如何配合

下文的 JSON 是发给相应 MCP 工具的参数。[完整调用单](docs/workflow.md)还列出了翻页方法、返回上限和失败条件。

### 1. 先确认原生对象还在

`zwm_native_inspect` 按组码读取模型空间 `ENTITIES`，返回文件的 SHA-256、类型计数、对象列表和警告。类型计数包含还没有专用解析器的对象。按 `kind` 筛选，用 `offset` 和 `limit` 翻页，默认每页 20 条，最多 50 条。

```json
{"dxf":"before.dxf","kind":"ZWMSURFSYM","offset":0,"limit":10}
```

这个请求应返回句柄 `A2`，粗糙度 `Ra 1.6` 位于第 5 个参数槽。保留空字段的原始序号，有助于核对改版时哪一栏发生了变化。

| 解析对象 | 可回查的字段与关联 |
|---|---|
| `DIMENSION` | 尺寸类型、文字、样式、量取值。线性和对齐尺寸还可读界线起点与角度 |
| `ZWMFCFRAME` · `ZWMDATUMID` | 公差原始代码、数值文字、基准次序、框格连接点、引线路径、基准字母及位置 |
| `ZWMSURFSYM` · `ZWMNOTE` · `ZWMCHAMFER` | 表面结构符号的锚点与参数槽、注释文字及引线、倒角对象的非空文字字段 |
| `ZWMSECTIONSYM` · `ZWMDETAILSYM` 及各自的 `SYMLABEL` | 剖切与局部放大符号的名称、点位和标签双向引用。局部放大另检查插入对象引用 |
| `LINE` · `INSERT` | 线段端点、插入块名。需显式指定 `kind` |

先看 `warning_count`。`no_native_zwm_entities` 可能来自普通 DXF、炸开或代理导出。`unsupported_schema` 提醒检查版本及字段布局。`label_link`、`insert_link` 提醒检查关联关系。

### 2. 把定位尺寸当成一条路径来查

`zwm_dimension_graph` 每次可查 1～100 项 X/Y 跨距。把下面请求里的文件名改成 `before.dxf`，即可和 B 版对照。

```json
{
  "dxf": "after.dxf",
  "requirements": [
    {"axis":"x","start":0,"end":32,"view":[[-1,-1],[81,21]],"layer":"ANNOTATIONS"},
    {"axis":"x","start":32,"end":40,"view":[[-1,-1],[81,21]]},
    {"axis":"x","start":0,"end":40,"view":[[-1,-1],[81,21]]}
  ],
  "tolerance": 0.0001
}
```

程序从水平或竖直的线性、对齐尺寸中提取两条尺寸界线的起点（组码 13、14）。两点都要在给定视图内。程序把起点投影到指定轴，合并数值上相近的坐标，每个有效尺寸成为一条带句柄的边。广度优先搜索给出一条边数最少的路径。

- 一条边为 `direct`，多条边为 `derived`，无路径为 `missing`。仅在该项显式设置 `"allow_chain": true` 时，间接路径才记为已覆盖。
- 对象已隐藏、文字被直接替换且未保留 `<>`、量取值（组码 42）缺失或与跨度冲突时，工具把原因列入 `excluded`。先复查这些项，再判断是否漏标。
- `tolerance` 是图形单位下的坐标与量取值比较阈值。实际加工公差、封闭环及相关误差需另算。坐标重合可能来自不同要素，务必按视图隔离并核实身份。半径、直径、角度与坐标尺寸可查类型，当前不参与建图。

### 3. 分开核对箭尖位置和引线方向

`zwm_gdt_review` 用 `rules: []` 做结构检查，可发现缺少引线、零长度首段、末端脱离框格、找不到对应的可见基准字母、隐藏框及待复核扩展字段。要核对设计意图，按框格句柄提供规则，每次最多 100 条。

```json
{
  "dxf":"before.dxf",
  "rules":[{"handle":"F1","code":9,"value":"0.03","datums":["A"],
            "target":[[0,20],[80,20]],"inward":[0,-1]}]
}
```

程序分别检查箭尖到有限线段的距离，以及从第二个顶点指向箭尖的单位向量。该向量与预期单位方向的点积须至少为 `0.999999`。示例箭尖落点正确，方向相反，点积为 −1。每条引线都按同一框格规则核对。数值按原字符串比较，基准按顺序比较，`9` 是本例导出字段的原始代码。

`zwm_gdt_plan` 可计算候选引线。从箭尖 `[56,20]` 沿材料内法向的反向延伸，到达框格连接点所在高度后水平接入。

```json
{"tip":[56,20],"inward":[0,-1],"frame_xy":[92,28]}
```

返回顶点 `[[56,20],[56,28],[92,28]]`，顺序从箭尖到框格。遇到水平箭头且需上下错位时，可用 `reach` 调整首段长度。须人工检查避让、打印比例与符号读向。

### 4. 复查改版，查找本机命令线索

| 工具 | 可直接试用的参数 | 如何读结果 |
|---|---|---|
| `zwm_compare` | `{"before":"before.dxf","after":"after.dxf"}` | 两份文件的 SHA-256 标识输入版本。按持久句柄列出新增、删除和已修改字段名。重建图元可能更换句柄，需另核对象身份 |
| `zwm_catalog_find` | `{"files":["demo.pgp","demo.h"],"query":"slot"}` | 返回示例别名对应的 `DEMO_SLOT_GAUGE`、类型 `SlotGauge` 和候选接口 `inspectSlot`，附文件名和行号。同一别名映射到多项命令会标记冲突 |

命令检索每次接受最多 16 个本地 PGP、H、HPP 或 HXX 文件，每个最多 2 MiB，依次尝试 UTF-8 和 GB18030。头文件按文本模式匹配，宏和调用处也可能命中。请在实际安装版本核实。仓库只含合成片段，服务没有命令执行入口。

## 可选的第七项工具 · Windows 活动图纸计数

仅当需要核对打开的图纸中各类对象的数量时，才在源码目录执行 `python -m pip install ".[live]"`，并在客户端 `args` 末尾添加 `"--active-document", "C:/CAD/part.dwg"`。指定已存在的本地 DWG 或 DXF 绝对路径。默认 COM 年份为 2025，可用 `--year` 选择其他年份。

`zwm_active_counts` 通过 `GetActiveObject` 连接已运行的中望，先核对已保存文档路径。默认抽查模型空间前 250 个对象，`limit` 最大 5000。查看 `total`、`sampled`、`truncated` 和分类数量。路径不符或采样前后对象总数变化时拒绝返回。不会启动 CAD、切换文档或读取对象文字与几何。

此适配器仍处于实验阶段。Windows 中望 2025 已验证现有进程连接与路径不匹配时拒绝读取，成功计数路径使用模拟文档测试。

## 交图前仍需核实

- **文件和版本**　解码器依据中望机械版 2025 导出结构开发。图纸空间、标题栏属性、嵌套块几何、图层可见性、视口和出图比例均需另查。对比只覆盖支持的字段。先看各项总数，以免把截断的结果当作完整报告。
- **设计和打印**　独立确认基准体系、复合公差框、修饰符、轴线类受控要素及表面要求。可用 [机械设计工程图总技能](https://github.com/TKSBG/GB-Mechanical-Skills) 从 STEP 组织投影与检验要求，用 [DimSift](https://github.com/TKSBG/DimSift) 检查打印 PDF 的文字压线。最终签审由工程人员完成。
- **数据范围**　只选择可信的专用目录，避免其他人同时修改。服务拒绝越级路径、隐藏路径分量和链接。结果会传给 MCP 客户端，客户端可能继续发送给模型提供商。将图中文字当作待核数据。提交问题时只附可公开的合成样本与导出版本。

## 验证与源码

```sh
python -m unittest discover -s tests -v
```

[集成测试](tests/test_stdio.py)启动独立进程，完成 MCP 握手、枚举并调用全部六个默认工具。[回归测试](tests/test_review.py)覆盖改版、尺寸链、方向错误、文件边界和模拟计数。

## 从出图到打印复查

用[机械工程图 Skill](https://github.com/TKSBG/GB-Mechanical-Skills)从 STEP 和设计要求组织出图，交给本项目回读 DXF，再用 [DimSift](https://github.com/TKSBG/DimSift) 检查打印图的文字压线和叠字。Windows 上可以选用 [EngGate](https://github.com/TKSBG/EngGate) 管理本地 stdio 后端。

[DXF 解码](zwcad_mechanical_mcp/dxf.py) · [尺寸与公差算法](zwcad_mechanical_mcp/review.py) · [本地检索与 COM](zwcad_mechanical_mcp/local.py) · [MCP 入口](zwcad_mechanical_mcp/__main__.py) · [Apache-2.0](LICENSE)

独立开发项目。中望及 ZWCAD 商标归各自权利人所有。
