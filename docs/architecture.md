# 架构与执行路径

NX-Agent-Kit 让本地 Agent 使用电脑上已安装的 Siemens NX。仓库提供 MCP 服务、Python Journal、工具和验证流程。用户提供 Agent、NX 安装和有效许可。新用户从[安装指南](AGENT-SETUP.md)开始。

## 一次任务如何执行

| 阶段 | 代码入口 | 判断依据 |
|---|---|---|
| 环境检查 | [setup.ps1](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/setup.ps1) · [configure.py](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/configure.py) | 外部 Python 是否可用，目标安装目录及 Build 是否正确。多个 NX 版本由用户选择。 |
| 接口检索 | [nx_api](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/src/api_service.py) · [索引器](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/src/api_lookup.py) | `dev_environment` 核对安装。需要新接口时索引本机 XML 和 HXX，再验证 Python 绑定。 |
| 运行工具 | [agent.py serve](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/agent.py) · [服务入口](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/src/launch_nx_mcp.py) | `nx_runtime` 使用当前适配副本，按会话暴露工具。`nx_toolbox` 可解释部分工具为何隐藏。 |
| 独立新件 | [后台任务](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/src/background_tasks.py) | 提交、查询状态、读取结果。内置示例创建长方体，保存后重开并核对实体数与包围盒。 |
| 当前窗口 | [实时桥](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/src/nx_bootstrap/setimer_host.py) | 使用当前工作部件前先由 `nx_status` 确认会话。桥通过本机 TCP 接收请求，由主线程定时器执行 NXOpen 操作。 |
| 版本适配 | [适配工作流](../AGENTS.md) · [验证边界](adaptive.md) | 在副本里复现差异，离线检查后做目标版本实测，再激活或回退。 |

## 哪些步骤可以独立完成

- **外部 Python** 运行两个 stdio 服务。客户端加载配置后可以查询目标安装，尚未加载实时桥也能执行独立后台任务。
- **NX 内置 Python** 在 Runner 或现有 NX 会话内调用 NXOpen。外部解释器版本不能用来判断 NX 内置版本。
- **后台 Runner** 处理独立文件，不能读取另一个窗口尚未保存的修改。批量或复杂任务需要 Agent 编排并审阅额外的 Journal。
- **实时桥** 首次通过 Alt+F8 加载。每个测试会话只加载一次。长任务可能占用界面线程，超时时先核对模型和任务状态。

## 运行环境与数据边界

[Journal 环境模块](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/src/journal_env.py) 只为后台子进程构造环境。优先使用客户端传入的设置。许可服务变量缺失时，依次读取 Windows 当前用户和系统已有设置。临时目录变量缺失时复用另一项，两项均缺失时使用任务专属目录。该逻辑不会申请许可、修改注册表或把许可地址写入客户端配置。

生成配置包含本机路径。保留在本机的 `.local` 下，分享问题时只提供脱敏后的错误类别、Build 和验证结果。使用云端 Agent 时，另行检查其数据发送设置。

## 如何判断适配成功

[工具目录](tools.json) 中的声明数、客户端列出的工具数、已在目标版本跑通的功能数是三种不同的统计。具体任务应核对 NX 返回值、磁盘产物及重开后的几何。检索命中和 MCP 握手不能替代实测。见[验证记录](RELEASE.md)。

## 后续验证顺序

1. 在未装 Python 的 Windows 测试机上从仓库地址开始，记录自动补装、重复安装和失败恢复结果。
2. 用 WorkBuddy 验证配置导入、重载、`dev_environment` 调用及一次后台新件任务，再单独测试实时桥。
3. 在另一版 NX 上复用同一套任务，按 Build 记录工具可见性、实测结果及失败原因。只有复现了版本差异，才增加适配分支。

## 历史参考 · NX 1872 基线的工具边界

| 功能 | 入口和使用条件 |
| --- | --- |
| 草图与机械建模 | 尺寸约束、基础实体、拉伸、布尔运算、阶梯轴等工具。使用 `nx_feature_health`、`nx_list_bodies` 或 `nx_check_body` 复核生成结果。 |
| 工程图 | `nx_create_drawing_sheet` 有 Python 桥处理器。工具清单中的 `nx_create_projected_view`、`nx_create_roughness` 和 `nx_export_pdf` 依赖 C# Loader，随仓库提供的 Python 后端无法执行这些调用。 |
| 抽壳 | Python 后端的 `nx_shell` 会拒绝开口抽壳。闭合中空可查看旧工具 `nx_legacy_shell`。 |
| 运动仿真 | 运动模型和求解接口依赖 NX Motion 与相关许可证。`nx_sorting_cycle_plan`、`nx_roller_conveyor_plan` 给出理想运动学估算，结果范围限于工具所用的输入和模型假设。 |
| 桌面观察 | 发布目录包含 GUI 辅助脚本。`nx_gui_observe_pywinauto` 需安装可选依赖，观察接口返回窗口与控件信息。 |
| 脚本执行 | `nx_exec`、`nx_gui_script` 和 `nx_script_execute` 以 NX 进程权限运行代码。脚本运行记录用于追踪，执行路径没有静态安全扫描或通用的自动回滚。仅对审阅过的代码和测试零件使用这些入口。 |
