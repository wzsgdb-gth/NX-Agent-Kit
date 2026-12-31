# Windows 独立启动器

需要外部 Python 3.12 和可用的 py 启动器。解压到可信且可写的本地目录，双击 v2 下的 Start-V2.cmd。V1 用户仍从仓库根目录启动。只使用当前客户端需要的一套配置，避免重复工具名。

1. 选择 1 检查环境。v2_environment 为 false 表示尚未在本目录找到虚拟环境，检查结果可能来自外部解释器。
2. 选择 2 创建 v2/.venv 并安装 requirements.txt，然后执行 pip check 与 MCP 导入检查。只复用本启动器创建且仍带管理标记的环境。遇到其他 .venv 时请换新目录。需要联网或可用的本地依赖源。不会向 NX 内置 Python 或系统 Python 安装依赖。
3. 选择 3 验证本次生成的服务并在用户主目录的 .nxak-v2 下新建独立 JSON 文件。复制终端输出路径，按客户端要求导入 mcpServers，重载后查询 dev_discover_nx。配置含本机路径，请勿上传。多套安装需使用下面的 --root 命令。
4. 选择 4 执行离线测试，不启动 NX。实机步骤见 [验收单](NX1872_ACCEPTANCE.md)。
5. 退役前关闭相关客户端进程并移除对应 V2 配置。选择 5 并确认后仅将本启动器创建的环境改名为 .venv.retired-时间戳。可在确认无须恢复后自行清理。手工创建的环境、模型、配置、备份和适配数据均保留。恢复时先确认没有同名目录，再将原目录改回 .venv。
6. 选择 6 打开[桌面管理器](MANAGER.md)。需要先安装依赖，并在安装外部 Python 3.12 时保留 Tcl/Tk 组件。若缺少 Tk，仍可通过命令行操作。

7. 选择 7 检测适合后台任务的安装。如果有多个匹配项，按编号明确选择，留空取消。
   验证通过后在用户目录 .nxak-v2 下创建独立候选目录，输入配置为 nxak-profile.json。
   不会自动导入客户端、启动 UG 或验证许可。检查和修复参见[选版说明](PROFILE_CANDIDATE.md)。

## WorkBuddy 可选依赖

要使用包含窗口观察和对话框取消的 WorkBuddy 兼容入口，在 v2 目录执行
`py -3.12 -I bootstrap.py install --workbuddy`。首次安装或已使用选项 2 的环境均可。
它会在受管虚拟环境里安装并检查 psutil 和 pywin32，不激活插件、不修改客户端。
只用后台或文档查询可继续选择 2。仅通过依赖检查不能证明 UG 已连接。

## 其他命令

也可以在 v2 目录使用以下命令。py 不可用时用外部 Python 3.12 的完整路径替代 py -3.12。

~~~powershell
py -3.12 -I bootstrap.py check
py -3.12 -I bootstrap.py install
py -3.12 -I bootstrap.py profile --root 'D:\Siemens\NX1872'
py -3.12 -I bootstrap.py test
py -3.12 -I bootstrap.py manager
~~~

生成配置只验证 MCP 握手与工具列表。若检测不到 NX，请指定含 NXBIN 或 UGII 的安装根目录。若安装中断，不要删除现有目录中的用户文件。先确认 .venv 为本次创建，再将其移开重新安装。
