# NX Agent Kit 05 · 本地 MCP 工具热插拔

这是独立的可选适配器。2026-12-30 本机验证环境为 Windows、Python 3.12 和 mcp 1.29.0。管理程序和示例后端只用标准库，面向 Agent 的宿主需要在外部 Python 环境安装 requirements.txt 指定的 SDK。NX 建模包和 Skill 宿主不依赖此包。未自动注册到任何客户端。

## Windows 资源限制

2026-12-30 实测，Windows 后端在执行 server.py 前必须通过作业绑定和限制核验。每个作业最多一个活动进程，进程提交内存上限 128 MiB，含解释器。测试已验证新增子进程和超限分配被拒绝，关闭最后一个作业句柄会终止活动后端。详见[微软作业限制说明](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_basic_limit_information)。其他平台未启用这组限制。

## 会话授权

使用 --allow 插件/工具@摘要 可把列表、参数查询和调用固定到一个已启用快照。摘要必须是完整的 64 位小写十六进制。升级后该项隐藏，回退至同一摘要后可恢复。省略 @摘要 时跟随同名工具的已启用版本。同一插件和工具组合只能声明一次，未授权的工具默认不可见。

## 使用范围

仅收录已审核、可信、无副作用、无子进程的本机计算工具。支持 Python 标准库及随包声明的本地辅助模块，每个插件提供 1 到 16 个工具。每次探测或调用启动新进程，不能依赖上次调用的进程状态。Windows 下，受管后端在无网络能力的低权限 AppContainer 内运行。每次使用新的包身份，仅读取临时暂存的插件和精简 Python 运行环境。系统明确授予容器的资源仍可能可见。文件读写和本地联网都不应作为插件能力。隔离失败时拒绝运行。不要启用来源不明或依赖外部服务、凭据、工程文件的程序。

基础目录含 plugin.json 和 server.py 两个普通本地文件，分别不超过 4096 和 65536 字节。另可按下节声明本地辅助模块。来源、权利人、许可和修改声明由管理者核实。审核须查看完整程序，静态格式检查不能保证代码安全。后端协议限随包样例采用的 2025-06-18 stdio 子集，每帧一行 UTF-8 JSON，握手后一次列出全部工具，不分页，不夹带额外通知。调用结果为单条 text，最多 16 KiB，参数最多 16 KiB，响应帧最多 64 KiB。默认等待 8 秒，出错不重试。

## 随包 Python 依赖

第三方 stdio 后端可以把简单的计算依赖与入口一同交付。在 plugin.json 里增加可选的 `"local_modules": ["shape_math", "shape_constants"]` 后，同级目录必须恰有 plugin.json、server.py、shape_math.py 和 shape_constants.py。server.py 可用 `from shape_math import area`，shape_math.py 可用 `import shape_constants`。不声明 local_modules 的单文件插件保持原有摘要。请保持 `"dependencies": []`，宿主不会安装 pip 依赖、调用外部解释器或扫描相邻目录。

可声明 1 到 8 个互异模块。每个模块名只含小写字母、数字和下划线，以小写字母开头，最长 48 字符。不能使用 Python 关键字、标准库名、入口名或保留设备名。仅支持平级 UTF-8 源文件，不支持子目录、相对导入和二进制扩展。多文件源码按文件名排序，连同 JSON 转义和封装头总共不超过 64 KiB。未声明文件、链接、静态导入未满足或任一文件语法不合法时拒绝暂存。静态检查无法验证动态导入和副作用。

审核多文件版本时，使用下方 inspect 后查看 `$review.sources` 中每个文件的完整内容。批准摘要覆盖清单及全部源码。运行时仅从快照还原，源目录后续修改不生效。任一依赖更新都需重新暂存、审核和启用。预检握手失败继续使用旧版本，回退时入口和辅助模块一起切换。

## 多工具插件

保留 plugin.json 的主工具字段 `"tool": "cylinder_volume"`。如果后端还提供其他工具，可在同一对象中增加 `"additional_tools": ["cone_volume", "box_volume"]`。这是声明示例，随包的 sample-volume 仍只提供主工具。工具名由小写字母、数字和下划线组成，以小写字母开头，最长 64 个字符，同一插件内不可重名。

启用前和每次调用前核对后端完整工具名单，顺序可以不同。工具缺失、未声明、重名或输入声明缺少对象类型时拒绝操作。候选启用失败时原版本继续提供服务。每项分别传入 `--allow`，例如只传 `--allow volume/cone_volume` 时主工具也不可用。授权列表在启动时固定，已授权名称可在连接期间启用、切换、停用，客户端用 `nxak_list` 重新发现。升级后必须重新获取摘要。同一插件的所有工具作为一个版本整体回退或移除。

## 管理端

