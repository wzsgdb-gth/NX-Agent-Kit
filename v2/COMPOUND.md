# 组合建模

适用于独立后台新建的毫米单实体。完整试用包提供固定后台入口 nx_background_submit 和动态入口 nxak_model_submit。后者还需选定正在运行的 UG，传当前 epoch 并建议指定稳定 request_id。不会选取、修改或保存前台工作件。

## 先预览再提交

在 v2 目录运行下列命令校验六个样件的操作格式。预览不启动 NX，expected_mm3 是设计者独立计算的目标值，不能视作实测。

~~~powershell
python -B -S background_batch.py examples/compound-parts.json
~~~

[六份可直接使用的请求](examples/compound-parts.json)依次为 L 形支架、多孔板、阶梯轴、四孔法兰、带槽连接块、回转套筒。以下是带槽连接块的单次提交参数。先求交截取长 50、宽 32、高 20 的实体，再切掉宽 10、深 6 的通槽。体积为 50 × 32 × 20 − 10 × 32 × 6 = 30080 mm³。

~~~json
{
  "shape": "compound",
  "params": {
    "expected_mm3": 30080,
    "steps": [
      {"op":"box","l":60,"w":32,"h":20},
      {"op":"box","l":50,"w":36,"h":24,"origin":[5,-2,-2],"mode":"intersect"},
      {"op":"box","l":10,"w":36,"h":8,"origin":[25,-2,14],"mode":"subtract"}
    ]
  }
}
~~~

记录 task_id，轮询同一服务的状态，完成后查询结果并核对 artifact_integrity。用 inspect 接口重新打开副本检查体积和边界。失败时 failed_operation 表示阵列展开后从 1 开始的序号，仅在有可用诊断时返回。超时或结果未知时先核对任务号和已有产物，禁止自动重提。

## 允许的操作

- 2 至 32 个步骤。首步 box、cylinder、cone、sphere、extrude 或 revolve。前四项也可用作后续工具体，必须指定 mode 为 unite、subtract 或 intersect。每步须留下一个发生实际变化的实体。
- box 使用 l、w、h。cylinder 使用 d、h。cone 使用 d1、d2、h。默认 origin 为原点，dir 为正 Z。sphere 用 center 和 d。extrude 和 revolve 使用与后台轮廓配方相同的字段，限首步。
- hole 使用 x、y、d、top、depth、through，从指定顶面沿负 Z 钻孔，depth 为实际去除深度。通孔为 true，平底盲孔为 false。孔不得破边或与其他孔相交。
- grid 从首孔 x、y 按 rows、cols、pitch_x、pitch_y 展开，单行或单列对应方向节距为 0。circle 围绕 x、y，使用 radius、count 和可选 start_deg。两者均需上述孔参数。总计最多 32 孔。
- chamfer、fillet 需要 size 和 edges。每条直边用 [xmin,ymin,zmin,xmax,ymax,zmax] 指定，须在当前结果中唯一命中。更改拓扑后重新选择，禁止使用上一件的 Tag。
- 每次建体后核对实体数和几何变化。成品体积相对误差不得超过百万分之一或绝对误差在 0.001 mm³ 内。失败不签发成功回执。脚本路径、外部模型、任意代码和多个输出实体不属于计划格式。

## 07.76 扩展操作

在标准版后台选择 shape=compound，engine=auto 或 python。下列任一扩展出现时，展开后最多 128 步，仍受 32 KiB 请求限制，不能混用 C# 专用 prism、arc_extrude 和 freeform。所有坐标使用毫米。新零件保存后用第二个独立进程重开，确认单实体、体积、文件摘要及各原生特征。若后续切削破坏被复核的特征，整项验收失败。状态不明时只轮询原任务。

