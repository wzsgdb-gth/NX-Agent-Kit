# V1 → V2 迁移清单

基准为 main 的 a67a3b1。逐项登记 [运行时目录](../docs/tools.json) 中的 126 个声明，另列 [文档服务](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.2/src/api_service.py) 的 7 个入口。声明只表示工具存在于目录，不保证 V1 或 V2 能在指定 NX 版本执行。

同名只表示存在对应入口。V2 会话 ID、结果格式、参数和生命周期可能变化。模拟表示通过离线替身测试，计算表示独立数学计算。所有 NX 行为均待实机验收。V2 新增 dev_discover_nx、nx_live_capabilities、nx_list_planes、nx_task_history、check_dimension_tolerance、nx_sheet_bodies、nx_part_info、discard_draft、nx_task_status 与 prepare_test_box，最后一项只准备尺寸，不能替代 nx_box 或后台任务。

| V1 工具 | 类别 | V1 输入参数 | V2 覆盖 |
|---|---|---|---|
| `nx_toolbox` | 会话 | 无 | inspect · 仅探测集合 |
| `nx_status` | 会话 | 无 | runtime · 模拟，缺版本信息 |
| `nx_create_part` | 文件 | path, units | files · 仅测试目录，毫米制 |
| `nx_open_part` | 文件 | path | files · 仅测试目录 |
| `nx_save_part` | 文件 | 无 | files · 必须额外传 path 核对目标 |
| `nx_close_part` | 文件 | save | files · 仅单独加载且未修改的已保存测试件 |
| `nx_export_step` | 文件 | path | exchange · 已保存测试件，要求 snapshot，AP214 |
| `nx_list_sketches` | 模型查询 | 无 | inspect · 模拟，最多 50 项 |
| `nx_list_bodies` | 模型查询 | 无 | inspect · 模拟，最多 50 项 |
| `nx_list_features` | 模型查询 | 无 | inspect · 模拟，最多 50 项 |
| `nx_list_edges` | 模型查询 | body_id | geometry · 前 80 条边的索引、标签、端点 |
| `nx_list_faces` | 模型查询 | body_id | surface · 前 80 个面的类型、标签、颜色和边数 |
| `nx_create_sketch` | 草图 | plane, name | sketch · 仅 XY 内存草稿，暂不命名 |
| `nx_sketch_line` | 草图 | sketch_id, start, end | sketch · 有序凸轮廓 |
| `nx_sketch_rectangle` | 草图 | sketch_id, corner1, corner2 | sketch · 外轮廓 |
| `nx_sketch_circle` | 草图 | sketch_id, center, diameter | sketch · 外圆或内孔 |
| `nx_sketch_arc` | 草图 | sketch_id, center, radius, start_angle, end_angle | sketch · 单弧弓形或扇形拉伸 |
| `nx_finish_sketch` | 草图 | sketch_id | sketch · 校验并冻结草稿 |
| `nx_extrude` | 实体建模 | sketch_id, distance, reverse, start_offset, operation, target_body_id | sketch · 手动确认，仅创建新实体 |
| `nx_hole` | 实体建模 | body_id, center, diameter, depth, start_offset | edit · 从包围盒上沿向 −Z 切圆孔，要求 snapshot |
| `nx_counterbore_hole` | 实体建模 | body_id, center, hole_diameter, hole_depth, counterbore_diameter, counterbore_depth, start_offset | machining · −Z 两次布尔切除，要求 snapshot |
| `nx_countersink_hole` | 实体建模 | body_id, center, hole_diameter, hole_depth, countersink_diameter, countersink_angle, start_offset | machining · 夹角换算深度，要求 snapshot |
| `nx_shell` | 实体建模 | body_id, thickness, remove_face_index, inward | surface · 单面向内抽壳，要求 snapshot |
| `nx_edge_blend` | 实体建模 | body_id, radius, edge_indices | edit · 定半径圆角，必填选边和 snapshot |
| `nx_chamfer` | 实体建模 | body_id, offset, edge_indices | edit · 对称倒角，必填选边和 snapshot |
| `nx_unite` | 实体建模 | target_body_id, tool_body_ids | edit · 单个工具体，要求 snapshot |
| `nx_revolve` | 实体建模 | sketch_id, axis_start, axis_end, angle, reverse | sketch · 单一凸多边形轮廓，独立实体 |
| `nx_mirror` | 实体建模 | body_id, plane, offset | copy · 主平面及其偏移，要求 snapshot |
| `nx_linear_pattern` | 实体建模 | body_id, direction, count, spacing, reverse | copy · 移动副本，要求 snapshot |
| `nx_circular_pattern` | 实体建模 | body_id, axis, center, count, angle, reverse | copy · 旋转副本，要求 snapshot |
| `nx_undo` | 会话 | 无 | session · 仅当前预览任务 |
| `nx_fit_view` | 会话 | 无 | display · 确认后适合窗口 |
| `nx_release` | 会话 | 无 | session · 结束只读监听 |
| `nx_create_drawing_sheet` | 工程图 | name, size, projection, scale, model_view | drafting · 实验性 A3/A4 横向图纸及基本视图 |
| `nx_create_projected_view` | 工程图 | x, y, parent_view_id, name | drafting · 当前图纸，模拟 |
| `nx_list_drawing_sheets` | 工程图 | 无 | inspect · 模拟，最多 50 项 |
| `nx_list_drafting_views` | 工程图 | 无 | drafting · 当前图纸前 50 个视图 |
| `nx_list_dimensions` | 工程图 | 无 | drafting · 前 50 个尺寸名与计算值，无公差 |
| `nx_list_annotations` | 工程图 | 无 | drawings · 最多 30 条文字注释 |
| `nx_create_radius_dimension` | 工程图 | view_id, body_id, edge_index, pos_x, pos_y, dim_name | drafting · 模拟，限圆边并核对预期值 |
| `nx_delete_annotation` | 工程图 | annotation_id | drawings · 仅单行纯文字，手动确认 |
| `nx_export_pdf` | 工程图 | path, sheet_name | reports · 只导出当前具名图纸 |
| `nx_create_roughness` | 工程图 | pos_x, pos_y, value | drawings · 仅 Ra 注释，缺原生粗糙度符号 |
| `nx_create_title_block` | 工程图 | pos_x, pos_y | drawings · 仅标题信息文字，缺图框与原生模板 |
| `nx_set_attribute` | 属性 | name, value | assembly · 工作部件标量字符串 |
| `nx_list_attributes` | 属性 | 无 | assembly · 工作部件标量字符串 |
| `nx_measure_distance` | 测量 | body_id, edge_index_1, edge_index_2 | analysis · 同一实体的两条边 |
| `nx_create_note` | 工程图 | text, pos_x, pos_y | drawings · 指定当前图纸名，纯文字 |
| `nx_create_diameter_dimension` | 工程图 | view_id, body_id, edge_index, pos_x, pos_y, upper_tolerance, lower_tolerance, dim_name | drafting · 模拟，限圆边并核对预期值 |
| `nx_update_views` | 工程图 | 无 | drafting · 当前图纸过期视图，模拟 |
| `nx_create_dimension` | 工程图 | view_id, body_id, first_edge_index, second_edge_index, pos_x, pos_y, measurement, upper_tolerance, lower_tolerance, dim_name | drafting · 实验性水平或竖直标注，要求 snapshot，无公差 |
| `nx_script_execute` | 执行与后台任务 | code, run_id, expected_work_part_tag | scripts · 受限建模指令，手动确认 |
| `nx_script_report` | 执行与后台任务 | run_id | scripts · V2 任务回执 |
| `nx_background_submit` | 执行与后台任务 | length, width, height | background · 模拟，仅新建长方体 |
| `nx_background_status` | 执行与后台任务 | task_id | background · 模拟，仅新建长方体 |
| `nx_background_result` | 执行与后台任务 | task_id | background · 模拟，仅新建长方体 |
| `nx_gui_observe` | 界面 | 无 | gui · 指定安装目录的窗口统计 |
| `nx_gui_observe_pywinauto` | 界面 | 无 | gui · 可选 UIA 子控件数量 |
| `nx_gui_cancel_open_dialog` | 界面 | 无 | gui · 仅标准对话框，本机确认 |
| `nx_feature_health` | 模型检查 | 无 | inspect · 模拟，仅计数和抑制状态 |
| `nx_check_body` | 模型检查 | body_id, expected_volume, tolerance | geometry · 体积绝对偏差，无质量 |
| `nx_select_topology` | 模型检查 | body_id, kind, axis, position, tolerance, length, surface_kind, direction | analysis · 按包围盒中心坐标和边长筛选 |
| `nx_set_color` | 显示 | color, body_id, all_bodies, all_faces | display · 单实体及全部面，要求 snapshot |
| `nx_motion_setup` | 运动仿真 | 无 | motion · 本地开链运动学，未接入 NX Motion |
| `nx_motion_link` | 运动仿真 | bodies, fixed, name, all_bodies | motion · 本地开链运动学，未接入 NX Motion |
| `nx_motion_joint` | 运动仿真 | joint_type, link1, link2, origin, axis | motion · 本地开链运动学，未接入 NX Motion |
| `nx_motion_driver` | 运动仿真 | joint, value, name | motion · 本地开链运动学，未接入 NX Motion |
| `nx_motion_solve` | 运动仿真 | steps, solution_type, analysis_type | motion · 本地开链运动学，未接入 NX Motion |
| `nx_motion_status` | 运动仿真 | 无 | assembly · 只读集合检查 |
| `nx_motion_preflight` | 运动仿真 | 无 | assembly · 只读集合检查 |
| `nx_sorting_cycle_plan` | 输送计算 | belt_speed_mm_s, package_length_mm, gap_mm, sensor_distance_mm, stroke_mm, extend_speed_mm_s, return_speed_mm_s, latency_s, hold_s, package_count | plan · 理想计算 |
| `nx_roller_conveyor_plan` | 输送计算 | roller_diameter_mm, surface_speed_mm_s, duration_s, reduction_ratio, transmission, sample_count | plan · 理想计算 |
| `nx_set_face_color` | 显示 | color, face_tags | display · 同一实体，要求 body_id 和 snapshot |
| `nx_capabilities` | 会话与结构 | 无 | inspect · 仅探测集合 |
| `nx_tree` | 会话与结构 | max_depth | assembly · 只读限深 |
| `nx_datum_plane` | 几何与参数 | origin, normal | direct · 模拟，平面与平移 |
| `nx_trim` | 几何与参数 | body_tag, tool_tag, keep | direct · 模拟，平面与平移 |
| `nx_min_distance` | 几何与参数 | tag1, tag2 | analysis · 两实体间最近点和距离 |
| `nx_interference` | 几何与参数 | tag1, tag2 | analysis · 面干涉分类，无重叠体积 |
| `nx_delete_face` | 几何与参数 | face_tags, heal | direct · 单实体修补，模拟 |
| `nx_move_face` | 几何与参数 | face_tags, from_point, to_point | direct · 模拟，平面与平移 |
| `nx_mirror_body` | 几何与参数 | body_tag, plane_tag, plane_origin, plane_normal | compat · 主平面偏移镜像 |
| `nx_helix` | 几何与参数 | pitch, diameter, turns | machining · 默认位置的螺旋线 |
| `nx_expressions` | 几何与参数 | action, name, value | parameters · 仅列出可见表达式 |
| `nx_delete_body` | 几何与参数 | body_tags | direct · 单个实体，模拟 |
| `nx_gui_script` | 执行 | code | scripts · 受限指令别名 |
| `nx_sketch_new` | 草图 | 无 | sketch · 本地 XY 草稿 |
| `nx_sketch_add_line` | 草图 | x1, y1, x2, y2, sketch | sketch · 本地 XY 草稿 |
| `nx_sketch_add_arc` | 草图 | cx, cy, radius, start_deg, end_deg, sketch | sketch · 单弧弓形或扇形拉伸 |
| `nx_sketch_add_circle` | 草图 | cx, cy, radius, sketch | sketch · 本地 XY 草稿 |
| `nx_sketch_add_constraint` | 草图 | kind, ref1, ref2, help_point, sketch | sketch · 本地草稿计算 |
| `nx_sketch_add_dimension` | 草图 | kind, ref1, ref2, value, at, sketch | sketch · 本地草稿计算 |
| `nx_sketch_status` | 草图 | sketch | sketch · 本地草稿计算 |
| `nx_sketch_solve` | 草图 | sketch | sketch · 本地草稿计算 |
| `nx_sketch_close` | 草图 | sketch | sketch · 本地 XY 草稿 |
| `nx_batch` | 批处理与扩展建模 | ops, stop_on_error | batch · 仅独立实体创建，单批最多 12 项，失败停止 |
| `nx_boolean` | 批处理与扩展建模 | target, tool, operation | edit · 两个实体，要求 snapshot，仅单实体结果 |
| `nx_box` | 批处理与扩展建模 | l, w, h, origin, center, operation, target | primitive · 新建独立长方体，支持中心定位 |
| `nx_legacy_chamfer` | 批处理与扩展建模 | edges, offset | compat · 边索引与快照 |
| `nx_cone` | 批处理与扩展建模 | d1, d2, h, origin, dir, operation, target | primitive · 新建圆锥或圆台，d1 > d2 ≥ 0 |
| `nx_cylinder` | 批处理与扩展建模 | d, h, origin, dir, operation, target | primitive · 新建独立圆柱 |
| `nx_edges` | 批处理与扩展建模 | body, limit | compat · 限量只读 |
| `nx_exec` | 批处理与扩展建模 | code, timeout_seconds | scripts · 受限指令别名 |
| `nx_export` | 批处理与扩展建模 | filename, format | reports · 二进制 STL 或 STEP，后者要求 snapshot |
| `nx_legacy_extrude` | 批处理与扩展建模 | points, distance, dir, symmetric, operation, target | compat · 简单多边形新实体 |
| `nx_fillet` | 批处理与扩展建模 | edges, r | compat · 边索引与快照 |
| `nx_legacy_hole` | 批处理与扩展建模 | d, depth, origin, dir, type, cb_d, cb_depth, cs_d, cs_angle, through_length, target | compat · 平板负 Z 直孔 |
| `nx_import` | 批处理与扩展建模 | path, save_to, overwrite, fit | exchange · 可信 STEP，导入无几何体的测试件 |
| `nx_inspect` | 批处理与扩展建模 | 无 | compat · 限量只读 |
| `nx_loft` | 批处理与扩展建模 | profiles, body, arc_segments, ellipse_segments, operation, target | surface · 水平圆截面，创建实体或片体 |
| `nx_measure` | 批处理与扩展建模 | tags | geometry · 体积、面积、包围盒及拓扑计数，无质量 |
| `nx_new_part` | 批处理与扩展建模 | label | files · 限测试目录，保存仅限原件 |
| `nx_legacy_open_part` | 批处理与扩展建模 | filename | files · 限测试目录，保存仅限原件 |
| `nx_params` | 批处理与扩展建模 | feature | parameters · 按特征标签读取表达式 |
| `nx_pattern` | 批处理与扩展建模 | count, shape, type, operation, target, center, axis, angle, start_angle, step | compat · 直线独立副本 |
| `nx_legacy_revolve` | 批处理与扩展建模 | points, axis_point, axis_dir, angle, operation, target | compat · 凸多边形新实体 |
| `nx_save` | 批处理与扩展建模 | filename, overwrite | files · 限测试目录，保存仅限原件 |
| `nx_set_param` | 批处理与扩展建模 | feature, values, origin, dir | parameters · 数值常量，按表达式名，要求 nx_params 快照 |
| `nx_shaft` | 批处理与扩展建模 | segments, axis_point, operation, target | rotary · 分段直径和长度，沿 X 新建独立阶梯轴 |
| `nx_legacy_shell` | 批处理与扩展建模 | thickness, body, remove, tolerance | compat · 移除单面，向内抽壳 |
| `nx_sphere` | 批处理与扩展建模 | d, center, operation, target | primitive · 新建独立球体 |
| `nx_thicken` | 批处理与扩展建模 | thickness, body, faces, reverse, tolerance | surface · 整片加厚，要求 nx_sheet_bodies 快照 |
| `nx_tube` | 批处理与扩展建模 | od, id, h, origin, dir, operation, target | rotary · 旋转截面创建独立管件 |
| `nx_legacy_undo` | 批处理与扩展建模 | count | session · 当前预览且仅一步 |
| `nx_view` | 批处理与扩展建模 | action, orient, fit, fraction, scale | display · 标准方向及适合窗口，无 zoom |
| `nx_vpulley` | 批处理与扩展建模 | pitch_d, bore, grooves, angle, hub_d, hub_w, key_w, key_h, light_holes, light_d, light_r, filename | rotary · 简化带轮毛坯，改用外径，无键槽和轮毂 |
| `dev_environment` | 文档 | 无 | api · 指定根目录 |
| `dev_api_index` | 文档 | installation_id | api · 启动时选目录 |
| `dev_api_search` | 文档 | installation_id, query, limit | api · 按名称检索 |
| `dev_api_examples` | 文档 | query | guide · V2 本地调用示例 |
| `dev_api_errors` | 文档 | query | guide · 关键词诊断 |
| `dev_api_detail` | 文档 | installation_id, qualified_name | api · 仅成员标识及重载 |
| `dev_api_related` | 文档 | installation_id, qualified_name | api · 同一父级范围 |

