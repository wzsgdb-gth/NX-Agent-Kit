# P5.4 一次确认后连续建模

本功能使用一个前台 NX Journal 执行一份已经冻结的独立建模计划。每批 1 到 12 项，共用一次确认与一个撤销标记。仅允许 box、sphere、cylinder、cone、shaft、tube、vpulley 的固定参数。不能提交任意 Python、修改既有实体或保存文件。Windows / NX 1872 实机待验证。

## 从计划到执行

1. 先保存工作，在 NX 打开一个可丢弃的毫米测试件，确认工作件与显示件一致。下例保存为本机 plan.json。两项会各创建一个独立实体。

~~~json
{
  "ops": [
    {"op":"sphere","params":{"d":20,"center":[0,0,0]}},
    {"op":"box","params":{"origin":[30,0,0],"l":3,"w":4,"h":5}}
  ]
}
~~~

2. 从 v2 目录执行以下命令。预览、批准、提交时均需有匹配的 V2 只读会话。可分别在操作前播放 nxak2_journal.py，或在两条命令中都传入同一个 --resident 实例编号。核对安装、进程、工作件、参数与预期体积后，再复制 digest 批准。

~~~powershell
$py = '.\.venv\Scripts\python.exe'
$nx = 'D:\Siemens\NX1872'
& $py execution_modes.py --root $nx --mode batch --plan plan.json
& $py execution_modes.py --root $nx --mode batch --plan plan.json --approve '替换为已核对的digest' --write batch.local.json
~~~

3. 让本机客户端加载生成的隔离配置，调用一次空参数的 stage_reviewed_batch 并保存 task_id。此时还未建模。等只读 Journal 退出，再用 Alt+F8 播放 **authorized_journal.py**。旧 task_journal.py 不处理此类授权任务。
4. 在 NX 信息窗口核对所有参数和工作件。若信息窗口不可见或内容不全，请选择否。确认后在当前 NX 线程依次执行，逐项检查新增实体及体积。授权和任务各自有效期为 900 秒，以先到期者为准。脚本不会自动保存测试件。

## 从另一个终端查看、停止或撤销授权

~~~powershell
$task = '替换为32位task_id'
.\.venv\Scripts\python.exe authorized_journal.py --status $task
.\.venv\Scripts\python.exe authorized_journal.py --stop $task
.\.venv\Scripts\python.exe authorized_journal.py --revoke $task
~~~

--stop 针对本任务，--revoke 针对该任务消耗的整份授权。命令只落下本地请求标记，返回 requested 不能证明已停止。Journal 在确认前后及每一步前后检查标记、批准记录、时限、进程、安装和工作件，无法打断正在进行的 NXOpen 调用。若尚未播放，需播放一次让 Journal 读到标记并写入取消回执。完成后再请求停止不会撤回已有模型。

## 如何判断结果

| 状态 | 说明 |
|---|---|
| completed | 所有步骤均完成，核对 verified_steps 和实际模型 |
| cancelled、expired | 开始建模前已取消或过期 |
| rolled_back | 发生错误、过期或撤回，已执行整批撤销并核对工作件与实体快照。仍需在 NX 人工确认 |
| rollback_uncertain | 无法安全撤销或复查结果不符。停止操作，检查现场，勿覆盖原件 |
| failed、review_or_execution | 失败或尚未完成。若进程意外退出，先检查现场，不自动重试 |

有效任务在确认前独占回执，并记录一次性执行标记。批准凭据丢失、参数篡改或待办类型不匹配时拒绝接管，保留原待办。不要手动改写凭据或删除回执来重跑。执行后读取本机 .nxak-v2/receipts 下对应任务的 JSON，或使用上述 --status。标记和摘要用于本机一致性检查，无法隔离拥有同账号写入权限的程序。
