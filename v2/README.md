# NX-Agent-Kit V2 · 独立核心实验版

本目录可以单独运行。V1 继续使用原有入口。V2 只提供文档检索和两项只读会话查询，尚未在 Windows 或 NX 1872 实机验收。请用测试零件副本，勿用于生产。

## 模块与边界

| 模块 | 实现 | 当前范围 |
| --- | --- | --- |
| MCP 服务 | serve.py | 使用 Python MCP SDK 的 FastMCP，通过 stdio 启动 |
| 工具注册和路由 | serve.py | api 与 runtime 分进程，分别固定注册 3 项和 2 项 |
| 本机通信 | channel.py | IPv4 回环、动态端口、单次连接、随机挑战、双向 HMAC、32 KiB 消息体上限 |
| NX 内部执行 | nxak2_journal.py | 调用线程读取工作零件状态、几何体和特征数量，禁止任意脚本 |
| 文档检索 | catalog.py | 提取 .NET XML 成员标识和 HXX 类型线索，SQLite 事务重建 |

这是自建的 NX 连接层，依赖 MCP SDK 和西门子 NXOpen。没有移植 V1 的第三方桥接器，也没有加载第三方技能或知识库。暂不支持自动建模、CAM、常驻监听或完整 V1 工具兼容。

## 准备与离线测试

在本目录打开 Windows PowerShell。外部 Python 与 NX 内置环境分开安装，切勿把外部依赖装进 NX。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试会启动真实 MCP 子进程和本机 TCP 连接。文档与 NX 会话均为模拟数据。测试日志中的零件统计不能当作实机结果。NX 内部两个文件仅做了 Python 3.7 语法检查，实际解释器和 NXOpen 绑定仍需核对。

## 实机只读自检

1. 关闭其他测试客户端。在空闲 NX 会话打开测试件副本，先保存工作。
2. 在本目录运行 `.\.venv\Scripts\python.exe probe.py`，等终端提示后，90 秒内在 NX 通过 Alt+F8 播放本目录的 `nxak2_journal.py`。保留同目录的 channel.py。
3. 脚本依次调用 nx_status 和 nx_part_info。对照 NX 核对数量。没有工作零件时只能确认连通。若失败，记录版本及去敏错误，不要上传会话文件。

Journal 在前台同步等待，期间界面可能暂时无响应。成功返回零件信息后立即退出，否则接收窗口约 30 秒，进行中的请求可能延长等待。再次读取需要重新播放。退出时会清理会话文件。若异常中断，先确认旧 Journal 已结束，再移除残留的 `%USERPROFILE%\.nxak-v2\live-default.json`。

该文件含临时密钥，仅限本人读写。Windows 上请检查用户目录 ACL。消息认证不提供加密，无法隔离同账号下的其他程序。仅在可信本机使用，一次只连一个会话。

## 接入 Agent

以下为支持 mcpServers 的客户端配置示例。替换项目与 NX 安装目录，按需启用一个或两个服务。请避免与 V1 同名工具同时加载。

```json
{
  "mcpServers": {
    "nxak2_api": {
      "command": "D:/NX-Agent-Kit/v2/.venv/Scripts/python.exe",
      "args": ["D:/NX-Agent-Kit/v2/serve.py", "api", "--root", "D:/Siemens/NX1872"]
    },
    "nxak2_runtime": {
      "command": "D:/NX-Agent-Kit/v2/.venv/Scripts/python.exe",
      "args": ["D:/NX-Agent-Kit/v2/serve.py", "runtime"]
    }
  }
}
```

- 文档服务依次调用 dev_environment、dev_api_index、dev_api_search。环境结果含本机安装路径，发给外部模型前请留意隐私。默认读取 NXBIN/Managed 下的 NXOpen*.xml 与 UGOPEN/NXOpen 下的 *.hxx。只使用可信安装目录。单文件最大 96 MiB。
- 索引保存在用户目录的 .nxak-v2/docs.sqlite。切换安装或升级后手动重建。重建失败可能保留旧数据。搜索每次最多 25 条，HXX 只做启发式匹配，结果不能证明 Python 调用可用。
- 运行服务需要在播放 Journal 后及时调用 nx_status、nx_part_info。使用 Agent 时不要同时运行 probe.py，二者会争用会话。

## 来源与迁移记录

旧版 DEV-A 至 DEV-F 共 246 条校验记录匹配。对其中 66 个 Python 文件与 V1 非资源区 Python 文件做连续十行文本比对，忽略空白、空行与整行注释，未发现相同片段。此检查覆盖有限，不能证明原创或授权完整。旧包的授权说明仍有待核实之处，本目录没有导入旧交付包源码。保留仓库原有许可证与第三方声明。

迁移顺序为先核对真实 NX 文档和只读会话，再逐项对照 V1 的调用参数、结果、权限和失败行为。写操作与扩展加载需单独验收。通过前保持 V1 默认入口不变。
