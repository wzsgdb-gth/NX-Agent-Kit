# 07.30 本机 Agent 适配前台预览与后台建模

在 Windows 解压包的 v2 目录运行，使用外部 Python 3.12。命令只需标准库。报告含本机路径，保留在本机。只信任已核对来源的发行物、本地 NX 安装、编译器和操作者独占的缓存。

## 绑定预览桥构建

将本次 `agent_local.py preview` 准备报告保留为 `$ready`。核对 DLL 并在目标 NX 授权，通过同一报告的心跳核验后，按 [预览步骤](MODEL.md) 在准备和执行时都传入 `--preview-key $ready.build_key`。核对计划中的 PID、序号、尺寸和构建标识。构建标识不能替代 DLL 文件核对或会话授权。执行结果不明时停止并查记录，禁止重放。完成后释放预览授权。

## 一条命令准备任务

本机 Agent 只需选择通道。前台要求已有运行中的 NX，后台独立选择有执行器的安装。多会话加 --pid，多安装可用 --root 限定或用 --fingerprint 指定之前核对的安装指纹。任务含路径和参数，报告仅保存在本机。

### 多版本会话选择

先运行 sessions。它两次核对安装清单和进程快照，不读模型、不连接桥、不编译。installations 包括未运行的安装。sessions 按进程号排列，只有与安装匹配的进程才提供参数。unmatched_processes 仅统计清单外的进程。可重复使用 --root 指定安装范围。

~~~powershell
$scan = python -I -S -B agent_local.py sessions | ConvertFrom-Json
if ($LASTEXITCODE -or $scan.status -ne 'enumerated') { throw 'Rescan NX sessions' }
$scan.sessions | ConvertTo-Json -Depth 6
if ($scan.sessions.Count -ne 1 -or $scan.unmatched_processes) { throw 'Choose the intended NX process explicitly' }
$targetArgs = @($scan.sessions[0].args)
~~~

多会话时按已确认的安装路径、版本及 PID 选定一行，取该行的 args。不要默认选第一行。若安装位置非标准，使用 sessions --root 指定绝对路径，返回参数会带上原范围。将数组逐项传给前台准备和心跳命令。--started 为字符串形式的 UTC ticks，须同时给出 PID 和安装指纹。即使进程号被复用，启动时刻不匹配也会在读取登记和创建缓存前停止。重启 NX 后重新扫描。

仅给 --fingerprint 时，若该安装只有一个运行进程，可在其他版本同时运行时选定它。同一安装多开仍需 PID。没有选择条件时要求全机仅一个 NX 进程。指纹只标识安装，不代表实机验收或许可。版本文本来自安装清单，启动路径以 sessions 中各行的 installation.executable 为准。

### 双目录实时桥

07.25 的前台入口从同一进程快照取得 PID、启动时间和实际 ugraf.exe 路径。只接受选定安装内 NXBIN 或 UGII 下的程序。两者同时存在时，按进程路径构建只读桥与预览桥。路径进入绑定和构建标识，两个入口各自缓存。旧版准备结果需要重新扫描，勿直接复用旧构建编号。

两种桥需要同一 managed 目录中的 NXOpen.dll 和 NXOpen.Utilities.dll，预览另需 NXOpen.UF.dll。先检查实际入口旁的 managed。三项文件全部不存在时才可使用另一目录中的完整依赖。只要同侧有部分文件却不满足本次构建，立即停止。工具不会跨目录拼接依赖或修改 NX 安装。

建议使用 agent_local.py 自动准备。单独使用 preview_ready.py 复查已有前台候选时，传 --executable 指定原准备报告中的 installation.executable，另传相同的根目录、缓存目录、构建编号、DLL 摘要和 PID。静态扫描没有进程上下文，两入口同时存在时以 NXBIN 为默认，不能代替实际会话选择。

### 前台

在可信包的 v2 目录运行，沿用上一步的 $targetArgs。预览时把 readonly 改成 preview。

~~~powershell
$channel = 'readonly'
$ready = python -I -S -B agent_local.py $channel @targetArgs | ConvertFrom-Json
if ($LASTEXITCODE -or $ready.status -ne 'prepared') { throw $ready.next_action }
$ready.installation
$ready.process
$ready.artifact
~~~

