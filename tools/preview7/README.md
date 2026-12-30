# NX Agent Kit 07.3 · 批次停止与逐件复验

Windows，外部 Python 3.12，NX 1872.1500。解压后在包根目录运行。预览只用标准库。复验需要本机 NX 执行器，提交另需外部 mcp 1.29.0。只指定可信的本机 NX 安装。隔离进程会占用许可。例中命令分别为预览、一次提交和重开复验。

~~~powershell
$nx = 'D:\Program Files\Siemens\NX1872'
$case = 'profile'
python -I -S -B audit_batch.py $case --root $nx
$id = '替换为已核对的预览指纹'
python -I -B audit_batch.py $case --root $nx --approve $id
python -I -S -B audit_batch.py $case --root $nx --audit $id
~~~

- serial 按顺序建立 48 × 32 × 16 mm 长方体、两段阶梯轴和四孔法兰。
- stop 是专用停止演练。仅在没有其他后台作业时使用。首项法兰进入运行状态后自动请求停止，允许该件完成。检查启动时间、停止时间、完成时间与新建目录数量。没有确认停止则阻断后续项。阶梯轴和长方体均不应启动。
- profile 按顺序建立四孔板、带通孔的梯形拉伸件、绕 X 轴回转件和 90° 扇形拉伸件。

固定验收清单位于 v2/examples。每项完成后校验保存回执和文件摘要，独立重开副本核对几何后才继续。材料、加工公差和制造可行性不在验收范围内。--audit 只检查已有批次，不会提交或补做任务。该入口使用本机进度与文件时间，复制到另一台电脑的记录不可作为原机时序证据。

有旧记录或状态不明时禁止重复提交。可在包的 v2 目录执行 python -B background_batch.py --status $id 查询，在运行中用 --stop $id 请求在当前项后停止。批次记录与任务保存在用户主目录 .nxak-v2 下。旧版未保存摘要的记录不能通过复验。普通自定义计划仍使用 v2/background_batch.py，仅核对保存回执和摘要，额外的几何复验只适用于上述固定计划。

# NX Agent Kit 07.2 · 重开核验后台样件

verify_job.py 只复核已完成的本机任务。先从 nx_background_result 取得 task_id 和 artifact_sha256，确认 state 为 completed、artifact_integrity 为 matched。下例在解压目录使用 PowerShell，$result 是该工具返回的结构化对象。

~~~powershell
$nx = 'D:\Program Files\Siemens\NX1872'
python -I -S -B verify_job.py --root $nx --task $result.task_id --sha256 $result.artifact_sha256 --fixture block
~~~

仅适用默认 40 × 30 × 20 mm 长方体 block、两段直径及长度为 20 × 10 与 12 × 20 mm 的 +X 阶梯轴 shaft、外径 80 内径 30 高 10 分度圆 60 孔径 8 的 +Z 四孔 flange。限定验收单 C、F 的参数、方向和原点。校验请求、完成状态、保存回执和零件摘要，在隔离进程打开副本，核对实体数、平面与圆柱面、边数、范围、面积、体积和孔位。校验失败时不提交新任务。测量不改变原文件。前台验收 B 的双服务客户端另在仓库 v2/acceptance.py 中。

# NX Agent Kit 07.1 · 已保存零件的实体测量

2026-12-30，Windows、Python 3.12、NX 1872.1500。独立版不需要 V1。命令行只需标准库与可运行 Journal 的本机 NX。MCP 服务另需外部 mcp 1.29.0。两个工具是独立入口。

~~~powershell
$nx = 'D:\Program Files\Siemens\NX1872'
$part = 'D:\NXAK-Core-Lab-01\fixture071\pair.prt'
python -I -S -B measure_part.py --root $nx --part $part
python -I -B solid_mcp.py --root $nx --part $part
~~~

用可信本机绝对路径替换示例。第一条 Python 命令返回全件测量值。第二条是客户端用的 stdio 服务，在启动时仅创建一次独立 NX 进程，打开临时副本后退出。服务只提供 nx_measure。首次传 {}，可用本次返回的 tag 组成 {"tags":["22213"]} 查询，空数组与 null 都选全部。每次调用重新核对原文件，变化后重启服务。tag 仅对本次快照有效，不可用于前台编辑。无法获得未保存的改动。停用服务即可退出，既有 V1 配置不变。

