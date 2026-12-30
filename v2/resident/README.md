# 常驻只读连接原型

这是与默认 Journal 隔离的 Windows 实验入口。需在目标电脑用本机 NXOpen 程序集编译并验证。NX 1872 的 DLL 加载、重复调用、卸载、WinForms 消息泵与 NXOpen 调用时机均待实机确认。旧 Journal 和现有 MCP 服务继续使用原有入口。

## 编译与启动

从 v2 目录打开 Windows PowerShell。将安装目录改成与 UGII_BASE_DIR 一致的真实路径。使用匹配本机 NX 的 .NET Framework 编译器和程序集，以下仅为示例。输出到空目录，不要覆盖正在使用的 DLL。

~~~powershell
$nx = 'D:\Siemens\NX1872'
$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$out = Join-Path $env:TEMP ("nxak-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $out
& $csc /nologo /target:library /platform:x64 "/out:$out\NxakReadOnly.dll" /reference:System.Windows.Forms.dll "/reference:$nx\NXBIN\Managed\NXOpen.dll" "/reference:$nx\NXBIN\Managed\NXOpen.Utilities.dll" .\resident\Bridge.cs .\resident\NxPlugin.cs
if ($LASTEXITCODE -ne 0) { throw "Build failed" }
~~~

1. 在空闲 NX 测试会话通过执行外部程序的入口加载生成的 DLL。默认拒绝。在本机确认后开启 15 分钟只读授权，抄录 Listing Window 的 res 开头会话标识。授权范围为同一 NX 进程中的当前工作件，包括期间切换到的工作件。仅在测试环境使用。
2. 下列示例使用已安装 V2 依赖的外部 Python。用实际会话标识替换占位符。按需查询心跳，重复统计后监听保持开启。异常时不自动换用其他会话。
3. 用 nx_release 主动撤销，或在同一加载实例中再次执行入口。正常退出时插件尝试清理端点。若 NX 忙碌或阻塞，界面定时器可能无法及时执行，读请求会过期。确认 NX 已退出后再清除残留会话文件。

~~~powershell
$profileId = '替换为实际标识'
$py = '.\.venv\Scripts\python.exe'
& $py -m resident.client --root $nx --profile $profileId nx_status
& $py -m resident.client --root $nx --profile $profileId nx_part_info
& $py -m resident.client --root $nx --profile $profileId nx_release
~~~

如需 MCP，把最后一个参数换为 stdio，并将客户端工作目录设为 v2 的绝对路径。仅注册 resident_status、resident_part_info、resident_release。每次重新授权会换新标识，需更新客户端参数。

## 边界与验收

- 本机回环 TCP 端点使用 channel.py 的挑战和消息认证。每次请求独立短连接，监听器在授权期内保留。用户主目录 .nxak-v2 下的 live-res*.json 含明文密钥，切勿上传。文件权限无法隔离同账号的其他程序。
- 网络线程不调用 NXOpen。单槽最多等 1.5 秒，UI 定时器每 100 毫秒检查请求。每类对象统计超过 10000 个时返回错误。调用线程相同无法保证 NX 在模态对话框或编辑中允许读取，验收前仅在空闲测试件运行。
- 不执行脚本、不修改模型、不开放写入授权。离线测试在 Windows 编译 Bridge.cs 和 Offline.cs，模拟宿主与 Python 客户端交叉验证。Offline.cs 禁止编入插件。
- 验收时在空件和已有几何体的副本中分别核对计数。检查连续读取、授权过期、主动撤销、错误安装拒绝、重新授权旧标识失效、NX 退出清理及界面响应。失败时停止实验，回到默认只读 Journal。

## 查找会话与检查连续心跳

重新编译本批次插件后，在 v2 目录运行以下命令。第一条只读取当前用户目录中与所选安装匹配的候选配置，不连接 NX。请对照 NX 输出的完整 profile 再选择，即便只有一个候选也需显式指定。进程号提示和残留配置均不能证明会话有效。

~~~powershell
& $py -m resident.client --root $nx discover
$profileId = '替换为本次授权的完整标识'
& $py -m resident.client --root $nx --profile $profileId watch --samples 5
~~~

- watch 逐次调用主线程状态检查，默认 3 次，最多 20 次，成功后间隔一秒。首个失败会停止。nx_status 的 result 增加 session_pid 和 work_part_tag，无工作件时标签为 null。不要用单独的进程号或标签作为写入依据。
- 每个客户端实例串行处理请求，后续连接复核原端口、安装标识与凭据。只读请求在尚未发送时若连接或接收挑战失败，等待 100 毫秒后最多重连同一端点一次。发送后断开、认证失败、NX 忙碌或撤销时均不自动重发。
- 第二版协议将 profile 绑定到随机凭据摘要，响应带认证的 profile，心跳额外比对进程号。插件在一次授权期内拒绝重复请求编号，最多保留 16384 条，达到上限后停止接受新请求。授权到期由独立定时器停止监听，UI 线程不需要等待套接字。
- 旧插件的协议 1 仍可读取状态、统计和撤销，缺少进程标识及新版会话校验。每次重新授权均需手动选择新 profile。新版旧版请勿同时加载到同一 NX 进程。