- section_prism 指定 axis（X、Y 或 Z）、lo、hi、vertices。二维坐标分别按 YZ、XZ、XY 排列。首点 [u,v]，其余点可用 [终点u,终点v,弧上点u,弧上点v] 代替直线终点，末点用直线自动闭合。用作后续工具体时给出 mode。
- profile_hole 指定平面入口中心 origin、向内轴 axis、diameter、depth 和 through。通孔深度等于实际厚度，盲孔深度不含钻尖，tip_angle 默认为 180°。form 默认 simple，counterbore 增加 head_diameter、head_depth，countersink 增加 head_diameter、head_angle（包含角）。孔必须完整。
- symbolic_thread 选择完整圆柱，origin 为起始圆心，axis 指向螺纹延伸方向。给 internal、major、minor、pitch，可选 length 和 hand（right 或 left）。这是符号特征，不切出牙型。
- face_draft 用 origin、axis 定义中性平面，angle 为带符号角度，正值向轴正方向收缩。faces 列表的每项用 point 和 normal 指定原侧壁内点及外法线。仅限平面。
- native_shell 每件一次。thickness 为均匀内抽壳壁厚。openings 为需移除的面内点列表，空列表表示封闭。walls 至少一个测厚点，每项含保留外面内点 origin 和向内 axis。结果只证明给定测厚点。

以 40 × 30 × 20 板上的 M6×1 通孔为例，传入下列 params。体积按底孔直径 5 计算。

```json
{"expected_mm3":23607.300918301276,"steps":[
  {"op":"box","l":40,"w":30,"h":20},
  {"op":"profile_hole","origin":[20,15,20],"axis":[0,0,-1],"diameter":5,"depth":20,"through":true},
  {"op":"symbolic_thread","origin":[20,15,20],"axis":[0,0,-1],"internal":true,"major":6,"minor":5,"pitch":1}
]}
```

parametric 的 steps 仍限 32 步。数值支持单参数表达式 sin_deg、cos_deg、tan_deg（角度制）及 sqrt。每次按参数重新构建新件，参数表不会转成 PRT 内的关联表达式。32 KiB 中预留 1536 字节及封装空间用于结果校验。

- native_variable_blend 仅限末步，以 start、end 指定两垂直平面间直线凸棱的端点，start_radius、end_radius 指定对应半径。重开复查最近的原生 BLEND 及两端截面。

## 受限程序转组合计划

标准版 nxak2_guide 的 nxak_plan_program 接收 source 字符串。最多 16 KiB。用变量、向量、下标、算术和固定次数循环表达重复建模。sin、cos、tan 用弧度，sind、cosd、tand 用角度。禁止导入、属性访问和文件操作。以下文本只交给计划转换器。

```python
n = 4
h = 12
emit("box", l=60, w=60, h=h)
for i in range(n):
    a = i * 360 / n
    p = [30+18*cosd(a), 30+18*sind(a), h]
    emit("profile_hole", origin=p, axis=[0,0,-1], diameter=5, depth=h, through=True)
    emit("symbolic_thread", origin=p, axis=[0,0,-1], internal=True, major=6, minor=5, pitch=1)
expect(60*60*h-n*pi*2.5**2*h)
```

核对展开的尺寸、特征顺序、目标体积和本机能力，授权建模后才把完整 submit_arguments 交给同一配置的 nx_background_submit。program_digest 绑定展开的请求。在同一安装路径和任务目录内，相同摘要复用同一任务，失败或状态未知也不会重新启动。仅轮询原任务，禁止删掉摘要重试。此模式与 drawing_json 审阅入口分开，不可替代图纸确认。计划展开不执行 Python，不授予任意 NX Journal 执行权限。

## 末步原生特征与校验

- native_face_blend 以 first、second 两个仍会保留在面内的三维点定位相邻平面，radius 为恒定半径，side 选 convex 或 concave。复核原生面倒圆、半径和相切关系。
- detailed_thread 接收与 symbolic_thread 相同的字段，要求显式指定 length。internal=false 为外螺纹，internal=true 为内螺纹，须从完整柱面开始。仅支持单线 60° 螺旋切削，4 至 40 圈，至少留一个螺距的余量。成品体积须有独立依据，不可拿符号螺纹的毛坯体积代替。
- 复核 helical_cut 中的 backend、approximate、measured_pitch_mm、quarter_turn_mm 和 roots_checked。2612.1700 测得 ThreadBuilder，1872.1500 测得 ThroughCurves+Subtract 近似放样切除。两版牙尾和体积可能不同。这些检验不能证明牙底圆弧、配合等级或可直接用于生产。
- native_face_blend、native_variable_blend、detailed_thread 只能择一作为末步。校验不通过则保留本地失败记录。先检查原任务，状态未知不得自动重新提交。

## 关联草图

