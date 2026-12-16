本页记录原 1872 基线。当前原型的动态发现和验证边界见 [适配说明](adaptive.md)。

# 架构与功能范围

```mermaid
flowchart LR
    Client["MCP 客户端"] -->|stdio| Server["MCP 服务 · Python 3.12"]
    Server -->|JSON-RPC 2.0 · 本机 TCP| Bridge["NX 内置 Python 3.7.1"]
    Bridge -->|NX 主线程 · Win32 SetTimer| API["NXOpen / UF / NXOpen.Motion"]
```

外部 Python 服务负责工具注册、参数校验和调用转发。NX Journal 在进程内启动桥，监听 `127.0.0.1` 并检查会话令牌。桥把通信与 NXOpen 调用放在 NX 主线程的定时器回调中，定时器配置间隔为 40 ms。长时间建模与求解会占用该线程。

## NX 1872 Python 后端

| 功能 | 入口和使用条件 |
| --- | --- |
| 草图与机械建模 | 尺寸约束、基础实体、拉伸、布尔运算、阶梯轴等工具。使用 `nx_feature_health`、`nx_list_bodies` 或 `nx_check_body` 复核生成结果。 |
| 工程图 | `nx_create_drawing_sheet` 有 Python 桥处理器。工具清单中的 `nx_create_projected_view`、`nx_create_roughness` 和 `nx_export_pdf` 依赖 C# Loader，随仓库提供的 Python 后端无法执行这些调用。 |
| 抽壳 | Python 后端的 `nx_shell` 会拒绝开口抽壳。闭合中空可查看旧工具 `nx_legacy_shell`。 |
| 运动仿真 | 运动模型和求解接口依赖 NX Motion 与相关许可证。`nx_sorting_cycle_plan`、`nx_roller_conveyor_plan` 给出理想运动学估算，结果范围限于工具所用的输入和模型假设。 |
| 桌面观察 | 发布目录包含 GUI 辅助脚本。`nx_gui_observe_pywinauto` 需安装可选依赖，观察接口返回窗口与控件信息。 |
| 脚本执行 | `nx_exec`、`nx_gui_script` 和 `nx_script_execute` 以 NX 进程权限运行代码。脚本运行记录用于追踪，执行路径没有静态安全扫描或通用的自动回滚。仅对审阅过的代码和测试零件使用这些入口。 |

## 验证口径

2026-12-08 在 Windows 的独立 Python 3.12 虚拟环境中完成依赖安装和 stdio 自检。默认配置列出 **125 个工具入口**。该检查覆盖 MCP 握手和工具发现。连接 NX 后，使用 `nx_status` 检查当前会话，使用 `nx_capabilities` 查看声明与 NX 处理器注册情况。具体功能需要用实际零件或仿真场景验证。

