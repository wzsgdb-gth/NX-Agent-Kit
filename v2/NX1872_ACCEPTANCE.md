# NX 1872 实机验收单

**已分项实测，整体验收未签收。** 2026-12-30 的 A、B、C、F、I、L 记录见[开发方案](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.4/docs/V2-DEVELOPMENT-PLAN.md)。 Windows CI 使用模拟 NX 数据。每次验收在本机单独保存记录，写明 Git 提交、Windows 版本、NX 完整 Build、外部和内置 Python 版本、客户端、测试日期。每项填写通过、失败、受阻或未测，附脱敏回执、实际测量和截图。不要上传含路径、令牌或模型的原始文件。

使用[本地记录工具](VALIDATION_REPORT.md)生成 A 至 L 的空表并检查记录完整性。核对报告仍需要人工审核。

## 准备

1. 只用本机可信的 NX 1872 安装和可丢弃的空白毫米测试件。先保存工作，关闭其他 NX 会话，确认没有遗留待执行任务。每项换新测试件，确保工作件和显示件一致。
2. 按 [V2 说明](README.md) 创建独立虚拟环境。以下命令从 v2 目录执行，替换安装路径与输出文件名。--background 需要 NXBIN/run_journal.exe 或 UGII/run_journal.exe，缺失时去掉该选项，将后台项记为受阻。

~~~powershell
$nx = 'D:\Siemens\NX1872'
$py = '.\.venv\Scripts\python.exe'
& $py adapt.py --root $nx --background --verify --write nx1872.local.json
~~~

3. 确认 verification.ok 为 true 且 output_check 为 match 后，把生成的条目导入隔离的测试客户端。按需复制 runtime 条目，修改服务名及 args 的第二项为 geometry、files、rotary、edit，保留 --root。不要和 V1 同名服务同时运行。不得把配置、备份或 live-default.json 提交到仓库。

## 自动辅助检查 A 和 B

准备好前文的 $py 与 $nx 后，运行以下命令。脚本在临时目录生成独立 API 索引，结束后自动清理，已有个人索引不变。默认只做文档检查。--live 会在文档检查后提示播放只读 Journal，请在 90 秒内播放。不要同时运行 probe.py 或其他读取客户端。

~~~powershell
& $py acceptance.py --root $nx --live
~~~

可用 --live-only 单独复验 B。运行时和适配服务共享同一次只读 Journal，最后核对会话文件消失。重连须再次运行命令并重新播放。后台 C、F 可用[已完成任务复验工具](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.4/tools/preview7/README.md)独立重开副本。默认搜索 CreateBlockFeatureBuilder，只有 HXX 时用 --query 指定本机已知类型。review 表示返回了待核对的样例或统计。请人工完成下表的文档来源、会话版本、连接清理和重复连接检查。返回码 2 表示至少一项未取得可核对的结果。脚本没有建模、保存或后台提交入口。

## 核心检查

| 项目 | 操作 | 通过条件 |
|---|---|---|
| A 本机索引 | api 依次调用 dev_environment、dev_api_index、dev_api_search。XML 搜 CreateBlockFeatureBuilder，只有 HXX 时改查本机已知类型 | 新建索引的 files 和 symbols 均大于零，抽查结果与本次安装的文档一致。缺文档时记录受阻 |
| B 只读连接 | Alt+F8 播放 nxak2_journal.py，依次调用 nx_status、nx_live_capabilities、nx_part_info | 安装匹配，工作件、实体数与界面一致。最后一步结束监听，旧会话文件清理。重新播放能再读 |
| C 后台长方体 | 确认许可可用后，仅提交一次 nx_background_submit，长宽高取默认值 40、30、20。按 task_id 查 nx_background_status 和 nx_background_result | completed，按返回路径在用户目录 .nxak-v2 下找到 block.prt。重新打开，独立测得一个实体，尺寸 40 × 30 × 20 mm，体积 24000 mm³。前台件未改变 |
| D 前台拒绝与写入 | 按下方阶梯轴示例提交，首次在弹窗拒绝，检查模型。确认任务结束后再新建请求并批准 | 拒绝时没有新增实体，批准后有一个阶梯轴，回执、NX 测量与回读一致。再检查手动撤销 |
| E 前台简化法兰 | 按下方圆环与四孔步骤分步执行 | 一个实体、中心通孔和四个均布通孔，逐次核对尺寸及最终体积 |
| F 后台轴和法兰 | 按 [后台参数示例](BACKGROUND.md) 分别提交 shaft 和 flange。与 C 项一样独立查询回执和重开 model.prt | 各一个实体。轴沿 +X，体积 1720π mm³。法兰沿 +Z，体积 13110π mm³，核对中心孔与四个均布通孔。前台结果不能代替本项 |

