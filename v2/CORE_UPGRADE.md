# V2 独立安装与迁移验收

> 本页记录历史升级核对。旧目录采集脚本保留在 Beta 2，07.69.0 不运行 V1 代码。

## 当前边界

本流程在本地开发机并排安装 V2 源码包。安装仓库只管理 V2 候选，回退恢复上一个 V2 候选。原先 V1 的客户端、许可、文件和工作件保持原样。当前未提供一键替换 V1。核查日期 2026-12-30。

## 构建与独立检查

在受信任的 v2 源码目录执行。准备与源仓库分离的专用工作目录、外部 CPython 3.12 x64 和本机可信依赖。每次构建使用新的文件名。不要在安装仓库中创建虚拟环境。

~~~powershell
$lab = Join-Path $HOME 'nxak-candidate-lab'
New-Item -ItemType Directory -Force -Path $lab | Out-Null
$base = Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
& $base -I -m venv "$lab\runtime"
if ($LASTEXITCODE) { throw 'venv' }
$p = "$lab\runtime\Scripts\python.exe"
& $p -I -m pip install -r requirements.txt
if ($LASTEXITCODE) { throw 'dependencies' }
$build = Join-Path $lab ([guid]::NewGuid().ToString('N'))
$zip = "$build.zip"
$report = "$build.json"
$store = "$lab\store"
& $p -I -B package_v2.py build $zip
if ($LASTEXITCODE) { throw 'package' }
& $p -I -B core_gate.py $zip --report $report
if ($LASTEXITCODE) { throw 'offline gate' }
~~~

core_gate 先按固定发布清单校验压缩包和摘要，逐文件对照当前可信源码，再在临时目录运行依赖检查、直接导入扫描、全部角色注册检查、四个独立服务握手和离线测试。握手使用模拟安装，不加载 NX。符号链接权限和两项仓库外部扩展测试允许跳过，其他跳过应中止验收。仅在成功后新建报告，失败不覆盖旧报告。报告中的 offline_passed 仅代表离线检查。摘要用于内容一致性，不证明作者身份。动态加载、许可证、交互式授权和实机行为仍需独立审查。

## 安装与显式切换

~~~powershell
& $p -I -B core_versions.py --store $store install $zip
if ($LASTEXITCODE) { throw 'install' }
$id = (Get-Content $report -Raw | ConvertFrom-Json).package_sha256
& $p -I -B core_versions.py --store $store activate $id --report $report
if ($LASTEXITCODE) { throw 'activate' }
& $p -I -B core_versions.py --store $store status
~~~

独立测试客户端可将 command 设为上述外部解释器，args 依次为 -I、-B、可信管理目录中 core_launch.py 的绝对路径、--store、安装仓库绝对路径、--root、NX 安装根目录和服务名。服务名限 adapt、runtime、api、background。启动器复核文件后只在本进程加载选中版本。已运行的进程不会自动切换。后台建模及 NX 写入需单独授权，不要复制已有会话记录。

升级时重复构建、检查、安装和激活，保留旧环境和旧包。执行以下命令复核并切回上一候选。重载隔离客户端后重新检查服务。仓库只记录最近一次回退目标，首次激活没有上一版本。

~~~powershell
& $p -I -B core_versions.py --store $store rollback
if ($LASTEXITCODE) { throw 'rollback' }
~~~

## V1 迁移前检查

- 完整包使用已安装 MCP SDK 的 Python 对照原生角色注册。核心包加 --adapters-only 仅检查两个规划入口和 nx_measure。两种模式均不连接 NX，不执行旧工具。
- 输入 1 至 8 个 UTF-8 JSON 数组文件，每个最多 4 MiB、4096 项。支持纯名称数组或带 name/inputSchema、tool_id/input_schema 的记录。按输入顺序和文件 SHA-256 识别来源。多文件报告用 schema_conflicts 标出已知定义间的差异，missing_schema_in_any 指至少一处缺定义。优先确认实际使用的来源，禁止跨文件补全。
- same_fields_only 仅表示顶层名称与必填集合一致。另看 structure.equal、changed_fields、default_changes 和 root_changed。比较嵌套结构，忽略描述等注释，不解析外部引用，无法证明语义等价。
- next_step 给出每份清单的独立建议。缺定义先采集，缺同名入口保留旧工具，输入有变化先复核。结构相同仍需对照单位、结果、错误和授权。adapter 是独立入口，试算走 planners.py，测量只试已保存毫米件快照。所有报告均禁止自动切换。
- 为实际在用的旧操作建立逐项样件。先验证只读工具，再在副本中验证写入、撤销和异常恢复。发现不一致时沿用原入口。不要复制许可值、客户端密钥或用户模型。
- 现有桥和旧客户端未切换。发生结果不明的任务时按 [恢复说明](CORE_RECOVERY.md) 查询，禁止自动重写。完整上线条件见 [框架方案](CORE_PLAN.md)。

