# NX-Agent-Kit V2 · 独立核心实验版 · P3 第二批

本目录可以单独运行。V1 继续使用原有入口。V2 提供按需启用的文档、会话、检查、计算和建模准备服务，尚未在 Windows 或 NX 1872 实机验收。请用测试零件副本，勿用于生产。

[逐项迁移清单](MIGRATION.md) 记录 126 个运行时声明和 7 个文档入口。V2 目前有 28 个工具，含 4 个新入口。保留原有 runtime 配置时仍只加载 2 项。

| serve.py 参数 | 工具数 | 用途 |
|---|---:|---|
| api --root 安装目录 | 5 | 环境、索引、检索、重载标识和同级成员 |
| runtime | 2 | 会话状态、工作零件统计 |
| inspect | 7 | 集合探测、草图、几何体、特征、图纸和特征异常 |
| plan | 2 | 分拣推杆节拍、滚筒转速与轨迹 |
| model | 1 | 在本机准备待确认的测试长方体尺寸 |
| files | 4 | 新建、打开、保存测试件，查询任务回执 |
| sketch | 7 | 创建、绘制、冻结、丢弃草稿和准备拉伸 |

## 模块与边界

| 模块 | 实现 | 当前范围 |
| --- | --- | --- |
| MCP 服务 | serve.py | 使用 Python MCP SDK 的 FastMCP，通过 stdio 启动 |
| 工具注册和路由 | serve.py | 七个服务按需启动，每个进程只注册本组工具 |
| 本机通信 | channel.py | IPv4 回环、动态端口、单次连接、随机挑战、双向 HMAC、32 KiB 消息体上限 |
| NX 内部执行 | nxak2_journal.py | 只读桥查询工作零件和特征，建模实验通过独立的 box_journal.py 或 task_journal.py 手动操作 |
| 文档检索 | catalog.py | 提取 .NET XML 成员标识和 HXX 类型线索，SQLite 事务重建 |

这是自建的 NX 连接层，依赖 MCP SDK 和西门子 NXOpen。没有移植 V1 的第三方桥接器，也没有加载第三方技能或知识库。暂不支持无人值守建模、CAM、常驻监听或完整 V1 工具兼容。

## 准备与离线测试

在本目录打开 Windows PowerShell。外部 Python 与 NX 内置环境分开安装，切勿把外部依赖装进 NX。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

测试会启动真实 MCP 子进程和本机 TCP 连接。文档与 NX 会话均为模拟数据。测试日志中的零件统计不能当作实机结果。NX 内部四个文件仅做了 Python 3.7 语法检查，实际解释器和 NXOpen 绑定仍需核对。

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

## 四孔底板验收步骤

仅用于本地测试。按上面的 runtime 示例分别配置 nxak2_files 和 nxak2_sketch，最后一个参数分别填 files 和 sketch。两个服务共享一个待确认任务。无需启动只读桥。每次需要 NX 执行时，在 NX 里按 Alt+F8 播放本目录的 task_journal.py，核对目标零件、单位和参数，逐页确认。可在任何一页取消。

1. 用 nx_create_part 提交 path 为 plate01.prt 的新件任务并播放 Journal。只接受简单文件名，目录固定为 `%USERPROFILE%\.nxak-v2\test-parts`。新建只用毫米，已有文件会被拒绝。也可以手动打开无几何体的毫米制测试件来单测拉伸。
2. 在同一 sketch 服务中调用 nx_create_sketch，记录返回的 sketch_id。以下绘制、完成和拉伸均传这个 ID。调用 nx_sketch_rectangle，corner1 为 `{"x":0,"y":0}`，corner2 为 `{"x":100,"y":60}`。
3. 调用四次 nx_sketch_circle，diameter 均为 8。center 依次取 (12,12)、(88,12)、(88,48)、(12,48)，格式同上。先调用 nx_finish_sketch，再调用 nx_extrude，distance 为 20。收到 pending_manual_review 说明尺寸已提交，NX 尚未执行。
4. 检查当前工作零件与显示零件一致，播放 Journal 并确认。用 files 服务的 nx_task_status 传入 nx_extrude 返回的 task_id 查询。检查 XY 朝向、实体数 1、外形 100 × 60 × 20 mm、4 个直径 8 mm 通孔，理论体积约 115978.76 mm³。当前程序只自动检查单一实体，尺寸和孔位需额外核对。
5. 需要保存时才调用 nx_save_part，必须额外指定 path 为 plate01.prt，播放 Journal 并确认。保存会写入当前文件。关闭测试件后可用 nx_open_part 同样提交并确认打开。

**限制与恢复**

- 仅支持 XY 草稿，使用 NX 默认新草图平面，实际平面和方向需要实机核对。外形可用矩形、按顺序闭合的严格凸多边形或圆。仅支持独立正向或反向拉伸，可设起始偏移。内圆须位于外形内且互不接触。任意曲线、已有实体切除与独立孔特征尚未接入。
- 草稿存在当前进程内，重启会丢失。最多 16 份，可用 discard_draft 丢弃。每份最多 64 条线和 33 个圆。nx_finish_sketch 冻结草稿，成功提交任务后移除草稿。
- 待处理文件位于 `%USERPROFILE%\.nxak-v2\pending-task.json`，有效期 15 分钟。过期后播放一次 Journal 会拒绝并清除过期请求。任务文件及 receipts 目录只限本人访问。只在可信本机使用，不要导入他人提供的任务文件。
- 回执可能为 pending_manual_review、review_or_execution、completed、cancelled、expired 或 failed。completed 只说明 Journal 执行结束。失败或崩溃后请查看 NX 和磁盘的实际状态，不要自动重试。拉伸失败会尝试撤销。文件操作没有自动回滚。长期停在 review_or_execution 时，先检查 NX 有无未处理弹窗。原有 prepare_test_box 使用独立流程，不提供该回执。

## 来源与迁移记录

旧版 DEV-A 至 DEV-F 共 246 条校验记录匹配。对其中 66 个 Python 文件与 V1 非资源区 Python 文件做连续十行文本比对，忽略空白、空行与整行注释，未发现相同片段。此检查覆盖有限，不能证明原创或授权完整。旧包的授权说明仍有待核实之处，本目录没有导入旧交付包源码。保留仓库原有许可证与第三方声明。

迁移顺序为先核对真实 NX 文档和只读会话，再逐项对照 V1 的调用参数、结果、权限和失败行为。写操作与扩展加载需单独验收。通过前保持 V1 默认入口不变。
