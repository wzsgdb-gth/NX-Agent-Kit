# Windows 独立启动器

需要外部 Python 3.12 和可用的 py 启动器。解压到可信且可写的本地目录，双击 v2 下的 Start-V2.cmd。V1 用户仍从仓库根目录启动。只使用当前客户端需要的一套配置，避免重复工具名。

1. 选择 1 检查环境。v2_environment 为 false 表示尚未在本目录找到虚拟环境，检查结果可能来自外部解释器。
2. 选择 2 创建 v2/.venv 并安装 requirements.txt，然后执行 pip check 与 MCP 导入检查。已有 V2 虚拟环境会复用，请先确认其来源。需要联网或可用的本地依赖源。不会向 NX 内置 Python 或系统 Python 安装依赖。
3. 选择 3 验证本次生成的服务并在用户主目录的 .nxak-v2 下新建独立 JSON 文件。复制终端输出路径，按客户端要求导入 mcpServers，重载后查询 dev_discover_nx。配置含本机路径，请勿上传。多套安装需使用下面的 --root 命令。
4. 选择 4 执行离线测试，不启动 NX。实机步骤见 [验收单](NX1872_ACCEPTANCE.md)。
5. 退役前关闭相关客户端进程并移除对应 V2 配置。选择 5 并确认后仅将本启动器创建的环境改名为 .venv.retired-时间戳。可在确认无须恢复后自行清理。手工创建的环境、模型、配置、备份和适配数据均保留。恢复时先确认没有同名目录，再将原目录改回 .venv。
6. 选择 6 打开[桌面管理器](MANAGER.md)。需要先安装依赖，并在安装外部 Python 3.12 时保留 Tcl/Tk 组件。若缺少 Tk，仍可通过命令行操作。

也可以在 v2 目录使用以下命令。py 不可用时用外部 Python 3.12 的完整路径替代 py -3.12。

~~~powershell
py -3.12 -I bootstrap.py check
py -3.12 -I bootstrap.py install
py -3.12 -I bootstrap.py profile --root 'D:\Siemens\NX1872'
py -3.12 -I bootstrap.py test
py -3.12 -I bootstrap.py manager
~~~

生成配置只验证 MCP 握手与工具列表。若检测不到 NX，请指定含 NXBIN 或 UGII 的安装根目录。若安装中断，不要删除现有目录中的用户文件。先确认 .venv 为本次创建，再将其移开重新安装。