首步 constrained_profile 输入 points（从首点起按顺序给出 3 至 64 个 XY 顶点，单个直线轮廓允许斜边，自动闭合，勿重复首点）和 height。可追加 regenerate，包含同拓扑、同首点的新 points 与 height。每条边的 X、Y 分量符号及各顶点转向必须保持。斜边通过水平和竖直分量驱动。非零分量至少为 0.01 mm，边长至少为 0.1 mm，不接受相交、共线退化或过近的非相邻边。expected_mm3 始终按修改后的终态计算。重开核对 degrees_of_freedom=0、驱动尺寸数与关联拉伸。独立直线轮廓拉伸还要逐条匹配顶底边、竖边和各平面的边界，端点偏差不超过 0.002 mm。后续切削改变外形时不按初始棱柱验收最终实体。单独的 section_prism 或 constrained_profile 也可以构成单步计划。

工程图通道可把单轮廓线弧板及平行圆孔展开为 section_prism 与 profile_hole。要求所有圆孔有独立孔组、从端面进入且不相交。几何边距为正只说明孔未穿破外轮廓，不能保证壁厚符合工艺要求。反查仍须独立核对图纸，图像和三视图未核实时不得报告已核实。

## 多截面放样与路径扫掠

以下两种特征可单独创建或作为第一步。长度单位为 mm，设计体积须根据独立尺寸计算。后台保存后使用独立进程重开核验。

- section_loft 以 axis 指定 X、Y 或 Z，sections 为按 at 递增的 2 至 16 个平行截面。每个截面给出二维 center 和 radius，或给出逆时针凸多边形 vertices。多边形顶点数及对应顺序必须一致。相邻截面间按直线过渡，跨段不保证相切。
- path_sweep 使用 2 至 32 个三维折点 points，按内角顺序输入 bend_radii，指定外径 od 和内径 id。实心杆取 id=0。圆弧与直线相切，限开放路径、固定圆截面。设计体积等于截面积乘修圆后的中心线长度。

## 前台单次审阅

优先使用后台。需演示时，在空闲 NX 中用 Alt+F8 运行本包 compound_front776.py。在同一个 drawing 连接器调用 nxak_compound_review，传入与后台 Python compound 一致的 params。多窗口时传 expected_pid 指定目标 UG 进程。每次在线审阅都会分配独立任务号，第二个窗口若提示占用，请等待原监听退出，勿删除端点。监听最长 180 秒，确认和执行共用后续 300 秒。仅当 live_ready 为真且核对 pid、摘要和体积无误后，仅向 nxak_compound_submit 传回 digest、task_id 和 pid 一次。在 NX 确认新建未保存测试件，期间不要切换工作件。调用 nxak_compound_status 查看原任务。等待确认不等于完成，未知状态或撤销不确定时禁止重试。前台不保存、不导出，也没有后台的跨进程重开证明。

## 弹簧、片体和已有零件

- compound 首步 spring 创建关联螺旋线和圆线径扫掠。origin 是起始轴心，axis 为轴向，radial 是垂直于轴的起始径向。另给 mean_diameter、wire_diameter、pitch、turns（0.25 至 32）和 hand（left 或 right）。不含端圈磨平。
- 独立 shape=surface_patch。params.poles 是 XYZ 控制网，外层沿 V、内层沿 U，各方向 2 至 12 点。可选同尺寸正权重 weights、次数 degree_u 和 degree_v（1 至 5）、归一化夹持节点 knots_u 和 knots_v。省略次数及节点时按 Bézier 处理。只生成一张开放 BREP 片体，没有体积。核对 surface.samples、max_error_mm、self_intersection 和 reopened。
- guide 的 nxak_check_surface 接收 params={ "a": 曲面参数, "uv": [[0.5,0.5]] }。比较接缝时给出 a、b、edge_a、edge_b，边界为 u0、u1、v0 或 v1。必要时显式 reverse=true。只比较指定控制网的对应参数采样，奇异处可能无法判定，不代表整个区间通过。
- 独立 shape=face_offset。params 包含已完成任务的 source_task_id、source_sha256 和 offset。offset 给出平面内部点 point、外法线 normal、沿该法线的有符号距离 distance、独立体积 before_mm3 和 after_mm3。仅在新副本改一个平面，重开核对原生 OFFSET 和结果。拒绝任意文件路径。
- 独立 shape=heal_hole。params 包含 source_task_id、source_sha256 和 heal。heal 给出入口圆心 origin、指向出口的 axis、直径 diameter、孔深 depth、修补前后体积 before_mm3 和 after_mm3。仅删除并修补两平行平面间的完整直圆柱通孔。不要用于沉孔、盲孔、相交孔或斜切孔口。返回 heal.hole_removed 和副本重开证据。
- surface_thicken 使用 surface 控制网、正数 thickness 和 direction（positive 沿 du×dv，negative 反向）。成功时生成一实体及隐藏的关联源片。核对厚度、材料侧、关联和独立积分体积，变形过大或偏差超限会拒绝。

