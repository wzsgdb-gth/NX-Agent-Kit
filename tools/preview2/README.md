# NXAK 02 · 目标电脑 Agent 的实时桥适配

范围为本机 Windows x64、外部 Python 3.12、Windows PowerShell 5.1、.NET Framework 64 位编译器和兼容的 NXOpen .NET 程序集。无需 pip、MCP SDK、旧桥或 V1。仅对信任的本地源码和 NX 安装操作。发布包不包含 Siemens 程序集、许可证或会话文件。

## 在解压目录运行

1. 先运行只读检查。已有匹配授权时复用该连接。无进程时提示启动目标 NX。多进程或目标不一致时停止。自定义路径可追加 --root 指定绝对安装根目录。
2. 没有可用只读授权时，先核对已有本机构建。没有候选或依赖已变化才 build，使用新的本地目录，保存 DLL 和 build.json。若编译失败，读取本机 compile.log。不要把编译错误解释成许可证失效。
3. 用 verify 核对候选。它比较输入和 DLL 文件，不能验证文件发行者或证明运行中的 NX 已加载该 DLL。确认安装来源、版本和文件无误后，在空闲测试会话中由用户按 Ctrl+U 加载输出的 NxakReadOnly.dll，自愿确认 15 分钟只读。不要重复加载仍有效的桥，重复运行同一实例会撤销。更新 DLL 前关闭旧授权并重启 NX。
4. 再次 check。仅当 connected 为 true 时报告心跳通过。work_part 表示有无工作件。只验证响应、安装目录、协议、授权会话和进程匹配，不代表已验证工作件单位、其他 API 或许可证。不要上传本机报告和路径。

~~~powershell
py -3.12 -I -S -B bridge_probe.py check
py -3.12 -I -S -B bridge_probe.py build
py -3.12 -I -S -B bridge_probe.py verify --dll '替换为本次输出的 DLL 绝对路径'
py -3.12 -I -S -B bridge_probe.py check
~~~

没有 py 启动器时使用可信外部 Python 3.12 绝对路径。退出码 0 表示当前操作成功，2 表示需处理 next_action。仅 check 的 read_only_ready 表示已连通。若提示 check_read_only_grant，先核对用户是否已允许以及安装路径，不能区分未加载、已撤销和已到期。无法确认时不替用户授权。

## 升级和退回

核对项目包括安装路径、ugraf.exe 版本和内容、两个 NXOpen 引用、编译器和两份桥源码。发现同目录升级、跨版本切换或候选变化时，重新构建再验证。遇到多个程序集目录或不兼容的运行时，停止并记录该版本受阻。不能仅凭文件摘要认定其他版本可用。没有修改客户端、系统配置和 NX 安装。退回时在 NX 重复运行已加载的同一入口撤销，或等待授权到期，继续使用原版本。许可配置只由用户和授权管理员维护。

验证记录 2026-12-30。NX 1872.1500 本地编译、文件复核、用户确认和授权后的连续心跳通过。其他版本仍待实机验收。离线执行 py -3.12 -I -S -B test_probe.py 可检查候选选择、无会话、授权匹配及文件变化。另有完整仓库的 resident 回归测试。
