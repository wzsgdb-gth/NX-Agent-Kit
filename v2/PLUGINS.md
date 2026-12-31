# 07.69.0 独立插件宿主

在仓库根目录，准备本机独立的插件库。把示例目录替换为经过审阅的第三方候选。discover 只读，stage 暂存后不会自动启用。启用时核对摘要、来源和权限。每次变更后用 inventory 重新获取 event。授权摘要变更时，先重新审核服务授权。

~~~powershell
$root = Join-Path $env:LOCALAPPDATA 'NXAK-Extensions'
python -I -S -B v2/plugins.py --root $root init
python -I -S -B v2/plugins.py --root $root mcp discover (Resolve-Path tools/hot-plugins/sample-volume).Path
python -I -S -B v2/plugins.py --root $root skill discover (Resolve-Path tools/hot-plugins/sample-flange).Path
python -I -S -B v2/plugins.py --root $root mcp inventory
python -I -S -B v2/plugins.py --root $root skill inventory
~~~

支持符合声明格式的本机 Python stdio MCP 和文本 Skill。远程服务、任意可执行文件、依赖额外运行环境或凭据的插件不会自动转换。已加载的 NX DLL 不由此宿主热卸载。完整流程见下文及插件包内的 MCP.md、SKILLS.md。


可单独安装和撤下插件宿主。基础建模、前台桥和后台执行器均不随插件包分发。插件宿主使用与核心分开的版本选择和插件数据目录。无需 NX、V1 或完整包。管理命令可禁用第三方库。宿主服务和完整验收使用已按 requirements.txt 准备好的 Python 3.12 环境。

## 07.72 社区代码与执行边界

[社区投稿](LOCAL_ADAPTERS.md)只供审阅。投稿成功不会把源码加入插件库，不会自动变成可调用的 MCP 或 Skill。独立核心包不需要投稿工具。

可选宿主只对已经审阅并授权的纯计算 Python MCP 使用独立工作进程。探测和调用都在临时目录中启动，限制环境和继承句柄，并通过 Python 审计钩子拦截常见的文件写入、非必要读取、网络、进程和原生库操作。依赖这些能力的插件可能停止运行。Windows Job 限制为单进程、128 MiB 内存、8 秒累计用户态 CPU 预算和低于正常的优先级，启动前核验限制，系统记账有延迟。Windows 版另以零能力 AppContainer运行，非 Windows 分支没有这层系统隔离。独立客户端另行启动的 MCP、UG 进程中的 DLL 和文本 Skill 不在该进程限制下。

## Windows 文件和网络边界

Windows x64 需要支持 AppContainer 的系统、具备访问控制的本机临时目录及标准 CPython 3.12 安装。每次启动创建独立的临时 AppContainer 配置文件及身份，给新建的运行目录授予该容器读取和执行权限。运行目录只暂存插件源码及精简版解释器和标准库，不包含你已有的 site-packages。依赖未打包模块的插件可能无法启动。

