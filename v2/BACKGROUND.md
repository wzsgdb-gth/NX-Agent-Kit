# P6 后台单件建模实验

**NX 1872 待验收。** 仅在 Windows 本机、可信 NX 安装和已确认可用的许可上运行。每次提交会启动独立的 NX 进程，可能占用许可。没有前台弹窗，启用 background 服务前请确认允许 Agent 创建本机测试文件。

## 运行步骤

1. 按 [V2 说明](README.md) 安装外部 Python 依赖，运行 `adapt.py --root "D:\Siemens\NX1872" --background --verify --write nx1872.local.json`，替换安装路径，选择未使用的配置文件名。确认安装中有 NXBIN/run_journal.exe 或 UGII/run_journal.exe。--verify 只检查 MCP 握手。
2. 在测试客户端加载生成的 background 服务。调用 nx_background_submit，每次只提交下表的一组参数。默认长方体仍可传 `{}`。所有长度单位均为 mm，槽夹角单位为度。
3. 保留 task_id，按 `{"task_id":"替换为本次编号"}` 调用 nx_background_status。完成后以相同参数调用 nx_background_result。请先完成一个任务再提交下一个。
4. completed 后从用户主目录下的 .nxak-v2 进入 relative_path，重新打开零件，核对实体数、尺寸、方向与 NX 实测体积。结果、回执和测试件留在用户电脑上，分享报告前移除个人路径及零件文件。

## 结果文件核对

nx_background_status 仅报告运行状态。新任务在后台进程退出并核对保存回执后，将 PRT 的 SHA-256 写入本机任务完成记录。nx_background_result 重新读取文件，核对摘要、保存回执中的请求和适用的实测体积。内容发生变化时拒绝返回路径，请先核对原任务，不要自动重跑。

- artifact_integrity 为 matched 时，artifact_sha256 是本次匹配的文件摘要。这只说明文件与完成记录一致，仍需在 NX 中重开并检查几何。
- 历史记录缺少摘要时，结果保留原路径并标注 legacy_unverified。不会用当前文件反推历史摘要。
- 以上核对以本机任务记录可信为前提。若要继续编辑，建议在副本上操作。

## 参数示例

| 几何体 | nx_background_submit 参数 |
|---|---|
| 长方体 | `{"length":40,"width":30,"height":20}` |
| 球 | `{"shape":"sphere","params":{"d":6}}` |
| 圆柱 | `{"shape":"cylinder","params":{"d":6,"h":8}}` |
| 圆锥或圆台 | `{"shape":"cone","params":{"d1":6,"d2":0,"h":8}}` |
| 阶梯轴 | `{"shape":"shaft","params":{"segments":[{"d":20,"l":10},{"d":12,"l":20}]}}` |
| 套筒 | `{"shape":"tube","params":{"od":20,"id":10,"h":40}}` |
| 带键槽带轮 | `{"shape":"keyed_pulley","params":{"pitch_d":140,"bore":42,"grooves":7,"angle":34,"hub_d":90,"hub_w":150,"key_w":12,"key_h":4.3,"light_holes":6,"light_r":53,"light_d":8}}` |
| 阵列倒角孔板 | `{"shape":"array_plate","params":{"l":100,"w":60,"h":20,"rows":2,"cols":2,"pitch_x":76,"pitch_y":36,"hole_d":8,"chamfer":1,"corner_r":5}}` |
| 简化带轮 | `{"shape":"vpulley","params":{"outer_d":80,"bore":20,"grooves":2,"angle":40,"depth":4,"pitch":12,"margin":3}}` |
| 简化法兰 | `{"shape":"flange","params":{"od":80,"id":30,"h":10,"pcd":60,"hole_d":8,"count":4}}` |

- 基础形状固定使用原点，阶梯轴沿 +X，套筒、法兰和简化带轮沿 +Z。轴允许 1 到 24 段，相邻同径段请先合并。圆锥要求 d1 大于 d2。
- 法兰用套筒毛坯加 2 到 32 个均布通孔。pcd 为分度圆直径，hole_d 为孔径，首孔在 +X。孔间、孔到内外圆最小几何间隙 0.01 mm。法兰和带轮只用于几何验证，未检查行业标准或加工可行性。
- 固定参数不接受自定义路径、脚本或 NX 命令。每个任务只创建一个实体。任务目录为 jobs/任务编号，原有长方体保留 block.prt，其他形状使用 model.prt。
- 长方体验证单个实体和保存回执。新增形状还要求保存前测量的 volume_mm3 与理论 expected_mm3 相对偏差不超过 0.1%。示例阶梯轴体积为 1720π mm³，示例法兰为 13110π mm³。体积一致不能证明拓扑和尺寸正确。

## P6.8 后台轮廓建模

以下参数也可直接加入 [后台批处理](BACKGROUND_BATCH.md) 数组。每个任务只生成一个独立零件。运行前按批处理的预览步骤核对形状和理论体积。