~~~powershell
& $p -I -B core_contract.py
& $p -I -B core_migration.py $catalog $devCatalog $namesOnly
& $p -I -S -B core_migration.py --adapters-only $catalog
~~~

## 按发布范围核对工具

依次指定内部工具目录、发布白名单、实际发布服务的 tools/list 完整结果。可以传 JSON 数组或 tools 对象。分页结果先收齐，禁止用历史基准填充旧服务未声明的参数。三个文件分别记录摘要，仍需自行核实其来源。核心包只运行第一条命令。

~~~powershell
& $p -I -S -B core_migration.py --release --scope-only $inventory $allowed $observed
& $p -I -B core_migration.py --release --verify-menus $inventory $allowed $observed
~~~

白名单有目录外名称、实列名称有增减、实列工具缺少输入声明时停止，退出码为 2。ready_for_review 只表示清单可供对照。完整包生成 roles，selected 为选取项，excluded 为该角色额外提供的项，only_args 可用于单独的试验进程。no_native_match 标记无同名原生入口的项。未提供 --verify-menus 时仅进行进程内注册检查。加此选项会在临时目录逐个启动原生角色，核对 stdio 实列名称及其与原生注册的输入结构，不调用 NX 工具。api 角色需要明确安装，此项自动验证不支持该角色。menus_verified 只证明受限菜单与预期一致，不证明 V1 调用兼容。

~~~powershell
& $p -I -B serve.py runtime --only nx_status
~~~

--only 可重复，重名或不属于该角色时拒绝启动。不传时保留该角色的默认完整菜单。该选项只限制工具入口，不代替工作件授权。未验证行为前保留 V1，禁止自动切换生产配置。

开发仓库可针对可信的 MVP-001.1 发布目录运行以下采集工具。它会以显式指定的旧版 Python 执行旧启动脚本，仅做初始化和工具枚举。请用可信路径并将输出存入新的本机文件，勿上传含默认值的原始声明。采集工具不随安装包分发。

~~~powershell
$data = & $p -I -B tools/preview7/verify_release_catalog.py --runtime $runtime --server-python $oldPython
if ($LASTEXITCODE) { throw 'V1 discovery failed' }
$file = [IO.File]::Open($observed, [IO.FileMode]::CreateNew)
try { $file.Write([Text.Encoding]::UTF8.GetBytes($data)) } finally { $file.Dispose() }
~~~

## 文件任务升级

07.35.1 的完整包对新建、打开、保存和关闭任务使用 file_binding。提交时记录操作、目标路径、是否存在。已有文件还记录卷和文件标识、大小、修改时间及 SHA-256。在 NX 弹窗前和确认后重新检查。不匹配则停止。核对期间仍须独占测试目录，检查不能锁定其他应用的写入。外部 Python 与 NX 内置 Python 使用同一 Windows 卷序列号低 32 位。

升级前先用原包处理待办。新版拒绝旧版未绑定的文件任务。若出现失败回执，先检查文件和 NX 当前状态，禁止根据失败回执自动重发。

