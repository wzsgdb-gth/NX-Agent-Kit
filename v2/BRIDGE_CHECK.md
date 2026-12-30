# 07.7 · 本机查找与跨版本复用

在独立包 v2 目录使用外部 Python 3.12。候选库是已有的本地目录，每个直接子目录保存一次 prepare 的结果。示例中的库在首次使用时新建。已有库可跳过创建步骤。

~~~powershell
$store = Join-Path $HOME 'nxak-bridges'
New-Item -ItemType Directory -Path $store
python -I -S -B bridge_inventory.py --store $store
~~~

扫描不会启动 NX、执行旧包脚本、联系实时桥或编译。可重复传入 --root 指定要检查的 NX 安装。输出含本机路径，请在本地保留。每个库最多 256 项、32 个候选，直接子目录中的 candidate.json 为候选标记。多套安装需明确选择目标，多份匹配候选需指定其中一个目录。禁止按修改日期猜测。

| 下一步 | 操作 |
|---|---|
| choose_installation | 传单个 --root 复查指定安装 |
| prepare_in_new_directory | 核对 unmatched_count、rejected_count 与实际安装，确认需要后在新目录 prepare |
| choose_candidate | 核对来源和编译编号，再明确指定要复核的目录 |
| review_candidate | 用返回的 folder 作为 --out 执行 review |

~~~powershell
$out = Join-Path $store 'test-01'
python -I -S -B bridge_check.py prepare --out $out
python -I -S -B bridge_inventory.py --store $store
python -I -S -B bridge_check.py review --out $out
~~~

新候选绑定 NX 安装、程序、引用程序集、编译器路径和文件内容，以及构建脚本与两份 C# 源码的字节。仅移动独立包且上述内容相同时可继续 review，无需旧目录。若源码换行符变化也会要求重新编译。候选库仅保存本机文件，不能把 DLL 直接分发给其他安装。重启或切换工作件后仍需重新核对当前状态。

07.6 候选保留旧格式。跨目录时请把 --origin 指向原来解压位置的包根目录，包含 v2 和 tools。仅以数据读取旧文件，按原路径重算输入摘要。原目录丢失或内容不符时在新目录编译。后续 review、check、release 和 expiry 对该旧候选均需传同一个 --origin。

~~~powershell
python -I -S -B bridge_inventory.py --store $oldStore --origin $oldPackage --report $oldCheck --report $oldRelease
python -I -S -B bridge_check.py review --out $oldCandidate --origin $oldPackage
~~~

--report 可选，接受最多 32 个本机绝对路径，内容为 check、release 或 expiry 的成功 JSON 输出。每个候选的历史记录须来自同一次 NX 进程运行。历史记录仅作一致性检查，不能证明记录真实性或当前授权。新请求必须重新查验活动桥。授权过期或主动撤销后需在 NX 中重新同意。缺记录时不推断结果。

# 07.6 · 只读桥本机适配

在独立包 v2 目录用 Windows 外部 Python 3.12 运行。只使用 Python 标准库、系统 PowerShell、.NET Framework 64 位编译器和本机 NXOpen 引用。请使用可信安装和新的本机目录。桥仅查询当前工作件状态、单位、实体数和特征数，授权期间切换工作件会改变读取对象。仅在空闲的专用测试会话中使用。

~~~powershell
$out = Join-Path $HOME 'nxak-bridge-076'
python -I -S -B bridge_check.py prepare --out $out
python -I -S -B bridge_check.py review --out $out
~~~

只有一套安装和一个匹配进程时可自动选择。多套安装时每条命令加 --root 指定安装根目录，多个匹配进程再加 --pid 指定进程号。已运行时使用实际进程路径，未运行且两个入口同时存在时静态准备优先 NXBIN。详见[双目录实时桥](MACHINE_PLAN.md#双目录实时桥)。尚未启动 NX 也可先生成候选，启动后再 review。进程不匹配时停止。prepare 不会自动启动 NX、加载 DLL、申请权限或写入模型。

仅当 review 输出 candidate_matches 和 load_in_nx_and_confirm，在刚核对的进程中通过 Ctrl+U 加载返回的 dll，按现场意愿决定是否同意 15 分钟只读查询。出现 check_existing_bridge 时先核对当前授权，勿重复加载。拒绝后不应出现新的活动端点。

~~~powershell
python -I -S -B bridge_check.py check --out $out
python -I -S -B bridge_check.py release --out $out
~~~

check 校验程序、程序集、编译输入、安装摘要和 DLL，再比对活动桥返回的编译编号与目标 PID。双读时有工作件则核对单位与计数，无工作件则仅核对状态，计数为空。release 只主动结束当前匹配的只读授权。验证自然到期请改用单独一次新授权，尽早执行以下命令并保持会话不变。

~~~powershell
python -I -S -B bridge_check.py expiry --out $out
~~~

该检查约需 15 分钟，沿用 [到期采样](FRONT_CHECK.md)。状态 observed 只表示这一项观测成功。文件摘要与编号用于区分本机旧构建，不提供来源认证。每次命令单独选择目标，执行期间复核 PID 与进程启动时刻，不跨授权自动续接。若收到 inspect_session_do_not_replay，撤销可能已经发生，先检查现场。安装或受检文件内容变化后使用新目录重新 prepare。旧编号、旧版只读桥和写入桥均不能通过本入口的实机匹配。原有 [只读桥入口](resident/README.md) 仍可单独使用。