| 类型 | nx_background_submit 参数 |
|---|---|
| 四孔板 | `{"shape":"plate","params":{"l":100,"w":60,"h":20,"holes":[[12,12,8],[88,12,8],[88,48,8],[12,48,8]]}}` |
| 带孔三角形拉伸 | `{"shape":"extrude","params":{"vertices":[[0,0],[20,0],[0,20]],"holes":[[4,4,2]],"distance":10}}` |
| 矩形截面绕 X 轴回转 | `{"shape":"revolve","params":{"vertices":[[0,2],[10,2],[10,4],[0,4]],"axis_start":[0,0],"axis_end":[1,0],"angle":360}}` |
| 四分之一圆扇形拉伸 | `{"shape":"arc_extrude","params":{"center":[0,0],"radius":10,"start_deg":0,"end_deg":90,"closure":"sector","distance":3}}` |

- plate 从 XY 原点沿 +X、+Y、+Z 构造，l、w、h 分别对应三轴。holes 为最多 32 个通孔的 [x, y, 直径] 列表，孔边到轮廓或其他孔的间距需大于 0.01 mm。示例理论体积为 120000 − 1280π mm³。
- extrude 和 revolve 使用 XY 平面上的 3 到 64 个多边形顶点 [x, y]，可顺时针或逆时针。自动闭合，无需重列首点。extrude 支持简单凹形或凸形，可选 holes。revolve 仅限严格凸形且无孔，旋转轴由两个 XY 点确定，不能穿过轮廓内部。角度 0.01 到 360 度，可用 reverse 反转轴向。示例理论体积依次为 (200 − π) × 10 和 120π mm³。
- arc_extrude 接受弧心、半径、起止角和封闭方式。sector 为扇形，chord 为弓形，角度增量需大于 0 且小于 360 度。示例理论体积为 75π mm³。
- extrude 与 arc_extrude 默认沿 +Z 拉伸，可用 reverse 反向，offset 为沿所选方向的非负起始偏移。上述四种形状都需在保存前校验实体数与体积。请在 NX 中重新打开，复查孔位、孔数、方向和截面。离线模拟无法确认当前 NXOpen 版本的草图构造器和截面选择行为。

## 失败与恢复

queued、running 表示排队或运行。failed 可按 stage 定位进程启动、请求、NX 运行器或回执检查。等待运行器超过 600 秒记为 interrupted，排队或运行状态超过 660 秒未更新时查询显示 unknown。此时请先核查本机 NX 进程、许可和任务目录，勿自动重试、删除任务或使用残留的零件。仅在确认任务已结束、无需保留结果后手动清理对应任务目录。

每次提交由外部进程和 Journal 校验请求摘要、固定字段和数值范围。摘要用于检测请求变更，无法隔离有权访问同一账号文件的其他程序。请仅使用可信本机环境。

## 已完成任务的只读拓扑检查

适用于新版后台服务中有成品摘要且可通过 nx_background_result 核对的单实体毫米件。每次检查都要占用 NX 许可，串行运行。只接受已有 task_id，不能指定任意文件或脚本。服务在独立进程中重开临时副本，核对体积并在读取前后复查原件。正常完成后删除检查副本。未验证的历史任务仍可查询原回执，不能直接进入此流程。

### 查看尺寸与孔口

对 nx_background_inspect 只传 task_id 时返回面数、边数、圆柱面数、包围盒、实测体积及指纹。若还需确认四个直径 8 mm 的上孔口，传入以下参数。side 也可设为 bottom。

~~~json
{"task_id":"替换为本机法兰任务号","diameter_mm":8,"expected_count":4,"side":"top"}
~~~

选择器仅识别贯穿整个零件高度、轴线平行于 Z、两端为平面且上下孔口均为单条完整水平圆边的直孔。直径与边界容差 0.001 mm。分割边、盲孔、沉孔、斜孔和带倒角孔口不在本轮支持范围。按匹配的孔数严格核对，不猜选。face_id 和 edge_id 只在单次报告内有效，不可用于写入或在重开后复用。

### 对比同一坐标系下的孔位

nx_background_compare_holes 串行重开两份任务副本。两件必须位于相同坐标系，给定直径的目标孔数量应一致。不会自动配准或推断两个孔之间的设计关联。

~~~json
{"before_id":"第一件任务号","after_id":"第二件任务号","diameter_mm":8,"expected_count":2,"side":"top"}
~~~

removed_centers_mm 和 added_centers_mm 分别给出消失和新增的孔口中心，unchanged_centers 给出未变数量。中心按各轴 0.001 mm 匹配，一对多或多对一会中止。指纹使用六位小数的局部几何与面边邻接摘要，独立于临时编号。指纹变化可能比孔位容差更敏感。指纹相等不能证明曲面完全一致，也不能授权编辑。未识别的几何以 other 记录。

### 重现实机对比

使用本机已核验的标准法兰任务，外径 80、内径 30、厚 10、节圆直径 60、四孔直径 8，首孔沿 +X。以下命令会额外创建两个独立后台板件任务并保留结果。运行中断后先核对原任务，勿直接重跑。