## 前台写入与回读

[07.5 前台辅助检查](FRONT_CHECK.md)提供逐步几何核验、常驻只读桥双读与到期检查、历史记录核对。

每次提交前结束只读窗口。收到任务编号后用 Alt+F8 播放 task_journal.py，核对工作件和参数后决定是否执行。用 files 的 nx_task_status 查同一 task_id。重新播放 nxak2_journal.py，调用 geometry 的 nx_measure 核对几何，最后调用 nx_part_info 退出。只读监听约 30 秒，其间可接受多次短连接，成功的 nx_release 也会结束监听。

- **阶梯轴**用 rotary 的 nx_shaft，输入 `{"segments":[{"d":20,"l":10},{"d":12,"l":20}]}`。沿 +X，总长 30 mm，理论体积 1720π mm³。
- **简化法兰**用 rotary 的 nx_tube，输入 `{"od":80,"id":30,"h":10}`。默认沿 +Z，圆心在原点。用 edit 的 nx_hole 依次切孔，每次将最新 nx_measure 的 bodies 中目标实体的 id 作为 body_id，并传本次 snapshot，diameter 为 8，depth 为 12。center 从 `{"x":30,"y":0}` 开始，另外三处为 (0,30)、(-30,0)、(0,-30)。每次确认并重新测量后再继续。最终理论体积为 (40² − 15² − 4 × 4²) × 10π = 13110π mm³。此例仅验证组合建模，不代表标准法兰设计。
- 每项记录实测值、测量精度和偏差。安装不符、回执缺失、任务超时、模型不符时停止，先核查现场，不自动重试。后台 interrupted 或 unknown 需先确认进程、许可和输出。任一未通过项都应单独披露。

## 扩展检查

- G 常驻原型按 [插件说明](resident/README.md) 编译并加载，拒绝后应无端点。批准后连续查询两次，核对界面可操作、计数正确、主动撤销及 15 分钟到期后均拒绝新请求。
- H 在同一测试件按 [执行配置](EXECUTION_MODES.md) 验证只读菜单无写入，限定批次在换件、过期和重复领取时均失败。按 [连续建模说明](AUTHORIZED.md) 验证跨进程拒绝和正常完成回执。另开测试件，在批次开始前撤权，再在长批次执行时请求停止。核对实际实体数与回执，不要把请求已发送当作撤销成功。
- I 单件通过后按 [串行批处理](BACKGROUND_BATCH.md) 提交长方体、轴和法兰，逐一核对回执与零件。另用不同计划测试中途停止，当前项结束后不得再启动下一项。

- J 按 [接口修复说明](BINDING_REPAIR.md) 采集本机签名，核对候选的参数顺序及原文件未变，再验证候选副本回退。无法取得明确签名时记录受阻，不推断参数。

- K 按 [桌面管理器说明](MANAGER.md) 选择安装，运行诊断、验证并另存独立配置。确认旧配置未变。预览 [示例](examples/profile-parts.json)，比对 [批处理理论值](BACKGROUND_BATCH.md)。此时不得启动 NX 或提交任务。
- L 在隔离的测试安装中依次验证示例里的四种新增形状。每次先确认上一项已完成，重开 model.prt，核查单实体、单位、孔数、方向和实际体积。与理论值的相对偏差不应超过 0.1%。离线预览和回执不能代替重开检查。

## 记录模板

| 项目 | 状态 | 预期与实测差异 | 脱敏证据编号 | 下一步 |
|---|---|---|---|---|
| A | 未测 | | | |
| B | 未测 | | | |
| C | 未测 | | | |
| D | 未测 | | | |
| E | 未测 | | | |
| F | 未测 | | | |
| G | 未测 | | | |
| H | 未测 | | | |
| I | 未测 | | | |
| J | 未测 | | | |
| K | 未测 | | | |
| L | 未测 | | | |
