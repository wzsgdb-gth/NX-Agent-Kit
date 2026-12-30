# 07.6 · 只读桥本机适配

在独立包 v2 目录用 Windows 外部 Python 3.12 运行。只使用 Python 标准库、系统 PowerShell、.NET Framework 64 位编译器和本机 NXOpen 引用。请使用可信安装和新的本机目录。桥仅查询当前工作件状态、单位、实体数和特征数，授权期间切换工作件会改变读取对象。仅在空闲的专用测试会话中使用。

~~~powershell
$out = Join-Path $HOME 'nxak-bridge-076'
python -I -S -B bridge_check.py prepare --out $out
python -I -S -B bridge_check.py review --out $out
~~~

只有一套安装和一个匹配进程时可自动选择。多套安装时每条命令加 --root 指定安装根目录，多个匹配进程再加 --pid 指定进程号。NXBIN 和 UGII 同时存在时优先 NXBIN。尚未启动 NX 也可先生成候选，启动后再 review。进程不匹配时停止。prepare 不会自动启动 NX、加载 DLL、申请权限或写入模型。

仅当 review 输出 candidate_matches 和 load_in_nx_and_confirm，在刚核对的进程中通过 Ctrl+U 加载返回的 dll，按现场意愿决定是否同意 15 分钟只读查询。出现 check_existing_bridge 时先核对当前授权，勿重复加载。拒绝后不应出现新的活动端点。

~~~powershell
python -I -S -B bridge_check.py check --out $out
python -I -S -B bridge_check.py release --out $out
~~~

check 校验程序、程序集、编译输入、安装摘要和 DLL，再比对活动桥返回的编译编号与目标 PID。双读时有工作件则核对单位与计数，无工作件则仅核对状态，计数为空。release 只主动结束当前匹配的只读授权。验证自然到期请改用单独一次新授权，尽早执行以下命令并保持会话不变。

~~~powershell
python -I -S -B bridge_check.py expiry --out $out
~~~

该检查约需 15 分钟，沿用 [到期采样](FRONT_CHECK.md)。状态 observed 只表示这一项观测成功。文件摘要与编号用于区分本机旧构建，不提供来源认证。每次命令单独选择目标，执行期间复核 PID 与进程启动时刻，不跨授权自动续接。若收到 inspect_session_do_not_replay，撤销可能已经发生，先检查现场。安装、受检文件或源码位置变化后使用新目录重新 prepare。旧编号、旧版只读桥和写入桥均不能通过本入口的实机匹配。原有 [只读桥入口](resident/README.md) 仍可单独使用。
