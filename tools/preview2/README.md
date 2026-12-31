# NXAK 06 · 按安装目录验收双引擎

在解压目录用 Python 3.12 和已有本机独立记录目录操作。仓库下从 tools/preview2 运行。扫描无写入，不传 --root 可自动发现，多个目录可重复指定 --root。验收需显式指定一套可信安装，并允许创建测试件。

~~~powershell
$store = "D:\NXAK-Core-Lab-01\matrix06"
python -I -S -B matrix.py scan --store $store
python -I -S -B matrix.py test --store $store --root "D:\Program Files\Siemens\NX1872" --allow-test
python -I -S -B matrix.py scan --store $store
~~~

test 在记录目录创建唯一 job 子目录，保留四孔法兰 model.prt、原请求和回执。后台重开复核后，另起隔离宿主编译运行预览桥，比较几何并检查自动撤销和退出。每次 test 新建样件。异常时检查 job 和进程，不自动重试。后台先失败时不运行宿主。

只有同一 job 和模型摘要的两项通过才显示 isolated_pair_verified。安装目录、版本、所检查运行文件或包代码变化会改变记录键。记录含时间，只代表历史测试，不保证当前许可可用。摘要用于检测意外损坏，无法防止本机用户重写。未测的 interactive 指真实 NX 窗口，保持 unknown。扫描不会授予任何权限，原有 dispatch 授权流程独立。没有读取或修改许可文件。

# NXAK 03.7 · 法兰逐孔核对

前台预览在自动撤销前采集圆柱面，后台建模在独立进程重开副本时采集。可用原始单件计划复核已保存的可信毫米法兰，包含此前版本生成的 PRT。只在临时副本上测量。仅支持底面在 Z=0、中心在原点、轴线沿 Z、无倒角的单实体标准法兰。

~~~powershell
$root = "D:\Program Files\Siemens\NX1872"
py -3.12 -I -S -B check_part.py flange.json --root $root --part "D:\Samples\model.prt"
~~~

成功为 verified（退出码 0）。holes 按计划从 +X 起逆时针给出实际孔中心、孔径和分布圆直径。逐项核对外圆、中心孔、周孔的位置、直径、Z 范围和分布圆直径，采用 0.001 mm 的模型比对阈值。测量基于 NX 圆柱面和包围范围，不能用于判定加工公差或任意复杂零件的形状一致性。参数不合法或无法读取返回 rejected（2），实测不匹配返回 mismatch（3）。measured.cylinders 按 NX 返回的顺序列出 X、Y、直径、Z 下限、Z 上限和方向（内壁 −1，外壁 +1）。

本版使用新编译的 NxakPreview037.dll。旧预览桥缺少逐孔数据，调度前会拒绝。旧批次回执请用对应版本的 audit 核对，或逐件提供原计划与 PRT 用本版重新测量。不要把旧回执视为已完成逐孔复核。可保留原 03.6 目录回退。

# NXAK 03.6 · 前后台统一调度

在完整包解压目录用外部 Python 3.12 运行。Agent 根据用户需要选择 preview（新测试件上临时预览并撤销）或 create（在全新目录生成单件或批量 PRT）。意图不明时先询问用户。预览需要已授权的 03.7 受限桥。生成文件需要可用的后台执行器和建模许可。调度器不切换通道，不自动重放。

先查看方案，不带 --approve 的命令不写模型。下例使用自动发现。多安装时可在两次调用都指定 --root 和可信的 NX 安装绝对路径。前台多会话时需用 front.py list 核对 PID，用 --profile 明确选择。自动选择要求唯一可用的预览会话。

~~~powershell
$out = "D:\NXAK-Core-Lab-01\dispatch-example"
$p = py -3.12 -I -S -B dispatch.py create flange.json --output $out | ConvertFrom-Json
$p | ConvertTo-Json -Depth 5
~~~

核对 prepared、安装位置、输出、毫米参数和顺序，确认已有本次写入许可后执行下方命令。批量创建将两次调用的输入都替换为 flanges.json，使用新目录。前台则将两次命令中的 create 改为 preview，去掉 --output 及其值。前台授权与释放见下文。

~~~powershell
py -3.12 -I -S -B dispatch.py create flange.json --output $out --approve $p.fingerprint
~~~