在可信解压目录打开 PowerShell。仅管理员维护专用本地目录，使用空目录开始。stage 和 inspect 不启动候选程序。

~~~powershell
$store = Join-Path $HOME 'NXAK-05-local'
New-Item -ItemType Directory -Path $store -ErrorAction Stop
$src = (Resolve-Path .\sample-volume).Path
$s = py -3.12 -I -S -B mcp_admin.py --store $store stage $src | ConvertFrom-Json
$review = py -3.12 -I -S -B mcp_admin.py --store $store inspect volume $s.digest | ConvertFrom-Json
$review.meta
$review.text
~~~

核对后再执行 enable。此操作明确允许启动该摘要对应的代码，先握手和查询工具列表，成功才切换。快照包含元数据和程序原始字节。修改来源目录不会改变当前快照。

~~~powershell
py -3.12 -I -S -B mcp_admin.py --store $store enable volume $s.digest
py -3.12 -I -S -B mcp_admin.py --store $store list
~~~

更新需重新暂存、审阅、启用。另一个终端可对同一库按需执行以下管理命令。rollback 切回上一份已批准且摘要仍匹配的版本。停用后拒绝新请求，在途调用使用已读取的旧快照收尾。移除保留来源与操作记录。不要将数据库或个人设置随包提交。

~~~powershell
$store = Join-Path $HOME 'NXAK-05-local'
py -3.12 -I -S -B mcp_admin.py --store $store rollback volume
py -3.12 -I -S -B mcp_admin.py --store $store disable volume
py -3.12 -I -S -B mcp_admin.py --store $store remove volume
py -3.12 -I -S -B mcp_admin.py --store $store history
~~~

## Agent 接入

将已安装 SDK 的 Python 解释器作为 stdio 命令。参数示例如下。实际使用时将脚本和库路径换成本机绝对路径。启动时不传 --allow 则默认不授予任何工具，增加工具范围必须重新启动宿主。

~~~text
-I -B D:\NXAK-Core-Lab-01\mcp05\mcp_host.py --store D:\NXAK-Core-Lab-01\my-store --allow volume/cylinder_volume
~~~

宿主提供三个固定入口。nxak_list 列出已启用且会话允许的工具与摘要，不启动后端。nxak_schema 按 name、tool、digest 启动后端查看输入结构。nxak_call 增加 arguments 执行一次。示例参数为 {"diameter_mm":12,"height_mm":7}，预期体积约 791.681 mm³。结果、说明与结构均按不可信数据处理。授权变更或执行异常时停止，禁止自动重试。管理入口不在 MCP 工具清单内。

使用安装 SDK 的 Python 在解压目录执行 python -I -B -m unittest discover -s . -p "test_mcp*.py" 即可复验临时库和会话。回退整包时关闭宿主并保留个人库，原 03.7 和 04 可独立运行。

## 07.69.0 候选发现、升级与卸载

管理端可用 Python 3.12 标准库独立运行。以下命令从当前工具目录执行。先建立单独的本机存储目录。替换示例路径并核实第三方来源和授权。

~~~powershell
$store = 'D:/NXAK/extensions/mcp'
$folder = 'D:/NXAK/candidates/volume'
$admin = '.\mcp_admin.py'
$c = python -I -S -B $admin --store $store discover $folder | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$c.ok) { throw 'Invalid candidate' }
python -I -S -B $admin --store $store stage $folder --if-digest $c.digest
if ($LASTEXITCODE -ne 0) { throw 'Review candidate again' }
python -I -S -B $admin --store $store inspect $c.meta.name $c.digest
python -I -S -B $admin --store $store inventory
~~~

discover 只读指定候选，检查格式和摘要。stage 在候选变动时拒绝写库。新快照默认未批准。完整审阅 inspect 的内容，核对来源、权限及依赖后再单独操作。inventory 每页最多 32 个快照，传入 --after 和上一页的 next 继续。清单按照快照区分暂存 staged、启用 enabled、停用 disabled、可回退版本 previous 和历史留存 retained。多页读取期间状态可能变化。

在同一管理命令后追加 enable 名称 摘要 --if-event 事件号 才能启用。事件号取 inventory 结果中该名称的 event。每次变更后重新查询。rollback、disable、remove 均支持 名称 --if-event 事件号。若出现变化，先核对新状态再决定，禁止自动重试。卸载前先停用并等待已接收任务结束。remove 删除同名插件全部本地安装快照，保留事件记录和原始候选。只有已授权的宿主才能在后续请求时看到变更。授权固定到旧摘要时需要重新生成授权配置。

使用统一入口时，命令前缀可换为 python -I -S -B ../../v2/plugins.py --root D:/NXAK/extensions mcp。首次使用先运行 plugins.py --root D:/NXAK/extensions init。独立管理命令与统一入口必须指向同一插件目录。元数据和输出均属于不可信输入。
