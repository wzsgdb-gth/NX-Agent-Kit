# NX MCP Adaptive · 多版本工具发现原型

基于 NX 1872 项目。当前仅提供 Windows Python Journal 桥，外部服务使用 Python 3.12。适配目标是能运行该 Journal 的 NX 版本。尚未完成跨版本实机验收。请在独立目录和测试零件上试用，保留原安装。

## 自适应使用

1. 按下文安装。使用同一份发布包里的 Journal 和服务，旧桥不支持新增的会话查询。客户端条目可命名为 nx_adaptive。
2. 运行 nx_toolbox。state 为 connected 时查看 nx_version、python、work_part、visible 和 hidden。api_checks 列出做了额外检查的工具，具体失败原因见 hidden。
3. 打开零件、切换 NX 或加载模块后重新获取工具列表。服务端每次 tools/list 都会重查，缓存列表的客户端可能需要重载 MCP。本版没有主动推送列表变化。只跟随当前 bridge.json 指向的会话，不支持同时指定多台 NX。
4. 断开连接、协议不匹配或探测超过 3 秒时保留诊断和本地工具。nx_status 是连接诊断入口，离线时会报连接错误。工具可见不代表许可证、参数、零件或结果已验证。

服务端默认隐藏 nx_exec、nx_script_execute、nx_gui_script、nx_batch。仅在可信环境中按需设置 NX_MCP_ENABLE_SCRIPT_EXECUTION=1 并重启 MCP。此开关只限制 MCP 入口，不是 NX 进程沙箱，也不会禁用其他写入工具。

[适配范围和测试](docs/adaptive.md) · [上游与修改记录](THIRD_PARTY_NOTICES.md)

通过支持本地 stdio MCP 的客户端操作 Windows 上的 Siemens NX。项目提供几何查询、零件建模、装配、创建工程图纸张和部分运动仿真接口。工程图、脚本执行和仿真的支持范围见 [架构与功能范围](docs/architecture.md)。

## 安装

准备可正常启动的 **Siemens NX 1872**、有效的 Siemens 许可证、**64 位 Python 3.12** 和支持本地 stdio MCP 的客户端。其他 NX 版本需要另行验证。

打开克隆或解压后的仓库根目录，在 PowerShell 中运行：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

如果没有 `py` 启动器，用本机 Python 3.12 的 `python.exe` 执行第一条命令。依赖安装到 `.venv`，NX 内的 Journal 使用 NX 自带的 Python。

## 连接 NX

1. 启动 NX。按 **Alt+F8** 打开 Journal 播放界面，选择仓库中的 `src\nx_bootstrap\setimer_host.py` 并运行。出现 `READY` 时，桥已启动，可在 `logs\runs\setimer_host.log` 中确认。
2. 将 [mcp.json.example](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/mcp.json.example) 中的 `nx_adaptive` 条目合并到客户端的 MCP 配置。把 `command` 和 `args` 中的路径换成自己的绝对路径。JSON 中每个反斜杠写成两个。重新加载客户端配置。
3. 在客户端调用 `nx_status`。可给客户端发送“调用 `nx_status`，告诉我 NX 版本和当前工作零件”。接着可用 `nx_list_bodies` 查看当前零件中的实体，或用 `nx_capabilities` 查看桥接能力。

模型和任务文件默认存放在仓库根目录的 `workspace`。如需指定其他绝对路径，请在启动 NX 的环境和 MCP 客户端配置中设置相同的 `NX_MCP_WORKSPACE`。关闭 NX 会结束桥接。每次重启 NX 后重新播放 Journal。

## 可选功能

- 后台建模原型 `nx_background_submit` 需要在 MCP 客户端的 `env` 中设置 `UGII_BASE_DIR`，指向包含 `NXBIN\run_journal.exe` 的 NX 安装根目录。后台进程继承本机的许可环境。
- 使用 `nx_gui_observe_pywinauto` 前，在同一个虚拟环境中执行 `.\.venv\Scripts\python.exe -m pip install -r requirements-gui.txt`。
- 运动仿真等操作需要相应的 NX 模块、许可证及已经准备好的模型。建议在测试零件上先试用写入类工具。

只在可信的本机账户中使用此服务。脚本和 GUI 工具以当前账户权限运行。桥接描述文件 `%LOCALAPPDATA%\nx-mcp\bridge.json` 含当前会话令牌。

## 自检与排查

```powershell
.\.venv\Scripts\python.exe tests\smoke_stdio.py
```

自检通过 stdio 完成握手，使用临时本机模拟桥验证会话切换，无需启动 NX。实际连接用客户端调用 `nx_status` 验证。

| 现象 | 检查 |
| --- | --- |
| 客户端启动 MCP 失败 | 用配置里的 Python 路径运行自检，确认依赖装在该环境中。 |
| `nx_status` 无法连接 | 确认 NX 仍在运行、桥日志出现 `READY`，并且客户端与 NX 使用同一 Windows 用户。若同一 NX 会话已加载旧桥，先退出该会话再重新启动。 |
| 工具无法读取输入文件 | 确认输入文件位于两端共同使用的 `NX_MCP_WORKSPACE` 内。 |

## 上游与许可

项目采用 [GPL-3.0](LICENSE-GPL-3.0)，各复用组件的声明见 [第三方来源与许可](THIRD_PARTY_NOTICES.md)。Siemens NX 和 NXOpen 由使用者自行安装。

