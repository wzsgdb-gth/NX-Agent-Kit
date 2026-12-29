# V2 来源线索与依赖边界审查

本轮对 V2 工作区中的 79 个 Python 文件和 3 个 C# 文件进行静态检查，包含测试和审查工具本身。扫描时的 V2 清单摘要为 `2e19fd69d14a2df22392bbe843ae18eeedbbaa1113499ec9d28ff1c9e758eb56`。后续代码变动时应重跑，不能沿用本次结论。

| 本机对照材料 | Python 文件 | 连续十行命中的文件对 | 清单摘要前 16 位 |
|---|---:|---:|---|
| 主线 a67a3b18fc65ee51079803e83bc9562929daeb94 | 118 | 0 | dc2a7594220ff122 |
| DEV-A 0.1.0-alpha | 23 | 0 | 17d09dc4f1cb75e4 |
| DEV-B 0.1.0-alpha | 4 | 0 | 1c9bf424306a85f0 |
| DEV-C 0.1.0-alpha | 15 | 0 | cbdf943166cf7b43 |
| DEV-D 0.1.0-alpha | 1 | 0 | e1833568079dd9d7 |
| DEV-E 0.1.0-alpha | 13 | 0 | c1d37d133ee7ea77 |
| NXAK-004-DEV-F-OFFLINE-CANDIDATE | 10 | 0 | 3466fcad522db0ec |

主线包含 third_party 下 33 个、resources 下 59 个、其他位置 26 个 Python 文件。旧模块六份归档独立扫描，共 66 个 Python 文件。对照集中没有 C# 文件，无法评价 C# 与其他 C# 项目的相似度。以上结果仅表示指定版本与给定材料在该规则下没有命中。**不能由此推定独立原创、无其他来源或授权完整。** 继续保留上游许可证、作者说明和迁移记录。

## 如何复现

从可信的 V2 目录用 Python 3.12 运行。仓库完整检出时可直接对照当前分支 V2 以外的代码。若要复现上表，应另备指定主线提交的 ZIP 和仅含六份旧包的本地目录。

~~~powershell
py -3.12 provenance.py --reference ..
py -3.12 provenance.py --reference D:\audit\audit-nx.zip --packs D:\audit\auditpacks
~~~

--reference 可重复指定。每个对照目录或 ZIP 单独计数，不解压到磁盘、不执行被扫描代码、不访问网络。仅使用本人可信的本地材料。报告只输出相对位置、标签、导入名、行号、计数和摘要等元数据。对外分享前检查本地文件名是否敏感。退出码 0 表示扫描完成，有命中也需要阅读报告。输入缺失、归档异常或源码无法读取时请先修复扫描条件。

- 清单摘要按文件相对路径与 UTF-8 正文 SHA-256 排序后，以紧凑 JSON 再计算 SHA-256。忽略 UTF-8 BOM，换行统一为 LF。ZIP 的单层仓库前缀会剥离。完整摘要见 inventory_sha256 和 v2_inventory_sha256。
- 扫描 .py 和 .cs。跳过隐藏目录、__pycache__、venv、node_modules、bin、obj、build、dist，以及对照材料顶层的 v2。单文件上限 4 MiB。未覆盖 Markdown、提示词、PowerShell、二进制、构建产物或未提供的仓库历史。
- 排除空行及以 # 或 // 开头的对应语言整行注释。删除行内空白后逐文件滑动十行窗口，用摘要比对，报告首个匹配位置及窗口数。不会跨文件拼接。字符串内部空白也可能丢失。通用样板可能误报，短片段、改名、重排、翻译与改写可能漏报。命中后应在原始上下文逐项人工核实。

## 依赖边界

当前 Python AST 和 C# using 检查未发现 LEGACY 清单中的直接导入线索。external_names 列出需要核对的顶层依赖名，包含 Siemens NXOpen、MCP SDK、Pydantic，以及 Windows 功能使用的 psutil、pywinauto 和 win32 系列模块。该表不判断安装状态、直接或传递依赖，也不覆盖所有构建引用。

dynamic_and_process_calls 给出需人工复核的动态加载、执行和同名调用点。建议优先查看以下边界。

- nxak2_journal.py、task_journal.py 和相关 Journal 按路径加载同目录模块，核对安装目录和随包文件来源。
- extensions.py 可启动仓库的外部工具管理器，resource_index.py 读取资源快照。第三方后端及资源仍应独立核对来源，参见 [扩展说明](EXTENSIONS.md)。
- background.py、bootstrap.py 和 gui.py 存在子进程调用，核对实际解释器和程序路径。C# using 的正则扫描无法识别全部反射、运行时程序集加载或完全限定调用。

静态检测可能遗漏别名、动态构造的模块名、环境覆盖及当前目录外的代码。发布前另行复查依赖清单、许可证与实际运行轨迹。
