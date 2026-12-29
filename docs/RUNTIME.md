# 本机 Agent 如何接管 UG

## 技术路线

作者提供桥、工具定义、索引器、示例和适配流程。用户自己的 Agent 负责理解需求，按本机版本查证 API，选择执行方式，维护本地副本，测量结果。无需作者预先为每个版本写一套工具。

- nx_api → src/api_service.py → api_lookup.py → 本机文档和 SQLite。提供 .NET 声明与 C++ 类名线索。检索结果不能证明 Python 绑定存在。
- nx_runtime → agent.py serve → 当前副本 src/launch_nx_mcp.py → AdaptiveServer。nx_toolbox 查看隐藏原因，重新请求 tools/list 更新可见工具。外部 Python 运行 MCP，NX 自带解释器运行 NXOpen。
- 通用适配先查文档，再用目标版本的只读 Journal 核实 Python 类型、参数和重载。无法观察的签名标为未知。仅在获准维护框架时将版本差异放入 .local/variants，新副本验证后再激活。普通扩展任务只改 .local/extensions 下的副本和已授权配置，若需要改核心则报告阻塞。命令见根目录 AGENTS.md。

## 验证层次

| 现象 | 下一步 |
|---|---|
| 双服务自检通过，客户端看不到工具 | 检查客户端是否加载了本次生成的两项配置并重载。 |
| `nx_status` 报 `NX_BRIDGE_UNAVAILABLE` | 检查实时桥和工作区。只创建独立新件时可直接测试后台任务。 |
| Runner 初始化失败或无结果文件 | 在本机检查任务目录的 `nx.log`、授权状态与临时目录写入权限。不要上传原始日志、许可地址或环境变量。 |
| 请求中断，结果未知 | 按原任务编号查询状态并检查文件。确认没有重复建模风险后再决定下一步。 |

## 后台新建和批量

无需现有 GUI 或 TCP 桥。检查所选 NXBIN/run_journal.exe 和本机许可。内置提交工具只接收长、宽、高。批量长方体需由 Agent 逐行提交，不直接接收 CSV。请保持本次 MCP 会话直到任务结束。固定块示例依次调用以下工具。

1. nx_background_submit 传入 {"length":100,"width":60,"height":20}，保存返回的 task_id。缺少 Runner 时该工具会隐藏。
2. nx_background_status 传入 {"task_id":"实际编号"}，等待终态。若中断或状态不明，先检查产物，不自动重放。
3. nx_background_result 使用同一编号。查看 NX_MCP_WORKSPACE/background_tasks/编号 下的 state.json、journal.py、result.json 和 model.prt。检查 geometry_verified、重开后的实体数和包围盒。长宽高乘积只是理论体积，实际体积需另调质量属性。

其他形状由 Agent 生成独立 Journal。先执行 SETUP.md 的环境同步，再创建任务。

~~~powershell
$job = New-Item -ItemType Directory -Path (Join-Path $env:NX_MCP_WORKSPACE ([guid]::NewGuid().ToString()))
$runner = Join-Path $env:UGII_BASE_DIR 'NXBIN\run_journal.exe'
$job.FullName
~~~

把经检查的 journal.py 写入新目录，使用该任务内的绝对输出路径。每件单独运行，默认串行。

~~~powershell
Push-Location $job.FullName
try {
    & $runner "$($job.FullName)\journal.py" *> journal.log
    $LASTEXITCODE | Set-Content exit-code.txt
    Get-Content journal.log -Tail 30
} finally { Pop-Location }
~~~

脚本按本机证据建模，保存 PRT，按需导出 STEP，写 result.json。重开复核单位、尺寸、体积、实体数与容差。STEP 应等待文件结束标记和大小稳定，设置超时。不要把退出码、文件存在或代码生成当作几何验证。通用脚本通过终端运行，不能把任意脚本传给固定块接口。

## 实时操作当前模型

1. 确认目标版本和工作区。已有窗口若未继承 NX_MCP_WORKSPACE，先核对桥实际目录和用户文件状态。不要强退 NX。首次建议从已同步环境的终端启动专用空白 NX。
2. 在根目录运行虚拟环境的 python agent.py status，取得当前入口。默认 src/nx_bootstrap/setimer_host.py。NX 按 Alt+F8，浏览该文件，编辑后点 ▶ 一次。在同一会话只加载一套桥。
3. MCP 经回环 TCP 发送请求，SetTimer 回调处理 NXOpen。调用 nx_status、nx_toolbox，核对目标会话与工作部件。连接失败先排查日志、解释器、工作区及旧桥，不影响独立后台路径。
4. 只在已授权目标上调用可见工具。修改已有模型先保留副本。未经确认不覆盖原文件。保存后重新检查，记录实测值与日志。切换版本后重载客户端并在新会话重新绑定。实时桥无法访问未保存零件时，不用后台打开旧磁盘文件冒充当前状态。
