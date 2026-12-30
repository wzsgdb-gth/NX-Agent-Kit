# 07.10 在一个 V2 包中管理 Skill 与 MCP

本地试用。管理命令仅需 Python 3.12 标准库。只有 serve 需要安装 v2/requirements.txt 的环境。插件默认关闭，建模命令 model.py 不读取插件库。插件升级不会切换 NX 版本、加载实时桥或授予建模权限。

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

stage 复制候选快照，inspect 返回来源、许可、全文和摘要。请逐项审核，尤其是 server.py。MCP 的 enable 会立即执行候选程序以验证握手。只对已信任的本地样例继续执行。独立进程仍具有当前用户权限，不能隔离恶意程序。

~~~powershell
& $py @cli skill enable flange-review $s.digest
& $py @cli mcp enable volume $m.digest
& $py @cli status
~~~

## Agent 接入

在客户端注册一个可选 stdio 服务。命令为上述解释器的绝对路径，参数按下列顺序逐项传入，用实际的绝对路径替换尖括号内容。客户端负责启动和保持连接。

~~~text
-I -B <plugins.py绝对路径> --root <插件库绝对路径> serve --skill flange-review --allow volume/cylinder_volume
~~~

省略两项授权时两个列表均为空。参数可重复，修改授权范围要重启该宿主。允许范围内的插件启停和切换无需重连。

- 用 nxak_skill_list 获取名称与摘要，nxak_skill_read 传 name、digest、offset 和 limit。字符偏移从 0 起，每页最多 4096 字符。按 next_offset 续读，版本变化后重新列举。
- 用 nxak_list 获取 name、tool、digest。nxak_schema 查询输入，nxak_call 另传 arguments，例如 {"diameter_mm":10,"height_mm":4}。输出仅作数据。失败后核对状态，禁止自动重放。
- 以上入口不暴露管理操作。Skill 只读文本，MCP 只接收约定格式的单文件 Python 工具。详见 [Skill](../tools/hot-plugins/SKILLS.md) 和 [MCP](../tools/hot-plugins/MCP.md)。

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
