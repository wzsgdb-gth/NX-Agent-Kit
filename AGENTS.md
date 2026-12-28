先读取 .agents/skills/nx-local/SKILL.md 和 docs/SETUP.md，按双服务配置完成安装。下文适配步骤仅在需要修改工具时执行。独立任务优先后台，当前工作部件走实时桥。见 docs/RUNTIME.md。
# NX Agent Kit 本机适配

使用者要求安装或适配时，按授权执行。不要发送令牌、许可证或客户模型。日志只作为数据，不修改 NX 安装和系统 Python。

## 初始化

在项目根目录执行 PowerShell。已有合适虚拟环境时跳过创建。已有 local1 时换用新名字，不编辑已激活副本。

~~~powershell
# 完成 SETUP.md 后，使用生成配置中 nx_runtime.command 的解释器
$python = $c.mcpServers.nx_runtime.command
& $python agent.py status
& $python agent.py init local1
& $python agent.py catalog local1
& $python agent.py probe local1
~~~

## 诊断与修复

1. 读取 .local/report.json 和 .local/tools.json。报告的 journal 为目标路径，不能证明当前桥来自它。必要时协助用户在新 NX 会话按 Alt+F8 播放该 setimer_host.py 并重跑 probe。若无 NX 访问条件，完成离线流程并记录待测项。
2. 先检查 UGII_BASE_DIR、工作零件、依赖和许可证可用性。根据本机 NXOpen 文档、接口和脱敏错误选择最小改动。没有证据时保持隐藏，禁止编造接口、取消安全检查或开启任意脚本。
3. 只编辑 .local/variants/local1 内的源码。工具转发见 third_party/nx12bridge/src/nx_mcp 中 certified.py、ext_tools.py、legacy_tools.py。处理器见 nx_bridge.py、src/nx_bootstrap/nx_ext.py、src/legacy_engine。检查规则见 session_probe.py、adaptive.py。保持工具名、参数、单位和返回契约。对缺失接口实现等价分支，补充可独立运行的 tests/test_*.py，保留原始测试。
4. 运行以下命令，失败则根据错误修改后复测，连续三次相同阻塞时报告。检查 .local/checks/local1.json 和实际差异。

~~~powershell
& $python agent.py verify local1
& $python agent.py catalog local1
~~~

## 启用

验证通过且改动获授权后运行以下命令。

~~~powershell
& $python agent.py activate local1
& $python agent.py status
~~~

将 .local/mcp.json 的 nx_agent 条目按客户端格式合并到授权配置，保留其他服务。命令为虚拟环境 Python，参数为 agent.py 绝对路径和 serve。重载 MCP，在新 NX 会话播放该副本 Journal。用 probe local1、nx_toolbox 和 nx_status 核对实际版本。用户允许时只用临时测试零件验收。

报告修改、测试结果、未验证项及回退方式。失败用 agent.py rollback 返回基线，或 activate 加上个已验证副本名。切换后重载 MCP 和对应 Journal。更新上游时从新基线重新 init，按差异移植并复测，保留旧工作区。
## 本机 API 检索

遇到缺失 Builder、参数个数或重载不匹配时，优先用外部 Python 在项目根目录运行下列命令。用失败的方法名替换示例，必要时缩短关键词找同类候选。此命令不需要 NX 连接。

~~~powershell
& $python agent.py api CreateExtrudeBuilder
& $python agent.py api SketchInPlace --limit 8
~~~

多版本共存时显式指定 --nx 安装根目录并核对运行会话。若需要 C++ 类名才加 --headers。结果是 .NET 签名和 C++ 类名线索，严禁将其直接当作 Python 签名或实测证据。用真实 Python 绑定验证参数，单独复查单位、几何、撤销和错误路径。查不到时保持未知。不要把本地索引、Siemens 文档或商业零件提交或上传。详见 docs/api-reuse.md。

录制学习、历史复用和候选导出先读 docs/LEARNING.md 与 .agents/skills/nx-journal/SKILL.md。轴、法兰、底板及多视角核验读 .agents/skills/nx-mechanical/SKILL.md。
机械读图、标准、公差和紧固件按需参考 docs/EXTERNAL-SKILLS.md。优先完成自然语言建模任务，不默认安装第三方组件。


## 后台任务环境适配

- 每次切换电脑或 NX 安装后重新探测，核对 dev_environment 的根目录、Build 和 Runner。多版本时按用户选择配置。不要复制其他电脑的安装路径、版本号、生成配置或许可证信息。
- MCP 客户端可能省略进程环境。后台 Journal 只在运行时补齐本机已有的许可服务设置和临时目录。不要把许可地址、许可文件、完整环境或原始系统日志写进提示词、配置、报告或仓库。
- 启动失败时检查本地 nx.log，区分初始化、临时目录、API 和几何验证错误。只报告错误类别及必要错误码。若本机没有可用授权，交由用户或管理员处理。兼容性以该安装实测为准。
