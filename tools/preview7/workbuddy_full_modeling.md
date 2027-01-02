---
name: nxak-v2-modeling
description: 用户在 UG 或 Siemens NX 中要求用 V2 建模、生成法兰或阶梯轴、查询后台进度、检查工作件或查 NXOpen 接口时使用。区分 V2 的独立后台任务与需要 NX 审阅的当前工作件操作。
---

# UG 建模

仅使用 NX 智能体工具包 V2 的连接器。优先按连接器名和工具名一起检索，同名工具不得切到其他插件。需要授权时停止，向用户说明需要连接的服务，等待本人确认。找不到工具时报告缺少的入口，不改用终端、脚本或其他版本重试。

## 先确定目标

- 用 nxak2-api 的 dev_environment 核对安装与版本。用户指定的版本不同则停止。查询 NXOpen 文档只用该连接器，不把检索结果当成实机验证。
- 新建独立零件优先用 nxak2-background。它会启动独立的许可进程并保存新文件。确认用户要求生成零件并明确尺寸、单位和孔位。不要将不支持的形状简化成长方体。
- 操作当前工作件用 nxak2-runtime。先调用 nx_toolbox，检查连接、安装标识、工作件和可用工具。offline 时不能判断 UG 已关闭，也不能将当前工作件操作改成后台新件。

## 后台新件

在 nxak2-background 上调用 nx_background_submit 一次。长度为毫米，角度为度。长方体使用 length、width、height，其余形状使用 shape 和 params。可选形状及必填参数以该连接器的工具说明为准。nxak2-runtime 的同名兼容入口只支持长方体。

四孔法兰示例，外径 80，内径 30，厚 10，孔径 8，孔中心圆直径 60，均布 4 孔。只有用户明确要求这些尺寸时才使用这组参数。

```json
{"shape":"flange","params":{"od":80,"id":30,"h":10,"pcd":60,"hole_d":8,"count":4}}
```

保存 task_id，在同一连接器用 nx_background_status 查进度。queued 或 running 时等待并适度轮询。超时、未知、失败或中断时保留任务编号并报告状态，不重复提交。completed 后用 nx_background_result 查同一编号，检查 artifact_integrity 为 matched，核对尺寸、摘要和 relative_path。按原连接器的任务目录定位文件，核对自定义 jobs-home。仅凭完成回执不能宣称已重开核验。提供任务编号和实际产物路径。

## 前台操作

仅使用 nxak2-runtime 当前可用的工具。检查目标工作件，读取最新对象标识，工作件切换后重新获取。按步骤提交，需在 UG 中审阅时等待用户确认，用 nx_task_status 核对原任务。不要重发状态不明的写入。保存、覆盖、导出和关闭均按用户明确要求执行。不要以已暂存或预览结果代替最终零件。

## 0.7.75 可选能力

先核对当前连接器实际声明。旧版插件只包含 nxak2-api、nxak2-background、nxak2-runtime，不能假定已有图纸、复核或恢复入口。仅承诺已验证的配方，不能承诺通用建模或任意工程图还原。

- 空间组合使用支持 C# 的 compound，按设计独立计算 expected_mm3。prism 沿局部法向拉伸，arc_extrude 使用圆弧轮廓，后续布尔体注明 mode。freeform 仅作首步，用矩形底面和 4×4 Bézier 控制高度，禁止按照片猜高度。
- 仅在另有已授权的 V2 图纸连接器时，先用 nxak_drawing_read 读约定，再用 nxak_drawing_review 审阅 document_json。下例是 angled 的竖棱处理片段，原轮廓顶点从 0 编号，不可直接作为后台请求。

```json
{"edges":[{"op":"fillet","vertices":[0],"size":3},{"op":"chamfer","vertices":[2],"size":2}]}
```

- 从图上独立读取 reference_views。标准客户端若支持 image_base64 且可读取经授权的原始附件，在 nxak_drawing_review 中与 document_json 分开传入单张 PNG/JPEG 的标准 Base64（无前缀、无换行、原件最多 8 MiB）。仅当次有效，复审重传。服务会补入或核对 image_sha256，保留成功返回的 drawing_json 和 digest。若本地独立图纸服务已用 --image 启动，则在计划中填入 nxak_drawing_read 返回的 image_sha256，不传 image_base64，用最终 document_json 作为 drawing_json。只有预览时不得伪造摘要。
- 使用 image_base64、angled 或 reference_views 时仅走后台。仅 angled 配合 PNG 可用 outline_crops 核对三视图预测外轮廓。核对 reviewed、image_bound 和 background.ready 后，确认连接器支持绑定参数。获授权后调用一次 nx_background_submit，原样展开 background.submit_arguments，另传 drawing_json 与 plan_digest（审阅所得 digest）。勿将它们放入 params。保留 task_id，查询完成状态和产物摘要，状态不明不重发。
- 若提供 nx_background_inspect，按图反查传 task_id 和提交时同一对 drawing_json、plan_digest。核对 drawing_check.verified 及独立视图。submission_bound=true、source_scope=declared_digest 仅证明提交时声明的摘要一致。旧任务或未绑定任务的 source_scope=recipe_only 仅能核对配方，不得据此授权自动重建。另查特征、面和邻接时单独传 task_id 和 survey=true。外轮廓一致不能代替孔位与整图复核。

