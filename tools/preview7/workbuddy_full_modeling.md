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

## 07.75 Dev5–6 可选能力

先核对当前连接器实际声明。旧版插件只包含 nxak2-api、nxak2-background、nxak2-runtime，不能假定已有图纸、复核或恢复入口。仅承诺已验证的配方，不能承诺通用建模或任意工程图还原。

- 空间组合使用支持 C# 的 compound，按设计独立计算 expected_mm3。prism 沿局部法向拉伸，arc_extrude 使用圆弧轮廓，后续布尔体注明 mode。freeform 仅作首步，用矩形底面和 4×4 Bézier 控制高度，禁止按照片猜高度。
- 仅在另有已授权的 V2 图纸连接器时，先用 nxak_drawing_read 读约定，再用 nxak_drawing_review 审阅 document_json。下例是 angled 的竖棱处理片段，原轮廓顶点从 0 编号，不可直接作为后台请求。

```json
{"edges":[{"op":"fillet","vertices":[0],"size":3},{"op":"chamfer","vertices":[2],"size":2}]}
```

- 从图上独立读取 reference_views，选定 PNG 后绑定 image_sha256，可用 outline_crops 核对三视图外轮廓。angled 或含参考视图的计划仅走后台。确认 reviewed 和 background.ready，保留 digest，获授权后在 nxak2-background 提交一次 background.submit_arguments。
- 如果提供 nx_background_inspect，可传 task_id 和 survey=true 重开副本，查看特征、面和邻接。按图检查则另传 task_id、原 drawing_json 与 plan_digest。外轮廓一致不能代替孔位与整图复核。

## 纠错与权限

投影冲突时，图纸审阅可选 batch_repair=true。单个斜通孔或 2–31 个可唯一对应的通孔才考虑纠错。斜孔对照三视图轴线，竖孔仅核俯视圆。逐项展示 changes，重新审阅 candidate_document 并核对 candidate_digest。候选不代表已执行。

已完成件的 drawing_loop775.py 仅在旧配方与 PNG 外轮廓均通过时允许纠错重建副本。无产物的 C# 组合件若确认 runner_failed，recover_job775.py 仅可提议在毛坯外延长已定位的贯穿圆柱刀具。两者都是独立 CLI，本插件不提供对应 MCP 工具，不能自行转终端执行。说明需由具备权限的本机流程先检查，再凭用户明确批准的 approval_digest 执行一次。保留源件和任务号，状态不明不重放，恢复任务不得继续恢复。survey_verified 只覆盖重开、单实体、一致性和体积。
