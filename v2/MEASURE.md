# 07.34 已保存零件的实体测量

在解压包 v2 目录使用外部 Python 3.12。仅选取来源可信的本机 PRT。此入口使用后台 NX 许可，在临时副本中读取单个毫米零件，不切换交互工作件，不保存修改。支持 0 至 32 个实体。装配、片体、英寸零件和不完整加载均不接受。

## 命令行

~~~powershell
$part = (Resolve-Path 'D:\samples\pair.prt').Path
python -I -S -B measure.py read --part $part
~~~

替换为自己的测试件绝对路径。只有一套安装时自动选择，多套安装可先运行 machine_plan.py，再给测量命令加 --root 指定安装。可传 --sha256 加 64 位文件摘要绑定已核对的文件。不一致时不会启动后台 NX。CLI 只需标准库与本机 NX 运行环境。

成功时 status 为 measured。result.bodies 给出每个实体的名称、当前快照的 tag、体积 mm³、表面积 mm²、质量 kg、面数和边数。质量来自 NX 返回的单体属性，受模型材料设置影响。体积和面积另用 UF 结果核对。多体 total 按各项相加，重叠部分重复计入。若结果为 unverified，请检查安装、许可、文件状态和零件类型，不自动重试。

## 已保存零件检查

核心包可用第一条命令一次性读取实体名称、体积、表面积、包围盒、尺寸和面边数。第二条另需完整包中的 optional_mcp.py 与 MCP SDK，启动独立服务。两者都只读后台临时副本，适用上面的单件限制。请替换安装根目录和可信样件路径。一次采集只启动一次后台 NX。

~~~powershell
$digest = (Get-FileHash -LiteralPath $part -Algorithm SHA256).Hash
python -I -S -B part_inspect.py read --root $nxA --part $part --sha256 $digest
python -I -B part_inspect.py serve --root $nxA --part $part --sha256 $digest
~~~

- nx_snapshot_status 明示 live_session=false，提供版本、毫米单位、件摘要和数量。实时 nx_status 仍由 runtime 角色负责。
- nx_list_bodies 返回本次快照的实体名称和独立编号。请在同一服务调用 nx_check_body，传 body_id。禁止混用其他快照、V1 引用和 NX Tag。使用独立服务名以区分同名的实时命令。
- nx_check_body 支持非负 expected_volume（含 0）和非负绝对公差 tolerance，单位 mm³，默认 0.001。返回未舍入的 UF 体积、面积和包围盒等，volume_matches 只描述体积是否符合预期。未给预期时为 null。此工具不判断特征健康。另用常规测量值交叉核对。
- 发现文件身份或内容改变后，本次快照失效，重新核验并启动服务。不能读取未保存修改。没有对现有客户端做自动替换。

## 两次独立测量

本机 Agent 先确定可信的已保存毫米件。只复测同一安装用第一条，比较两套不同安装用第二条。两条命令任选一条。$nxA、$nxB 为各自安装根目录绝对路径，$part 同上。仅安装一套时第一条可省略 --root $nxA。

~~~powershell
$digest = (Get-FileHash -LiteralPath $part -Algorithm SHA256).Hash
python -I -S -B measure.py compare --root $nxA --repeat --part $part --sha256 $digest
python -I -S -B measure.py compare --root $nxA --other-root $nxB --part $part --sha256 $digest
~~~

程序先检查安装和执行器，再依次用两个临时副本启动后台 NX，首轮失败立即停止。检查原件身份、摘要及安装指纹是否变化。scope 为 repeat、different_installations_same_version 或 different_versions。版本取自安装清单。只在非空且逐体测量匹配时返回 matched 和退出码 0。empty 表示两个空件，different 表示差异，unverified 表示未能完成核验，均返回 2，不自动重试。

按面数、边数、体积与表面积（各保留三位小数）、质量（六位小数）和名称联合比较。忽略顺序和当次编号，保留重复次数。geometry_equal 仅比较上述几何指标，mass_equal 和 names_equal 在这些指标上分别加入质量和名称。同几何指标的实体之间交换质量时，应以联合结果 equal 为准。报告不含路径、实体名称和编号。结果不能证明形状全等或所有零件兼容，不能自动切换生产配置。

## 可选 MCP

仅完整包提供 planner_mcp.py 适配器，需另装 MCP SDK。

在已装 v2/requirements.txt 的外部环境中，以 python.exe 为客户端命令并按顺序传参。

~~~text
-I -B <measure.py绝对路径> serve --root <NX安装根目录> --part <PRT绝对路径>
~~~

服务启动时只采集一次，首次连接需等待后台 NX 打开副本。只提供 nx_measure。第一次传 {} 读取全部，随后传 {"tags":["编号"]} 选取当前快照的实体，多个编号按请求顺序返回。省略 tags、传 null 或空列表均表示全部。服务拒绝重复或未知编号以及通过工具参数更换路径。源文件被移动或修改后，请重新核对文件并重启服务。编号不能跨会话复用。

保留 V1 的输入与输出结构。旧声明中关于钢密度的说明已在服务端修正。此功能针对保存时的状态，不包含 NX 中未保存的编辑。需要回退时停用这个独立入口，恢复原客户端绑定。
