# V2 标准版安装与排障

本文适用于 v2.1.1 正式版（内部版本 0.7.76）。升级时请使用新目录，保留旧版配置与任务记录。

[下载 Windows 安装包](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.1.1/NX-Agent-Kit-v2.1.1.zip) · [SHA256SUMS.txt](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.1.1/SHA256SUMS.txt) · [回退到 v2.1.0](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.1.0)

推荐使用标准版通用 stdio MCP 配置。WorkBuddy 用户也可以选择[五连接器原生插件](V2-WORKBUDDY.md)。优先只选一种，避免同名工具混用。

## 复制给本机 Agent

复制整段发给能操作本机的 Agent。已下载时可指定正式版 ZIP 和同批 SHA256SUMS.txt 所在目录。

~~~text
请在 Windows x64 为当前 Agent 安装 NX-Agent-Kit v2.1.1 正式版（内部版本 0.7.76），使用标准配置。
若我指定了本地包或目录，只用其中的 NX-Agent-Kit-v2.1.1.zip 和同批可信 SHA256SUMS.txt。
找不到指定的包、候选不唯一或缺校验文件时停下向我确认。
仅当我未指定本地包时，从 https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.1.1
下载 NX-Agent-Kit-v2.1.1.zip 和 SHA256SUMS.txt。
按 ZIP 完整文件名查找唯一校验项，用 Get-FileHash -Algorithm SHA256 核对，不匹配就停止。
完整解压到新的固定、个人专用、可写英文目录，保留旧版、配置和历史任务。
在含 01-安装V2.cmd 的根目录读 00-使用说明.txt 和 docs/V2-STANDARD-0773.md，
核对说明首行的正式版 v2.1.1 和内部版本 0.7.76，任一不符就停止。
审阅脚本，检查 Python 3.12、py 启动器、Tcl/Tk 和依赖源。检查通过后依次运行以下命令。
.\01-安装V2.cmd --no-pause
.\v2\.venv\Scripts\python.exe -I -B .\v2\auto_setup69.py --standard
若 status 为 ambiguous，让我选 UG，再给第二条命令加 --root "所选安装目录"。
未找到 UG 或自检失败就停止。核对 selected_root 和 build，仅当 status 为 staged 或
verified 且 verification.ok 为 true 时，备份客户端配置，按 profile 指向的 nxak-profile.json
合并服务，保留其他条目。同名冲突或已有其他后台入口先问我，勿同时启用两版。
无法导入或需刷新时告诉我具体步骤。在新会话确认 nxak2_background 的
nx_background_submit 有 shape、params、drawing_json 和 plan_digest。核对 nxak2_drawing 的
nxak_drawing_review 有 image_base64、batch_repair、outline_crops 和 projection_scan，
反查 nx_background_inspect 有 survey 和 projection。若缺参数，先核对新会话实际加载的服务和路径，不提交旧任务。
用 nxak2_adapt 的 dev_discover_nx 传入 {"shape":"box"}，报告 requested_runtime 的 channel、reason 和 next_action。
用 nxak2_preflight773 的 nxak_check_model 传入
{"shape":"box","params":{"length":20,"width":12,"height":5}}。
预期 expected_mm3 为 1200。若当前客户端为 Codex 且项目目录已明确，将同版 v2/skills/nxak-modeling
复制到该项目 .agents/skills/nxak-modeling，已有不同内容时先停止并报告。核对新会话可发现 nxak-modeling。
报告包版本、服务数、工具数，分列自检、客户端实测和未验证项。
最后用两三句话介绍本机可用的功能和需要自己添加的功能。说明核心框架和标准建模工具的范围，
区分参数预检与 UG 实际建模。CNC 刀路、后处理和 NC 输出需自行接入 CAM 工具，
可用 Skill 定义流程、用 MCP 连接工具。指向 docs/EXTERNAL-SKILLS.md，不自动安装扩展。
不要启动 UG、修改 UG 内置 Python 或许可、提交任务、启用旧兼容包或运行 V1 安装脚本。
~~~

低版本 UG 请先看[运行环境诊断](../v2/RUNTIME774.md)。官方 MCP 不可用时，仍可检查本地后台通道。NX 12.0.2.9 尚待实机验证。

## 手动安装

准备 Windows x64、Python 3.12（含 Tcl/Tk 和 py 启动器）、可用的 Python 依赖源以及支持本机 stdio 的 MCP 客户端。真实建模需要相应的 NX 安装与许可。

核对 `NX-Agent-Kit-v2.1.1.zip` 的 SHA-256 后，完整解压到新的个人专用可写英文目录，例如 `D:\NXAK\v2.1.1`。保留旧安装、配置和任务目录。双击 01-安装V2.cmd，查看安装引导中的建模能力和扩展说明。CNC 刀路、后处理和 NC 输出需[自行接入 CAM 工具](EXTERNAL-SKILLS.md)。依赖自检后按 **Y** 生成标准配置。**C** 为原精简版，**P** 自选扩展，**N** 只安装依赖。已有环境可用 v2/Start-V2.cmd，选 8 生成标准版，选 3 自选。若检测到多套 UG，先按编号选择目标安装。生成器不会替用户修改客户端，未找到 UG 可用选项 6 离线预览。