## 从已有实体反查剖面

对已完成且摘要匹配的单实体使用 nx_background_inspect，传 task_id 和 section。例如 {"origin":[0,8,0],"axis":[1,0,0],"up":[0,0,1],"offsets":[1,2.5,4]}。服务在副本上沿 origin + offset × up + t × axis 双向追踪，返回每条采样线中材料所占的 t 区间，单位 mm。axis 和 up 须正交，自动归一化。每次 1 至 64 行。uncertain 为 true 的行不能判为空腔。误差只说明双向采样一致性，不表明采样线之间无漏项。此入口暂不接收独立片体和保留源片的加厚件。

对于提交时已绑定图像的任务，额外提供 section_expected，字段为 image_sha256、spec（与 section 一致）、tolerance_mm、rows。每行包括 offset、intervals、evidence_id、estimated。区间来自原图，不得从待验模型反推。缺料和多料分别给出差集，估算行不能算通过。图像摘要只校验与提交时一致，无法证明人工或模型解读正确。whole_drawing_verified 固定为 false。

## 局部曲面提取

独立 shape=surface_trim。params 包含 surface、u 和 v，如 u=[0.1,0.8]、v=[0.25,1]。仅矩形参数域，保留隐藏原片，生成非关联子片，不提供任意裁边。重开检查四条边、端点和映射误差。

## 多剖面复核与缺料定位

### 从已绑定原图提取投影抽样点

在 nxak_drawing_review 审阅 compound 或 surface_sew 时，可另传 projection_scan。先用两条已知尺寸核对比例与方向。仅在无透视、比例一致、线条清楚的正交视图上选择穿过完整轮廓的扫描行。以下为示意，必须据图调整。

```json
{"crop":[10,10,230,150],"origin_px":[120,80],"px_per_mm":2,"row_pixels":[45,80],"crossings":[2,4],"view":"XY","min_width_px":1,"clearance_px":6}
```

crop 为左上含、右下不含的原图像素边界。origin_px 对应模型零点，row_pixels 为原图绝对行号，向下递增。XY、XZ、YZ 的首轴向右，次轴向上。crossings 逐行指定独立辨认的轮廓交点数量，含内孔边。每行必须从背景进入并回到背景。扫描 2 至 8 行，总交点不超过 32。min_width_px 为保留笔画的最小水平宽度（1 至 5），clearance_px 为两侧起始取样距离（4 至 24）。检查 evidence 中的本行、上下邻行笔画和取样点。若存在标注、隐藏线、局部遮挡或歧义，不应使用该行。未支持透视矫正或根据渲染图判断深度。

默认核查整行，裁剪外有笔画时拒绝。多视图页面须根据图纸总宽和基准另给 view_span_px，填完整视图最左、最右两列的原图像素位置，裁剪框必须覆盖两端。该范围由操作者或读图 Agent 指定，填错仍可能把内孔当作外形。窄于 min_width_px 的笔画默认中止抽查。只有确认是中心线或尺寸界线才可在 ignore_thin_px 逐列列出，报告会保留忽略的像素列。请同时核查两侧确实为空白背景。

服务按图片内容识别格式。JPEG 使用标准版宿主环境的 Pillow 解码，保留原始字节摘要，拒绝需旋转的照片。PNG 沿用内置解码，扫描时拒绝带 eXIf 的图片。图片和计划绑定不包含取样配置，请在测量前独立保留 projection_samples 及其依据。核对后仅把 projection_samples.projection 与 task_id 交给 nx_background_inspect。逐点比对不可用作完整轮廓或制造公差证明。

### 提交前固定轮廓，再测量边界偏差

