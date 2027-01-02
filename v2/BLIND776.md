# 07.76 陌生工程图盲测封存协议

`blind776.py` 是本地离线核算工具。它只处理脱敏 JSON，不打开 UG、不提交任务、不接收图纸或 PRT 文件，也没有发布权限。当前仓库未提供真实盲测样本、答案或成绩。离线测试仅验证记账逻辑。

## 1. 在测试开始前分工

- 独立保管者准备从未给建模者看过的材料，审定类别、难度、完整尺寸和验收范围。使用全新批次目录，保留时间戳、协议版本、工具源码摘要、标准版包摘要与见证人身份。将这些原始记录独立保管。
- 建模者只能看到本题图纸及必要的原始件副本。不得查看答案、提前调试、选择性删除失败、按题号编写模板或在评分中更换类别。自动纠错仅使用模型自身的错误和可见图纸，不能调用答案。
- 独立见证者观察真实客户端调用，按实际发生顺序在外部追加保存历次请求、结果、耗时、重开与独立检查证据，逐件核对任务号、图纸、构建版本、输出字节和模型。不得根据项目自己提交的布尔值签发见证。

仅在可信 Windows 本地固定盘运行。目录应只允许受信人员写入，不能使用网盘、共享、符号链接、联接点或硬链接。输入文件为 UTF-8 无 BOM，单个最多 2 MiB。杜绝私人路径、账号、授权内容、客户名称、原图、模型、源码和任意日志文本。所有摘要均为文件实际字节的 SHA-256 小写十六进制，不要重新排版或转换行尾。禁止使用空文件摘要或单个字符重复的假摘要、任务号和盐值。答卷、答案与见证保留在受控本地，禁止上传公共仓库。

## 2. 固定编号和门槛

| 类别 | 编号（含两端） | 真实样本数 | 最终通过要求 |
|---|---|---:|---:|
| 基础机械 | basic01–basic10 | 10 | 10/10 |
| 复杂机械 | complex01–complex15 | 15 | 至少 14/15（≥90%） |
| CNC 竞赛 | cnc01–cnc10 | 10 | 至少 8/10 |
| 高级曲面 | surface01–surface10 | 10 | 至少 7/10 |
| 已有件修改 | edit01–edit05 | 5 | 至少 4/5 |

另设 `three_slot_disk`（三槽圆盘）与 `radial_rib_disk`（双面放射筋盘体），两项的 `group` 均为 `regression`。其他组填编号的英文前缀。三份清单的 `cases` 都必须有完整 52 个键。两件回归分别通过正式 MCP 重建，记录真实版本、来源摘要、任务号、PRT、重开检查和每次耗时。复用历史完成件、只读取旧结果或仅运行开发脚本不构成回归。回归结果在报告的 `regressions` 下，任何一项都不能代替陌生样本、补分或改变门槛。双版本对照须另开独立记录，已曝光的图纸不能重复算作新的陌生题。

## 3. 封存、锁卷、评分

以下示例均是格式片段，尖括号为说明占位，无法当作有效证据。命令在仓库根目录运行。替换目录和外部保管的摘要。不要从待评分目录自行计算并信任锚点。

### 封存

保管者先在建模者不可访问的位置制作 `answers.json`。顶层仅有 `salt`（独立生成的 32 个随机字节的小写十六进制）和 `cases`。每题必填三个字段。

- `volume_mm3` 给出正数闭区间 `[下限, 上限]`。
- `dimensions` 给出 1–512 个闭区间，键为 `d001_mm`、`d002_deg` 等三个十进制数字加单位的编码。独立检查表必须预先固定编码对应的基准、位置、量具、容差、单位及测量方法。长度、深度、孔径等统一毫米，角度统一度。不得以估算值充当准确标注。
- `checks` 给出不重复的必检项名称，至少包括 `solid`、`editable`、`three_views` 和 `features`。高级曲面必须有 `surface_deviation`，已有件修改必须有 `original_preserved`。按图纸增加 `section`、`threads`、`continuity`、`design_intent`、`tolerances`、`holes`、`rounds`、`draft`。每项的检查方法、合格条件和定量阈值应在外部清单中预先封存，尤其是曲面偏差、连续性和剖面要求。

建模者的空批次目录中只放 `inventory.json`。哈希按原始材料字节计算。多文件题使用保管者统一规范且有序的材料清单，包含各输入的字节摘要。已有件修改要绑定原始 PRT 摘要；回归要绑定指定旧图纸。另由独立审查者归并同一零件的裁剪、换版、重绘和变体，给同一设计族相同的规范化摘要。工具拒绝全批次重复的图纸或设计族摘要。

~~~json
{
  "answers_sha256": "<外部保管的完整答案文件摘要>",
  "cases": {
    "basic01": {"group":"basic","drawing_sha256":"<材料摘要>","family_sha256":"<设计族摘要>"},
    "three_slot_disk": {"group":"regression","drawing_sha256":"<三槽图摘要>","family_sha256":"<设计族摘要>"},
    "radial_rib_disk": {"group":"regression","drawing_sha256":"<放射筋图摘要>","family_sha256":"<设计族摘要>"}
  }
}
~~~

