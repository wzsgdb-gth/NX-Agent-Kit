# NX Agent Kit 07 · 滚筒输送计算迁移

2026-12-30，Windows，Python 3.12。只提供 nx_roller_conveyor_plan。理想匀速无滑移计算，单位为 mm、s、rad/s、rpm 和度。没有接触力、摩擦、扭矩验证或 NX Motion 求解。无需启动 NX。

## 独立版

在解压目录运行。默认固定 V2，不查找旧实现。第二条命令的反向输送距离为 −500 mm。

~~~powershell
python -I -S -B route.py call
python -I -S -B route.py call --arguments '{"surface_speed_mm_s":-250}'
~~~

CLI 输出 engine、ok 和 result 或 error。MCP 可选，实测外部环境 mcp 1.29.0。运行 python -I -B roller_mcp.py 启动 stdio，或用 python -I -B verify_live.py 启动临时客户端与服务自测。MCP 保持 docs/tools.json 中的原始工具声明，成功返回结果本体，业务错误通过 isError 和 JSON 文本返回。引擎标记位于 _meta。参数必须按声明类型提交，未知参数拒绝。

## 迁移演练包

另含旧版调用适配器。只在可信源码和专用本机目录上演练。NXAK_V1_ROOT 指向含旧版 src/nx_bootstrap/nx_ext.py 和 third_party/nx12bridge/src/nx_mcp 的项目根。适配器在本机编译该源码的原始滚筒函数并使用旧版真实错误类，未加载整个旧服务。该过程会执行旧代码。不要指向未审阅目录。旧源码、外部 SDK 和 NX 均未打包。

~~~powershell
$env:NXAK_V1_ROOT = 'D:\NX-Agent-Kit-V2'
python -I -S -B route.py compare
python -I -B verify_live.py --migration
$store = Join-Path $HOME 'NXAK-07-local'
New-Item -ItemType Directory -Path $store -ErrorAction Stop
python -I -S -B route.py init-v1 --store $store
python -I -S -B route.py switch-v2 --store $store
python -I -S -B route.py call --store $store
python -I -S -B route.py rollback --store $store
~~~

需要同一会话切换时，在继承相同环境的客户端中以 python -I -B roller_mcp.py --store $store --allow-v1 启动，另一个终端使用同一目录管理。只在明确允许时给 MCP 开启旧版。切换前逐项比较成功、错误、单位和轨迹。失败保留旧路由，回退前检查 V1 默认算例。变更通过临时文件原子替换，当前请求保持已选择的路径。文件摘要用于检测变化，无签名保护。程序更新后重启服务并在新目录重新演练。意外中断遗留 roller.lock 时先检查管理进程和记录，可改用新目录恢复。不会注册全局工具、改写 V1 或更改其他入口。

来源为本项目公开接口声明、V2 planning.py 及本轮兼容代码。沿用仓库许可和第三方声明。旧版只作外部对照。输出字段、诊断和说明文字按旧接口保留，未经单独权属复核不得据此重新授权。
