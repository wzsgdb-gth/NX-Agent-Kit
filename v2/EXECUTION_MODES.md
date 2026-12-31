# 前台执行配置

在隔离的 MCP 客户端中只启用一份配置，关掉其他 NX 写入入口。配置限定这一个 MCP 服务的工具菜单，无法限制客户端自行运行其他进程或同账号修改本地文件。普通创建任务使用 task_journal.py。预审批次仅使用 [authorized_journal.py](AUTHORIZED.md)。两个入口均须在 NX 测试件中确认。默认只读，未提供无人值守授权。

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
2. 在目标 NX 安装中播放 nxak2_journal.py。运行预览命令，核对安装标识、进程号、工作件标签、全部步骤、坐标、尺寸和预期体积。核对无误后由本人将本次 digest 填入第二条命令。预览、授权和 MCP 提交时均需要有效的只读窗口，超时则重新播放。
3. 将 batch.local.json 导入隔离客户端，调用 stage_reviewed_batch。此入口没有参数，拒绝替换步骤。收到 pending_manual_review 后结束只读窗口，播放 authorized_journal.py，核对完整计划、NX 弹窗和实际工作件后再决定是否执行。执行后重新测量核对实体和尺寸。

~~~json
{"ops":[{"op":"sphere","params":{"d":20,"center":[0,0,0]}},{"op":"sphere","params":{"d":10,"center":[25,0,0]}}]}
~~~

~~~powershell
& $py execution_modes.py --root $nx --mode batch --plan ops.json
& $py execution_modes.py --root $nx --mode batch --plan ops.json --approve '替换为本人核对过的摘要' --write batch.local.json
~~~

- 每次授权冻结步骤、安装、进程和工作件标签。授权与待办各自有效 15 分钟，在更早的截止时间停止。旧版只读 Journal 缺少进程号，请先更新全部 V2 文件并重新预览。进程号和工作件标签可能被复用，切换会话后请重新生成授权。
- 使用 [新版常驻只读插件](resident/README.md) 时，预览与批准两条命令均附加相同的 `--resident res…`（替换为实际标识）。也可在 read 模式使用。程序不会退回其他实例。常驻插件仅提供读取和身份检查，写入仍由独立 Journal 在 NX 内执行。结束只读连接不能代替撤销已提交的任务。
- 提交前可运行 `python execution_modes.py --revoke-grant 审批编号`。编号为配置中 --grant 后的 64 位值。提交后按 [批次操作说明](AUTHORIZED.md) 使用 task_id 停止或撤回。标记生效需以回执为准。授权只领取一次，即使提交失败也不要自动重试。
- 仅在可信本机使用。配置、审批文件和模型参数留在本地。摘要用于检查步骤一致性，无法确认操作者身份。升级前请先处理旧待办并关闭旧版服务。NX 1872 实机待验收。