~~~powershell
$p = '.\.venv\Scripts\python.exe'
& $p -m p9.check_topology --flange-task $taskId --create-two-plates
~~~

## P9.5 只读选择与孔型统计

nx_background_inspect 的 bore_counts 按内圆柱壁分类。through 是无台阶直通孔，blind 是平底盲孔，counterbore 是两个同轴圆柱段共享平肩的贯穿沉孔。unsupported 表示无法可靠分类的内圆柱壁数量，不代表完整孔数。外圆不计入。只有上下端面之间的标准 Z 向整圆直通孔可按直径选择。沉孔和盲孔仅统计。单侧完整的同轴外扩圆锥入口可归入 conical_entry。分割孔壁和其他复杂孔可能归入 unsupported 或未被识别。

使用 nx_background_select 时，先从 nx_background_inspect 取得本次任务的 fingerprint，然后选择一种几何意图。示例中的编号及指纹需要替换为实际返回值。

~~~json
{"task_id":"任务号","expected_fingerprint":"检查所得的64位指纹","intent":{"kind":"end_plane","side":"top"}}
~~~

~~~json
{"task_id":"任务号","expected_fingerprint":"检查所得的64位指纹","intent":{"kind":"hole_rims","side":"bottom","diameter_mm":8,"expected_count":4}}
~~~

服务重新打开已核验的任务副本并复算几何指纹。发生变化时拒绝旧请求，需重新检查。end_plane 只选择实体 Z 极值处唯一的水平端面，返回边界列表，不推断外圈顺序。side 必须为 top 或 bottom。孔数范围为 1 至 32。选择条件不接受 Tag、面号或边号。返回的编号仅在对应报告中有效，不能用于前台写入。

混合孔板验收脚本 p9/bore_fixture.py 仅供独立 NX 测试进程使用。需在新的空测试目录运行 run_journal.exe，子进程环境设置 NXAK_BORE_FIXTURE=isolated。它创建未保存的 100 × 60 × 20 mm 板件，输出 fixture.json。按 X 坐标顺序预期为通孔、平底盲孔、平肩沉孔和锥形入口孔。不要从前台播放。


## P9i 对称倒角预览

仅处理有可核验完成记录的后台任务。先用 nx_background_inspect 读取任务的 fingerprint。含圆锥的旧报告需重新生成。新报告中的 conical_entries 最多列出 32 个确定匹配的外扩入口，记录孔径、入口直径、轴向深度和圆锥夹角。相同的几何可以来自倒角或沉头加工，不能仅凭外形确定设计用途。

向 nx_background_preview_chamfer 传入以下参数，替换任务号和指纹。该调用消耗一次独立 NX 进程，返回数值预览，不保存新件或图片，也不改变当前窗口。

~~~json
{"task_id":"本机任务号","expected_fingerprint":"当前检查报告中的64位指纹","diameter_mm":8,"expected_count":4,"side":"top","setback_mm":1}
~~~

- side 取 top 或 bottom。仅处理所选一侧的完整 Z 向直通孔口，按孔径筛选并严格核对数量。输入为 0.01 至 10 mm 的等距退让量，孔口截面的倒角为 45°。
- 用同端面的圆边及直线边包围盒估算净距。退让量加 0.001 mm 必须小于壁高与半净距的较小值。尺寸不合格、边界不明确、指纹变化或数量不符时拒绝预览。该筛查不覆盖内部所有干涉，也不能推导出可加工的圆角半径。
- 在副本内重新解析边，预览后按每个孔心复核入口直径、深度、90° 夹角、锥面数量与总去除体积。撤销后体积和几何指纹均应恢复。只有 rolled_back_preview 表示验证完成。失败或超时时核对原始任务状态，不自动重试。
- 单孔去除体积为 π × s² × (r + s/3)，r 为原孔半径，s 为等距退让量。预览回执中的 removed_mm3 是 NX 实测差值，expected_mm3 是几何理论值。

## 凹轮廓拉伸

07.37 可使用以下后台请求生成带一个直径 2 mm 通孔的 U 形板。外框 20 × 15 mm，缺口 8 × 10 mm，厚 5 mm，预期体积约 1084.292 mm³。

```json
{"shape":"extrude","params":{"vertices":[[0,0],[20,0],[20,15],[14,15],[14,5],[6,5],[6,15],[0,15]],"holes":[[3,5,2]],"distance":5}}
```

外轮廓仅允许一个简单多边形。孔心必须在材料内部，孔边与轮廓和其他孔的距离须大于 0.01 mm。示例中将孔心移动到 [10,10] 会落入缺口，准备阶段即拒绝。后台沿用 0.01 mm 的转角检查。

交互式草稿用 nx_sketch_line 逐段添加并显式闭合，第 64 段必须回到起点。重复顶点、自交、共线折返和低于 0.001 mm 建模容差的转角或非相邻边间隙会被拒绝。添加失败时从上一个有效端点继续。尺寸及对齐约束若导致绕行方向翻转，保留原草稿。约束仍由本地求解器处理，未写入 NX 原生约束。
