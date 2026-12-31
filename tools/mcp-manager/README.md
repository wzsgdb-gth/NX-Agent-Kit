# 第三方 MCP 按需管理

适用于可执行本机命令的 Agent。内置 nx_api、nx_runtime 继续按原方式工作。外部 stdio 工具只配置在本机清单，客户端不用注册管理器或各个后端。已有客户端直连项仍会暴露工具；先备份，确认迁移可用并经用户同意后再停用对应重复项，重载客户端。不要移除其他服务。

## 查找与配置

在仓库根目录执行 `python tools/mcp-manager/manage.py find 尺寸链`。仅查本机标签，不启动服务，无需额外依赖。留空查看前 5 项，自定义服务可按名称或 tags 搜索。找不到时换短关键词。enabled 仅表示配置状态，不表示已安装或实测可用。EngGate 是进程管理辅助程序，不作为独立业务工具注册。

实际调用需要独立的管理器环境。以下为 Windows PowerShell 示例，使用已安装的 Python 3.12。仅在用户同意安装后执行，不修改 NX 或主项目的 Python 环境。

~~~powershell
python -m venv .local/mcp-manager/venv
$py = ".local/mcp-manager/venv/Scripts/python.exe"
& $py -m pip install "mcp==1.29.0"
~~~

按 [源码索引](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/resources/mcp/README.md) 在独立扩展副本中准备所选后端和依赖。备份后向 `.local/mcp-manager/servers.json` 合并需要的条目。以下示例默认关闭，替换为实际绝对路径并核对授权后才改为 true。只允许可信的可执行文件，不允许命令行临时指定新程序；白名单限制工具名，不能隔离程序自身的行为。

~~~json
{
  "dimsift": {
    "enabled": false,
    "command": "D:/NX-Agent-Kit/.local/extensions/dimsift/venv/Scripts/python.exe",
    "args": ["-m", "dimsift.tolerance.mcp"],
    "allow": ["tolerance_stack"],
    "tags": "公差 尺寸链 配合"
  }
}
~~~

## 按需读取

~~~powershell
$mgr = "tools/mcp-manager/manage.py"
& $py $mgr tools dimsift stack
& $py $mgr schema dimsift tolerance_stack
# 按 schema 在本机准备 JSON 对象，确认参数和操作权限后再调用
& $py $mgr call dimsift tolerance_stack --input .local/input.json
~~~

每次只启动一个选中的 stdio 后端，进程内按页读取其目录（最多 40 页），只向 Agent 返回匹配的白名单名称，每次最多 5 个，用 `--offset 5` 翻页。按具体名称取参数，已有足够上下文可跳过重复查询。长输出仅显示前 1200 字符，完整 JSON 留在本机；截断的参数必须补读，敏感结果用完清理。默认不转发后端 stderr。超时或异常时先检查状态，禁止盲目重试写入。

命令结束即关闭本次连接。只适合独立请求，不承诺保留绑定文档、会话或事务。需要持续连接的服务请单独评估，不能假设多次调用共享状态。在线服务、写操作及任意代码执行仍需单独核对授权。停用时将 enabled 改回 false。脚本不是常驻 MCP 服务器，纯聊天客户端无法直接使用。
