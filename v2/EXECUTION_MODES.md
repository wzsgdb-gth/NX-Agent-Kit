# 前台执行配置

在隔离的 MCP 客户端中只启用一份配置，关掉其他 NX 写入入口。配置限定这一个 MCP 服务的工具菜单，无法限制客户端自行运行其他进程或同账号修改本地文件。所有写入仍由本人在 NX 测试件中播放 task_journal.py 并确认。默认只读，未提供无人值守授权。

| 模式 | 可用入口 | 写入边界 |
|---|---|---|
| read | nx_status、nx_part_info | 无建模入口 |
| confirm | 只读入口和 nx_box、nx_sphere、nx_cylinder、nx_cone | 仅提交独立实体，每项在 NX 内确认 |
| batch | 只读入口和无参数的 stage_reviewed_batch | 仅可提交一次已审阅的固定步骤，NX 内再确认整批 |

## 生成隔离配置

在 v2 目录用已有 V2 虚拟环境运行。选择对应命令，输出文件只新建。读取状态需要播放 nxak2_journal.py，nx_part_info 会关闭本次只读监听。

~~~powershell
$py = '.\.venv\Scripts\python.exe'
$nx = 'D:\Siemens\NX1872'
& $py execution_modes.py --root $nx --write read.local.json
& $py execution_modes.py --root $nx --mode confirm --write confirm.local.json
~~~

## 限定批次

1. 在空白毫米测试件中保存一个本地计划文件 ops.json。每步仅限独立新增 box、sphere、cylinder、cone、shaft、tube、vpulley，整批 1 至 12 步。以下是两个独立球体。
2. 在目标 NX 安装中播放 nxak2_journal.py。运行预览命令，核对安装标识、工作件标签、全部步骤、坐标、尺寸和预期体积。核对无误后由本人将本次 digest 填入第二条命令。预览、授权和 MCP 提交时均需要有效的只读窗口，超时则重新播放。
3. 将 batch.local.json 导入隔离客户端，调用 stage_reviewed_batch。此入口没有参数，拒绝替换步骤。收到 pending_manual_review 后结束只读窗口，播放 task_journal.py，核对 NX 弹窗和实际工作件后再决定是否执行。执行后重新测量核对实体和尺寸。

~~~json
{"ops":[{"op":"sphere","params":{"d":20,"center":[0,0,0]}},{"op":"sphere","params":{"d":10,"center":[25,0,0]}}]}
~~~

~~~powershell
& $py execution_modes.py --root $nx --mode batch --plan ops.json
& $py execution_modes.py --root $nx --mode batch --plan ops.json --approve '替换为本人核对过的摘要' --write batch.local.json
~~~

- 每次授权冻结步骤、安装标识和工作件标签，15 分钟内仅能领取一次。提交失败也可能已消耗授权，先核查待处理任务和回执，不自动重试。待处理任务沿用原 Journal 的独立 15 分钟有效期。
- 配置中的 --grant 对应用户目录 .nxak-v2/approvals 下同名 JSON。未领取时可先停止服务，再删除该文件撤销。领取后保留 .claimed 标记，已进入待处理阶段的任务须在 NX 确认框拒绝。配置、授权文件及模型参数只保留在本机。
- 同一安装的不同 NX 进程可能复用工作件标签。此版本没有跨进程唯一身份保证，仅在单一测试会话使用。会话改变后请重新预览并生成授权。摘要用于检查步骤一致性，不能证明操作者身份。仍需人工核对测试件。未在 NX 1872 实机验收。