- V1 的 nx_save_part 不带路径，V2 要求明确的测试件文件名，只允许匹配的工作件原位保存。
- V1 的 nx_close_part 默认先保存。迁移时先独立申请保存，确认回执和文件内容后再单独申请关闭。V2 只允许关闭唯一加载、未修改、已保存的独立测试件。旧请求中的 save=false 也不允许丢弃修改。无法确认修改状态时停止。
- nx_export_step 要求已保存且未修改的毫米工作件、新目标文件名和当前快照。使用所选安装自带的 AP214 定义（如有），显式关闭 FileSaveFlag。导出到临时文件后核对 STEP 分段、结束标记、重复采样的文件身份及内容，并检查源件未变，再发布到新路径。只检查交换文件结构与稳定性，几何仍需另行验证。

## 草图拉伸核验

07.36 完整包沿用 `serve.py sketch`。可按需只开放以下四个工具，调用时请保持同一个 MCP 会话。

1. `nx_create_sketch(plane="XY")` 返回本次会话的 sketch_id。
2. `nx_sketch_rectangle` 使用该 ID 和两个对角点，例如 corner1 为 {"x":13,"y":-4}，corner2 为 {"x":-7,"y":8}。需要通孔时另开放 `nx_sketch_circle`，在结束草图前添加。
3. `nx_finish_sketch` 冻结草图。单段长度至少 0.01 mm，圆周也必须在坐标限制内。
4. `nx_extrude` 使用该 ID、distance=5、start_offset=3、reverse=true。无孔时返回 expected_mm3=1200，Z 范围应为 -8 至 -3 mm。distance 是厚度，起点沿所选方向偏移。

前三步仅在内存准备，第四步生成 pending_manual_review。请在空白毫米测试件中按原流程复核，确认后才建模。Journal 按截面扣除圆孔后计算预计体积，测量实体并检查体积和 Z 上下界。体积相对容差 0.1%，绝对容差 1e-8 mm³，Z 容差 0.001 mm。超差会尝试撤销。通过检查仍不能证明每个孔的位置或直径都正确。

V1 的非 XY 平面、草图名称和对目标实体做布尔运算不在本次适配范围。请勿把待确认状态当成 NX 已生成实体。

## V1 正式版输入兼容入口

07.38 完整包提供独立的 `release_mcp.py`。它只暴露 MVP-001.1 的 13 个工具，保留 V2 的任务回执、草稿和确认流程。需要完整包的 MCP 依赖，不加载 V1 实现。请单独试用，避免和 V1 同名工具混用。

在完整包 v2 目录下运行。$p 为安装过依赖的 Python，$nx 为本机 UG 安装根目录，$observed 是前文采集的完整 tools/list 文件。

~~~powershell
& $p -I -B release_mcp.py --root $nx --check-inputs $observed
& $p -I -B release_mcp.py --root $nx --only nx_create_sketch --only nx_sketch_rectangle --only nx_finish_sketch --only nx_extrude
~~~

第一行只比较名称和输入结构，匹配返回 0，差异或格式错误返回 2。第二行是独立 stdio 服务的启动示例。省略 --only 列出全部 13 项。inputs_match 不证明返回结构、执行时机或旧客户端自动化兼容，cutover_allowed 保持 false。

| V1 工具 | V2 试用行为 |
|---|---|
| nx_status、nx_list_bodies、nx_check_body、nx_release | 需要已授权且与安装匹配的只读 Journal。检查按 mm³ 绝对误差。释放将结束 V2 只读监听，后续查询需要重新授权。 |
| nx_create_part、nx_open_part | 仅测试目录 .prt 简名，新建只接受 mm。 |
| nx_save_part、nx_close_part | 单独启动服务时指定 --part demo.prt。固定启动时文件状态，文件变化须重新绑定。关闭必须显式传 save=false，且工作件已保存、未修改。默认先保存再关闭的请求会被拒绝。 |
| nx_export_step | 单独启动时指定 --snapshot，值取自 V2 geometry 服务对目标工作件的 nx_measure 结果。与 --part 互斥。仅导出新 .step 或 .stp 文件，确认时复查。 |
| nx_create_sketch、nx_sketch_rectangle、nx_finish_sketch、nx_extrude | 同进程的未命名 XY 草稿，毫米制独立拉伸。拒绝其他平面、命名、减料及目标体。 |