适用范围为毫米制单零件、最多 32 个实体。拒绝装配、片体、英寸件、无效或重复 tag。质量来自 NX 单体属性，受零件材料与默认密度影响。UF 独立复核体积和面积。多体合计按各体数值相加，重叠部分重复计入。保留 V1 输入输出结构，更新工具说明和合计注释。无法在当前快照中切换到旧引擎。

迁移包另支持以下验收。设置可信旧源码根后，--compare-v1 在同一副本中编译执行原测量函数和合计修正，比较每个实体、面边数、体积、面积、质量和合计数值。旧文件来自 src/legacy_engine，不随包分发。verify_solids.py 需要两个互不相交、高 10 mm、直径 10 和 20 mm 的圆柱体，验证 MCP 选择与失效。标准 Windows 环境缺少运行设置时复用项目 journal_env.py，仅为子进程补齐已有本机配置，不保存许可内容。

~~~powershell
$env:NXAK_V1_ROOT = 'D:\NX-Agent-Kit-V2'
python -I -S -B measure_part.py --root $nx --part $part --compare-v1
python -I -B verify_solids.py --root $nx --fixture $part
~~~

# NX Agent Kit 07 · 滚筒输送计算迁移

2026-12-30，Windows，Python 3.12。滚筒入口提供 nx_roller_conveyor_plan。理想匀速无滑移计算，单位为 mm、s、rad/s、rpm 和度。没有接触力、摩擦、扭矩验证或 NX Motion 求解。无需启动 NX。

## 独立版

在解压目录运行。默认固定 V2，不查找旧实现。第二条命令的反向输送距离为 −500 mm。

~~~powershell
python -I -S -B route.py call
python -I -S -B route.py call --arguments '{"surface_speed_mm_s":-250}'
~~~

CLI 输出 engine、ok 和 result 或 error。MCP 可选，实测外部环境 mcp 1.29.0。运行 python -I -B roller_mcp.py 启动 stdio，或用 python -I -B verify_live.py 启动临时客户端与服务自测。MCP 保持 docs/tools.json 中的原始工具声明，成功返回结果本体，业务错误通过 isError 和 JSON 文本返回。引擎标记位于 _meta。参数必须按声明类型提交，未知参数拒绝。

## 迁移演练包

另含旧版调用适配器。只在可信源码和专用本机目录上演练。NXAK_V1_ROOT 指向含旧版 src/nx_bootstrap/nx_ext.py 和 third_party/nx12bridge/src/nx_mcp 的项目根。适配器在本机编译该源码的原始滚筒函数并使用旧版真实错误类，未加载整个旧服务。该过程会执行旧代码。不要指向未审阅目录。旧源码、外部 SDK 和 NX 均未打包。

~~~powershell
$env:NXAK_V1_ROOT = 'D:\NX-Agent-Kit-V2'
python -I -S -B route.py compare
python -I -B verify_live.py --migration
$store = Join-Path $HOME 'NXAK-07-local'
New-Item -ItemType Directory -Path $store -ErrorAction Stop
python -I -S -B route.py init-v1 --store $store
python -I -S -B route.py switch-v2 --store $store
python -I -S -B route.py call --store $store
python -I -S -B route.py rollback --store $store
~~~

需要同一会话切换时，在继承相同环境的客户端中以 python -I -B roller_mcp.py --store $store --allow-v1 启动，另一个终端使用同一目录管理。只在明确允许时给 MCP 开启旧版。切换前逐项比较成功、错误、单位和轨迹。失败保留旧路由，回退前检查 V1 默认算例。变更通过临时文件原子替换，当前请求保持已选择的路径。文件摘要用于检测变化，无签名保护。程序更新后重启服务并在新目录重新演练。意外中断遗留 roller.lock 时先检查管理进程和记录，可改用新目录恢复。不会注册全局工具、改写 V1 或更改其他入口。

来源为本项目公开接口声明、V2 planning.py 及本轮兼容代码。沿用仓库许可和第三方声明。旧版只作外部对照。输出字段、诊断和说明文字按旧接口保留，未经单独权属复核不得据此重新授权。