fingerprint 用于比较两次计划是否相同，不能代替用户许可。它包含原始请求、任务类型、目标、关键运行文件摘要及前台会话状态或后台父目录标识。变更后重新核对，不沿用旧批准。prepared 只表示预检成功，不代表已取得 NX 建模许可。

完成时前台返回 rolled_back，后台返回 verified，完整执行回执在 receipt。拒绝退出码 2，结果不明退出码 3，批次停止退出码 4。任何中断先检查原工作件、原目录和回执。不要在另一通道重复执行。旧单件、批量和预览入口仍可单独使用。可切回独立的 03.5 目录。

# NXAK 03.5 · 前台法兰预览与自动撤销

本地可信目录解压后，使用外部 Python 3.12、Windows .NET Framework 编译器和目标机 NX。以下示例限已实测的 NX 1872.1500。先离线检查，再编译预览专用 DLL。指定空的新目录。

~~~powershell
$root = "D:\Program Files\Siemens\NX1872"
py -3.12 -I -S -B prepare.py foreground flange.json
.\v2\p9\build.ps1 -PreviewOnly -Root $root -OutDir "D:\NXAK-Core-Lab-01\my-preview-bridge"
~~~

在空闲 NX 测试会话用 Ctrl+U 或“文件 → 执行 → NX Open”加载新编译的 NxakPreview037.dll。核对 NXAK 03.7 Preview 提示，本人同意后会创建新的未保存毫米测试件，授权 15 分钟，最多 150 次预览。期间不要切换、保存或编辑该件。重复加载同一 DLL 可提前撤销授权。原 P9 通用写入桥和只读桥均不能用作本版预览桥。

~~~powershell
py -3.12 -I -S -B front.py list --root $root
$session = "替换为本次授权对应的 profile"
py -3.12 -I -S -B front.py preview flange.json --root $root --profile $session --allow-preview
py -3.12 -I -S -B front.py release --root $root --profile $session
py -3.12 -I -S -B front.py list --root $root
~~~

按 PID 和本次授权明确选择会话。preview 仅允许样例固定法兰单步预览。DLL 在 NX 主线程创建实体，检查尺寸、面数及体积，再撤销并复核快照。预览可能快到屏幕未刷新。rolled_back（退出码 0）表示几何已测量、撤销和后置状态通过，空白测试件仍打开。没有保留成品或保存功能。release 只释放授权。

rejected（退出码 2）表示未发起预览。uncertain（退出码 3）表示提交或回滚未完整确认，保留 operation_id 和 seq，人工检查测试件与本机回执。不要自动重放、切换通道或跨工作件撤销。换件发生在建模后时，原测试件可能留有实体，桥会锁定。授权到期不替代结果核验。独立验证脚本 verify_front.py 只用于自建 NXOpen 测试进程，不代替交互会话授权。

前后台入口均保留，可单独切回 03.4 解压目录。切回前先释放预览授权。

# NXAK 03.4 · 后台批量法兰

在可信的解压目录使用外部 Python 3.12。样例 flanges.json 包含四孔、六孔和八孔法兰。每批 1 至 12 件，文件为不带 BOM 的 UTF-8 JSON，最多 16384 字节。每项都是 [原始单件计划](PLAN.md)，request_id 在批内唯一。首次运行先离线预检。

~~~powershell
$p = py -3.12 -I -S -B batch.py preview flanges.json | ConvertFrom-Json
$p.items | ConvertTo-Json -Depth 5
$p.batch_sha256
~~~

确认毫米参数、顺序、可信安装与个人输出目录后再执行。下例沿用预览结果，--approve 表示调用者明确允许执行该摘要对应的整批内容，不能用摘要代替用户授权。父目录必须存在，批次目录必须全新。会在独立进程逐件占用 NX 许可，生成 model.prt 并重开副本测量。

~~~powershell
$out = "D:\NXAK-Core-Lab-01\my-first-batch"
py -3.12 -I -S -B batch.py run flanges.json --root "D:\Program Files\Siemens\NX1872" --output $out --approve $p.batch_sha256
py -3.12 -I -S -B batch.py audit $out
~~~

