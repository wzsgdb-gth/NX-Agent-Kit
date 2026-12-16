# v0.2 开发预览 · 从一次操作到可复用工具

本分支未运行回归。先按 SETUP.md 将选定配置导入当前终端，确认 $python 指向配置中的解释器。所有命令都在仓库根执行。

## 1 诊断与录制

~~~powershell
& $python agent.py doctor
& $python agent.py probe
& $python agent.py learn flange .\recording.py
~~~

doctor 读取本地配置和文件，不连接 NX。probe 另查会话。使用一次性测试件录制 Python Journal，先移除私人信息。learn 只解析 Python AST，不导入或执行录制。plan.json 按源码位置列出调用名、参数槽和行号，分支、循环及嵌套表达式的实际顺序需人工复查。不会自动提取完整设计意图。

## 2 让 Agent 生成参数化候选

> 阅读 nx-journal 技能，把 flange 候选改成按参数生成法兰的独立 Journal。先查本机声明，列出尺寸、单位和未确认绑定，不直接重放录制。

在 .local/安装标识/learning/candidates/nx_local_flange 下编辑三个文件。

- journal.py 初始会拒绝执行。替换为只使用目标 NX 解释器语法的脚本。以脚本所在目录为根读取 params.json，用绝对路径新建 output.prt，关闭重开，测量后写 result.json。
- params.json 保存明确的毫米尺寸和参数范围。脚本逐项检查有限数值和几何约束。
- API_TRACE.md 记录 Build、绑定、来源、关键调用、容差和限制。不得嵌入客户路径、凭据或完整专有文档。

## 3 审阅与运行

~~~powershell
& $python agent.py run-journal flange
& $python agent.py run-journal flange --reviewed-sha256 <审阅过的摘要>
& $python agent.py history flange
& $python agent.py export-adapter flange
~~~

第一次只打印脚本与参数摘要。先核对授权、目标安装、读写范围和源码，再替换占位符执行第二条。摘要只能确认内容一致，不能证明安全。脚本拥有当前用户权限，禁止自动执行外来脚本。每次任务独立目录，保存输入、journal.log 和状态。600 秒超时后检查残留进程与副作用，不自动重试。

重开测量后 result.json 可记录 reopened_verified、size_mm、volume_mm3、body_count、单位和误差。reported_success 仅代表退出码为零、有非空 PRT 且脚本报告重开成功。独立核验通过前不可当成可信几何证据。未完成或异常时检查日志。dev_api_examples 与 dev_api_errors 仅返回本地摘要，查询关键词为候选名。dev_api_detail 最多从前 100 条候选筛选同名重载，dev_api_related 只按限定名前缀检索。

## 4 复用与分享

同一 Build 下先看 history，核对参数和脚本摘要，只有适用时才复用。导出的本地 ZIP 仅含脚本、参数、API 记录与清单。分享前检查这三份内容，另补许可与独立验证说明。导出不会上传、注册或激活。要成为正式工具，请按 AGENTS.md 在独立副本实现声明、参数校验和处理器，复核后才切换。