文件、导出与拉伸仅生成 pending_manual_review。请在 NX 按原流程确认，并通过独立 files 服务的 nx_task_status 核对 task_id。未确认前不能把草稿 ID 或任务号当成 NX 实体 ID。不要自动重试写操作。--part 只绑定保存与关闭，限制可见工具请使用 --only。

## 文件会话和 WorkBuddy 试用

07.39 的三个独立 stdio 启动示例，均在 v2 目录执行。保留 V1 配置和已有任务。

~~~powershell
& $p -I -B release_mcp.py --root $nx --file-session
& $p -I -B workbuddy_api.py --root $nx
& $p -I -B workbuddy_runtime.py --root $nx --background --gui
~~~

--file-session 仅在当前服务进程内跟踪已确认的测试件。先核对上一项回执，再继续操作。打开或首次保存后可沿用回执绑定保存、关闭或导出 STEP。只在有测量依据时允许导出。关闭默认请求先保存再关闭，仍需人工确认。若 save_completed 为真而 close_verified 为假，请先在 NX 里核对工作件和磁盘文件，禁止自动重试。省略开关时仍采用上表的独立启动规则。

WorkBuddy 的 nx_api 使用 dev_environment 返回的 selected_id 查询本机文档。每个进程独立建索引，搜索最多 25 项，示例与排错提示仅使用 V2 资料。nx_runtime 默认关闭后台提交和窗口工具。--background 允许在已绑定的 NX 上提交长方体，使用 V2 任务号核对回执。completed 仅表明保存完成，须另行重开检查几何。--gui 需安装窗口依赖。取消打开对话框须在同一会话中先观察到唯一的前台目标，30 秒内复核并由本人确认。

两个 WorkBuddy 入口仅面向离线菜单。未迁移历史任务、用户记录或在线工具集。请勿将输入声明匹配作为替换客户端的依据。

## WorkBuddy 在线只读查询

07.40 在运行入口追加 --live 可启用动态只读菜单。单独试用时可以省略 --gui 和 --background。

~~~powershell
& $p -I -B workbuddy_runtime.py --root $nx --live
~~~

1. 在空闲的 NX 测试会话手动播放同一版本的 nxak2_journal.py。监听持续约 30 秒。刷新 MCP 工具列表或调用 nx_toolbox，核对 connected 和 work_part。nx_status 单独调用不会绑定新监听。
2. 有工作件时用 nx_list_bodies 列出前 50 项。nx_check_body 只接受最近一次列表的实体引用，要求当前显示的毫米工作件，最多 32 个实体。expected_volume 和 tolerance 以 mm³ 计。这里只核对几何读数，未检查特征健康状况。
3. 结束时调用 nx_release。它仅结束本次只读监听，不关闭 NX 或保存文件。无工作件时仍可释放。监听重启、切换工作件或断开后请重新刷新列表并重新选择实体。拒绝时不要沿用旧编号。

该入口不会加载 V1 桥。实体引用只在本次 MCP 会话中有效，不能当成 NX 标签或用于写入。启用在线菜单不会开启文件写入、建模或脚本执行。

## STEP 导入适配

07.40 保留通用 CreateStepImporter 路径。缺少该方法且本机提供 CreateStep214Importer 时，只接受已核对的 AP214 AUTOMOTIVE_DESIGN 版本标识和本机 STEP214UG/step214ug.def 设置文件。其他格式或缺少设置时停止。旧版路径会展平装配，仅用于空白毫米测试件上的实体导入。请勿用此流程保留装配层级或属性。导入会修改当前测试件，仍按原任务流程由本人确认。

核验时用独立后台进程重新导入刚导出的测试件，比较实体数、顶点、面积和体积。粗包围盒可能含转换余量，不能单靠它判定尺寸。

## WorkBuddy 草图与文件会话

07.41 提供独立的本地草图服务。在 v2 目录执行以下命令。与已有运行服务并排试用时，请将服务名称区分开。

~~~powershell
& $p -I -B workbuddy_sketch.py --root $nx
~~~

