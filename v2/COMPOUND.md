# 07.69.1 组合建模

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
