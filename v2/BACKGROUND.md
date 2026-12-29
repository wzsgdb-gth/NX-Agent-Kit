# P6 后台单件建模实验

**NX 1872 待验收。** 仅在 Windows 本机、可信 NX 安装和已确认可用的许可上运行。每次提交会启动独立的 NX 进程，可能占用许可。没有前台弹窗，启用 background 服务前请确认允许 Agent 创建本机测试文件。

## 运行步骤

1. 按 [V2 说明](README.md) 安装外部 Python 依赖，运行 `adapt.py --root "D:\Siemens\NX1872" --background --verify --write nx1872.local.json`，替换安装路径，选择未使用的配置文件名。确认安装中有 NXBIN/run_journal.exe。--verify 只检查 MCP 握手。
2. 在测试客户端加载生成的 background 服务。调用 nx_background_submit，每次只提交下表的一组参数。默认长方体仍可传 `{}`。所有长度单位均为 mm，槽夹角单位为度。
3. 保留 task_id，按 `{"task_id":"替换为本次编号"}` 调用 nx_background_status。完成后以相同参数调用 nx_background_result。请先完成一个任务再提交下一个。
4. completed 后从用户主目录下的 .nxak-v2 进入 relative_path，重新打开零件，核对实体数、尺寸、方向与 NX 实测体积。结果、回执和测试件留在用户电脑上，分享报告前移除个人路径及零件文件。

## 参数示例

| 几何体 | nx_background_submit 参数 |
|---|---|
| 长方体 | `{"length":40,"width":30,"height":20}` |
| 球 | `{"shape":"sphere","params":{"d":6}}` |
| 圆柱 | `{"shape":"cylinder","params":{"d":6,"h":8}}` |
| 圆锥或圆台 | `{"shape":"cone","params":{"d1":6,"d2":0,"h":8}}` |
| 阶梯轴 | `{"shape":"shaft","params":{"segments":[{"d":20,"l":10},{"d":12,"l":20}]}}` |
| 套筒 | `{"shape":"tube","params":{"od":20,"id":10,"h":40}}` |
| 简化带轮 | `{"shape":"vpulley","params":{"outer_d":80,"bore":20,"grooves":2,"angle":40,"depth":4,"pitch":12,"margin":3}}` |
| 简化法兰 | `{"shape":"flange","params":{"od":80,"id":30,"h":10,"pcd":60,"hole_d":8,"count":4}}` |

- 固定使用原点，阶梯轴沿 +X，其余有轴线的回转件沿 +Z。轴允许 1 到 24 段，相邻同径段请先合并。圆锥要求 d1 大于 d2。
- 法兰用套筒毛坯加 2 到 32 个均布通孔。pcd 为分度圆直径，hole_d 为孔径，首孔在 +X。孔间、孔到内外圆最小几何间隙 0.01 mm。法兰和带轮只用于几何验证，未检查行业标准或加工可行性。
- 固定参数不接受自定义路径、脚本或 NX 命令。每个任务只创建一个实体。任务目录为 jobs/任务编号，原有长方体保留 block.prt，其他形状使用 model.prt。
- 长方体验证单个实体和保存回执。新增形状还要求保存前测量的 volume_mm3 与理论 expected_mm3 相对偏差不超过 0.1%。示例阶梯轴体积为 1720π mm³，示例法兰为 13110π mm³。体积一致不能证明拓扑和尺寸正确。

## 失败与恢复

queued、running 表示排队或运行。failed 可按 stage 定位进程启动、请求、NX 运行器或回执检查。等待运行器超过 600 秒记为 interrupted，排队或运行状态超过 660 秒未更新时查询显示 unknown。此时请先核查本机 NX 进程、许可和任务目录，勿自动重试、删除任务或使用残留的零件。仅在确认任务已结束、无需保留结果后手动清理对应任务目录。

每次提交由外部进程和 Journal 校验请求摘要、固定字段和数值范围。摘要用于检测请求变更，无法隔离有权访问同一账号文件的其他程序。请仅使用可信本机环境。
