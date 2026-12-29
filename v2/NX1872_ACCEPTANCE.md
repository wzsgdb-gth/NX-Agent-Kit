# NX 1872 实机验收单

**当前状态为待实机验收。** Windows CI 使用模拟 NX 数据。每次验收在本机单独保存记录，写明 Git 提交、Windows 版本、NX 完整 Build、外部和内置 Python 版本、客户端、测试日期。每项填写通过、失败、受阻或未测，附脱敏回执、实际测量和截图。不要上传含路径、令牌或模型的原始文件。

## 准备

1. 只用本机可信的 NX 1872 安装和可丢弃的空白毫米测试件。先保存工作，关闭其他 NX 会话，确认没有遗留待执行任务。每项换新测试件，确保工作件和显示件一致。
2. 按 [V2 说明](README.md) 创建独立虚拟环境。以下命令从 v2 目录执行，替换安装路径与输出文件名。--background 需要 NXBIN/run_journal.exe，缺失时去掉该选项，将后台项记为受阻。

~~~powershell
$nx = 'D:\Siemens\NX1872'
$py = '.\.venv\Scripts\python.exe'
& $py adapt.py --root $nx --background --verify --write nx1872.local.json
~~~

3. 确认 verification.ok 为 true 且 output_check 为 match 后，把生成的条目导入隔离的测试客户端。按需复制 runtime 条目，修改服务名及 args 的第二项为 geometry、files、rotary、edit，保留 --root。不要和 V1 同名服务同时运行。不得把配置、备份或 live-default.json 提交到仓库。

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

每次提交前结束只读窗口。收到任务编号后用 Alt+F8 播放 task_journal.py，核对工作件和参数后决定是否执行。用 files 的 nx_task_status 查同一 task_id。重新播放 nxak2_journal.py，调用 geometry 的 nx_measure 核对几何，最后调用 nx_part_info 退出。只读监听约 30 秒，其间可接受多次短连接，成功的 nx_release 也会结束监听。

- **阶梯轴**用 rotary 的 nx_shaft，输入 `{"segments":[{"d":20,"l":10},{"d":12,"l":20}]}`。沿 +X，总长 30 mm，理论体积 1720π mm³。
- **简化法兰**用 rotary 的 nx_tube，输入 `{"od":80,"id":30,"h":10}`。默认沿 +Z，圆心在原点。用 edit 的 nx_hole 依次切孔，每次将最新 nx_measure 的 bodies 中目标实体的 id 作为 body_id，并传本次 snapshot，diameter 为 8，depth 为 12。center 从 `{"x":30,"y":0}` 开始，另外三处为 (0,30)、(-30,0)、(0,-30)。每次确认并重新测量后再继续。最终理论体积为 (40² − 15² − 4 × 4²) × 10π = 13110π mm³。此例仅验证组合建模，不代表标准法兰设计。
- 每项记录实测值、测量精度和偏差。安装不符、回执缺失、任务超时、模型不符时停止，先核查现场，不自动重试。后台 interrupted 或 unknown 需先确认进程、许可和输出。任一未通过项都应单独披露。

## 记录模板

| 项目 | 状态 | 预期与实测差异 | 脱敏证据编号 | 下一步 |
|---|---|---|---|---|
| A | 未测 | | | |
| B | 未测 | | | |
| C | 未测 | | | |
| D | 未测 | | | |
| E | 未测 | | | |
| F | 未测 | | | |