首次在 %LOCALAPPDATA% 下创建 NXAK-Local，也可用 --store 指定专用缓存根，父目录须已存在。自动核对安装、进程和登记，检查完成标记，复用或新建独立候选，再做被动诊断。编译中断或缓存损坏会保留原件，下次运行在其他位置恢复。使用独立候选时，store 是本次实际目录，original_store 是统一入口的缓存根。

- prepared 表示本次没有目标登记，候选已通过文件核对。仅在确认空闲、干净的测试会话后用 Ctrl+U 加载 artifact.dll，并在 NX 中确认授权。保留本次 $ready，加载后不要覆盖它。
- registered 表示发现已有登记，可能来自其他通道。本次未编译、未连桥，也不返回 DLL。不要再次加载，使用先前保留的准备结果检查目标。
- rejected 或非零退出时检查 next_action。禁止自动切换通道、重载或重放任务。

若确认已授权，用原始准备结果发起双心跳。使用自定义 --store 时沿用原缓存根。多会话等限定参数也须沿用。

~~~powershell
$hb = python -I -S -B agent_local.py $channel @targetArgs --store $ready.original_store --heartbeat --binding $ready.binding --sha256 $ready.artifact.dll_sha256 | ConvertFrom-Json
if ($LASTEXITCODE -or $hb.status -ne ($channel + '_verified')) { throw 'Check original grant' }
$hb.status
~~~

心跳模式不创建缓存或编译。仅在登记唯一、两次状态一致且构建匹配时返回 readonly_verified 或 preview_verified。这个过程不授予写入权限，也不释放桥。其他细节见下方实时桥诊断。

### 只读核验并释放

如果只想核验一次并结束本次只读授权，在 NX 同意后使用下面的命令。它可替代上述单独的心跳命令。保留 prepared 阶段的 $ready 和 $targetArgs，不能用其他进程或其他构建的报告。不要对仍需继续使用的授权执行此命令。

~~~powershell
if ($ready.channel -ne 'readonly' -or $ready.status -ne 'prepared') { throw 'Check original preparation' }
$receipt = python -I -S -B agent_local.py readonly @targetArgs --store $ready.original_store --verify-and-release --binding $ready.binding --sha256 $ready.artifact.dll_sha256 | ConvertFrom-Json
if ($LASTEXITCODE -or $receipt.status -ne 'readonly_released') { throw 'Inspect grant manually. Do not replay.' }
$receipt.observation
~~~

只接受唯一匹配的只读登记。先复核会话、候选摘要和两次心跳，再核对两次读取的工作件标识、单位、实体和特征数。没有工作件时计数为 null，不记作零实体。登记和构建仍匹配时只发一次释放请求。成功要求端点移除、原登记不再可用、同一进程未出现其他登记，且会话和缓存复核一致。回执不含工作件标识或登记凭据。释放不会退出 NX 或卸载 DLL。

--heartbeat 仍保留授权。--verify-and-release 不能与 --heartbeat 合用。失败时检查 next_action，尤其是 inspect_release_outcome_do_not_replay 表示最终状态需人工核实，禁止自动重试或重复加载。

### 预览核验并释放

07.28 在预览心跳成功时返回 grant_binding，绑定本次登记、会话及 DLL 摘要。保留开始预览前的 $hb、$ready 和 $targetArgs。不要用新授权的心跳覆盖原报告。仅在确定没有待处理请求、工作件仍是该桥创建的空测试件时执行。

下例适用于刚授权、未提交过操作的预览桥。完成预览后，应将 $next 改为最后一份已确认 rolled_back 回执中的 dispatch.receipt.seq 加一。若操作结果不明，先检查历史及现场，禁止猜测序号或重放。