1. 用 nx_create_part 或 nx_open_part 绑定独立的毫米测试件。通过 task_journal.py 确认后核对回执。当前服务的文件会话不能跨进程沿用。
2. 用 nx_create_sketch 创建未命名 XY 草稿。把返回的 sketch_id 显式传入每一步。使用 sketch 参数的工具同样要求这个编号。草稿在内存中编辑，不返回 NX 原生曲线标签。
3. 例如用四条 nx_sketch_line 顺序连接 (0,0)、(20,0)、(20,12)、(0,12)、(0,0)，再用 nx_sketch_circle 在 (10,6) 添加直径 4 mm 的圆。nx_sketch_add_circle 接受半径。圆弧须显式补弦或两条半径才能闭合。nx_sketch_solve 只计算轮廓，不能验证原生约束自由度。
4. nx_finish_sketch 冻结轮廓后，用 nx_extrude 提交独立拉伸。示例厚度 5 mm，理论体积 1200 − 20π mm³。旋转使用 nx_revolve，仅允许合适的凸多边形和外侧或边界轴。两项均需已绑定的工作件与 NX 人工确认。禁止对结果不明的任务自动重试。
5. 确认成功后再保存、关闭和重开核对。未提交的草稿可以 discard_draft。不能用它撤销已经交给 NX 的操作。

## WorkBuddy 统一运行入口

07.42 允许在同一个 stdio 进程中组合只读查询、文件、草图和独立实体建模。使用包含完整依赖的外部 Python 启动完整包，在 v2 目录中运行。

~~~powershell
& $p -I -B workbuddy_runtime.py --root $nx --live --inspect --model
~~~

- --live 绑定同版只读 Journal，--inspect 增加特征、拓扑、装配结构和图纸等 13 项查询。刷新工具列表或 nx_toolbox 后，再通过 nx_list_bodies 获取当次引用。每个实体最多读取 80 条边，nx_edges 按实测长度降序排列。标有 partial 的列表不能代表全部对象。未打开图纸时视图列表为空，no_active_sheet 为真，无法据此修改图纸。
- --model 启用 07.41 的草图与文件会话，以及独立长方体、圆柱、圆锥、球、阶梯轴、圆管。仅支持 create 且无目标体。阶梯轴沿 X 轴从零开始，每段输入 d 和 len，圆管要求单位方向。带轮粗坯不能替代带轮毂与键槽的完整带轮，因此未在此入口提供。
- 请先用 nx_create_part 或 nx_open_part 提交测试件任务，结束监听后在 NX 播放 task_journal.py 确认，再用同一服务的 nx_task_status 查询返回的 task_id。确认成功后才能基于该文件提交建模。只读查询不会绑定写入目标。提交后旧的实体引用失效，回读需要重新开启 Journal 并列举实体。任务回执只限同一进程和建模会话。状态未知、未完成或失败时禁止重复写入，请先检查 NX 和回执。
- --background 和 --gui 仍需显式启用。仅使用示例命令时，离线有 32 项，连接到有工作件的测试会话时有 48 项。列出工具不证明对应许可证或编辑能力可用。使用 --only 缩小范围时请同时选择必要的查询、文件绑定与任务状态工具。旧入口和当前客户端不会被自动替换。

## 在线选体与编辑

07.43 提供两个可选开关。配合当前版本的 nxak2_journal.py 和 task_journal.py 使用。

~~~powershell
& $p -I -B workbuddy_runtime.py --root $nx --live --inspect --queries --model --edit
~~~

1. 用当前服务新建或打开独立毫米测试件。按原有流程在 NX 中播放 task_journal.py，核实任务完成。需要现有实体时先完成建模并查询回执。
2. 在 NX 播放只读 nxak2_journal.py，刷新工具菜单并调用 nx_list_bodies。--queries 增加边距、拓扑及可见表达式查询。长度单位为毫米，位置筛选按包围盒中心。表达式 list 和 eval 只读取 NX 提供的数值，不执行字符串，不支持修改表达式。缺少数值时不能用公式文本代替。
3. --edit 允许对该文件会话的实体提出编辑请求。孔中心使用 XY 毫米坐标。普通孔按 V1 从绝对 Z 高度 start_offset 沿正 Z 切削，柱形与锥形沉孔从实体顶部向下。圆角与倒角必须先用 nx_list_edges 列出边，并提供明确的零基索引。每次只提交一个任务。
4. 请求进入 pending_manual_review 后调用 nx_release，等待监听结束，核对任务、工作件和参数再播放 task_journal.py。最后用 nx_task_status 查询结果。若工作件、进程、几何或边已变化，请停下核对，不要沿用旧引用。当前服务不能将任意打开的用户件当成测试件。