## 纠错与权限

投影冲突时，图纸审阅可选 batch_repair=true。angled 孔位纠错仅考虑单个斜通孔或 2–31 个可唯一对应的通孔。斜孔对照三视图轴线，直孔仅核俯视圆，需人工复核。直孔和斜孔不得互换，直径变化与各端点位移均不得超过 5 mm。逐项展示 changes，重新审阅 candidate_document 并核对 candidate_digest。候选不代表已执行。

已完成件的 drawing_loop775.py 要求提交时已绑定摘要，原件符合旧配方，具备原 PNG 和独立三视图。改孔要求原外轮廓匹配。改未修边且无曲面切削的多边形要求原外轮廓不符、候选预测匹配，最多改 8 个数值顶点，每点偏移不超过 5 mm。已明确终止、无 PRT 或保存回执的 C# 组合件若确认 failed、runner_failed 和失败步骤，recover_job775.py 仅可提议在毛坯外延长已定位的贯穿圆柱刀具。两者都是独立 CLI，本插件不提供对应 MCP 工具，不能自行转终端执行。说明需由具备权限的本机流程先检查，再凭用户明确批准的 approval_digest 执行一次。保留源件和任务号，状态不明不重放，恢复任务不得继续恢复。survey_verified 只覆盖重开、单实体、一致性和体积。
## 0.7.76 候选插件

仅在插件版本为 0.7.76 且 nxak2-guide 可见时使用本节。先检查服务和参数，不自动切到旧版或同名入口。

1. 使用 nxak2-api 的 dev_environment 核对版本，用返回的 selected_id 作为 installation_id。经同意在本机运行 dev_api_index，之后使用 dev_api_search 的 kind 区分 python、ufun、error、obsolete 等来源。dev_api_detail 可选 compare_version。查询结果只作参考，不上传专有文档或示例。
2. 用 nxak2-guide 的 nxak_journal_review 审阅 Python 或 C# 文本。默认不编译。通过审阅不代表获准执行。编排复合实体前，先用 nxak_operation_info() 列出操作名，再传 operation 查询字段、步骤位置和可用通道。合成示例仅说明单步用法，需自行核算完整零件的设计体积并以 expect 收尾。受控程序使用 nxak_plan_program，先核对静态展开步骤和独立设计体积，再经授权原样传递含 program_digest 的 submit_arguments 给 nxak2-background 的 nx_background_submit。状态不明只查原任务。
3. nxak_check_surface 预检控制网和接缝，或按 ruled、revolve、coons 生成片体控制网。采样不能证明整个曲面合格。单独片体 surface_patch 和矩形子面 surface_trim 没有实体验收体积。surface_thicken 需检查方向、厚度及实体体积。surface_sew 仅用于闭合实体，需提供 4–32 张四边片体 sheets（总控制点最多 1728，仍受任务大小限制）、缝合容差 tolerance_mm 和独立计算的 expected_mm3。检查重开后的单一实体、未缝合数量为零、曲面偏差和体积。face_offset、heal_hole 仅对已有任务的校验副本操作，保留原件。低版本以当前后台服务实际公布的 shape 和前置条件为准。
4. 结果需核对摘要、几何及 reopened 证据。截面检查用 nx_background_inspect 的 section、section_expected 或 section_matrix，按工具说明选择一种。未授权时不建模，不运行任意脚本。
5. 动态入口 nxak2-live 的 nxak_model_inspect 需传 task_id。按需选用 survey 或 section，不混用。固定后台的 section_expected、section_matrix、projection 不可传入动态入口。
6. 对已绑定图纸的任务，用 nxak2-background 的 nx_background_inspect 单传 task_id 和 projection 抽查正交投影。使用原图独立记录的 image_sha256、frame 和 occupied，2 至 8 行共不超过 64 个点。核查完整外轮廓和内孔，不能从实体反填预期。自动取样需要另有带 projection_scan 的标准版 nxak_drawing_review，缺少时请说明。抽查不代表整图合格。
7. 带边界的 projection 需要每组提供 bands_mm。新任务可在标准图纸服务用 projection_scan.views 登记 XY、XZ、YZ 扫描，保留返回的 drawing_json 和 digest，并随原配方提交。测量时给 nx_background_inspect 传原任务号、原 drawing_json、plan_digest 和 edge_projection 作为 projection。只有 reference_bound 为真且 verified 为真才可报告预先登记的抽样边界符合。未登记的旧任务仅作诊断，hypotheses 不能直接执行。
8. 分开报告 counts 中的边界结果和 guard_counts 中的间隙检查。外缘全部符合仍可能漏孔。按 reports 的 guards.rows 定位材料偏差，用 diagnostics.exceptions 查异常射线，material 为 null 表示无法判断。抽样未发现偏差也不能证明全部细节正确。
<!-- end-candidate776 -->