~~~powershell
if ($ready.channel -ne 'preview' -or $ready.status -ne 'prepared' -or $hb.status -ne 'preview_verified' -or !$hb.grant_binding -or $hb.binding -ne $ready.binding) { throw 'Check original preview heartbeat' }
$next = 0
$receipt = python -I -S -B agent_local.py preview @targetArgs --store $ready.original_store --verify-and-release --binding $ready.binding --sha256 $ready.artifact.dll_sha256 --grant-binding $hb.grant_binding --expected-sequence $next | ConvertFrom-Json
if ($LASTEXITCODE -or $receipt.status -ne 'preview_released') { throw 'Inspect grant manually. Do not replay.' }
$receipt.observation
~~~

释放时核对唯一登记和两次空件状态，只发一次请求。先等原登记消失，再通过新连接确认原登记失效，最后复查进程、缓存和空登记。失败后禁止自动重发。此操作不会关闭测试件、保存文件或退出 NX。

### 后台执行器选择

07.30 在每个选定安装根目录内优先选择 NXBIN/run_journal.exe。仅当文件或目录确实不存在时选择 UGII/run_journal.exe。两处都缺失、路径异常或执行失败时停止，禁止改用另一安装或重发任务。发现文件仅表示有候选，不能证明许可、内置 Python 或建模接口可用。

agent_local.py background 返回 runner 绝对路径。核对所选安装、执行器、计划和新输出目录后再单独批准。自研建模入口将执行器相对路径和文件摘要绑定到审批，在单件、批次和重开测量时复查。更新安装或更换执行器后需要重新准备。旧包生成的后台审批记录请保留原包复核。UGII 目录支持已通过模拟测试，实际适用性仍需在对应版本验证。

### 后台

~~~powershell
$out = Join-Path $HOME ('nxak-' + [guid]::NewGuid().ToString('N'))
$job = python -I -S -B agent_local.py background --source ..\tools\preview2\mixed.json --output $out | ConvertFrom-Json
if ($LASTEXITCODE -or $job.status -ne 'prepared') { throw $job.next_action }
$job.artifact.plan | ConvertTo-Json -Depth 10
$job.runner
$job.estimates_mm3
~~~

输出目录必须尚不存在。入口复核源文件、目标安装、请求、输出和审批摘要，estimates_mm3 是按计划顺序排列的理论体积。不会启动 NX、创建零件或登记审批。核对后如需执行，按 [MODEL.md](MODEL.md) 另行提交同一源文件、安装、输出目录与 artifact.approval。该命令不接受 --approve。

以下分步入口保留，便于逐项排查环境。

## 按任务自动匹配安装

在可信包的 v2 目录执行。只读桥用 readonly，预览桥用 preview，后台建模用 background。首次扫描不编译。返回 selected 后核对安装版本和路径，再传 binding 进行准备。它只绑定通道、安装、进程身份及编译输入，不能授权执行。

未指定条件时前台按全局唯一的运行中 NX 匹配。可在两步中使用相同的 --fingerprint 限定安装，仍有多个匹配会话时加 --pid 指定同一进程。缓存放在 NX 和发行包之外的个人本机目录。

~~~powershell
$channel = 'readonly'
$store = Join-Path $env:LOCALAPPDATA 'NXAK-Local'
if (!(Test-Path -LiteralPath $store)) { New-Item -ItemType Directory -Path $store | Out-Null }
$route = python -I -S -B adapt_local.py $channel | ConvertFrom-Json
if ($LASTEXITCODE -or !$route.binding) { throw 'Check NX session' }
$route
$ready = python -I -S -B adapt_local.py $channel --binding $route.binding --store $store | ConvertFrom-Json
if ($LASTEXITCODE -or !$ready.artifact.dll) { throw 'Review cache and rescan' }
$ready.artifact
~~~

created 为 false 表示已核对并复用候选。只读桥后续用 [bridge_check.py review](BRIDGE_CHECK.md) 核对，--out 为 $store 下的 ro- 加 $route.build_key。预览桥按下文第三步核对，使用 $route.installation.root、$route.build_key、$ready.artifact.dll_sha256 和同一缓存。两种桥都不会自动加载、连接或申请权限。手工加载前应再次核对 PID 和启动时间。安装、程序集、编译输入或目标会话变化时重新扫描。若准备中断或缓存损坏，按下方步骤保留原目录并恢复。

