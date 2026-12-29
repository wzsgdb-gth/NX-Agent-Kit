# NX-Agent-Kit V2 · 独立核心实验版 · P3 第一批

本目录可以单独运行。V1 继续使用原有入口。V2 提供按需启用的文档、会话、检查、计算和建模准备服务，尚未在 Windows 或 NX 1872 实机验收。请用测试零件副本，勿用于生产。

[逐项迁移清单](MIGRATION.md) 记录 126 个运行时声明和 7 个文档入口。V2 目前有 17 个工具，含 2 个新入口。保留原有 runtime 配置时仍只加载 2 项。

| serve.py 参数 | 工具数 | 用途 |
|---|---:|---|
| api --root 安装目录 | 5 | 环境、索引、检索、重载标识和同级成员 |
| runtime | 2 | 会话状态、工作零件统计 |
| inspect | 7 | 集合探测、草图、几何体、特征、图纸和特征异常 |
| plan | 2 | 分拣推杆节拍、滚筒转速与轨迹 |
| model | 1 | 在本机准备待确认的测试长方体尺寸 |

## 模块与边界

| 模块 | 实现 | 当前范围 |
| --- | --- | --- |
| MCP 服务 | serve.py | 使用 Python MCP SDK 的 FastMCP，通过 stdio 启动 |
| 工具注册和路由 | serve.py | 五个服务按需启动，每个进程只注册本组工具 |
| 本机通信 | channel.py | IPv4 回环、动态端口、单次连接、随机挑战、双向 HMAC、32 KiB 消息体上限 |
| NX 内部执行 | nxak2_journal.py | 只读桥查询工作零件和特征，建模实验通过单独的 box_journal.py 手动操作 |
| 文档检索 | catalog.py | 提取 .NET XML 成员标识和 HXX 类型线索，SQLite 事务重建 |

这是自建的 NX 连接层，依赖 MCP SDK 和西门子 NXOpen。没有移植 V1 的第三方桥接器，也没有加载第三方技能或知识库。暂不支持自动建模、CAM、常驻监听或完整 V1 工具兼容。

## 准备与离线测试

在本目录打开 Windows PowerShell。外部 Python 与 NX 内置环境分开安装，切勿把外部依赖装进 NX。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试会启动真实 MCP 子进程和本机 TCP 连接。文档与 NX 会话均为模拟数据。测试日志中的零件统计不能当作实机结果。NX 内部三个文件仅做了 Python 3.7 语法检查，实际解释器和 NXOpen 绑定仍需核对。

## 实机只读自检

1. 关闭其他测试客户端。在空闲 NX 会话打开测试件副本，先保存工作。
2. 在本目录运行 `.\.venv\Scripts\python.exe probe.py`，等终端提示后，90 秒内在 NX 通过 Alt+F8 播放本目录的 `nxak2_journal.py`。保留同目录的 channel.py。
3. 脚本依次调用 nx_status 和 nx_part_info。对照 NX 核对数量。没有工作零件时只能确认连通。若失败，记录版本及去敏错误，不要上传会话文件。

Journal 在前台同步等待，期间界面可能暂时无响应。成功返回零件信息后立即退出，否则接收窗口约 30 秒，进行中的请求可能延长等待。再次读取需要重新播放。退出时会清理会话文件。若异常中断，先确认旧 Journal 已结束，再移除残留的 `%USERPROFILE%\.nxak-v2\live-default.json`。

该文件含临时密钥，仅限本人读写。Windows 上请检查用户目录 ACL。消息认证不提供加密，无法隔离同账号下的其他程序。仅在可信本机使用，一次只连一个会话。

## 接入 Agent

以下为支持 mcpServers 的客户端配置示例。替换项目与 NX 安装目录，按需启用服务。请避免与 V1 同名工具同时加载。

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

## 使用新增服务

复制上面的 runtime 配置，将服务名改为 nxak2_inspect、nxak2_plan 或 nxak2_model，并把最后一个参数 runtime 改成对应的 inspect、plan 或 model。用完关闭不需要的服务。

- inspect 使用同一个只读 Journal。先查询集合和特征，最后再调用 nx_part_info，因为它会结束监听。集合探测仅确认属性存在。清单只返回前 50 项，超出会标记 partial。名称最多 32 个可打印字符，标识仅在当前会话使用。结果可能包含内部命名，请注意隐私。nx_feature_health 中缺失的诊断为 null，不能当成零错误或完整质量检验。
- plan 不启动 NX。分拣计算从包裹前缘触发计时，以中心到达时完全伸出为目标。若 feasible 为 false，时间表只表示目标。滚筒按无滑移计算，传动比为电机与滚筒转速绝对值之比。两项均未模拟接触、加速度或驱动能力。
- api 的 dev_api_detail 与 dev_api_related 接收 qualified_name，如 M:Demo.Add(Int32)。前者按完整名称找重载，后者按父级范围找成员，最多 25 条。结果只提供标识和来源。

### 长方体实验（会修改当前零件）

1. 在 model 服务调用 prepare_test_box，传入 length、width、height，例如 100、60、20，单位 mm。只创建一份待处理 JSON，已有请求会拒绝覆盖。
2. 在 NX 中新建无几何体的毫米制测试零件。核对当前工作零件，结束只读 Journal，用 Alt+F8 单独播放 box_journal.py。核对弹窗尺寸后再确认。拒绝会消耗本次请求。若需放弃尚未播放的请求，可删除自己用户目录下的 .nxak-v2/pending-box.json。
3. 目标是在原点创建一个长方体，不自动保存、不做布尔运算。创建异常时尝试撤销。实机需要确认弹窗、单位、实体数量、尺寸和撤销行为。若发生异常，请检查模型并关闭测试件，不保存。切勿在生产零件中使用。

## 来源与迁移记录

旧版 DEV-A 至 DEV-F 共 246 条校验记录匹配。对其中 66 个 Python 文件与 V1 非资源区 Python 文件做连续十行文本比对，忽略空白、空行与整行注释，未发现相同片段。此检查覆盖有限，不能证明原创或授权完整。旧包的授权说明仍有待核实之处，本目录没有导入旧交付包源码。保留仓库原有许可证与第三方声明。

迁移顺序为先核对真实 NX 文档和只读会话，再逐项对照 V1 的调用参数、结果、权限和失败行为。写操作与扩展加载需单独验收。通过前保持 V1 默认入口不变。