- 预检失败或摘要不符返回 rejected（退出码 2）。整批校验通过才建目录。输出按 01、02 等编号隔离，每件有 request.json 和完成时的 receipt.json。批次保留 batch.json、start.json、逐件开始与验证记录、最终 batch-receipt.json。
- 如需停止，在批次目录新建名为 STOP 的空文件（无扩展名）。当前件继续完成，下一件开始前返回 stopped（退出码 4）。最后一件已开始时会继续完成整批核验。
- 遇到写入或复测异常停止，返回 uncertain（退出码 3）。缺少最终回执也应按结果未知处理。保留现场，检查已运行的各件，不自动重试或更换目录重放。相同目录无法重复执行，不同目录之间不按请求编号去重。
- 整批 verified（退出码 0）要求每件均通过，并在最后重新核对所有文件。audit 仅读取完整批次的请求、回执及 PRT 摘要，不打开 NX，也不恢复任务。它检查本地一致性，无法证明文件来源或替代重新测量。

停用本版本时直接切回 03.3 的独立解压目录即可。

# NXAK 03.3 · 后台新建并复测法兰

将完整包解压至可信的本地目录，使用外部 Python 3.12。在下方命令中指定可信的 NX 安装目录和个人控制的本地输出位置。输出目录的父目录必须存在，最后一级必须是新目录。一次建模和一次复测依次使用 NX 许可。仅在 NX 1872.1500 实机验证。

~~~powershell
py -3.12 -I -S -B prepare.py background flange.json
py -3.12 -I -S -B build.py flange.json --root "D:\Program Files\Siemens\NX1872" --output "D:\NXAK-Core-Lab-01\my-first-flange" --allow-write
~~~

也可将输入换成 flange_inch.json，使用新的输出目录。输入始终为[原始计划](PLAN.md)，预检回执不可执行。--allow-write 仅表示调用者允许本次创建新目录和零件。Agent 须先获得用户写入许可。此开关不提供用户身份验证。缺少许可、计划无效、目录已存在时返回 rejected，退出码 2。读取计划失败退出码 1。

新目录保留 request.json、程序副本、runner.log、model.prt、保存记录 saved.json 和最终回执 receipt.json。仅对 verified（退出码 0）使用成品。后台重新校验原请求，在空会话建立单个毫米实体，用独立 NX 进程重开副本，核对源摘要、绝对包围盒（0.001 mm）、面数和体积（与理论值相差不超过 0.1%，与保存前相差不超过百万分之一）。

若返回 uncertain（退出码 3）、进程中断或缺少最终回执，先保留目录并核查现场，禁止自动重试或改走前台。相同目录不能复用，换目录不会按请求编号去重。日志可能含本机路径，请勿随包发布。原 03.2 可单独保留使用。

# NXAK 03.2 · 前后台指令预检

查看 [法兰计划用法](PLAN.md)。以下为独立保留的测量与诊断入口。

# NXAK 03 · UG/NX 单件测量

在可信的解压目录中使用 Windows 外部 Python 3.12，先运行 diagnose.py 检查目标。命令行显示中文摘要，给 measure.py 加 --json 可供 Agent 读取。两个入口均统计单个零件中的全部实体，忽略片体。装配件不支持。units 表示原件单位，bounds_mm 为绝对坐标系的最小 XYZ 和最大 XYZ，size_mm 为三个方向的跨度，均换算成毫米。空件或无实体返回 null，多个实体取整体范围。UF AskBoundingBox 给出轴向包围范围，复杂几何可能偏大，不作公差检验、最小旋转包围盒或体积依据。

## 后台测量

仅在确认可信 NX 安装、可信本地单件和可占用许可后执行。指定两个本机绝对路径。只打开临时副本，禁止加载装配组件，执行前后复核源文件和副本。每次启动一个独立 NX 进程，失败或超时停止检查，不自动重试。部分 NX 的 Python 枚举缺少 None，工具通过同一安装的 NXOpen.dll 提取映射并对照内置 Python 其他成员，无法确认时停止。

~~~powershell
py -3.12 -I -S -B measure.py --json background --root "D:\Siemens\NX1872" --part "D:\Samples\part.prt"
~~~

## 前台测量