后台独立匹配唯一有 run_journal.exe 的安装。多个执行器时两步都传 --fingerprint 指定下方清单中的完整指纹。前台进程不决定后台目标。将 $output 设为已有本地父目录下尚不存在的绝对路径。

~~~powershell
$route = python -I -S -B adapt_local.py background | ConvertFrom-Json
if ($LASTEXITCODE -or !$route.binding) { throw 'Select a runner' }
$job = python -I -S -B adapt_local.py background --binding $route.binding --source ..\tools\preview2\mixed.json --output $output | ConvertFrom-Json
if ($LASTEXITCODE -or !$job.artifact.approval) { throw 'Review plan and prior jobs' }
$job.artifact | ConvertTo-Json -Depth 10
~~~

后台仅生成待核对的执行请求，未启动 NX 或创建输出。需要执行时按 [MODEL.md](MODEL.md) 核对计划、目标和审批摘要。此入口没有执行参数。所有通道都可重复传 --root 指定扫描范围，失败退出 2，禁止按版本号、时间或其他通道自动回退。

## 桥缓存恢复

仅适用于前台 readonly 和 preview。原缓存目录必须是现有、可信、本机个人目录，放在 NX 和发行包之外。使用本次扫描的 $route.binding 及原始缓存根目录。若原先使用 --pid、--root 或 --fingerprint，恢复和诊断时沿用相同限定。安装或目标会话变化时先重新扫描。

~~~powershell
$originalStore = $store
$repairArgs = @($channel,'--store',$originalStore,'--binding',$route.binding)
if ($ready -and $ready.artifact.dll_sha256) {
    $repairArgs += @('--sha256',$ready.artifact.dll_sha256)
}
$fixed = python -I -S -B bridge_repair.py @repairArgs | ConvertFrom-Json
if ($LASTEXITCODE -or $fixed.status -ne 'prepared') { throw $fixed.next_action }
$ready = $fixed
$store = $fixed.store
~~~

若编译中断且没有原摘要，省略 --sha256。只有摘要与原件完全匹配才复用原件。否则按固定编号检查同一安装及构建的恢复目录，复核完成标记、编译输入和 DLL。没有可用副本时只在一个全新目录编译一次，不改动原件。新摘要需重新核对。created 为 false 表示已复用。后续诊断使用返回的 store，再次恢复始终使用 original_store，不把恢复目录当作缓存根。

已有目标登记、登记无法分类、进程变化、同库并发恢复或缓存路径异常时停止。恢复失败的目录原样保留，不自动清理。每种通道、构建前缀最多八个目录，耗尽时返回 review_full_cache，检查原记录后另选干净目录。空文件 .nxak-bridge.lock 在进程退出后保留，锁由操作系统释放。该锁只协调恢复命令。恢复不连接、加载或重启 NX，也不重新提交模型。缓存标记用于一致性核对，不能鉴别不可信来源。

## 实时桥诊断

沿用上面的前台 $channel、$route、$ready 和 $store。多会话时把原来的 --pid 参数也传给诊断入口。扫描曾限制 --root 或 --fingerprint 时也沿用。禁止用后台任务的 binding。

~~~powershell
$opts = @($channel,'--store',$store,'--binding',$route.binding,'--sha256',$ready.artifact.dll_sha256)
$diagnosis = python -I -S -B bridge_doctor.py @opts | ConvertFrom-Json
$diagnosis
~~~

默认只核对本机安装、进程、缓存、DLL 摘要和登记文件。前后两次检查一致才输出结果。不会编译、加载 DLL、联系端点或修改授权。输出含本机路径，勿公开。

| 状态 | 含义与处理 |
|---|---|
| no_registration | 未找到目标登记，无法推断 DLL 是否仍在内存中，也不能判断过期、拒绝或撤销。仅在确定是空闲、干净的测试会话时，按对应桥的说明核对后加载，并由操作者决定是否授权。 |
| registered | 有唯一登记，勿重复加载。确认 NX 已授权后再显式检查心跳。 |
| unverified | 按 next_action 检查原安装及进程、缓存或登记。过期、旧构建、通道错误、登记歧义、状态变化均不得自动重载或重试。 |
| readonly_verified / preview_verified | 本次双读状态一致，目标进程和构建标识匹配。授权仍可能随后结束，操作须另行核对。 |