新任务在 projection_scan 传入含 views 键的对象，其值为上述扫描配置的数组。一次可选 XY、XZ、YZ 中的 1 至 3 个不同视图，使用同一张图和同一模型坐标系。全部视图合计不超过 8 行和 64 个端点。每个交点必须有左右两个不同采样点，且跨越本行及上下邻行的完整笔画。斜视、镜像视图或无法明确标定的图纸请保留为待复核。

1. 在 nxak_drawing_review 检查 projection_samples.views 中的像素、忽略列和方向，保存 edge_projection、edge_sha256 与返回的 drawing_json 和 digest。配置本身另存。摘要绑定的是毫米位置、预期材料状态及原图笔画范围，不能证明标定正确或来源独立。
2. 仅在确认计划后，用返回的 drawing_json 和 digest（作为 plan_digest）及原配方提交一次。已完成的旧任务不能补签。
3. 用同一服务调用 nx_background_inspect，传 task_id、上述 drawing_json、plan_digest 和 projection（取 edge_projection）。摘要不符时拒绝测量。仅作诊断时可省略成对的文档和摘要，未绑定的轮廓即使吻合也只返回 sampled_match，reference_bound 和 verified 都为 false。
4. 逐行查看 reports。bands_mm 按扫描方向计量，用相邻三行同一笔画的最左和最右像素外缘形成。observed_mm 为射线定位区间，signed_residual_mm 为实测减原图的区间差，min_deviation_mm 是离开笔画范围的最小距离。像素宽度不代表制造公差。相邻采样发生多次翻转或材料无法确定时保留 uncertain。端点已矛盾时只报告不符，不能把未定位的区间当成准确边界。
5. 若多个交点共同支持一种偏移，hypotheses 可给出测量减图纸的可能偏移区间。请复核视图原点、方向和尺寸，不自动平移或重建。离散射线不能排除未采到的小孔或证明整图一致。

核验正交投影时，可单独给 nx_background_inspect 传 task_id 和 projection。先在原始视图上按已标尺寸定标并记录原点、朝向和取样依据。每行选取有材料与无材料的点，避开标注、相切线和模糊区域。原图摘要要与任务绑定一致。下面以两行示意，实际使用时替换摘要、坐标与布尔值。

```json
[
  {"image_sha256":"<sha256>","frame":{"origin":[0,5,0],"axis":[0,0,1],"up":[1,0,0],"offsets":[2,45]},"occupied":[true,false]},
  {"image_sha256":"<sha256>","frame":{"origin":[0,15,0],"axis":[0,0,1],"up":[1,0,0],"offsets":[2,45]},"occupied":[true,false]}
]
```

一次传 2 至 8 行，合计最多 64 条不同射线。axis 为沿 X、Y 或 Z 的单位视线，正负均可。每个样点位于 origin + offset × up，单位 mm。occupied 按 offsets 顺序填写，整条视线穿过材料为 true，完全空白为 false。空白仅指没有测到材料区间，不能排除相切。盲孔底有材料，孔深另用剖面核对。报告按行给出偏差，uncertain 表示无法判断。只检验所给位置，不识别输入像素或推断完整轮廓。

相邻轮廓之间，在前一对采样的右端点与下一对的左端点之间另查四分之一、中点和四分之三处的材料状态。guard_counts 与边界 counts 分开计数，逐行明细见 guards。任一额外位置不符或无法判断都会阻止通过，并暂停平移建议。仍可能漏掉采样之间的细小特征。

对仍未决且两端材料状态相反的边，系统从有材料一侧最宽的实测区间取四分之一和四分之三深度，交换射线方向和扫描方向。每条边最多追加两次横向测量，排除过薄或超范围的区间。reports[].cross_sections 中的 depth_mm 沿原 axis，boundary_mm 沿原 up，均相对原点。witnessed 表示该层找到材料边界，conflict 表示横向结果与原采样冲突，uncertain 表示无法判定。有限层不能证明整个投影边界，不能据此把未决改成通过。

轮廓细分回执中，每行 diagnostics.probe_count 统计边界采样位置数。exceptions 按边列出出现异常的采样过程，edge 从 1 开始，probes 按测量顺序列出偏移、材料状态和原因。material 为 null 表示未知。unresolved 为 false 表示独立的双侧采样已夹住过渡，原异常点依然未知。bracket_width_mm 是最后保留的区间宽度，不能当作加工公差。