- 当本机有可用的 Runner 和文档且未移除扩展时，标准版实测为 8 个服务、44 个工具（随环境而异）。已注册工具仍有各自的授权和工作件要求。
- 把 Profile 指向的 nxak-profile.json 中需要的服务合并到支持 stdio 的客户端并刷新会话。初次生成目录内的 nxak-capabilities.json 记录当时的工具和诊断结果，不能作为授权或客户端已加载的证明。
- 标准版带[建模 Skill](../v2/skills/nxak-modeling/SKILL.md)，按客户端方式显式导入或直接让 Agent 阅读。草稿保存在服务进程中，服务重启后需重建。
- **仅限 WorkBuddy**，本机实测实时桥前台建模较慢，建议优先独立后台建模。若已安装原生插件，请核对连接器名称和任务目录。通用配置使用 nxak2_background，插件使用 nxak2-background。旧 runtime 同名入口仅支持长方体。查不到任务时不要跨服务重提。
- 图纸入口随标准配置生成。读图由视觉 Agent 完成，前台执行仍需[图纸 Journal 和 UG 确认](../v2/DRAWING771.md)。离线、授权拒绝或状态不明时停止。

## 从图纸生成后台零件

1. 标准版已注册 nxak2_drawing，默认未指定图片。让视觉 Agent 先读 nxak_drawing_read 的约定，独立从原图提取标注、基准和三视图。不得用生成模型或预测图反填参考数据。能读取获准使用的原始附件时，调用 nxak_drawing_review，分开传 document_json 和 image_base64，无需重载服务。单张 PNG 或 JPEG 原件最多 8 MiB，使用无前缀、无换行的标准 Base64，复审时重传。保留返回的 drawing_json 和 digest。若独立图纸服务已用 `--image` 指定原图绝对路径，则将 nxak_drawing_read 返回的 image_sha256 写入计划，不传 image_base64，保留最终 document_json 作为 drawing_json。摘要只能绑定文件。
2. 对 angled 计划，使用原 PNG，通过 nxak_drawing_review 的 outline_crops 提供 top、front、right 三个裁剪框，去掉标注与延长线。plan_outlines 只比较预测与原图外轮廓，内孔另查。使用 image_base64、angled 或 reference_views 时只走后台。核对 reviewed、image_bound 和 background.ready 均为 true，并核对目标运行环境。取得建模授权后，调用 nx_background_submit 一次，原样传入 background.submit_arguments 中的 shape 和 params，另传 drawing_json 和 plan_digest（即最终 digest）。详见[图纸流程](../v2/DRAWING771.md)。状态不明时只查原任务号。
3. 等到 completed 且 artifact_integrity 为 matched 后，经授权用 nx_background_inspect 重开副本，需占用 NX 许可。按图检查传 task_id、drawing_json、plan_digest。单独测量特征、面和边时传 task_id 和 survey=true。两种检查均不能证明整图、螺纹及公差合格。

**已完成件纠错**　先用 drawing_loop775.py 检查原配方、独立三视图和绑定的 PNG。改通孔要求原外轮廓匹配。批量纠错限唯一对应的 2 至 31 个通孔，每个端点和直径改动均不超过 5 mm。直孔仅据俯视圆定位，需人工复核。改多边形要求完整的俯视线段和三视图端点，原外轮廓不符且候选匹配。仅限未修边、无曲面切削的数值轮廓，最多 8 个顶点，各偏移不超过 5 mm。

**已失败任务恢复**　recover_job775.py 仅处理明确终止、失败步已知、无 PRT 或回执的 C# compound 减料任务，须为 failed / runner_failed。仅在能证明贯穿圆柱刀具两端已超出毛坯时才考虑向外延长。许可异常、状态不明或已恢复的任务不得重放。

两项均为独立命令行工具。首次检查不加 `--approve`。逐项核对修改并取得明确批准后，才可带对应 approval_digest 生成一次新件。保留原件与任务记录，重开核查。详见[图纸命令、示例与适用范围](../v2/DRAWING771.md)。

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

**升级到 v2.1.1**　待当前任务结束，保存零件，备份客户端配置并记下原 Profile、UG Build 和后台任务目录。新包独立解压，重新生成标准配置。确认切换后停用旧连接器，接入新配置并重开会话，执行上方预检。不要复用旧虚拟环境或直接覆盖旧目录。

**恢复 v2.1.0**　等任务结束并保存工作，停用 v2.1.1 服务，恢复原安装和配套 Journal、客户端配置及任务目录。需要重装时请另取 [v2.1.0 ZIP](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.1.0/NX-Agent-Kit-v2.1.0.zip) 和[同版校验文件](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.1.0/SHA256SUMS.txt)。新开会话复查 UG 版本、后台参数和 1200 mm³ 预检。保留 v2.1.1 任务目录，不要重提历史任务。

**恢复 v2.0.0**　等新任务结束，保存工作，停用 v2.1.0 服务，恢复 [v2.0.0](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0) 安装、配置和原任务目录。前台操作使用配套 Journal。新会话重查所选安装、后台 shape、params 及 1200 mm³ 预检。保留 v2.1.0 目录和任务号，切换配置不会撤销已保存的零件修改。

等待任务结束并保留模型，停用 Beta 7 的连接器，恢复 [Beta 6](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.6) 对应的引擎和配置。不要混用不同发布版的插件及引擎。

如需[回退到 V1](../README.md#回退到-v1)，先保存工作，停用 V2 连接器，再恢复独立的 V1 安装与原客户端配置。

[查看 V1/V2 审计范围和差异](V2-AUDIT-0773.md)