~~~powershell
$dir = 'D:\BlindRun\batch01'
& .\v2\.venv\Scripts\python.exe -I -S -B .\v2\blind776.py seal $dir
~~~

独占新建 `sealed.json`。**开始答题前**将输出的 `seal` 交给独立保管者在批次目录之外保存和加时戳。保管者始终不发放答案，直至锁卷与独立取证完成。

### 记录并锁卷

`attempts.json` 顶层仅有 `seal` 和 `cases`。以下片段演示某一题的失败记录。所有题都要按原顺序保留全部尝试，已失败的题也必须记录。

~~~json
{
  "drawing_sha256": "<与清单一致>",
  "attempts": [{
    "mode":"initial", "engine":"NXOpen", "build":"<实际版本>",
    "task_id":"<32位小写十六进制>", "receipt_sha256":"<真实回执摘要>",
    "elapsed_ms":1234, "state":"failed", "reason":"geometry"
  }]
}
~~~

- 每题 1–3 次，第一条为 `initial`，后续只能为同一构建的 `automatic`。仅允许 `1872.1500` 和 `2612.1700`。毫秒耗时为 1–86400000 的整数，按每次从接收题目或纠错开始到独立检查结束计时，不得只报 NX 运行耗时。
- `failed`、`blocked`、`uncertain` 要填写原因编码。允许 `interpretation`、`ambiguous`、`unsupported`、`planning`、`license`、`runner`、`geometry`、`reopen`、`timeout`、`verification`。仅 `uncertain` 使用且必须使用 `unknown_state`。阻塞、状态不明、超时或已经合格之后都不得重提。无法取得真实任务号或回执时，保留原始失败记录并标记整批证据不全，不得编造任务号。
- `completed` 仅代表任务完成。删除 `reason` 字段，增加 `artifact_sha256`、`reopen_sha256`、`inspection_sha256`、`artifact_integrity`（必须为 `matched`）、`reopened`（必须为 true）、`volume_mm3`（重开实测正值）、`dimensions`（编码映射到实际数字）及 `checks`（名称映射到布尔值）。检查项不能填预期值。每一个任务号和证据摘要在该批次须唯一。已测尺寸的绝对值及区间端点均不得超过 1e17。
- 合格须全部尺寸和体积在范围内、所有必检项有证据且通过。任何额外失败项也会导致失败。缺测尺寸计错，未完成尝试按该题全部尺寸未命中计。外部审查者须逐题核实原始回执、PRT 摘要、真实重开、实体完整性、原生可编辑性、三视图与图纸及其他必检项。已有件修改对比操作前后的原件摘要并确认仅修改副本。

~~~powershell
$seal = '<保管者提供的 seal>'
& .\v2\.venv\Scripts\python.exe -I -S -B .\v2\blind776.py lock $dir --seal $seal
~~~

独占新建 `locked.json`。将输出的 `lock` 独立保存并加时戳。锁卷前目录内出现 `answers.json` 会拒绝。锁卷后任何字节变化都会造成摘要不一致。协议不允许通过删除锁文件重新封存。

### 见证与评分

独立见证者复核外部逐次日志、真实 MCP 和 UG 证据、时序与封存摘要，再制作 `witness.json`。顶层精确字段为 `lock`、`basis`（固定 `independent_real_ug_mcp`）、`all_attempts_observed`（必须为 true）、`custody_sha256`（保管与时序记录摘要）、`audit_sha256`（独立验收记录摘要）。最后两个摘要必须不同且有可复核原件。通过独立渠道提供见证文件摘要。保管者核对无误后，才将原封不动的答案文件交给独立评分者，在受控评分目录执行。

~~~powershell
$lock = '<外部保管的 lock>'
$witness = '<见证者独立提供的见证文件摘要>'
& .\v2\.venv\Scripts\python.exe -I -S -B .\v2\blind776.py score $dir --seal $seal --lock $lock --witness $witness
~~~

工具在读答案前重查封存、答卷和见证。退出码 2 表示记录拒绝，0 仅表示命令处理成功。报告的 `groups` 按各组最终合格件数与整数百分比判定，`blind` 汇总 50 题。首次成功率按第一次通过数除以样本数，纠错后成功率按最后一次通过数除以样本数。`recovered` 表示纠错新增通过件数。尺寸准确率按全部应测尺寸加权。每题逐次列出已命中尺寸数、应测尺寸数、失败原因和耗时，保留首次耗时与含纠错总耗时。

## 4. 独立见证流水与正式评分

正式验收需要额外使用 `blind_reference776.py`。上面的基础核算命令只复算登记表，不能替代此项。独立见证者应在真实调用发生时记录事实，禁止由建模者的答卷反推或补造证据。所有原始证据留在独立保管者的本地私有目录。该目录与批次目录必须分离，不能互相嵌套。

**出题前**，独立保管者先准备 `references.json`，字段见 `blind_reference776.py --help`。公开题单已封存、尚无任何作答时运行下列命令。将返回的 `reference` 和 `seal` 在外部保存并加时戳。

