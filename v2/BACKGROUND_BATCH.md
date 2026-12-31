# 后台参数化批处理

07.30 起指定安装且执行器可用时，批次批准指纹也绑定执行器路径和文件内容。runner_binding 为空时只能预览理论值，不能提交。切换目录或更新程序后重新预览。旧任务保留原记录，结果不明时禁止重发。

使用 V2 外部 Python 在本机运行。每批 1 至 12 项，每项生成一个独立零件。程序复用 [后台单件建模](BACKGROUND.md) 的参数检查、固定 Journal 和结果校验，无需新增 MCP 服务。实机执行要求 Windows、可信 NX 安装、可用的 run_journal.exe 和许可。2026-12-30 已在 NX 1872.1500 实测三件串行、运行中停止和四种轮廓，见[07.3 固定验收入口](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.4/tools/preview7/README.md)。普通批处理在完成时要求任务文件摘要匹配并保存 artifact_sha256，几何重开核验由固定验收入口提供。

## 1. 预览

可直接使用 [四件套示例](examples/profile-parts.json)。在 v2 目录执行 `.\.venv\Scripts\python.exe background_batch.py examples/profile-parts.json`，无需 NX 即可核对下表。真实提交请先逐件验证，确认所选安装和许可证可用。

| 顺序 | 形状与关键尺寸（mm） | 理论体积（mm³） |
|---|---|---|
| 1 | 100 × 60 × 20 底板，4 个直径 8 的通孔 | 120000 − 1280π |
| 2 | 梯形上下底 40、80，高 40，通孔直径 10，拉伸 15 | 36000 − 375π |
| 3 | 绕 X 轴回转 360°，内外半径 10、20，长度 30 | 9000π |
| 4 | 半径 30 的 90° 扇形，拉伸 12 | 2700π |


把下面的 UTF-8 数组存为本机 jobs.json，最大 32 KiB。顺序与数量有意义，重复列出的任务会分别创建零件。参数单位为 mm。

~~~json
[
  {"length":40,"width":30,"height":20},
  {"shape":"shaft","params":{"segments":[{"d":20,"l":10},{"d":12,"l":20}]}},
  {"shape":"flange","params":{"od":80,"id":30,"h":10,"pcd":60,"hole_d":8,"count":4}}
]
~~~

从 v2 目录运行。无 --root 的预览可在未安装 NX 的电脑上检查形状和理论体积。指定 --root 后指纹会绑定安装目录。两条命令均不会启动 NX 或创建任务。

~~~powershell
$py = '.\.venv\Scripts\python.exe'
$nx = 'D:\Siemens\NX1872'
& $py background_batch.py jobs.json
& $py background_batch.py jobs.json --root $nx
~~~

核对指向正确安装、每个 request 和对应的 expected_mm3。上述三项预期体积分别是 24000、1720π、13110π mm³。预览不会测试 NXOpen 可用性或版本。相同目录内覆盖升级后，应重新核对安装。

## 2. 批准与执行

确认全部内容后，复制第二条预览命令输出的 fingerprint，在本机明确批准这组参数。指纹包含任务顺序、参数和安装目录标识。它用于检测变更，不能替代操作系统权限或用户授权。

~~~powershell
$id = '替换为已核对的64位指纹'
& $py background_batch.py jobs.json --root $nx --approve $id
~~~

运行期间保持终端打开。程序按顺序提交，当前项成功并通过结果检查后才会提交下一项。每项独立启动 NX，可能占用许可。请勿同时启动另一批次。每项最多等待约 700 秒。执行完整通过返回 0，遇到失败、停止、超时或状态不明确返回 2。

## 3. 检查与停止

在另一终端进入 v2 目录执行。停止标记在每项提交前检查，已开始提交或运行的任务仍可能完成。停止请求不会强杀 NX，也不会撤销已生成的零件。

~~~powershell
$id = '替换为本批次指纹'
.\.venv\Scripts\python.exe background_batch.py --status $id
.\.venv\Scripts\python.exe background_batch.py --stop $id
~~~

本机进度保存在用户主目录 .nxak-v2/batches/指纹/progress.json。按每项 task_id 用 nx_background_result 查看最终文件。记录存在时，同一指纹拒绝再次执行，包括失败、中断和已完成的批次。请勿删除批次记录来绕过此检查。此保护仅适用于同一指纹，无法识别不同计划之间的重复零件。

若看到 failed、interrupted、timeout、unknown，或执行窗口关闭后仍为 submitting、waiting、running，应先核对本机进程、许可、任务回执与现有文件。提交到写入 task_id 之间异常退出可能缺少编号，请检查 .nxak-v2/jobs。确认哪些项尚未执行后，仅为剩余工作编制并审核新计划。没有自动恢复或自动重试。