~~~powershell
py -3.12 -I -S -B bridge_probe.py build --measure --root "D:\Siemens\NX1872"
py -3.12 -I -S -B bridge_probe.py verify --dll "替换为输出的绝对路径\NxakMeasure.dll" --root "D:\Siemens\NX1872"
~~~

candidate_matches 后在目标 NX 空闲测试会话 Ctrl+U 加载对应的 NxakMeasure.dll 并确认 15 分钟只读测量授权。不要同时开启两份授权。基础版 NxakReadOnly.dll 不提供测量。测量版需同目录 NXOpen.UF.dll，授权范围包括期间切换的工作件。测量时保持工作件与显示件一致且不编辑。仅选择唯一匹配会话，检查三次响应的零件标识。测量版在读取零件计数时一并计算包围盒，最多 256 个体（含片体），循环预算约 500 ms，超限或数据不一致拒绝返回尺寸。退出码 2 表示需检查，不应改用另一执行通道重试。

~~~powershell
py -3.12 -I -S -B measure.py --json foreground
~~~

本版修改了桥源码，02.4 候选可能需要重新核对。可继续使用原包与原 DLL 回退。2026-12-30 实测 NX1872.1500 独立进程加载测量版和临时空白件，验证毫米、英寸与多实体合并。后台副本核对 13 个样件，原件摘要一致。交互式加载和其他 NX 版本另行验收。下文保留历版诊断命令。

# NXAK 02.4 · 本机适配经验库

适用于 Windows 和外部 Python 3.12，解压后在包根目录运行。首次使用见下文 02.2。每台电脑独立存储。经验库只帮助找回匹配的诊断配置、查看最近一次成功的能力和时间。它不会启动建模或恢复授权。

~~~powershell
py -3.12 -I -S -B experience.py find
py -3.12 -I -S -B experience.py observe
py -3.12 -I -S -B experience.py recall
~~~

- find 按实际安装重新计算配置摘要。多版本可加 --root 指定安装根目录。prepare_profile 表示需创建候选。review_candidate 表示已有匹配配置，核对后可用 local_profile.py activate 加输出的 revision 显式启用。reuse_selection 表示已选中。不自动切换目标。
- observe 仅记录本次实测通过的项目。前台须有当前授权并读取工作件单位与实体数。默认不启动后台 NX。只有在明确允许占用许可后，才可追加 --background-root 和已选中的绝对安装根目录，启动一次空会话并再次核对安装与前台状态。后台失败返回 1，不自动重试。
- recall 不写文件，不启动后台 NX。它重新核对当前配置并查询前台。只以 live_part_read_verified 表示本次前台读取。history.background 只表示过去一次空会话可用，不能证明当前许可或建模能力。checked_at 为 UTC Unix 秒。recorded 只列本轮新增或更新的项目。
- 经验记录保存在配置目录下 experience 子目录。配置和诊断输出包含本机路径，经验文件仅含版本摘要、时间、内置 Python 版本及校验信息。不要上传本机诊断输出。配置文件变化按 02.3 处理，附加引用、XML 或诊断实现变化返回 changed，需重新实测。损坏的记录停止使用，保留原件核对。
- 默认使用用户配置目录。独立试验时在每个工具的子命令前加入相同的 --store 路径。回退到 02.3 不需要迁移该目录，旧版不会使用经验记录。运行 py -3.12 -I -S -B test_experience.py 可执行模拟回归。

# NXAK 02.3 · 本机诊断与配置恢复

在解压目录使用外部 Python 3.12。首次使用先按下文 02.2 创建并选择诊断目标。要直接查看前后台中文建议，可运行 py -3.12 -I -S -B diagnose.py。默认不会启动 NX 或改变任何配置。

## 配置恢复

~~~powershell
py -3.12 -I -S -B repair.py plan
~~~

- healthy 仅表示安装文件与选择记录一致。查看 live_part_read_verified 和 instructions 判断当前桥、授权、工作件读数及后台状态。缺少授权不触发配置切换。
- rollback 表示当前安装不再匹配，上一目标通过复核。核对 source 和 destination，可能跨 NX 版本。
- rebuild 表示重新生成同一路径下的只读诊断配置。保留旧配置，不修改 DLL 或 NX 安装。
- manual 表示需要检查选择记录、文件或安装，工具不会删除占用标记或猜测目标。