只读试用可以去掉 --model 和 --edit。已列出的工具仍受实际形状和 NX 接口限制。边距只支持同一实体的两条不同边，拓扑筛选尚不支持曲面种类和方向。

## 多实体选择与合并

在 WorkBuddy 统一入口启用 `--live --inspect` 后，按需增加以下选项。

- 加入 `--queries` 后，用 `nx_list_bodies` 返回的临时整数 `tag` 查询两个实体的最小距离或面干涉。面干涉不能确认完全包含，也不计算重叠体积。请勿将其用于判定装配无碰撞。
- 加入 `--model --edit` 后，用列表里的字符串 `id` 指定目标和工具体。`nx_boolean` 支持两实体并、减、交。`nx_unite` 接受 1 至 15 个不同的工具体，多工具合并只生成一条待审任务。请在同一文件会话中复核并执行，成功后工具体会被消耗。多工具模式要求存在体积重叠，仅接触的组合可能被撤销。
- 重新列出实体后请丢弃旧引用。切换工作件、重连或几何变化后请重新选择。不要传入 NX 原生 Tag。

这些入口仅覆盖当前毫米工作件内的实体。输入声明与 V1 匹配不代表所有返回字段与操作语义都已兼容。

## 文件、镜像和阵列

WorkBuddy 统一入口在 `--model` 模式下支持 `nx_new_part` 和 `nx_save`。前者使用简单文件名，默认 `nx_mcp_v2.prt`，仅新建毫米测试件。后者只能保存同一进程确认过的同名工作件，不提供另存为。文件已存在时，需显式指定 `overwrite=true`，并且文件内容与绑定时一致。每次写入仍须在 NX 审阅，收到完成回执后再继续。

再启用 `--live --inspect --edit` 后，使用最新 `nx_list_bodies` 返回的字符串 `id` 调用以下工具。

- `nx_mirror` 以 XY、XZ 或 YZ 平面镜像，偏移量沿法向，单位为毫米。
- `nx_linear_pattern` 沿 X、Y 或 Z 方向阵列，间距至少为 0.01 mm。
- `nx_circular_pattern` 需明确三维中心、轴和角度，支持 0.01 至 360 度。

阵列数量包含源实体，当前允许 2 至 32，执行后总数不得超过 32。生成独立实体，不建立关联阵列。工具返回待审任务并废止旧引用，执行后请重新列出实体。上述范围尚未通过 NX 实机完整验收。

## 颜色、视图和零件属性

在 WorkBuddy 统一入口启用 `--model --live --inspect --edit`，先在同一进程完成测试工作件的新建或打开任务。以下操作均需 NX 审阅。待审回执不代表执行成功，写入后重新读取引用。

- 实体颜色。先用 `nx_list_bodies` 选择一个实体，把返回的字符串 `id` 传给 `nx_set_color` 的 `body_id`。色号为 1 至 216。省略实体仅适用于单实体零件。当前要求同时给所有面着色，执行后会核对实体及各面的颜色。
- 面颜色。用 `nx_list_faces` 获取同一实体的临时整数 `tag`，将 1 至 32 个不同的值作为 `face_tags` 传给 `nx_set_face_color`。每次重新列面会作废上一组引用，禁止使用原始 NX 标签。执行后若实体颜色也发生变化，任务会请求撤销。
- 视图。用 `nx_view` 选择标准方向或执行 `fit`。默认等轴测并适应窗口。暂不支持自定义缩放、留白比例或取消自动适应。
- 零件属性。先调用 `nx_list_attributes`，再以 `nx_set_attribute` 设置一个字符串属性。允许空零件。属性名限 1 至 40 个英文字母、数字、汉字、下划线或连字符，值限 1 至 80 个可打印字符。属性列表变化后必须重新读取。

本版为隔离候选包，新增能力仍待 NX 实机验收。V1 客户端配置保持不变。