## 第二批调用差异

files 与 sketch 的写入接口都需要用户在 NX 播放 task_journal.py 并确认。草图标识仅用于当前 MCP 进程中的草稿。完成草图不会立刻更改 NX。调用 nx_extrude 或 nx_revolve 后才会准备拉伸或旋转任务。内圆可以随草图拉伸一起形成通孔。任务回执仅反映 Journal 执行结果。详见 [四孔底板验收步骤](README.md#四孔底板验收步骤)。

## 第三批调用差异

第三批为 16 个 V1 入口提供受限实现，尚未在真实 NX 验收。各服务的名称、选择方式和验证样例见 [实体建模与测量](README.md#实体建模与测量)。创建基础实体与布尔运算分开提交。修改既有实体前必须取得当前会话的 snapshot。阵列按独立副本处理。测量结果不能代替拓扑检查。

## 第四批调用差异

本批新增 20 个与 V1 同名的入口和 1 个片体查询入口。参数写入、STEP 交换、工程图标注、着色和视图操作都遵循单次确认流程。详见[第四批实验工具](README.md#第四批实验工具)。所有条目仍待目标版本实机验收。

## 第五批调用差异

新增 14 个与 V1 同名的受限入口和 2 个辅助工具。原生粗糙度符号、标准标题栏和模型公差写入仍未完成。批量任务不支持通用脚本或后台队列。详见[第五批实验工具](README.md#第五批实验工具)。

## 第六批和本机适配

新增 15 个同名受限入口及 3 个辅助入口，累计 89/133 项同名。草稿约束仅参与本地计算。后台服务独立启用，只接受固定长方体任务。安装发现和会话探测只提供适配线索。详见[第六批实验工具](README.md#第六批实验工具)。

## 第七批和诊断工具

新增 19 个同名受限入口，累计 108/133。文件和草图共用已有 V2 状态，compat 提供 10 个独立入口，guide 查阅本地示例并给出排查建议。原表输入参数仅供对照，调用前需读取当前工具定义。详见[第七批兼容入口](README.md#第七批兼容入口)。

## 第八批

新增 4 个受限入口，累计 112/133 项同名。圆弧须显式选择闭合方式。径向标注须指定当前快照和预期尺寸。详见[第八批圆弧与标注](README.md#第八批圆弧与标注)。

## 第九批

新增 5 个受限入口，累计 117/133。撤销需要预览 Journal、任务编号和 NX 确认。关闭文件和刷新视图使用普通任务 Journal。参见[第九批会话和图纸操作](README.md#第九批会话和图纸操作)。

## 第十批

新增 8 个同名入口，累计 125/133。其中 5 个 motion 入口用于本地开链运动学，未实现 NX Motion 原生建模和求解。投影视图和两种删除操作均待实机验证。参见[第十批运动计算与模型编辑](README.md#第十批运动计算与模型编辑)。

## 第十一批

对照清单的 133 个名称均已有入口。最后 8 项包括 3 个指向同一受限建模流程的脚本入口、回执查询、3 个窗口工具和单行注释删除。名称覆盖不代表功能等价或验证完成。尤其需要核对 NXOpen 实机绑定、Windows 窗口行为、本地运动计算与原生求解之间的差异。V1 通用 Python 脚本不能原样运行。详见[第十一批使用说明](README.md#第十一批受限脚本窗口和文字注释)。

## 工具之外的迁移范围

- 独立核对安装检测、Journal 学习、历史记录、适配器导出与启动器。
- V2 可通过[独立资源适配器](EXTENSIONS.md)检索现有专业技能、题录、本地笔记并按需调用外部 MCP 管理器。默认关闭。未安装或验证真实第三方后端。
- 后续先校验工作部件、单位、对象身份和撤销，再补齐草图约束、独立孔特征、复杂布尔运算与导出。脚本执行、后台任务和界面操作单独评估权限。
