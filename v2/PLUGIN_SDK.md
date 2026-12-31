# 声明式参数化零件插件 SDK

适用于想让本机 Agent 编写可重复使用的零件模板的用户。一个插件就是一份 UTF-8 JSON 文件，描述一组独立实体。SDK 只支持固定操作和数值引用。外部 Python 负责静态预览和提交，NX 内仍需手动确认。这里没有自动安装、执行用户脚本或常驻服务。

## 创建第一根阶梯轴

在 v2 目录打开 PowerShell，使用与 V2 相同的虚拟环境。

~~~powershell
$py = '.\.venv\Scripts\python.exe'
& $py plugin_sdk.py init shaft.json
& $py plugin_sdk.py preview shaft.json
~~~

检查 job 中的轴向、原点和各个台阶。示例沿 +X，直径 20、长度 10，接直径 12、长度 20，单位 mm。理论体积为 1720π mm³。preview 输出参数、每个实体的理论体积、总和与 preview_id，无需启动 NX。它不验证干涉、实机结果或设计规范。

确认要创建待执行任务时，替换安装目录和刚才的 preview_id，再执行下行。文件或参数变化后重新预览。

~~~powershell
& $py plugin_sdk.py stage shaft.json --root 'D:\Siemens\NX1872' --preview-id '替换为预览标识'
~~~

1. pending_manual_review 表示成功提交至现有单任务队列。stage 会绑定安装目录，不会打开 NX、修改零件或覆盖已有任务。
2. 在相同安装中新建空白、显示中的毫米测试件。通过 Alt+F8 播放 task_journal.py，仔细核对工作件与每项操作，再决定是否确认。
3. 用 files 服务的 nx_task_status 查询 task_id，重新测量核对结果。异常或回执不确定时不要自动重试。详见 [实机验收单](NX1872_ACCEPTANCE.md)。

分享独立模板时执行 `python plugin_sdk.py export shaft.json share.json`。导出会重新校验默认值，只保存模板，不含本机安装路径、队列、回执或临时参数。init 和 export 均要求新的 JSON 文件名。

## 模板约定

- schema 固定为整数 1。name 使用英文字母开头的字母、数字和下划线，最长 48 字符。version 采用 1.0.0 形式。发布内容变化时自行更新版本。
- parameters 为最多 64 个数值参数的字典，每项只包含 min、default、max。每个参数都必须被引用。尺寸限制、方向、轴段和壁厚等还需通过现有生产模块校验。
- ops 是 1 到 12 项的数组。每项只包含 op 与 params，支持 box、sphere、cylinder、cone、shaft、tube、vpulley。复用 [V2 批量创建规则](README.md)，显式提供原点和适用的方向。数值可替换为完整引用字符串，如 `"$main_d"`。不支持算术表达式、文件路径、布尔值或任意脚本。
- max_total_mm3 是所有新增独立实体理论体积之和的上限，必须为正。模板不超过 32 KiB，展开后的任务也要留足票据空间。实际体积由执行时的 Journal 再检查。
- CLI 的 preview 和 stage 都支持 --values，参数为 JSON 对象，如 `{"main_d":25}`，两次使用同一组覆盖值。不同终端对引号的处理有差异，也可直接调用 Python API。

## Python API

~~~python
from plugin_sdk import read_template, preview, stage, export_template

template = read_template("shaft.json")
values = {"main_d": 25, "tip_l": 30}
report = preview(template, values)
print(report)
# 核对后才手动执行下一行
# receipt = stage(template, r"D:\Siemens\NX1872", report["preview_id"], values)
# export_template(template, "shared.json")
~~~

preview_id 用于发现模板和参数变化，不能作为身份凭证。分享前检查设计尺寸是否适合公开。