## 基准面与直接编辑

WorkBuddy 的 `--live --inspect --model --edit` 模式新增五项待审操作。仅在已确认绑定的毫米测试件上使用，先检查工作件、保留侧和选择范围。一次只提交一个任务。结束只读监听并在 NX 中确认执行后，再重新连接并刷新列表。

- `nx_datum_plane` 通过原点和非零法向创建基准面，默认原点为 (0,0,0)，法向为 +Z。
- `nx_trim` 先从 `nx_list_bodies` 获取临时整数 `body_tag`，然后从 `nx_list_planes` 获取临时整数 `tool_tag`。两者均使用对应行的 `tag` 值。仅支持基准面，重新列面或变更位置和法向后须重新选择。默认保留 back 侧。
- `nx_move_face` 只接受当前实体最新一次 `nx_list_faces` 返回的 1 至 16 个不同整数引用，使用毫米坐标起点和终点定义平移。
- `nx_delete_face` 仅支持修复模式，单次 1 至 8 个面。不得删除实体的所有面。
- `nx_delete_body` 每次只允许删除一个实体，必须至少保留一个实体。执行时会移除该实体唯一的独立生成特征。若该特征还生成其他实体、存在下游依赖或所属特征不唯一，操作会被拒绝。

禁止直接传入 NX 原始标签。重新列出实体会废止之前的实体、面及基准面引用。直接编辑可能影响下游特征，请在测试件验证几何和特征健康状况后再决定是否保留。

## 圆柱尺寸编辑

WorkBuddy 兼容服务开启 `--live --inspect --model --edit` 后，在已绑定的毫米工作件中调用
`nx_list_features`，用列表里的圆柱引用调用 `nx_params`。核对直径 d 和高度 h 后，
向 `nx_set_param` 传入同一个 feature 和需要改变的 values，例如 `{"d":12,"h":15}`。
单位为毫米，每项范围 0.01 至 100000，最多六位小数。提交只生成待审任务，需在 NX 审阅执行。
每次提交后重新读取参数。重新列举特征、切换工作件或尺寸状态发生变化后应从列表重新开始。

仅限正向、独立、由直径与高度定义的简单圆柱。拒绝公式、锁定或共享表达式、
布尔特征、带依赖的特征、原点或方向修改。执行前再次核对绑定和快照，
更新后检查尺寸、位置和其他实体。其他特征类型的参数编辑尚未覆盖。

## 选边圆角

在启用了 `--live --inspect --model --edit` 的 WorkBuddy 服务中，先调用
`nx_list_bodies`，再用返回的实体 id 调用 `nx_edges(body=...)`。
核对长度和端点，将同一实体的 1 至 32 条边的临时 tag 传给
`nx_fillet(edges=[...], r=1)`，在 NX 中审阅后执行。r 为毫米半径，接受 0.01 至 100000，
实际可用半径取决于零件几何。每次列边只给本次返回的边签发引用，重新列边后旧引用失效。
按长度排序的名次不能用作原生边索引。若使用工具白名单，需要同时启用以上三个工具。
`nx_list_edges` 和 `nx_edge_blend` 保留原来的索引调用方式。

## 单面开口抽壳

在 WorkBuddy 服务启用 `--live --inspect --model --edit --queries` 后，
调用 `nx_list_bodies` 选实体，`nx_list_faces` 获取面索引，结合
`nx_select_topology` 的轴向和位置核对目标面。确认两次快照相同，再用
`nx_shell(body_id=实体引用, thickness=1, remove_face_index=面索引, inward=True)`
提交待审任务。壁厚和内腔各方向尺寸须大于 0.01 毫米。只支持轴对齐长方体向内抽壳，移除一个面。
切换零件或修改几何后请重新选择。执行后核对开口、内腔与其他实体。

## 文件交换

WorkBuddy 统一入口启用 `--model`。所有文件均使用 `~/.nxak-v2/test-parts` 下的简单文件名。
每步写入后先在 NX 审阅，等 `nx_task_status` 确认完成再继续。不要重试结果不明的任务。