~~~powershell
$private = 'D:\Witness\batch01'
& .\v2\.venv\Scripts\python.exe -I -S -B .\v2\blind_reference776.py seal $dir $private --seal $seal
~~~

**锁卷前**，见证者按真实发生的先后次序形成私有 `audit.json`。顶层仅含 `protocol`（固定 `nxak.observation776/1`）、`seal`、`reference`、`events`。将文件原始字节的 SHA-256 独立保存并加时戳，作为评分参数 `--audit`。不可从评分目录自行推定摘要。

- `events` 覆盖全部 52 题的每次尝试，可交错记录不同题。每项必含全局序号 `sequence`、题号 `case`、题内序号 `attempt`、`drawing_sha256`、`mode`、`task_id`、`engine`、`build`、`state`、`elapsed_ms`、`receipt_sha256`。两种序号均从整数 1 连续递增。
- 未完成项另含 `reason`。完成项另含 `artifact_sha256`、`reopen_sha256` 和 `inspection_sha256`。流水不含测量数值，后者由独立检查文件提供。任何失败和纠错均单独保留。
- 每项保存独立采集的结果对象 `receipt-<task_id>.json`，至少核对 `task_id` 和 `state`。完成项还核对 `artifact_sha256` 和 `artifact_integrity`（须为 `matched`）。缺少真实回执时本批证据不全。
- 原生回执原样保存。后台若原样返回 `unknown` 或 `interrupted`，只允许在流水和答卷中记作 `uncertain`，原因填 `unknown_state`，禁止重提。此类原生回执如含 `retry_allowed`，须为布尔值 false。其他状态须与答卷一致，不得把排队或运行中的任务记作终态。
- 原生回执若另含 `case`、`drawing_sha256`、`build`、`engine`，须与本次记录一致。完成项如含 `reopened`，只接受布尔值 true。如含 `volume_mm3` 或 `reopened_mm3`，每个值都须为正数且与独立重开体积一致。仅为消除数值舍入差异，两数之差不得超过 0.000001 mm³ 和两数较大值的十亿分之一中的较大者。此容差不能扩大答案的合格区间。
- 私有证据目录只放本批文件，顶层最多 1,024 项。`receipt-`、`model-`、`reopen-`、`inspection-` 是保留前缀，封存参考资料前不得出现。评分时逐项核对，文件名大小写须与约定一致。发现无对应尝试的回执、未完成任务的额外成品或其他未登记证据时暂停评分，原样保全并交见证者复核，禁止删除失败记录。
- 全部 52 题含两项回归的成品摘要均不得复用任何题的原始件、参考 STEP、图像或图纸摘要。文件摘要不同仍需独立检查几何、编辑历史和原件保护情况。
- 每个完成项还需保留 `model-<task_id>.prt`、`reopen-<task_id>.json` 和 `inspection-<task_id>.json`，对应上述三个摘要。PRT 限 512 MiB，仅读取字节计算摘要，不载入 NX。所有文件直接放在私有目录中，任务号使用完整的 32 位小写十六进制值。
- 重开和检查文件共同字段为 `case`、`drawing_sha256`、`task_id`、`build` 和 `artifact_sha256`。重开文件另含 `reopened`（须为 true）和实测 `volume_mm3`。检查文件另含 `reopen_sha256`、`dimensions`、`checks`。两者字段必须完全匹配，不额外添加其他键。原始 NX 记录另行保管。凡实测缺项，按此前评分规则扣分，不得补填推算值。

**锁卷后**，在私有目录生成 `reference_witness.json`，精确字段为 `seal`、`reference`、`lock`、`audit_sha256`、`custody_sha256`（实际保管记录摘要）和 `references_verified`（须为 true）。公开 `witness.json` 中的 `custody_sha256` 必须改用这份私有见证文件自身的字节摘要。两份见证的 `audit_sha256` 均须与锁卷前的独立摘要一致。保管者核对后按上节要求交接答案，评分者使用分别保存的外部摘要。

~~~powershell
$reference = '<封存参考资料时得到的摘要>'
$audit = '<锁卷前外部保存的流水摘要>'
& .\v2\.venv\Scripts\python.exe -I -S -B .\v2\blind_reference776.py score $dir $private --seal $seal --reference $reference --lock $lock --witness $witness --audit $audit
~~~

任何已登记证据的缺失、篡改、错序、次数或测量内容不一致都会在读取答案前拒绝。输出 `attempts_cross_checked` 为核对的尝试总数，包括回归与所有失败，不计为成功件数。

## 5. 可信边界

独立工具核对证据字节和记录一致性。它不能证明采集者身份、时戳真实性、未曝光或几何实测的真实性，也不能发现从未登记在任一方记录中的尝试。独立见证者仍须现场确认正式 MCP 调用、原件保护、NX 重开及几何检查。工具不验证数字签名，不读取原图或答案以外的几何参考模型，不执行任何外部文件。报告始终标记 `provenance_verified_by_tool=false` 和 `release_authorized=false`。缺少独立封存与真实验收，不得据此发布。