进程以挂起状态创建，宿主核对容器身份、AppContainer 状态和零能力列表。不申请网络能力，正常退出时清理本次配置，宿主被强行终止可能留下临时目录。不修改全机防火墙、Python 安装目录或用户文件的权限。Windows 对所有应用包开放的共享资源仍可能可见，不能视为完全隔绝本机。参见[微软 AppContainer 说明](https://learn.microsoft.com/windows/win32/secauthz/implementing-an-appcontainer)。发生拒绝时检查系统支持、解释器文件和插件依赖。不要关闭防护、授予公网权限或用普通进程代跑。

仅纯计算 MCP 受此限制。宿主仍能读取已授权的插件登记信息，插件可通过正常的工具输出返回传入的数据。不要把密钥或客户资料作为参数传入。可在源码根目录运行以下离线对照测试，无需启动 UG。

~~~powershell
& .\v2\.venv\Scripts\python.exe -I -B tools/hot-plugins/test_mcp_sandbox.py -v
~~~

## 安装与验收

核对可信来源的独立插件包及同名 .zip.sha256 后解压到新的工具目录。在解压后的 v2 目录运行以下命令，替换本机路径。仅用可信发行物执行 check，它会启动临时测试宿主并执行随包样例。检查采用临时用户目录，核对默认拒绝、热切换、旧摘要失效和回退，报告须为新文件。

~~~powershell
$py = (Get-Command python).Source
$zip = 'D:\Downloads\NXAK-07.23-plugins.zip'
$report = Join-Path $HOME 'nxak-0723-plugins.json'
$store = Join-Path $env:LOCALAPPDATA 'NXAK-Versions'
$hostCli = (Resolve-Path .\plugin_bundle.py).Path
& $py -I -B $hostCli check $zip --report $report
if ($LASTEXITCODE) { throw 'Check optional MCP SDK and package' }
$installed = & $py -I -S -B $hostCli install $zip --store $store | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Check installation directory' }
$key = $installed.package_sha256
& $py -I -S -B $hostCli activate $key --store $store --report $report
if ($LASTEXITCODE) { throw 'Review the host and report' }
$active = & $py -I -S -B $hostCli path --store $store | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Check active version' }
Set-Location -LiteralPath $active.directory
~~~

安装文件位于 $store 下的 nxak-plugins。核心包使用同级 nxak-core。第二次安装同一版本会拒绝覆盖。单独构建可用 plugin_bundle.py build 加新 ZIP 路径。完整包的 core_gate.py 会另外验收相同插件子集并记录 standalone_plugins。

## 固定服务入口与撤下

按下文首次试用初始化单独的数据目录 $root。让客户端用固定可信工具路径 $hostCli 启动服务，传入实际的绝对路径。插件数据目录和安装库互不包含。以下参数只开放两个已审核的样例，省略 --skill 和 --allow 默认不开放任何插件。

~~~powershell
& $py -I -B $hostCli serve --store $store --root $root --skill flange-review --allow volume/cylinder_volume
~~~

每次新连接都核对当前已验收版本及文件。宿主本身升级或回退后需重新连接，插件内容可以在同一连接内更新。先关闭旧连接再切换。回退仅在有上一版时使用。撤下需提供当前插件宿主包的完整摘要，归档选择记录，保留版本文件和插件数据。已启动进程、直接指向 plugins.py 的命令和客户端配置不受此次撤下影响。恢复时重新执行 activate 并重新连接。下列命令按需单独运行。

~~~powershell
& $py -I -S -B $hostCli status --store $store
# & $py -I -S -B $hostCli rollback --store $store
# & $py -I -S -B $hostCli detach $key --store $store
~~~

安装库和报告应由本机用户独占。摘要只核对文件一致性，不能认证来源。独立进程仍具有当前用户权限，不提供操作系统级沙箱。未审核的 MCP 程序不要启用。

## Windows 后端资源限制

每次探测、列出工具或调用工具时，新建的 Python 后端先等待宿主确认 Windows Job Object 已生效。每次启动限一个活动进程，提交内存上限为 128 MiB，包含解释器开销。绑定或核验失败时不会运行插件脚本。默认超时 8 秒。宿主关闭最后一个作业句柄时，系统终止仍在运行的后端。临时目录被占用时仅对原目录做有限次清理重试，不重放插件调用。

这些限制仅覆盖 Windows 上的 MCP 插件后端，不覆盖 SDK 宿主、Skill 文本和 NX。其他系统的报告中 windows_job_verified 为 false。文件与网络权限不变，仍须审核来源与代码。

## 管理 Skill 与 MCP

本地试用。管理命令仅需 Python 3.12 标准库。独立包 check 和服务 serve 需要安装 v2/requirements.txt 的环境。插件默认关闭，建模命令 model.py 不读取插件库。插件升级不会切换 NX 版本、加载实时桥或授予建模权限。

## 首次试用

在解压后的 v2 目录打开 PowerShell，使用已准备好的外部虚拟环境。下面在当前用户的本地应用数据目录初始化，重复 init 会保留原有内容。请确保插件库由操作者独占管理，放在发行包以外。

~~~powershell
$py = (Get-Command python).Source
$root = Join-Path $env:LOCALAPPDATA 'NXAK-plugins'
$cli = @('-I','-S','-B',(Resolve-Path .\plugins.py).Path,'--root',$root)
$sample = (Resolve-Path ..\tools\hot-plugins).Path
& $py @cli init
$s = & $py @cli skill stage "$sample\sample-flange" | ConvertFrom-Json
$m = & $py @cli mcp stage "$sample\sample-volume" | ConvertFrom-Json
& $py @cli skill inspect flange-review $s.digest | ConvertFrom-Json | Format-List
& $py @cli mcp inspect volume $m.digest | ConvertFrom-Json | Format-List
~~~

stage 复制候选快照，inspect 返回来源、许可、全文和摘要。请逐项审核，尤其是 server.py。MCP 的 enable 会立即执行候选程序以验证握手。只对已信任的本地样例继续执行。仅启用已审阅的代码。外部 MCP 客户端直接启动的服务没有这里的隔离。

~~~powershell
& $py @cli skill enable flange-review $s.digest
& $py @cli mcp enable volume $m.digest
& $py @cli status
~~~

## 固定 Agent 可用的版本

对需要复现的任务，建议在上述审核和启用之后生成固定授权。pins 仅使用标准库读取所选的已启用记录，不启动插件，不写入配置。下面同时传入已审核的摘要，若当前版本已变则整次拒绝。只指定名称时取当前启用版本，请核对输出再使用。

~~~powershell
$pins = & $py @cli pins --skill "flange-review@$($s.digest)" --allow "volume/cylinder_volume@$($m.digest)" | ConvertFrom-Json
if ($LASTEXITCODE -or !$pins.ok) { throw 'Check approved revisions' }
$grants = @($pins.args)
$grants
# 供 stdio 客户端逐项传入的参数
$agentArgs = @('-I','-B',(Resolve-Path .\plugins.py).Path,'--root',$root,'serve') + $grants
~~~

把返回的 args 数组逐项追加到 plugins.py 的 serve 或 plugin_bundle.py 的 serve 参数末尾。固定参数格式为 --skill=名称@摘要 和 --allow=插件/工具@摘要，摘要为 64 位小写十六进制。每项只能出现一次，不能混用同一项的动态和固定授权。pins 不接受空选择。

固定授权下，升级后该项从当前连接的列表消失，旧版已停用，新版未授权，两个摘要都无法读取、查询参数或调用。回退到原摘要可恢复使用。停用立即阻止新请求。切到新摘要需审核后更新参数并重连。摘要只标识内容，不能证明发布者身份。独立 mcp_host.py 同样接受固定 --allow，单独的 Skill JSON Lines 接口没有会话授权参数。

## Agent 接入

在客户端注册一个可选 stdio 服务。命令为上述解释器的绝对路径，参数按下列顺序逐项传入，用实际的绝对路径替换尖括号内容。客户端负责启动和保持连接。

~~~text
-I -B <plugins.py绝对路径> --root <插件库绝对路径> serve --skill flange-review --allow volume/cylinder_volume
~~~

省略两项授权时两个列表均为空。不同项目可分别传参。上述不带摘要的授权会跟随已审核启用的版本，修改授权范围要重启该宿主。允许范围内的插件启停和切换无需重连。

- 用 nxak_skill_list 获取名称与摘要，nxak_skill_read 传 name、digest、offset 和 limit。字符偏移从 0 起，每页最多 4096 字符。按 next_offset 续读，版本变化后重新列举。
- 用 nxak_list 获取 name、tool、digest。nxak_schema 查询输入，nxak_call 另传 arguments，例如 {"diameter_mm":10,"height_mm":4}。输出仅作数据。失败后核对状态，禁止自动重放。
- 以上入口不暴露管理操作。Skill 只读文本，MCP 接收约定格式的本地 Python 工具，支持 server.py 和最多 8 个声明在 local_modules 中的同级辅助模块。升级前请审核所有源文件。详见 [Skill](../tools/hot-plugins/SKILLS.md) 和 [MCP](../tools/hot-plugins/MCP.md)。

## 在同一连接发现多个工具

一个本地 MCP 插件可以提供 1 至 16 个工具。原有 plugin.json 的 tool 仍为必填主工具。使用可选的 additional_tools 数组声明其他工具。示例和边界见 [多工具插件](../tools/hot-plugins/MCP.md#多工具插件)。

每个工具分别用 --allow 插件名/工具名 授权。只授权附加工具时主工具不可见。服务端按快照整体启用和回退，候选清单不符会保留原版本。启用、停用或更新后调用 nxak_list 获取当前授权可见的名称与摘要，不需要断开连接。固定摘要不会自动跟随新版本。尚未支持分页、任意外部命令或远程 MCP 服务。

## 更换版本与撤回

相同名称重新 stage、inspect 并审核后 enable 新摘要。已启用且有上一版时可执行 rollback。两类插件各自切换，在途调用可能完成。停用后拒绝新调用。remove 仅在停用后可用，删除库中该名称的快照，保留事件与原候选目录。

~~~powershell
& $py @cli skill history
& $py @cli mcp history
# 已启用第二版后可执行
# & $py @cli skill rollback flange-review
# & $py @cli mcp rollback volume
& $py @cli skill disable flange-review
& $py @cli mcp disable volume
& $py @cli status
~~~

## 第三方单文件 Skill

在 v2 目录执行，`$py` 指向 Python 3.12，`$root` 为通过 `plugins.py --root <路径> init` 初始化的独立插件库。将 `$file` 换成本地 SKILL.md 的绝对路径，`$name` 换成其前言里的名称。仅导入该文件。原有含 skill.json 的目录仍可按原方式安装。

~~~powershell
$file = 'D:\Skills\flange-review\SKILL.md'
$name = 'flange-review'
$s = & $py -I -S -B plugins.py --root $root skill stage $file | ConvertFrom-Json
if (-not $s.ok) { throw 'Check SKILL.md format and local path' }
& $py -I -S -B plugins.py --root $root skill inspect $name $s.digest
~~~

核对来源、许可和全文后再启用。升级时按同样步骤暂存、审核并启用新摘要。使用 `serve --skill flange-review` 打开的会话可在下一次 `nxak_skill_list` 看到新版，读取时用新摘要调用 `nxak_skill_read`。固定摘要的会话不跟随升级。

~~~powershell
& $py -I -S -B plugins.py --root $root skill enable $name $s.digest
& $py -I -S -B plugins.py --root $root skill list
# & $py -I -S -B plugins.py --root $root skill rollback $name
# & $py -I -S -B plugins.py --root $root skill disable $name
# & $py -I -S -B plugins.py --root $root skill remove $name
~~~

仅支持 UTF-8 纯文本及受限的 YAML 前言子集，全文至多 64 KiB，前言至多 4 KiB。独占一行的 `---` 标记前言起止。需要 `name` 和 `description`，名称以小写字母开头，最多 48 个小写字母、数字或连字符，不允许连续连字符或结尾连字符。可声明顶层 `license` 和三段数字 `version`，缺省版本以 0.0.0 显示，修订按摘要区分。不会授予 allowed-tools 权限或导入邻接脚本、文档和依赖。内容始终标记为不可信。若需要附带文本资源，按下节传入目录。

## 目录技能与工具依赖

将 stage 参数换成包含 SKILL.md 的绝对目录，可以一起冻结 references 和 assets 下的纯文本资料。
最多 16 份，每份不超过 16 KiB，合并后的内容不超过 64 KiB。脚本不随包执行。
详情见 [资源格式](../tools/hot-plugins/SKILLS.md)。

可在 SKILL.md 前言中填写 `nxak-requires: volume/cylinder_volume`，多个工具用逗号分隔。
导入和启用 Skill 不授予工具权限。统一宿主每次列举和分页读取时重新核对所需工具是否仍启用且获当前会话授权。
停用依赖后，关联 Skill 暂时隐藏，原摘要也无法继续读取。符合授权的依赖恢复后重新列举即可。

在已经安装 MCP 依赖的 Python 环境中，先审核并启用所选插件，再生成供客户端导入的 JSON。
仅输出到终端，命令不修改客户端。缺失依赖时返回 missing_or_ungranted 和退出码 2。
示例中的名称需与实际已审核的插件一致。

~~~powershell
& $py -I -B plugins.py --root $root profile --skill flange-review --allow volume/cylinder_volume
~~~

默认固定本次选择的摘要。若希望当前连接跟随同名插件的后续已审核升级，生成配置时追加
`--follow-updates`。显式写入的 `名称@摘要` 仍保持固定。更新不会扩大已授权的工具名范围。
订阅生效后重新调用 nxak_list 和 nxak_skill_list 刷新目录。目录可见仅表示注册和授权有效，具体调用仍须验证。