1. 用 `nx_create_part(path="receiver.prt")` 创建空毫米件，准备可信的 STEP 文件。
2. 调用 `nx_import(path="source.step")` 导入并适合窗口，再单独调用 `nx_save_part()`。
   也可以在导入时传入 `save_to="receiver.prt"` 一起审阅首次保存。此名称须与新件相同。
   `fit=False` 跳过适合窗口。若回执含 `import_completed=True` 但任务失败，先核对工作件和磁盘，禁止重复导入。
3. 已保存或重新打开的件可用 `nx_export(filename="copy.step")` 导出 STEP AP214，
   或用 `nx_export(filename="mesh.stl", format="stl")` 导出二进制 STL。省略后缀会自动补齐。
   改动后须先保存。STL 验证最多 50 万个三角形，要求网格闭合、体积相对误差不超过 2%，复杂或薄壁几何可能被拒绝。

此入口只导入 1 至 32 个实体，不导入装配。NX 1872 使用 AP214。
暂不支持覆盖已有文件、绝对路径、子目录、IGES 或 Parasolid 导入。已有 PRT 使用 `nx_open_part`。

## 工程图和 PDF

在 WorkBuddy 的 `--model` 文件会话中，打开或创建毫米测试件并准备实体。
调用 `nx_create_drawing_sheet()` 生成横向 A4、第一角投影、1:1 俯视图。
可指定 A0 至 A4、第一角或第三角以及比例和模型视图。每次修改均需在 NX 中审阅。

使用 `--live --inspect --model` 和已授权的只读 Journal，在当前图纸调用
`nx_update_views()` 刷新过期视图，`nx_create_note(text="Part 01|Rev A")` 添加两行注释，
或 `nx_export_pdf(path="part01.pdf")` 输出到测试件目录。注释位置默认 (20,20) mm。
PDF 仅导出当前图纸，若提供 sheet_name 必须与当前名称相同，禁止覆盖文件。
切换图纸、撤销授权或执行待审任务后应重新核对状态。保存用 `nx_save_part()`。

## 双版本适配

运行 `python adapt.py` 查看本机安装。用 `python adapt.py --version 2612 --background --verify` 或
`--version 1872` 选择唯一匹配的可执行文件版本。多补丁共存时可指定 `--version 2612.1700`，
仍有歧义时用 `--root` 指定安装目录。目录名只作提示。离线检查不证明授权或会话可用。

后台 Journal 按任务隔离 NXBIN、UGII 和临时目录。未绑定 UGII_BASE_DIR、UGII_ROOT_DIR 的旧进程
启动与 Windows 当前配置匹配的版本时，会为子进程读取已配置的 SPLM_LICENSE_SERVER。
设置 `NXAK_KEEP_PROCESS_LICENSE=1` 可保留已有进程许可设置。不会改写系统或导出许可地址。

官方 MCP 可选。用 `python dc_mcp.py --root <安装目录> --workspace <本机独立目录>` 查看配置，
显式加 `--enable` 才生成启用配置。未自动写入客户端。开发仓库中可运行
`python tools/preview7/verify_dc_mcp.py --package <解压目录> --root <安装目录> --status`。
DCMCP-E002 表示需在 Designcenter 中启动 MCP 服务。握手不证明已经绑定指定工作件。
自研后台独立运行，不依赖官方 MCP。

## V1 读取结果

在独立测试客户端的 `workbuddy_runtime.py --root <安装目录> --live --inspect --queries` 后附加
`--v1-results`。默认保留原生结果。该选项只转换成功且完整的读取，同步调整 MCP 声明、
文本与结构化数据。截断、失效或跨进程引用会被拒绝，写入与任务审核流程不变。

- `nx_list_bodies`、`nx_list_features`、`nx_list_sketches` 返回 ObjectListResult。
- `nx_list_drawing_sheets`、`nx_list_drafting_views`、`nx_list_dimensions`、`nx_list_annotations`
  将列表 JSON 放入 OperationResult.message。`nx_measure_distance` 保留测量消息。
- 旧对象结构没有数字标签，因此该模式隐藏 `nx_min_distance` 和 `nx_interference`。
  需要这两项时使用默认模式，并在同一进程重新列举实体。两种模式均不复用 V1 会话。
