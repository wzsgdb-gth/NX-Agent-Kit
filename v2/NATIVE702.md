# 07.70 原生表达式与复杂零件

如果希望在 UG 中打开 PRT 后直接改尺寸，选用 `native_hub` 或 `native_shaft`。这两个模板把毫米制表达式和特征关联保存在零件中。如果希望按尺寸表生成一批独立的轴承座或箱体，选用 `parametric`。后两种零件的尺寸关系保存在 JSON 模板里，改尺寸后需要重新生成新件。

## 重开后回读

用 nx_background_inspect 或 nxak_model_inspect 传入原任务号，可以对已校验的后台产物副本进行重开检查。两类原生零件额外返回 expressions，包含各项 mm 数值与派生尺寸的 formula。尺寸或公式和模板不一致时拒绝。此检查不修改源文件，也不会跟踪用户后来另存的文件。

## 从模板生成新件

在项目根目录打开 PowerShell。以下命令只检查输入并计算设计体积，不启动 UG，也不会生成 PRT。

~~~powershell
py -3.12 -B -S v2/background_batch.py v2/examples/native-hub.json
py -3.12 -B -S v2/background_batch.py v2/examples/native-shaft.json
py -3.12 -B -S v2/background_batch.py v2/examples/complex-parts702.json
~~~

确认目标 UG 安装和可用许可后，用固定后台入口 `nx_background_submit` 提交数组中的**一个对象**，保留 `shape` 和完整的 `params`。若选用动态入口 `nxak_model_submit`，另传当前选定会话的 `epoch` 和该请求专用的稳定 `request_id`。用同一入口的状态和结果工具查询原任务。遇到超时，先按原任务号查询，避免重复生成。

待任务完成且 `artifact_integrity` 为 `matched`，按结果中的相对路径找到 PRT。复制到独立工作目录，再打开副本修改。原任务目录里的文件用于校验，覆盖后会导致校验失败。

## 带通孔凸台盘

[示例 native-hub.json](examples/native-hub.json) 的底盘和凸台同轴，中心孔贯穿两者。尺寸单位为 mm。

| 输入 | UG 表达式 | 默认值 | 控制对象 |
|---|---|---:|---|
| od | nxak_od | 100 | 底盘外径 |
| plate | nxak_plate | 12 | 底盘厚度 |
| hub | nxak_hub | 48 | 凸台外径 |
| rise | nxak_rise | 16 | 凸台高出底盘的部分 |
| bore | nxak_bore | 20 | 中心通孔直径 |

总高由 `nxak_height = nxak_plate + nxak_rise` 决定。底盘外径、凸台外径和通孔直径须依次减小，前后两项直径差均至少为 0.2 mm。

**试改**　把 `nxak_plate` 从 12 改为 16。底盘应加厚 4 mm，凸台露出高度保持 16 mm，总高从 28 变为 32 mm。沿轴线剖切，检查中心孔仍然贯穿整个零件。

## 带底部沉孔的三段空心轴

[示例 native-shaft.json](examples/native-shaft.json) 从大径端开始沿轴线依次排列三段。下表中的长度均指单段长度，单位为 mm。

| 输入 | UG 表达式 | 默认值 | 控制对象 |
|---|---|---:|---|
| d1、d2、d3 | nxak_d1、nxak_d2、nxak_d3 | 64、48、32 | 由大到小的三段外径 |
| l1、l2、l3 | nxak_l1、nxak_l2、nxak_l3 | 12、28、40 | 三段轴向长度，名称首字符为小写字母 l |
| bore | nxak_bore | 16 | 全长通孔直径 |
| recess | nxak_recess | 26 | 大径端沉孔直径 |
| depth | nxak_depth | 6 | 大径端面到沉孔底部的距离 |

从大径端量到第二段末端为 `nxak_mid = nxak_l1 + nxak_l2`。总长为 `nxak_height = nxak_mid + nxak_l3`。保持外径递减、通孔直径小于最小外径、沉孔直径大于通孔直径且小于大径端外径、各项直径差至少为 0.2 mm。沉孔深度要比第一段长度至少小 0.1 mm。修改前可先将新值写入模板副本，运行离线检查。

**试改**　把 `nxak_l2` 从 28 改为 36。第二段末端距大径端应从 40 变为 48 mm，总长应从 80 变为 88 mm。第一段和第三段各自的长度应不变。剖切后检查小径端仍然通透，大径端沉孔深度保持 6 mm。

## 在 UG 中改尺寸并核对关联

1. 确认当前工作部件是刚复制的 PRT。用命令查找器搜索「表达式」或 `Expressions`，打开表达式列表并查找 `nxak_`。
2. 在上表中选择一个基础尺寸，只改右侧的数值。保留 `nxak_height` 和 `nxak_mid` 的公式。直接填入常数会切断后续联动。
3. 应用修改并更新模型。检查部件导航器有没有特征更新错误，核对派生表达式、实体数量、台阶位置和实测尺寸。若更新失败，撤销修改，核对各直径和长度关系后再试。JSON 模板的输入限制不会自动变成 UG 编辑时的保护条件。
4. 将修改后的副本另存为新 PRT，关闭后重新打开。再次查看公式和尺寸，确认关联仍然存在。修改副本不会更新原任务回执或 JSON 模板。

## 卧式轴承座与敞口箱体

[complex-parts702.json](examples/complex-parts702.json) 含两个 `shape=parametric` 的对象。复制模板后仅改 `params.variables`，保留派生尺寸、约束、步骤和体积公式。需要多个规格时可用[尺寸表生成工具](PARAMETRIC.md)。

| 序号 | 零件 | 修改建议 |
|---|---|---|
| 1 | 双端凸肩卧式轴承座 | `length`、`width`、`foot` 控制底脚长、宽、厚。修改 `web` 会改变立座轴向厚度，两端凸肩和横向通孔随之调整。`span` 为立座方形截面边长，`collar` 为单侧凸肩厚度，`boss` 为凸肩外径。 |
| 2 | 带底脚和侧向穿线孔的敞口箱体 | `length`、`width` 是箱壁外轮廓尺寸，`height` 不含底厚 `floor`。修改 `wall` 会联动内腔、穿线孔长度和四个盖板盲孔的位置。`pilot` 为盲孔直径，`depth` 为盲孔深度。 |