确认计划中的目标后执行 py -3.12 -I -S -B repair.py apply 计划中的token。token 仅用于核对计划内容，不是授权凭证。执行时加锁并复核当前、目标和安装信息；已不匹配时拒绝切换。完成后运行 py -3.12 -I -S -B local_profile.py current 核对。使用实验配置目录时，两个工具都要在子命令前指定同一个 --store 路径。配置回退不能撤销建模操作。

## 中断任务只读核对

~~~powershell
py -3.12 -I -S -B repair.py job 原后台任务编号
py -3.12 -I -S -B repair.py p9 原会话编号 原序号 --request-id 原请求编号
~~~

只使用本机已有记录，不联系 NX，不清理文件，不自动补交或重放。后台 completion_reported 表示发现完成记录，需再用完整 V2 的 nx_background_result 核验成品并重开测量。超时或找不到任务不能证明没有执行。前台 changed 或 rollback_uncertain 需核对原工作件，禁止跨件撤销。诊断正常退出 0，需人工核对返回 1，输入错误或计划过期返回 2。保留 02.2 包可独立使用旧命令。

# NXAK 02.2 · 为本机 Agent 选择只读诊断目标

解压到可信的本地目录。在包根目录运行以下命令，使用 Windows、外部 Python 3.12 和系统 PowerShell。无需安装 pip 依赖。先检查输出里的安装目录和版本，再选择目标。若自动发现有歧义，给 prepare 增加 --root 指定绝对安装根目录。

~~~powershell
$candidate = py -3.12 -I -S -B local_profile.py prepare | ConvertFrom-Json
$candidate.diagnostic
if ($LASTEXITCODE -eq 0 -and $candidate.revision) {
    py -3.12 -I -S -B local_profile.py activate $candidate.revision
}
py -3.12 -I -S -B local_profile.py current
~~~

- prepare 只生成候选。activate 复核后原子切换本工具的默认诊断目标。current 按该目标重新检查，切换或升级后不会沿用旧读数。
- 选错版本时，用 py -3.12 -I -S -B local_profile.py rollback 复核并恢复上一个匹配的目标。首次启用没有上一版。无效目标会被拒绝，现有选择不变。
- selected 表示选中诊断配置。live_part_read_verified 只在本次真实读取单位、实体数与工作件标识一致时为真。没有授权仍可检查安装。操作本身成功返回 0，失败返回 2。此工具不启动后台 NX，不加载 DLL，不写客户端配置，不授予写权限。
- 默认目录 ~/.nxak-v2/diagnostic-profiles，仅保存本机安装路径、文件摘要、协议版本及当前和前一选择。不保存工作件、授权、进程编号或许可信息。每条命令均可在子命令前加 --store 指定独立的可信本地目录。文件摘要用于变更检测，不证明发行者身份。
- installation_changed 时重新 prepare 并核对版本。store_busy 时先核查其他写入进程，不自动移除锁。不要传递本机目录与报告给其他用户。
- 用 py -3.12 -I -S -B test_local_profile.py 运行本机配置离线测试。跨版本回退目前为模拟验证。另在 NX 1872.1500 的独立进程用新版 DLL 分别验证空会话、毫米和英寸空件的重复只读请求以及退出清理。交互式加载仍需另验。

# NXAK 02.1 · 前后台综合诊断

在 Windows 解压包根目录使用外部 Python 3.12。无需安装 pip 依赖。运行下面第一行查看中文摘要，第二行供本机 Agent 读取。默认只读，不加载 DLL、不启动后台 NX、不改动配置。

~~~powershell
py -3.12 -I -S -B diagnose.py
py -3.12 -I -S -B diagnose.py --json
~~~

可给出 --root 指定安装根目录。自动选择有歧义时停止，明确指定另一套安装只检查该目录，不读取不匹配的前台会话。文档 documented 表示找到 XML 成员。只有 foreground 中对应字段为 verified 才表示读到了运行时结果。前台检查以两次心跳核对中间的实体计数和零件标识。旧桥缺少计数身份信息时仅报告 called_without_identity，不能推断单位或实体数。请在新 NX 会话按下文构建、核对并授权新版 DLL。没有授权记录时无法区分未加载、到期或撤销。

## 可选的独立后台验收

