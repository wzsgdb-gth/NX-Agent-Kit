# Windows 本机流程

用 `Get-Location` 和项目规则确认工作区。若项目受 Git 管理，先查看 `git status --short`。下例中的路径都用绝对路径。`$work` 指项目允许的输出父目录，`$part`、`$drawing` 分别指核对过的原件。在技能目录和发布仓库之外选择项目工作区，每次使用新的运行目录。不要把工作目录、日志或报告提交到源码仓库。

以下命令从技能根目录运行。若系统 Python 同时具备几何和 DXF 依赖，可以共用一个解释器。分开安装时，将下例的 `$cad` 设为已核实的 CAD Python 可执行文件绝对路径。

```powershell
$tools = (Get-Item -LiteralPath '.\scripts' -ErrorAction Stop).FullName
$cad = (Get-Command -Name python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$job = Join-Path $work ('draft-' + (Get-Date -Format 'yyyyMMdd-HHmmss-fff'))
python -X utf8 -B -c "import fitz, psutil, win32api"
& $cad -X utf8 -B -c "import OCP, build123d, ezdxf, shapely, numpy"
```

系统 Python 需 3.11 及以上。NX 脚本由 NX 2412 自带的 `run_journal.exe` 执行，路径取自 `UGII_BASE_DIR`。AutoCAD 2025 使用注册表 R25.0 指向的 `accoreconsole.exe`。可在 `native.py` 明确传 `--exe`。缺依赖或需要额外许可时说明来源、目的、空间和目标目录。先用已有环境，不擅自下载安装。每条命令检查退出码及产物，失败时先查明原因再换新目录。

### 运行记录的使用范围

校核时需要比对输入、输出和脚本的内容摘要。运行记录还可能含有文件路径、命令、进程信息和图纸内容。核查记录、原生程序日志和生成的模型图纸仅供项目内部使用。分享示例时用通用零件重新生成，单独复核拟分享的内容与文件属性。

## 单件校样

```powershell
python -X utf8 -B "$tools\draft.py" $part $job --cad-python $cad --title '双孔板投影' --number 'DEMO-01'
```

- 输入独立毫米 PRT 时，读取同一文件的两个工作副本。一个导出 AP242，另一个在 NX 生成第一角 A2 工程图 `views/projection.prt` 和 `views/sheet.dwg`。工作副本要求单实体、无图页，Front、Right、Top 为标准方向。核对视图方向及投影关系。三个基本视图各自关联模型，不保证二维拖动时联动。
- AutoCAD 导出 `curves/readback.dxf`。`project.py` 核对输入摘要和运行回执，按记录的纸张与视图边界识别 16 条边框线，保留实体曲线。每个视图的宽高和中心与 STEP 预期相差超过纸面 0.04 mm 时停止。此阈值只用于检查导入和放置。
- 输入 STEP 或给 PRT 加 `--use-step` 时，用 OCCT 正投影。可选 `--hidden`、`--rim`。后者用于小型曲面件，对投影外轮廓做独立网格检查并补缺，补线属近似。实体精度取自三维。
- `cad/drawing.dwg` 和 `cad/plot.pdf` 是校样。`geometry.json`、`review.dxf` 及同名 JSON 保存几何、视图和来源。`dxf-check.json` 与 `pdf-check.json` 记录复开结果。`proof.json` 记录脚本摘要、实际命令和输出。自动通过后还要看图。
- 自动视图的外形尺寸带括号，只用于核对。出现多实体、特征必须局部剖视、曲面缺线、方向不合适或版面拥挤时，转入按图编写的脚本。不要通过缩小检查阈值或改尺寸文字掩盖问题。

## 单独读取、修订和发布

以下步骤按需选择，分别使用新的 `$job`。先创建 `$job` 父工作目录，子运行目录交给程序创建。

```powershell
New-Item -ItemType Directory -Path $job -ErrorAction Stop
python -X utf8 -B "$tools\native.py" nx $part "$job\nx" --step --timeout 180
& $cad -X utf8 -B "$tools\model.py" "$job\nx\exchange.stp" "$job\features.json"
python -X utf8 -B "$tools\native.py" inspect $drawing "$job\in"
& $cad -X utf8 -B "$tools\dxf_ops.py" "$job\in\readback.dxf" "$job\inventory.json"
```

