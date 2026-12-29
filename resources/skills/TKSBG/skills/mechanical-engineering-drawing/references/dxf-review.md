> 下列命令用于源码仓库。独立安装时使用[总入口](../SKILL.md)列出的命令。

# 从 DXF 回读槽的位置

一张图如果把槽的两条尺寸界线一起平移 1 mm，读数依然可以是 35。复核需要同时看定义点、量取值、文字模板和最终显示。这个模块直接在本地读取普通 DXF，使用 ezdxf，不依赖 CAD 会话。

## 最短复现

在项目根目录运行。第一步从可信示例生成投影，后续仅复核已有文件时可跳过第一步，单装 `ezdxf>=1.4,<2` 即可。

```sh
python -m pip install ".[drawing]"
python -m gbmech demo --out out/spindle
python -c "from pathlib import Path as P; from gbmech.dxf_review import review; p=P('out/spindle'); print(review(p/'drawing.dxf', P('out/check'), projection=p/'projection.json')['summary'])"
```

打开 `out/check/dxf-review.html`，搜索 `C05`。同一位置的 JSON 可用于自动比对。输入文件不会被重写，原有报告也不会被覆盖。

| 证据 | DS-002 教学件 |
|---|---|
| 特性 | C05，从右端面量至槽右壁 |
| 尺寸界线起点 | 该张 1∶1 图中的 (240, 180)、(275, 180)，单位 mm |
| 换算 | 沿尺寸线量取 35，尺寸比例因子为 1 |
| 实体文字模板 | `<>±0.05`，尖括号代表自动量取值 |
| 显示块 | `35±0.05` |
| 检验 | 槽宽 C06 另查。宽度正确仍不能保证槽位置正确 |

示例中，六段外径、轴向站点和通孔确定 13 项尺寸。其余 7 项所用符号按编号和文字对照，包含基准标识。内孔圆柱度旁的 A 是单独的基准标识。此处不把它当成圆柱度的引用基准。

## 查普通 DXF

调用 `review(path, output)` 可列出模型空间顶层实体、图层状态、中心线与剖切线候选、填充、文字、TOLERANCE 原始内容和尺寸证据。没有独立清单时会提示无法判断漏项。可用第三个关键字参数 `projection=Path("requirements.json")` 提供自己核定的要求。

```json
{
  "requirements": {
    "GROOVE": {
      "handle": "36",
      "nominal": 35,
      "template": "<>±0.05",
      "display": ["35±0.05"],
      "points": [[240,180],[275,180]]
    }
  }
}
```

- `handle` 为该版本 DXF 的实际十六进制句柄，须从自己的报告中选取。项目生成的投影用 `annotation_handles` 和 GBMECH 扩展数据关联特性，不要求其他 DXF 写入该扩展数据。
- `nominal` 为沿尺寸方向量取并应用正 DIMLFAC 后的目标名义值。先统一单位和图纸比例。`points` 按定义点原顺序给出二维坐标。`template` 为原始文字模板，`display` 为关联显示块中按实体顺序读取的文字。后三项可省略，省略后不检查相应差异。
- 图形一致性比较采用 0.000001 图形单位的数值阈值。项目投影的可见轮廓按纸面坐标保留 5 位小数，逐条比对位置和重复次数。二者均仅用于检查数据是否发生变化，不能替代图样公差或实物判定。
- `issues` 记录证据间的差异，`warnings` 记录固定文字、比例、缺失显示块、未覆盖范围等提示。`release` 恒为 `false`。引用文件必须来自同一版图样，重新编号或重新生成图块可能导致句柄失配。

## 如何验收

```sh
python -m unittest discover -s tests -p test_dxf_review.py -v
```

[错例测试](https://github.com/TKSBG/GB-Mechanical-Skills/blob/main/tests/test_dxf_review.py)只更改临时副本。删去 C05、单改显示块、移动单个定义点、保持读数同时平移两个定义点、缺少中心线、删掉投影边和误改符号值都应触发不同的核对提示。

仅检查模型空间顶层和尺寸的直接显示块。中心线与剖面线数量依赖图层或线型命名。复杂格式、折断尺寸、代理实体、嵌套块、图纸空间、视口裁切与符号引线指向须另核。坐标相同的外形可能属于不同功能面。最终请在实际打印图中逐项复读，不凭数量或零差异签发。

## English

Read standard DXF model space with `gbmech.dxf_review.review`. The optional projection or requirements JSON enables feature-specific comparisons. The HTML table filters by control ID, handle and text. Treat every mismatch as a review finding. The checker has no DWG writer, machine interface or production release function.
