# 07.70 参数化组合件

如需在 UG 的表达式中直接编辑轮毂或阶梯轴，见[原生表达式](NATIVE702.md)。

新建毫米制单实体。设计变量保存在 JSON 模板和任务请求里，参数变化后按模板重建独立零件，保留旧件。PRT 不包含可供用户直接改动的同名 NX 表达式关联。预览计算理论值，不启动 UG，也不代表所有尺寸组合都能建模。

## 在解压目录试用

打开 v2/Start-V2.cmd 选 6，再点「参数化零件预览」可看默认尺寸和理论体积。也可以直接用 Python 3.12 运行下面的命令。

~~~powershell
py -3.12 -B -S v2/background_batch.py v2/examples/parametric-parts.json
py -3.12 -B -S v2/family70.py v2/examples/parametric-parts.json --item 2 --variants v2/examples/hub-variants.json --out hub-family.json
~~~

第一条预览三个模板，第二条用 [尺寸表](examples/hub-variants.json) 为第 2 个模板生成三个规格的计划。空对象保留默认值，其他行只列出要变更的参数。输出文件须为新文件，可在管理器中选「预览批处理计划」。单次 1 至 12 个规格，总文件不超过 32 KiB。未声明的变量、重复的展开步骤、越界尺寸会中止整批，不自动提交。

| 编号 | [模板](examples/parametric-parts.json) | 常用输入（mm） | 变型示例 |
|---|---|---|---|
| 1 | 带肋双孔安装座 | length 底座长、base 底厚、wall 立板厚、rise 立板高、bore 横孔径、bolt 安装孔径 | 调 length 同时改变立板长和孔距 |
| 2 | 凸台沉孔六孔法兰 | od 外径、plate 盘厚、hub 凸台直径、rise 凸台高、pcd 分度圆直径、bore 内孔径、recess 沉孔径、depth 沉孔深、bolt 螺栓孔径 | 只把 od 从 100 改为 112，设计体积从 107844.593 增至 131821.228 mm³ |
| 3 | 双环槽四孔法兰空心轴 | groove 槽宽、root 槽底半径、tip 轴端长度、bore 内孔径、bolt 安装孔径 | 改槽宽时两段配合轴颈长度联动 |

## Agent 调用

由用户指定新件后，选择计划数组中的单个对象，保留 shape 和完整 params。固定入口 nx_background_submit 接受 shape=parametric。动态入口 nxak_model_submit 另传选定安装的当前 epoch 和稳定 request_id。每个新规格分配自己的编号，断线时查询原任务，不换号重试。按同一入口的 status、result、inspect 核验任务、产物摘要和重开后的实测数据。确认有独立运行 UG 的许可后再提交。

## 模板规则

- variables 为基础数值，derived 可选。两者合计最多 64 个名称，区分大小写，以英文字母开头，仅用字母、数字、下划线，长度最多 32。用 "$name" 引用名称，"$pi" 为圆周率。
- 表达式用 JSON 数组，例如 ["div",["sub","$od","$bore"],2]。add 和 mul 接受 2 至 32 个操作数，sub 和 div 只接受两个。拒绝循环定义、除零、非有限数、超限表达式和任意脚本。
- constraints 可选，最多 32 条，lt 表示小于，le 表示小于等于。例如 ["lt",["add","$pcd","$bolt"],"$od"] 防止孔口破边。错误中的序号从 1 开始。
- steps 沿用[组合建模](COMPOUND.md)的操作、方向和单位。expected_mm3 应使用独立设计公式，不能用实测结果回填。约束只覆盖模板列出的条件。建模还要满足实际拓扑、体积和边界要求。
