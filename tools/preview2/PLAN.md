# NXAK 03.2 · 前后台指令预检

解压后在该目录执行。两个命令均离线运行，无需 NX 或第三方包。输入必须为下文的原始计划，可用 - 从标准输入读取。

~~~powershell
py -3.12 -I -S -B prepare.py foreground flange.json
py -3.12 -I -S -B prepare.py background flange.json
py -3.12 -I -S -B -m unittest discover -s .
~~~

成功以退出码 0 返回 prepared。样例共用六步几何定义，先在原点沿 +Z 创建圆柱，再减中心孔和四个通孔。steps 是统一的几何描述，切具上下各超出 1 mm。payload 描述各通道可接受的形状。现有后台先建空心套筒再向下开孔，成品几何目标相同，特征树可能不同。

- foreground 仅接受样例固定几何。P9 必须在新建、空白、未保存的毫米测试件中单步预览，工作件和显示件一致。已有实体时 P9 会平移新件。payload.step 对应 P9 一行命令，尚未绑定实时会话。
- background 支持下文六项参数。payload 可交给后台配方检查器。实际建模还需隔离会话、新输出位置及重开复测。
- requirements 列出执行前后要检查的条件。预检不核实现场状态、不授予写入权限、不启动 NX。执行入口必须重新校验原始计划及独立授权。
- 未知通道、无效计划和前台不支持的尺寸返回 rejected，退出码 2，不切换通道。文件读取失败退出码 1。回执和 payload 均不可作为计划再次提交。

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