仅向 nx_background_inspect 传 task_id 和 section_matrix。数组中每项与上面的 section_expected 格式相同，使用同一张原图、同一单位。选 2 至 8 个不同截面，合计不超过 64 行。沿孔轴和横穿孔中心各取一组，避开与边界重合的采样线。先从图纸记录材料区间和依据，再提交检测。

服务在一次独立重开中检查同一份副本，返回各截面的偏差与可能原因。mismatch 时按 evidence_id 回看原图。uncertain 时补充尺寸或调整采样位置。verified 只覆盖采样线。镜像或平移等提示不能作为自动改图或重新提交的授权。

## 用受限程序表达放样

把下面的文本作为 nxak_plan_program 的 source。两端半径分别为 3 mm、2 mm，高度为 6 mm，第二截面沿 Y 偏移 1 mm。理论体积为 38π mm³。

```python
a={"at":0,"center":[0,0],"radius":3}
b={"at":6,"center":[0,1],"radius":2}
emit("section_loft",axis="Z",sections=[a,b])
expect(38*pi)
```

只静态展开受限语法，不能执行任意 Python。审阅通过后向 nx_background_submit 原样传入 submit_arguments，保留 program_digest。若返回 reused，查询该任务。状态不明时禁止再次提交。

## 从曲线生成开放片体

把下列任一行作为 nxak_check_surface 的 params。它在本地生成控制网，支持通过 uv 额外指定采样点。检查 regular_at_samples 和 points。仅在几何符合需要且返回 submit_arguments 后，才把该字段原样传给 nx_background_submit。

```jsonl
{"revolve":{"origin":[0,0,0],"axis":[0,0,1],"radial":[1,0,0],"angle_deg":225,"poles":[[10,0],[13,5],[8,12]],"degree":2,"weights":[1,0.8,1]}}
{"ruled":{"curves":[{"degree":2,"poles":[[10,0,0],[10,10,0],[0,10,0]],"weights":[1,0.7071067811865476,1]},{"degree":2,"poles":[[12,0,15],[12,4,16],[5,12,17],[0,12,15]],"knots":[0,0,0,0.4,1,1,1]}]}}
{"coons":{"u0":[[0,0,0],[0,30,0]],"u1":[[40,0,0],[40,15,4],[40,30,0]],"v0":[[0,0,0],[20,0,5],[40,0,0]],"v1":[[0,30,0],[40,30,0]]}}
```

- revolve 将半径和轴向高度组成的母线绕 axis 旋转，radial 指向起始半径。按右手定则输入有符号角度，绝对值大于 0 且小于 360°。不支持触轴或封盖。U 参数在圆弧段内与角度不成正比。
- ruled 连接同次数的两条空间曲线，统一节点后每条最多 12 个控制点。两条曲线起点相连，终点相连。若第二条方向相反，在 ruled 内指定 reverse_second 为 true。
- coons 使用四条非有理 Bézier 边界，每条 2 至 6 个控制点。u0、u1 沿 V 增大方向，v0、v1 沿 U 增大方向。四个角必须一致。

三者均交付独立 NURBS 或 Bézier 片体。原始构造曲线不作为可编辑父特征保存。采样不能排除点间缺陷，需检查后台任务的 reopened、artifact_integrity 和 surface。相邻片体的 G0/G1/G2 检查需另传两片控制网及匹配边。

## 桥接两条完整 Bézier 边界

向 nxak_check_surface 的 params 传入以下结构。

```json
{"bridge":{"a":{"poles":[[[0,0,0],[10,0,0]],[[0,8,0],[10,8,0]]]},"edge_a":"u1","b":{"poles":[[[20,0,2],[30,0,2]],[[20,8,2],[30,8,2]]]},"edge_b":"u0","continuity":"g2"}}
```

用 continuity 指定 g1 或 g2。两侧参数方向相反时设 reverse 为 true，可用 scale_a、scale_b 调整端部导数比例（0.1 到 2）。检查 conversion.seams.a 和 b 的采样结果。返回的 submit_arguments 只创建中间桥面，不包含两侧原片，不执行缝合。暂不支持多跨边界和部分边界。

## 原生缝合实体

