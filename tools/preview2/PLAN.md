# NXAK 03.1 · 离线法兰计划

解压到可信目录，进入该目录，用外部 Python 3.12 运行。无需启动 UG/NX、V1、插件或 MCP。

~~~powershell
py -3.12 -I -S -B plan.py flange.json
py -3.12 -I -S -B -m unittest discover -s . -p "test_plan*.py"
~~~

复制 flange.json，修改 params 中的外径 od、内径 id、厚度 h、孔分布圆直径 pcd、通孔直径 hole_d、孔数 count。units 可选 mm 或 in。孔数须为 2 到 32 的整数。长度换算后为 0.01 到 100000 mm，厚度上限 99998 mm。相邻孔之间以及孔至内外边缘的净距均须至少 0.01 mm。

Agent 可用 plan.py - 从标准输入读一个 UTF-8 JSON 对象（不带 BOM，最多 16384 字节）。request_id 为 1 到 64 位 ASCII 字母或数字，首位后还可用点、下划线和短横线。其余字段按样例固定，仅校验新件计划，不接受执行通道、文件路径或授权。未知或重复字段会被拒绝。

成功返回 validated 和规范化毫米计划，退出码 0。plan.expected 为理论值，包括绝对坐标范围、尺寸、体积和孔中心。法兰底面中心在原点，首孔在 +X 方向，沿 +Z 轴从正端看为逆时针。样例尺寸为 80 × 80 × 10 mm，四个孔中心距原点 30 mm。measured 为空，authorized 固定为 false，不能作为写入凭据。执行器须从原请求再次校验，禁止信任客户端提交的理论值。

格式、请求或参数错误返回 rejected 和错误代码，退出码 2。文件读取失败时标准错误给出提示，退出码 1。删除本次独立解压目录即可停用，原 03 测量包不受影响。