~~~powershell
python -I -S -B bridge_doctor.py @opts --heartbeat
~~~

仅 --heartbeat 且唯一登记时请求两次 nx_status。主动模式仅两类 verified 返回 0，其余返回 2。被动模式无登记或唯一登记返回 0。登记项超过 32 个或任一旧格式、损坏、无法分类即停。检查不返回端点凭据，不触发写入或释放。

自动编译的预览桥在状态回复中附带编译输入摘要。旧版或手工编译缺少该摘要，不能通过新心跳检查。只读桥核对原构建编号。磁盘 DLL 单独核对 SHA-256。相同编译输入可产生不同的预览 DLL，心跳不证明内存与磁盘逐字节相同。只使用可信本地安装和候选库。

## 第一步，分别核对两条通道

~~~powershell
$plan = python -I -S -B machine_plan.py | ConvertFrom-Json
$plan.installations | ConvertTo-Json -Depth 5
~~~

自动识别本机安装，连续两次检查一致后输出。可重复加 --root 指定绝对路径。当 selection 为 ambiguous 时，确认目标后仅传该安装的 --root 重新扫描。missing 或 rejected 时先检查安装路径。扫描不启动 NX，不读许可证内容，不验证实际许可或写入权限。

- 后台 runner_present 表示找到了 run_journal.exe。用[后台验收](BACKGROUND_READY.md)复核已有任务或进行隔离实测。按 [建模入口](MODEL.md)先离线 plan，再对指定安装和新输出目录核对 create 的执行请求。预览桥不可用时仍能检查后台条件。
- 前台 inputs_identified 表示可核对编译输入。inputs_unavailable 时检查 Windows .NET Framework x64 编译器、NXBIN/managed 或 UGII/managed 中的 NXOpen、NXOpen.Utilities 和 NXOpen.UF 程序集，以及发行包完整性。只读查询另见[只读桥](BRIDGE_CHECK.md)。

## 第二步，按当前安装生成或复用预览 DLL

~~~powershell
if ($plan.selection -ne 'unique') { throw 'Select one installation' }
$nx = $plan.selected_root
$key = $plan.installations[0].preview.build_key
if (!$key) { throw 'Check preview inputs' }
$store = Join-Path $env:LOCALAPPDATA 'NXAK-Preview'
if (!(Test-Path -LiteralPath $store)) { New-Item -ItemType Directory -Path $store | Out-Null }
$opts = @('--root',$nx,'--store',$store,'--build-key',$key)
$built = python -I -S -B preview_ready.py prepare @opts | ConvertFrom-Json
if ($LASTEXITCODE -or $built.status -ne 'candidate_matches') { throw 'Check build and cache' }
$built
~~~

首次创建以 build_key 命名的目录，后续仅复用核对通过的文件。相同内容的发行包可换位置。NX 安装指纹、程序集、编译器、编译参数或受检源码变化后重新扫描，使用新键，保留旧候选。缓存损坏或中断时先检查，再选择新的空缓存目录。文件摘要用于检测变化，不能证明来源。

## 第三步，核对目标进程

~~~powershell
python -I -S -B preview_ready.py review @opts --sha256 $built.dll_sha256
~~~

多个匹配进程另加 --pid 指定。review 复核 DLL、安装指纹、进程路径、PID 与启动时间，仅查看本机桥登记信息，不发起心跳。check_existing_bridge 时先核对已有授权，不重复加载。start_matching_nx_then_review 时先启动对应 NX，再复核。

仅在返回 load_in_idle_test_session_and_confirm 且已确认当前为空闲测试会话时，通过 Ctrl+U 加载返回的 NxakPreview079.dll。以前已加载其他版本的会话应先保存工作并另开干净测试会话。NX 弹窗由操作者确认。此桥仅支持法兰和固定阶梯轴预览，操作后自动回滚。按 [MODEL.md](MODEL.md) 单独核对请求和执行结果。命令不会自动加载 DLL、保存零件、切换通道或重试。