用 nxak_check_model 预检 shape 为 surface_sew 的任务。params 只包括 sheets、tolerance_mm、expected_mm3。每个片体使用 surface_patch 参数，输入 4 至 32 片，合计最多 1728 个控制点，任务 JSON 还须在 32 KiB 内预留回执空间，缝合容差限 0.0001 到 0.01 mm。体积须独立计算。预检核对全边配对、方向和连通性。仅接受整条边按相同或反向参数匹配，不会自动补洞、拆边或调整设计尺寸。

可先调用 guide 的 nxak_check_surface，传入 params.sew，其中 sheets 为原始控制网列表，tolerance_mm 为缝合容差。它会在每个非零节点区间分别做两阶高斯积分，给出设计估算体积和 submit_arguments。该数值独立于 NX 的实测结果，仍来自同一份设计，不能用它证明图纸解读无误、曲面连续或没有自交。

如果 UG 无法保留单片四边面，先确认旧任务已终止，再在 params.sew 中显式设置 split_spans=true，沿节点提取有理 Bézier 片。工具重查边界配对、体积及输出规模。存在 T 形接缝、体积漂移或片数超限时停止。更改后的参数须重新审阅，不能重发状态不明的任务。

经审阅后提交，后台使用选定 UG 的 Python 通道。在新零件上生成各片并执行原生缝合。检查重开的 surface 证明，要求一个可见实体、没有残留片体和未缝合输入、面数未变、双邻面边界连通、采样偏差及实测体积符合要求。若 UG 将相邻面合并使原面对应关系丢失，本通道会拒绝。未知执行状态仅查询原任务。

在建模前查看 seam_report。它按原片号和边名定位最大法向夹角、最大间隙和未决接缝。拆片后片号以返回的 sheets 顺序为准。尖角可能是设计要求，不能直接按最大夹角自动修改零件。

建模后可调用 nx_background_inspect，传原 task_id 和 survey=true。对末特征为 SEW 的单实体，查看 measurements.seam_normals。最多 64 条边，每边取 15 个内部位置，核对端点、边上位置、两侧面投影及法向。complete 仅表示采样完成。by_edge 保存本次重开的局部边序号及夹角，编号不保证跨重开一致。无法定位修剪边界、缺少测量或出现重复点时保持未完成。离散值不能证明整条边的 G1 或 G2 连续性。

## 查看操作参数与草图重生成

先调用 nxak_operation_info() 列出支持的组合操作，再用 operation 指定名称，如 constrained_profile。返回的是语法示例。尺寸、工序和目标体积仍由原始设计决定。以下为受限程序示例，在不改变闭合方向和锚点的条件下调整原生草图。

```python
v=[[0,0],[20,0],[20,10],[0,10]]
q={"points":[[0,0],[25,0],[25,12],[0,12]],"height":6}
emit("constrained_profile",points=v,height=4,regenerate=q)
expect(1800)
```

两点直线 path_sweep 可显式使用 bend_radii=[]。空列表只接受指定字段的字面量，不能用作任意向量。

## 开发版验收范围

下表记录 2027-01-02 的分阶段实测。只说明对应样例和构建，不代表全部工具均已通过真实客户端验收。

| 项目 | 已核实的结果 | 仍须验证 |
| --- | --- | --- |
| UG 1872 与 Designcenter 2612 前台 | 同一两步通孔块均为一个实体，体积约 1137.16815 mm³，未保存 | 新增最终原生特征复核后需再验收 |
| 两版后台 | 旋转、直纹、Coons、桥接四类独立片体保存和重开，逐片核对采样 | 桥面两端 G2 仅按控制网采样，未核验整件所有接缝 |
| 原生缝合 | 六平面实体 1200 mm³，弯曲盖板 1280 mm³。盖板中心截面五个测点为 5.48、5.5625、5.75、5.5625、5.48 mm | 任意裁边、自动修补和多实体尚不支持 |
| 图纸绑定 | 同一副本三个截面共九条采样线，另用 1 mm 偏差对照定位到错误区间 | 采样未覆盖的几何及图像解读仍须独立复核 |
| 安装与兼容 | 标准配置和候选插件在两版隔离环境完成过服务发现 | 每次更新后重新核对运行包与工具菜单。NX 12 未实机验收 |
| 程序 | 受限计划可静态展开，真实后台执行由受审模块完成 | 通用源码执行隔离条件未满足，保持关闭 |

上述项目均不计入 50 件陌生工程图盲测。未完成全部分类和真实客户端验收，不作为正式发布依据。
