# 07.13 滚筒与分拣计算兼容入口

在独立包 v2 目录使用外部 Python 3.12。计算不启动 NX，不需要旧仓库或 MCP SDK。保留 V1 的工具名、字段、默认值和业务错误。输出为理想匀速运动估算，未验证真实分拣效果、接触、摩擦或驱动能力。

## 本机命令

~~~powershell
python -I -S -B planners.py list
python -I -S -B planners.py call nx_roller_conveyor_plan
'{"surface_speed_mm_s":-250,"sample_count":3}' | python -I -S -B planners.py call nx_roller_conveyor_plan --arguments -
'{"gap_mm":160,"package_count":1}' | python -I -S -B planners.py call nx_sorting_cycle_plan --arguments -
~~~

参数为 UTF-8 JSON 对象，最多 16384 字节。成功返回 ok、engine 和 result。输入错误返回退出码 2。时间用秒，距离用毫米，角速度用弧度每秒，转速用转每分钟。采样数为 2 至 1000，包裹数为 1 至 1000。

分拣按连续全分流计算。以上面的 160 mm 间距为例。默认带速 500 mm/s、包长 200 mm 时到达间隔为 0.72 s。推杆从发出指令到回原位共需 0.75 s，包含 0.05 s 延迟，恢复裕量为 −0.03 s。即使只输出一个包裹，仍会提示连续处理能力不足。原生 V2 planning 接口的周期不含控制延迟，单件也不检查下一次回程，不可直接混用两种判定。

## 可选 MCP

使用安装了 v2/requirements.txt 的外部虚拟环境。客户端以该环境的 python.exe 为命令，按顺序传参。

~~~text
-I -B <planners.py绝对路径> serve
~~~

默认只列出这两个计算工具。可追加 --only nx_sorting_cycle_plan 或 --only nx_roller_conveyor_plan 逐一迁移。显式列出时只能调用所列工具。请让客户端以服务名区分同名工具，避免和原生 planning 服务冲突。若需回退，在客户端恢复原工具绑定，停用新入口。试用包不会改写客户端或加载旧代码。

## 开发态对照

仅在可信开发仓库根目录，指定可信的旧源码和新包，勿对未知源码执行。以下工具只留在开发仓库。

~~~powershell
python -I -S -B tools/preview7/verify_planners.py --legacy $legacy --package $package
python -I -B tools/preview7/verify_planner_switch.py --legacy $legacy --package $package
~~~

第一条比较两个工具的完整声明、原计算函数与适配器。第二条在独立测试服务中演练同一条 stdio 连接依次切换两个计算函数再逐项退回。演练使用临时路由文件，不会接管已运行的 V1 服务。