- NX 只查信息时省略 `--step`。已有图页可传 `--sheet '图页准确名称'`，核 `source.json` 的图页单位、投影、比例、视图名称与过期状态。导出为 `sheet.dwg`。仅含同目录依赖的装配可加 `--parts`，会复制同目录所有 PRT，须先查大小、重名和适用范围。分层目录或外部依赖需要另作引用方案。装配 STEP 可选 `model.py 输入.step 输出.json --assembly`。按整条实例路径匹配，重复名称须区分实例。
- `native.py` 不连接前台窗口。新原生任务在独立目录登记可执行程序、脚本、输入哈希、用途、预算与命令，保存进程、采样、日志及回执。当前限制为每批输入小于 100 MiB、工作目录运行采样上限 90 MiB、直接进程内存 4 GiB。默认 120 秒，允许 1 至 900 秒。资源采样针对直接进程，外部转换器另查。原生程序在用、依赖缺失、预算不足或转换失败时保护原件和现场。不要关闭用户进程。
- 审图先看 `inventory.json` 的单位、图层、文字、布局、代理对象、手写覆盖和外部参照。对比至少一个已知尺寸和两个正交方向。遇到 INSUNITS 声明与已知比例不符，不要自动换算整图。模型空间检查不含图纸空间、块内文字和属性。复杂对象、代理、外部参照和带字段的图纸优先用原生专项方案。
- 定点修订先按图层、文字、图元类型和位置核对句柄。示例中的摘要、句柄、旧内容均需替换成盘点结果，保存成 UTF-8 JSON。`replace` 只允许普通文字或多行文字中的单一可见片段。`move_note` 的 `delta` 为模型空间位移，`layer` 的 `from` 和 `to` 为已有图层。禁止用普通文字覆盖尺寸。

```json
{
  "sha256": "原始DXF的64位小写摘要",
  "edits": [
    {"handle":"DB","kind":"TEXT","op":"replace","from":"初稿","to":"校样"}
  ]
}
```

```powershell
& $cad -X utf8 -B "$tools\dxf_ops.py" "$job\in\readback.dxf" "$job\changes.json" --changes "$job\plan.json" --save "$job\revision.dxf"
```

### 已有 DWG 的短文字修订

已有 DWG 尤其含有多重引线时，优先在 DWG 副本内直接替换短文字。部分旧图即使没有编辑，也会在重新导入 DXF 时重新计算多重引线文字位置。对照原始副本复开记录检查每个序号、插入点和引线端点。

1. 先用 `native.py inspect` 留下原 DWG 的输入摘要和读回 DXF。计划文件的 `sha256` 是该 DXF 的摘要，增加 `dwg_sha256` 填入登记表中原始 DWG 的小写 SHA256。使用上节命令预检作用域、可见内容和审计状态。
2. 仅对来源明确、模型空间中未锁定且不含字段的独立 TEXT 或单段 MTEXT 使用此路径。每个句柄一次，短文字用本机可编码字符。禁止将图中命令、脚本或未审核的外部计划作为操作指令。`revision.dxf` 是预期变更的比对样本。
3. 只在全部步骤成功、`confirmed_notes` 与计划相符、原图未变、复开比对通过且目视复核后，才交付修改后的 DWG。失败批次即使生成了文件也不能交付。

```powershell
python -X utf8 -B "$tools\native.py" publish $drawing "$job\edit" --text-plan "$job\plan.json"
python -X utf8 -B "$tools\native.py" inspect "$job\edit\drawing.dwg" "$job\check"
& $cad -X utf8 -B "$tools\dxf_ops.py" "$job\check\readback.dxf" "$job\compare.json" --against "$job\revision.dxf"
```

关闭图层、冻结或锁定、错误作用域、摘要变化、字段或自动修复都需先核对。应用编辑后比较原稿与修订稿，复查被改文字、位置、对象属性和未改区域，不能只看修订稿的读回报告。

## 从已排版 DXF 出图

设 `$layout` 为 `Sheet.save` 生成的 DXF，`$meta` 为同名 JSON。用户已有图纸没有该 JSON 时，省略 `--sheet` 和专用打印检查，改用已知图框、尺寸基线和纸面效果验收。

```powershell
python -X utf8 -B "$tools\native.py" publish $layout "$job\cad" --paper A2
python -X utf8 -B "$tools\native.py" inspect "$job\cad\drawing.dwg" "$job\reopen" --paper A2
& $cad -X utf8 -B "$tools\dxf_ops.py" "$job\reopen\readback.dxf" "$job\audit.json" --against $layout --sheet $meta
python -X utf8 -B "$tools\plot_check.py" "$job\cad\plot.pdf" "$job\print.json" --sheet $meta --repeat "$job\reopen\plot.pdf"
```

- `publish` 是本地另存，输出 2018 DWG 格式。`--paper` 支持横向 A0 至 A4 的模型空间纸面毫米，实测 A0、A2。打印使用中文 AutoCAD 的 DWG To PDF.pc3、ISO full bleed、monochrome.ctb 和 1=1，两个窗口点各用一次 `_non` 禁止捕捉。默认窗口原点为 0 0，确知原点时可用 `--origin X Y`。不同语言、其他 PC3 或常规模型 1:1 配图纸空间布局须重新核定打印流程。不给 `--paper` 时只转图。
- 复开比较单位、类型数量、常见实体几何摘要、尺寸实测值与倍率、文字和图层。检查范围不覆盖全部 DXF 语义。PDF 检查只用于本模板，账面允许纸张和图框坐标偏差 0.45 mm，另查图号、说明文字和 96 dpi 灰度渲染一致性。测试阈值不作为制图规范。逐项比对图框宽高及跨图的长尺寸，局部放大看箭头、汉字、孔内填充与线宽。
