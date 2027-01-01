# V2 Beta 7 · 0.7.74 标准版安装与排障

[下载 Windows 安装包](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-beta.7/NX-Agent-Kit-v2.0.0-beta.7.zip) · [SHA256SUMS.txt](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-beta.7/SHA256SUMS.txt) · [回退到 Beta 6](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.6)

推荐使用标准版通用 stdio MCP 配置。WorkBuddy 用户也可以选择[四连接器原生插件](V2-WORKBUDDY.md)。优先只选一种，避免同名工具混用。

## 复制给本机 Agent

~~~text
请帮我安装 NX-Agent-Kit V2 Beta 7，接入当前 MCP 客户端。
从 https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.7
下载 NX-Agent-Kit-v2.0.0-beta.7.zip 和 SHA256SUMS.txt，已有文件可复用。
核对 SHA-256，不匹配就停止。完整解压到新的个人专用、可写的英文目录，保留旧版、配置和历史任务。
检查 Windows x64、Python 3.12、Tcl/Tk 和依赖源，审阅说明及安装脚本。
在根目录运行 .\01-安装V2.cmd --no-pause。成功后在同目录运行
.\v2\.venv\Scripts\python.exe -I -B .\v2\auto_setup69.py --standard
若存在多个 UG 版本，请让我选择再用 --root 指定安装目录。仅当 status 为 staged 或 verified 且 verification.ok 为 true 时继续。
根据 profile 字段查找 nxak-profile.json。先备份客户端配置，遇到同名冲突先问我。
仅合并所需服务。若无法直接导入，告诉我配置路径和下一步。
在客户端新会话核对 nxak2_background 的 nx_background_submit 有 shape 和 params。
用 nxak2_adapt 的 dev_discover_nx 传入 {"shape":"box"}，报告 requested_runtime 的 channel、reason 和 next_action。若缺失请检查服务版本，不要改动 UG 内置 Python。
再用 nxak2_preflight773 的 nxak_check_model 预检 box，params 为 {"length":20,"width":12,"height":5}。
预期 1200 mm³。报告服务数、工具数、漏项和未验证项，不启动 UG，不提交建模。
~~~

低版本 UG 请先看[运行环境诊断](../v2/RUNTIME774.md)。官方 MCP 不可用时，仍可检查本地后台通道。NX 12.0.2.9 尚待实机验证。

## 手动安装

准备 Windows x64、Python 3.12（含 Tcl/Tk 和 py 启动器）、可用的 Python 依赖源以及支持本机 stdio 的 MCP 客户端。真实建模需要相应的 NX 安装与许可。

核对下载包的 SHA-256 后，完整解压到新的个人专用可写英文目录。保留旧安装、配置和任务目录。双击 01-安装V2.cmd，依赖自检后按 **Y** 生成标准配置。**C** 为原精简版，**P** 自选扩展，**N** 只安装依赖。已有环境可用 v2/Start-V2.cmd，选 8 生成标准版，选 3 自选。若检测到多套 UG，先按编号选择目标安装。生成器不会替用户修改客户端，未找到 UG 可用选项 6 离线预览。

- 当本机有可用的 Runner 和文档且未移除扩展时，标准版实测为 8 个服务、36 个工具。已注册工具仍有各自的授权和工作件要求。
- 把 Profile 指向的 nxak-profile.json 中需要的服务合并到支持 stdio 的客户端并刷新会话。初次生成目录内的 nxak-capabilities.json 记录当时的工具和诊断结果，不能作为授权或客户端已加载的证明。
- 标准版带[建模 Skill](../v2/skills/nxak-modeling/SKILL.md)，按客户端方式显式导入或直接让 Agent 阅读。草稿保存在服务进程中，服务重启后需重建。
- **仅限 WorkBuddy**，本机实测实时桥前台建模较慢，建议优先独立后台建模。若已安装原生插件，请核对连接器名称和任务目录。通用配置使用 nxak2_background，插件使用 nxak2-background。旧 runtime 同名入口仅支持长方体。查不到任务时不要跨服务重提。
- 图纸入口随标准配置生成。读图由视觉 Agent 完成，前台执行仍需[图纸 Journal 和 UG 确认](../v2/DRAWING771.md)。离线、授权拒绝或状态不明时停止。

## 自选建模扩展

在 P 菜单第一行输入下列英文名，多个用空格分开。第二行可填写要移除的标准服务 guide、drawing、draft773、preflight773。留空回车保留默认值。每种组合生成独立配置。客户端已导入的旧条目需要单独停用，恢复时重新启用原条目。

| 名称 | 内容 | 启用后仍需核对 |
| --- | --- | --- |
| solids | 实体、旋转件、布尔、孔、倒角、阵列与镜像 | 目标和审阅范围 |
| features | 参数表达式、曲面、抽壳、放样与加厚 | 可用几何及版本限制 |
| sketch | 草图、约束、拉伸与旋转 | 草稿和 NX 执行阶段 |
| inspect | 特征和实体查询、测量与几何检查 | 前台 Journal、工作件和授权 |

在解压目录使用 PowerShell 也可以生成指定组合。例如同时增加实体和检查工具，关闭图纸服务。

~~~powershell
.\v2\.venv\Scripts\python.exe -I -B .\v2\auto_setup69.py --standard --with-pack solids --with-pack inspect --without drawing
~~~

## V1 输入兼容（可选）

P 菜单或 --with-pack 可选 legacy-drawing（7 项制图）、legacy-motion（5 项运动）、legacy-control（6 个旧入口及一个绑定预览的辅助入口）。不和旧同名连接器同时启用。先阅读[逐项限制](V2-AUDIT-0773.md)，不要把参数转换当作执行回执。卸载时停用相应服务并恢复上一个配置。

## 英文任务目录

标准版和精简版在用户主目录含非 ASCII 字符时，为后台服务指定安装包根目录下的 .local 作为 --jobs-home。将包解压在个人专用的可写英文目录。多个客户端接续任务时必须使用同一版后台服务和同一任务目录。实际文件位于该目录的 .nxak-v2/jobs 下，升级时保留原目录。旧任务不会自动迁移，查询旧任务应使用原配置，禁止自动重提。

## 找不到工具时

1. 先核对所选 UG、Runner 和文档。缺少 Runner 不生成后台服务。缺少本地文档时不会注册 API。index_exists 为 false 时，文档索引尚未建立。核对安装路径后，可让 Agent 使用同一 nxak2_api 的 dev_api_index 建立本机索引，再用 dev_api_search 验证。
2. 对已有通用 MCP JSON，在原生成命令后追加 --client-json 和本地文件路径。只比较条目，不执行其中的命令。missing 为漏项，changed 代表路径、参数或额外字段需核对，不能直接判定故障。此选项不读取 TOML 或插件缓存。
3. 安装检查列出工具，部分服务会执行只读探测或内存草图测试。无需 UG 的测试通过后，再在实际客户端重复上方预检。安装诊断不会自动提交建模任务。前台桥不可用时，不影响独立后台建模。
4. 旧配置被手动修改时保留原文件，用相同参数追加 --repair 和旧配置目录，检查新输出。不得把旧客户端命令直接拿来执行。

## 回退

等待任务结束并保留模型，停用 Beta 7 的连接器，恢复 [Beta 6](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.6) 对应的引擎和配置。不要混用不同发布版的插件及引擎。

[查看 V1/V2 审计范围和差异](V2-AUDIT-0773.md)
