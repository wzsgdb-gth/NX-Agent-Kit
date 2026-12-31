# NXAK 01.1 · 目标电脑 Agent 操作说明

本包独立提供 Windows NX 安装识别。保留旧版体检入口。用户可双击 Check-NX.cmd 或把本地安装目录拖到该文件上。Agent 应在本包目录运行以下命令，读取单个 JSON 对象。需要本机允许执行受信任的 PowerShell 脚本。无需 Python、V1、RC2 或管理员权限，不修改系统策略。

~~~powershell
powershell.exe -NoProfile -File .\Discover-NX.ps1 -Json
~~~

指定目录时在命令末尾添加 -Root "D:\Siemens\NX"。仅扫描指定位置，仍核对运行的 ugraf 进程。自定义路径未登记且未运行时可能需要用户提供一次目录。仅处理本地盘符路径。报告含本机路径，留在本机。

## Agent 决策表

检查退出状态、JSON 格式与 schema=1。失败时停止。读取 warnings，核对候选来源。不得把进程推断为已连接的桥，不得直接执行发现的文件。所有结果均未授权写入。

| next_action | 下一步 |
|---|---|
| provide_install_root | 提示提供安装根目录，重新只读扫描 |
| select_installation | 没有活动进程且有多个候选，使用用户已指定的版本或请其选择 |
| await_matching_session | 只报告候选，等待目标 NX 会话 |
| select_session | 多个进程，明确目标并核对桥绑定前停止 |
| resolve_session_mismatch | 检查进程访问状态和目标目录，不套用其他安装的配置 |
| verify_bridge_read_only | 若已配置可信只读桥，核对会话、工作件、安装路径和实际构建，无法核对时报告待连接 |
| 未知动作 | 停止并报告版本差异 |

这是文件和进程层的发现工具。磁盘版本可能与已启动会话不同。未提供配置写入、桥加载、接口修补或自动执行。在本机运行 Test-Discovery.ps1 可验证模拟路径和进程选择逻辑。退出后无常驻服务，直接使用原体检程序即可回退。
