# EngGate · 让 Windows MCP 后端按需运行

项目设计与维护 · [TKSBG](https://github.com/TKSBG)　·　[项目来源](AUTHORS.md)　·　[引用信息](CITATION.cff)

**打开客户端就能看到工具，调用时才启动后端，绑定图纸后保留同一个进程。** EngGate 是一个 Windows x64 可执行文件，放在 MCP 客户端和本地 stdio 服务之间。开启目录缓存并完成首次学习后，后续会话可以在后端尚未启动时列出工具。

[English](README.md) · [下载 Windows x64 发行包](https://github.com/TKSBG/EngGate/releases/latest) · [JSON 和 TOML 配置](docs/behavior.md#client-configuration) · [运行边界](docs/behavior.md#session-rules) · [16 项回归测试](tests/regression.py)

[![演示轨迹。命中目录后列出三个工具，新增后端进程为零。绑定后超过空闲时限仍使用进程 A，释放并退出后下次调用启动进程 B。](docs/demo.svg)](examples/demo.py)

## 先看一次完整的进程交接

假设一个 CAD 服务把“当前图纸”存在进程内。打开工具列表就启动它会占用资源，按固定时间回收又可能丢失图纸绑定。EngGate 把**目录是否可复用**和**进程能否退出**分成两个决定。网关始终保持客户端连接，后端可以单独启动和退出。

下载并解压 [ZIP](https://github.com/TKSBG/EngGate/releases/latest)，在解压目录打开 PowerShell。演示需要 Python 3.10+，只用标准库。它在临时目录里运行[示例服务](examples/server.py)，无需安装 CAD，也不改客户端配置。

```powershell
python examples/demo.py
```

| 演示操作 | 能观察到什么 |
|---|---|
| 第一次连接 | 启动示例服务，记录 `identity`、`bind`、`release` 三个工具。断开后服务读到 EOF。 |
| 再次连接、列出工具 | `3 cached tools, 0 new worker starts`。目录由网关直接返回。 |
| 调用 `bind`，等待 1.5 秒 | 空闲时限只有 1 秒。`identity` 仍返回相同的进程号和绑定状态。 |
| 调用 `release` 并等待空闲 | 网关关闭后端标准输入，服务读到 EOF 后自行退出。 |
| 再次调用 `identity` | 新进程完成握手，返回未绑定状态。 |

脚本还核对进程启动和 EOF 日志，避免只凭可能被 Windows 复用的 PID 判断。这里测的是合成服务的实际进程行为。具体 CAD 应用能节省多少内存、第一次调用要等多久，取决于所接后端。

## 接入自己的服务

把客户端命令换成 `EngGate.exe`，原程序和参数完整放在 `--` 后。每个后端配置一个网关。后端原有依赖仍需保留，使用预编译网关本身无需 Python。

```powershell
.\EngGate.exe --idle 180 --catalog demo.enggate.json --watch examples/server.py --pin bind --release release -- python.exe -u examples/server.py
```

这条命令会等待客户端发送 JSON-RPC。想直接看到输出，请运行上面的演示。桌面客户端可复制[完整配置](docs/behavior.md#client-configuration)，把路径改为绝对路径，并将 `bind` 和 `release` 换成实际工具名。接入后先做只读复核，确认等待前后的活动文档与进程符合预期。

| 你的后端 | 建议起点 |
|---|---|
| 无状态查询，工具列表稳定 | 用 `--catalog` 缓存目录，用 `--watch` 跟踪脚本和配置。每次重新启动时，第一条实际请求要等待后端完成初始化。 |
| 有明确的文档绑定与释放工具 | 用 `--pin` 和 `--release` 标出边界，按顺序串行调用。 |
| 同一工具既能绑定又能解绑 | 只设 `--pin`，保留至客户端断开。 |
| 多个独立目标、隐式事务或不可见的后台作业 | 先用 `--idle 0`。网关无法自行推断这些状态。 |
| 工具随账号、权限或远程配置变化 | 省略 `--catalog`。若连接中也会变化，可同时设置 `--idle 0`。 |

<details>
<summary>五个命令行选项</summary>

| 选项 | 行为 |
|---|---|
| `--idle N` | 空闲秒数，默认 180，范围 0 至 99999999。0 关闭空闲退出。 |
| `--catalog FILE.enggate.json` | 启用跨连接磁盘缓存。使用独立文件，父目录须已存在、可写且私有。 |
| `--watch FILE` | 将额外文件的路径、大小与修改时间纳入目录校验，可重复。后端可执行文件自动纳入。 |
| `--pin TOOL` | 按工具名匹配，在转发前保护后端，即使调用失败也保留保护。可重复。 |
| `--release TOOL` | 与 `--pin` 配套，必须使用不同的工具名。收到有效成功响应后才解除绑定保护。可重复。 |

所有绑定工具共用一个保护状态。多个名称不能分别管理多个文档。若后端用成功文本表示失败，省略 `--release` 更稳妥。

</details>

## 工作原理

### 1. 首次学习，后续按条件复用

第一次连接时，EngGate 转发 `initialize`、`notifications/initialized` 和 `tools/list`。成功的初始化结果和完整单页工具目录可写入磁盘。只有无参数或空参数的列表请求适用。分页游标依赖原进程，不能跨进程复用。

下次连接时，网关对工作目录、解析后的命令及参数、序列化的握手参数、可执行文件和监视文件的路径、大小、修改时间计算 SHA-256 指纹。命中时，网关可本地回答初始化和工具列表请求。后端休眠时 `ping` 也可本地应答。`tools/call`、`resources/list` 等请求会唤起后端。

### 2. 先核验握手，再交付排队请求

EngGate 通过 Windows `CreateProcessW` 直接启动后端。它暂存等待中的请求，重新发送初始化消息，逐项核对协议版本、能力和 `serverInfo`。一致时补发就绪通知并按顺序转发。握手不一致，或休眠期间检测到被监视输入变化时，网关会使目录失效并阻止这次会话继续转发。请核对变更后重新连接。

### 3. 只在状态允许时退出

网关分别跟踪客户端请求和后端发起的回调。初始化中、有未完成请求、回调仍待答复或会话受保护时，均不会因空闲退出。普通 `ping` 和 `tools/list` 不会重置空闲计时。

- **显式保护**由绑定工具触发。释放响应必须带 `content` 数组，且无协议错误或工具错误。新的绑定会使旧的释放响应失去解除权。
- **协议状态保护**覆盖任务请求与句柄、资源订阅、分页、日志级别设置，以及工具、资源或提示词列表变化通知。触发后保留后端到客户端断开。列表变化还会使缓存失效。
- **空闲退出**只关闭后端标准输入，最多等 5 秒。若后端仍未退出，本次会话会阻止启动替代进程。EngGate 不强杀进程。请先核对所用服务收到 EOF 后如何处理文档。

### 4. 写入后断线，先查实际结果

后端可能已写入图纸，却在回复前崩溃。此时 EngGate 会报告操作结果未知，**不会自动重放工具调用**。先复核实际文件和应用状态。受保护的后端丢失时必须重连。普通未受保护的后端断开后，后续新请求通常可以启动新进程。客户端关闭输入会结束整个会话，绑定保护也随之结束。

## 兼容范围与排查

- 适用于 Windows x64 上可信的本地 `.exe`，按 UTF-8 每行一条 JSON-RPC 消息走 stdio。标准输出专供协议，日志走标准错误。后端继承工作目录和环境。EngGate 无 HTTP 传输、沙箱、认证层或进程池。
- 缓存上限为 16 MiB。初始化信息、说明和工具定义以明文存储。不要把凭据放在命令行。指纹不覆盖环境变量、账号、远端状态或文件内容。目录异常时，停止使用它的客户端，备份并换用新文件名。
- 希望查清“为什么后端仍在运行”，可先核对绑定状态、任务、订阅与回调，再查客户端是否在主动请求资源。休眠期间单独到达的通知会被丢弃，初始化就绪通知除外。
- 恢复原配置时，把客户端命令和参数换回原值。网关不安装系统服务，也不自动编辑配置。

## 构建与验证

源码使用 C++17、支持 POSIX 线程的 MinGW-w64 GCC 和 Boost.JSON。`-BoostInclude` 指向包含 `boost/json/src.hpp` 的目录。发行版构建环境使用 GCC 13.2 和 Boost 1.82。[Windows CI](.github/workflows/windows.yml) 使用 MSYS2 UCRT64。

```powershell
.\build.ps1 -BoostInclude C:\deps\boost_1_82_0
.\.build\EngGate.exe --version
.\.build\EngGate.exe --help
python examples/demo.py .build/EngGate.exe
python tests/regression.py .build/EngGate.exe
```

[16 项回归测试](tests/regression.py)覆盖长请求、回调、并发排队、绑定与释放失败、写入后断线、重新握手、缓存失效、分页、延迟退出等。延迟退出用例会有意触发一次 5 秒警告。使用预编译 ZIP 时可直接运行 `python tests/regression.py`。

## 放进一次出图任务

智能体可以按[机械工程图 Skill](https://github.com/TKSBG/GB-Mechanical-Skills)规划 STEP 投影和工序，再按需请求[中望机械版 MCP](https://github.com/TKSBG/zwcad-mechanical-mcp)复核 DXF。EngGate 管理兼容的本地 stdio 子进程，不增加绘图命令，也不负责关闭桌面 CAD。有未纳入保护的会话状态时，先保持该后端运行。

[核心源码](src/gate.cpp) · [运行细节](docs/behavior.md) · [Apache-2.0](LICENSE) · [依赖许可](third-party/README.md) · [工程图审查工具 DimSift](https://github.com/TKSBG/DimSift)
