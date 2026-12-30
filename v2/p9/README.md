# P9 常驻测试件写入桥

仅限 Windows、NX 1872 和新建的未保存毫米测试件。独立 DLL 复用 resident/Bridge.cs 的读通道及 15 分钟授权。原只读 DLL 无写入逻辑。不要在生产会话试用，先保存手头工作。写入期间保持测试件为工作件和显示件，不进行人工编辑。

## 编译与加载

在 v2 目录，具备 .NET Framework x64 编译器和已安装的 NXOpen 程序集时运行以下 PowerShell 命令。使用新的输出目录，不覆盖已加载的 DLL。

~~~powershell
$nx = $env:UGII_BASE_DIR
$p = '.\.venv\Scripts\python.exe'
$out = Join-Path $env:TEMP ('P9-' + [guid]::NewGuid())
.\p9\build.ps1 -Root $nx -OutDir $out
~~~

在 NX 按 Ctrl+U 加载输出的 NxakTestWriter.dll。默认拒绝。选是会新建一件 p9test_ 开头的未保存零件。仅在该测试会话的 15 分钟内，同一 Windows 用户下有本地文件权限的客户端可提交受限计划。再次加载同一 DLL 会撤销本次授权。关闭只读桥与撤销此桥是独立操作。

~~~powershell
& $p -m p9.client --root $nx discover
$profile = Read-Host '填写当前 NX 进程对应的 profile'
& $p -m p9.client --root $nx --profile $profile status
& $p -m p9.client --root $nx --profile $profile profile
~~~

最后一条打印独立 mcpServers 配置。只向受信任客户端添加 nxak_p9 条目，每次重新加载都要选择新 profile。若客户端直接调用脚本，使用 v2 虚拟环境及 p9/client.py 的绝对路径。不要上传会话目录。当前用户可访问该目录，本实现不隔离同一 Windows 账号下的进程。

## MCP 调用

1. p9_status 返回授权状态、进程、零件标签、剩余额度、seq 和一次性 request_id。先核对工作件。
2. p9_submit 原样带入 request_id 和 seq。mode 默认 preview，执行测量后整批撤销。keep 在内存中保留。undo 配空数组，仅可撤销上一次符合条件的保留批次。发起撤销前再次查询状态。
3. p9_receipt 使用原 request_id 查回执。submitted 仅表示已提交。unconfirmed 表示无法确认，不要重发写入。检查当前零件、回执和 NX 状态。进程退出时可能没有终态。旧 profile 可用于在本机查询历史回执。
4. p9_stop 按 request_id 请求中止，检查点在每个零件前后，不能打断单个 NXOpen 调用。完成后不追溯撤销。p9_release 撤销授权，不清空已保留的零件。
5. 若状态为 rollback_uncertain、unknown、changed、locked 或工作件不符，停止提交并核对原测试件。切换目标后不跨件撤销。前一件可能留有部分几何。确认现场后释放会话，另开新测试件。

示例 steps 如下。首件基准点位于 X=0（法兰以圆心为基准）。后续按已有实体的实测最右边界沿 +X 排列，相邻包围盒留出 20 mm 间距，容差 0.001 mm。每步一个单独实体。

~~~json
[{"shape":"box","l":40,"w":30,"h":20},{"shape":"shaft"},{"shape":"flange"}]
~~~

- box 沿 +X、+Y、+Z，长宽高分别为 1 至 100 mm，最多三位小数。
- shaft 固定沿 +X，直径 20 长 10、直径 12 长 20。体积 1720π mm³。
- flange 固定沿 +Z，外径 80、内径 30、厚 10。节圆直径 60，首孔在 +X，均布四个直径 8 的通孔。体积 13110π mm³。
- 每计划 1 至 12 步，最多 32 个同时存在的实体，每会话最多尝试 150 步，预览和失败也占额度。每步核对包围盒和体积，限差 0.001 mm 和 0.1%。不接受外部文件路径、脚本、自由表达式或既有实体编辑。
- 请求发布使用本机受限目录和独占文件。请求需在 15 秒内被领取。NX 会话断开后不会自动重放。客户端断开不会自动中止已领取的计划。P9 v2 客户端与新 DLL 配套使用。请求内容先写完，再以不覆盖的原子重命名发布序号。发布前中断不占用序号，原请求 ID 不复用。旧回执仍可离线读取。遇到未知结果禁止手动删除记录重跑。

## 独立进程实机测试

下列命令会启动独立 NX 进程，占用许可。只使用新的本地目录。无需人工加载前台插件。

~~~powershell
$lab = Join-Path $env:TEMP ('p9lab-' + [guid]::NewGuid())
.\p9\test-nx.ps1 -OutDir $lab
& $p -m p9.faults "$lab\TestHost.exe"
~~~

TestHost.exe 是单独的测试宿主，测试钩子不在插件 DLL 内。完整验收会创建长方体并撤销，创建三种零件并撤销，再验证最大长方体与法兰的间距并撤销，随后执行 10 批各 10 步预览并释放。故障测试覆盖停止、撤权、写后抛错和中途切换零件。最后一项故意保留原测试件中的一个未保存实体，验证不误撤销其他件。独立进程退出后不保存任何零件。

## 回退

通过 p9_release 或再次运行活跃的写入 DLL 停止授权，移除客户端 nxak_p9 配置。确认测试件后自行决定保留或关闭。若需要更新已加载的程序集，保存工作并重新启动 NX，使用新的输出目录重新编译。原只读桥及后台建模配置可继续独立使用。

## 断线后核对批次

保留原 profile 与 seq。丢失请求 ID 时，可用 p9_recover(seq) 查询该序号实际占用者的回执。多个客户端争用时请核对返回的 ID。命令行示例如下。

~~~powershell
& $p -m p9.client --root $nx --profile $profile recover --seq 0
~~~

此操作只读本机记录，授权结束后仍可用。若没有保留记录、索引不一致或返回 unconfirmed，停止提交并人工核对。断开客户端不会自动取消已发布的 keep。换件后若返回 rollback_uncertain，桥已锁定，核对原测试件后手动决定是否丢弃未保存的测试件，不在其他工作件撤销。

独立测试宿主用加速定时器触发实际到期回调。断线用例让提交预览的客户端进程退出，再由新客户端按序号读取结果。稳定性用例对 15 组三件模型逐组比对 20 次，并验证新增实体会改变快照。
