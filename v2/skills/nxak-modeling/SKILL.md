---
name: nxak-modeling
description: 用 NX-Agent-Kit V2 标准版规划 UG 草图、校验参数、提交独立后台建模或审阅工程图。适用于需要创建、测量或核对 NX 零件的请求。
---

# NX 建模

先确认用户希望创建新件还是处理当前工作件。检查目标 UG 版本、服务前缀及参数。前台桥离线不妨碍独立后台任务。仅报告实测过的状态。

1. 用 nxak2_adapt 的 dev_discover_nx 核对安装，传入目标 shape，例如 {"shape":"flange"}。多个版本有歧义时请用户选择。读取目标安装的 requested_runtime，区分外部 external_python 和 UG 内置 embedded_python。仅在 channel 有值、runner_build 与目标 build 一致、supported_shapes 包含目标或星号时继续配方预检。box_runtime 仅针对长方体。遇到歧义、路径异常或不支持的零件时，报告 reason 和 next_action 并停止。不要替换 UG 的 Python、DLL 或安装依赖到 UG。
   后台默认保留 engine=auto。旧版按本机能力自动选 C# 或兼容的 Python。缺少内置 Python 时，managed_without_python 表示可使用相应的 C# 候选通道。csharp_shapes 只列可选形状，未验证前不能承诺执行成功。可用 dev_discover_nx(shape) 核对 requested_runtime。核对 routing_state，遇到 conflict 或 blocked 停止，unverified 时先核对安装。检查 unavailable_journals 和 csharp_shapes，缺失脚本时从原校验包恢复。C# 可用 vpulley 建普通带轮、keyed_pulley 建带键槽的带轮、arc_extrude 建扇形或弓形拉伸，也支持 compound 和配方变量 parametric。原生特征可选 native_hub、native_shaft、native_sketch、native_pattern、native_nodes、native_bearing。矩形草图用 native_sketch，要求 fully_constrained=true 且 degrees_of_freedom=0。需要特征树内的镜像与阵列时用 native_nodes，检查 mirror_verified、pattern_verified 和 holes_verified=6。native_pattern 为表达式定位。C# native_edit 限同一后台服务可核验的上述六类任务副本。只传 source_task_id、source_sha256、kind、base 和 changes，先查源任务再预检。再次改副本用上次的最终尺寸作 base。结果须有 edit_verified、expressions，源摘要与原任务一致，edited_sha256 与新产物摘要一致且不同于源摘要。不得导入任意外部文件或覆盖原件。前台 Journal 不继承后台兼容性。启动未确认时只查同一 task_id，不要手工启动 worker 或换通道重提。
2. 独立新件优先使用 nxak2_background。检查 nx_background_submit 同时声明 shape、params。若只见长宽高，停下检查连接器，不能向该入口提交其他形状。WorkBuddy 前台较慢，优先后台。
3. 标准件先用 nxak2_preflight773 的 nxak_check_model 检查毫米参数。选中 C# 时要求 csharp_recipe_supported=true，该字段只说明配方可编码。自定义平面轮廓在同一个 nxak2_draft773 服务内依次调用 nxak_draft_create、轮廓工具、nxak_draft_finish、nxak_draft_plan。草稿只驻留当前进程，规划结果不代表已生成 PRT。
4. 确认满足用户要求后，仅向独立后台提交一次 submit_arguments。保留服务名、任务号和所选版本，用同一服务查 status、result。结果不明或找不到任务时停止，不跨服务重试。核对体积、artifact_integrity 和文件相对路径。
5. 需要前台图纸流程时用 nxak2_drawing 的 nxak_drawing_read 读取约定。说明估算尺寸，提交前先 review。只向用户确认的空闲 UG 会话发起一次请求，保留 UG 内确认。未连接、拒绝或执行状态不确定时停下，不自动替换通道。
6. 本机用户名含非英文字符时，核对后台连接器的 --jobs-home。不同客户端需要接续同一任务时，确认两者使用同一目录、同一安装。失败后保留任务号和记录，不自动重提。
7. 可选 legacy-drawing、legacy-motion、legacy-control 只提供旧输入兼容。needs_review、review_only 和 static_transforms 都不能当作 UG 写入或仿真成功。不要执行任意脚本，撤销只限已绑定且由本人核准的单个预览。
8. 不调用不受限脚本，不读取许可或上传客户模型。发现工具缺失时说明缺失的连接器并建议重新生成标准配置。
