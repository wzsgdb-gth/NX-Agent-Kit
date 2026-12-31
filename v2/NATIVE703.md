# 07.70 第三轮 · 原生草图与修改副本

## 先预览，再提交

在解压后的引擎根目录，使用 Python 3.12 运行以下命令。可在本地管理器选择「预览批处理计划」打开同一份文件。预览只计算设计体积。

~~~powershell
py -3.12 -B -S v2/background_batch.py v2/examples/native-parts703.json
~~~

从[四个请求](examples/native-parts703.json)中选一个对象，通过 nx_background_submit 提交。使用动态连接器时，先选定安装，再给 nxak_model_submit 补齐当前 epoch 和本次唯一的 request_id。后台需要本机 UG 及许可。任务状态不明确时查询原任务，禁止自动重试。

| shape | 可改的毫米尺寸 | 如何联动 |
|---|---|---|
| native_sketch | length、width、height | XY 矩形有四个重合约束、水平和垂直约束、原点定位与两个驱动尺寸。草图完全约束后沿 Z 拉伸。 |
| native_bearing | length、width、foot、span、web、boss、bore、bolt | 底板厚度 foot 和立座边长 span 决定总高。立座轴向厚度 web 加 10 得到两端凸肩总跨度和通孔深度。 |
| native_pattern | length、width、height、pitch、margin、d | 三列中心由 length/2 和左右各一个 pitch 控制，第二排相对宽度中线镜像。修改间距或边距时六孔随动。 |
| native_nodes | 同 native_pattern | 在特征树内用原生线性阵列复制左右列，用中面镜像生成中列的另一孔。重开后检查阵列、镜像节点和孔位。 |

输入在 UG 表达式中带 nxak_ 前缀。验证拓扑与尺寸时使用对应入口的 inspect 和原任务号。结果包含 expressions、实际边界和体积。轴承座底脚孔中心 X 固定为 12 和 108，Y 固定为 12 和 48。立座轴线固定在 X=60、Z=44，沿 Y。改长、宽时底板向正方向延伸。孔板使用表达式驱动的智能点和孔轴线，数量固定为 3×2。

## 已有后台零件

固定入口调用 nx_background_result 取得原任务的 task_id、artifact_sha256、shape、dimensions_mm。仅当 state 为 completed 且 artifact_integrity 为 matched 时继续。在原任务目录对应的服务里提交一次新任务，shape 选 native_edit，参数如下。两个占位符必须换成真实回执数据。

~~~json
{
  "shape": "native_edit",
  "params": {
    "source_task_id": "<原任务号>",
    "source_sha256": "<原产物摘要>",
    "kind": "native_sketch",
    "base": {"length":80,"width":50,"height":12},
    "changes": {"length":100,"width":56,"height":16}
  }
}
~~~

只接受以上四类和[原生轮毂、空心轴](NATIVE702.md)。base 要与原件完整输入一致，changes 只列有改动的输入，不含派生公式。继续改上次副本时，source_task_id 和 source_sha256 换成副本回执，kind 仍用原生类型，base 合并前次改动。新任务只开放托管编号，不接受路径、脚本或表达式字符串。

两个独立进程先改副本，再重开回读。修改前后会检查原件摘要，校验工作件、单位、表达式、体积、边界以及对应配方的约束。原件始终保留，回退只需选回原任务。失败任务目录可能留有中间文件，不能当作成功结果使用。成功后通过新任务的 result 取得相对路径，使用 inspect 核验重开结果。

## 独立文件

本机命令行可单独处理可信的、已保存的单实体毫米 PRT。先关闭待测文件，保存好工作。使用全新纯英文目录。MCP 不开放任意文件路径。以下演示以具有 nxak_plate、nxak_od 和 nxak_bore 三个可改参数的原生轮毂为例，仅在原始尺寸与[示例](examples/native-hub.json)一致时使用该体积。

~~~powershell
$root = 'D:\Program Files\Siemens\NX1872'
$part = 'D:\NXAK\inputs\native_hub.prt'
py -3.12 -B -S v2/part_copy703.py inspect --root $root --source $part --work D:\NXAK\audit-a
$sha = (Get-Content -Raw D:\NXAK\audit-a\result.json | ConvertFrom-Json).source_sha256
py -3.12 -B -S v2/part_copy703.py edit --root $root --source $part --work D:\NXAK\edit-a --sha256 $sha --set nxak_plate=16 --set nxak_od=112 --set nxak_bore=24 --expected-mm3 172109.01193426322
~~~

只修改可编辑的命名数值尺寸。没有适用表达式的导入实体、装配和公式驱动尺寸不能通过这个入口直接修改。期望体积由设计尺寸独立计算，未确认时先停止。