确认允许使用该安装且可以短时占用许可后再运行。仅使用可信的本机安装绝对路径。下面的目录是示例。

~~~powershell
py -3.12 -I -S -B diagnose.py --root "D:\Siemens\NX1872" --probe-background --json
~~~

该命令启动一次 run_journal.exe，执行固定的空会话检查，不打开或保存零件。session_only 表示本次空会话实测可用，未检查具体建模模块的授权。超时、异常或没有有效回执时人工核对进程与日志，不自动重跑。无论哪种模式，报告都不授予写入权限。默认退出码 0 表示生成报告，前后台状态分开看。可选后台验收还要求空会话成功，否则返回 2。

2026-12-30 NX 1872.1500 实测旧桥连接、独立 NX 进程调用新版 DLL 读取毫米及英寸空件、后台空会话及内置 Python 3.7.1。新版 DLL 在交互式 NX 的端到端复验待做。未验证其他 NX 版本。包内离线回归分别执行 py -3.12 -I -S -B test_bridge_probe.py 和 py -3.12 -I -S -B test_diagnose.py。回退保留 02 原包和对应 DLL，关闭授权后在新会话加载同版文件，不覆盖原件。

## 兼容 02 · 目标电脑 Agent 的实时桥适配

范围为本机 Windows x64、外部 Python 3.12、Windows PowerShell 5.1、.NET Framework 64 位编译器和兼容的 NXOpen .NET 程序集。无需 pip、MCP SDK、旧桥或 V1。仅对信任的本地源码和 NX 安装操作。发布包不包含 Siemens 程序集、许可证或会话文件。

## 在解压目录运行

1. 先运行只读检查。已有匹配授权时复用该连接。无进程时提示启动目标 NX。多进程或目标不一致时停止。自定义路径可追加 --root 指定绝对安装根目录。
2. 没有可用只读授权时，先核对已有本机构建。没有候选或依赖已变化才 build，使用新的本地目录，保存 DLL 和 build.json。若编译失败，读取本机 compile.log。不要把编译错误解释成许可证失效。
3. 用 verify 核对候选。它比较输入和 DLL 文件，不能验证文件发行者或证明运行中的 NX 已加载该 DLL。确认安装来源、版本和文件无误后，在空闲测试会话中由用户按 Ctrl+U 加载输出的 NxakReadOnly.dll，自愿确认 15 分钟只读。不要重复加载仍有效的桥，重复运行同一实例会撤销。更新 DLL 前关闭旧授权并重启 NX。
4. 再次 check。仅当 connected 为 true 时报告心跳通过。work_part 表示有无工作件。只验证响应、安装目录、协议、授权会话和进程匹配，不代表已验证工作件单位、其他 API 或许可证。不要上传本机报告和路径。

~~~powershell
py -3.12 -I -S -B bridge_probe.py check
py -3.12 -I -S -B bridge_probe.py build
py -3.12 -I -S -B bridge_probe.py verify --dll '替换为本次输出的 DLL 绝对路径'
py -3.12 -I -S -B bridge_probe.py check
~~~

没有 py 启动器时使用可信外部 Python 3.12 绝对路径。退出码 0 表示当前操作成功，2 表示需处理 next_action。仅 check 的 read_only_ready 表示已连通。若提示 check_read_only_grant，先核对用户是否已允许以及安装路径，不能区分未加载、已撤销和已到期。无法确认时不替用户授权。

## 升级和退回

核对项目包括安装路径、ugraf.exe 版本和内容、两个 NXOpen 引用、编译器和两份桥源码。发现同目录升级、跨版本切换或候选变化时，重新构建再验证。遇到多个程序集目录或不兼容的运行时，停止并记录该版本受阻。不能仅凭文件摘要认定其他版本可用。没有修改客户端、系统配置和 NX 安装。退回时在 NX 重复运行已加载的同一入口撤销，或等待授权到期，继续使用原版本。许可配置只由用户和授权管理员维护。

验证记录 2026-12-30。NX 1872.1500 本地编译、文件复核、用户确认和授权后的连续心跳通过。其他版本仍待实机验收。离线执行 py -3.12 -I -S -B test_bridge_probe.py 可检查候选选择、无会话、授权匹配及文件变化。另有完整仓库的 resident 回归测试。
