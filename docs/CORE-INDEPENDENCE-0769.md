# 07.69.0 核心包独立性与 C# 来源核查

核查基线为 Beta 2 提交 `5737ce8`。本次范围是 `v2/core_bundle.py` 列出的标准库核心包，不包括完整运行时、用户安装的 MCP 与 Skill、NX、Python 或 .NET。操作系统和官方 NXOpen 接口属于运行环境。此检查仅支持审计与回归，不能证明全部代码均为独立原创。

## 来源证据

用 `git ls-files '*.cs'` 枚举基线仓库的 8 个 C# 文件，用 `git log --no-merges --format="%h %an" -- 文件路径` 核实每个文件记录。作者标识为火条猴和 wzsgdb-gth，署名关系见[许可审计](LICENSE-AUDIT.md)。旧参考提交 `a67a3b18` 的跟踪文件中没有 C# 同语言样本，因此没有 C# 相似度对照结论。此轮未进行外部代码库全量比对。

| 路径 | 首次提交 | 最近修改 | 核心包 | 用途 |
|---|---|---|---|---|
| v2/resident/Bridge.cs | 9bea4fa | d1baf42 | 是 | 会话与通信 |
| v2/resident/NxPlugin.cs | 9bea4fa | 8b180bb | 是 | 只读 NX 入口 |
| v2/p9/NxModel.cs | a9f37e6 | 3c0ffe3 | 是 | 模型操作 |
| v2/p9/Plugin.cs | a9f37e6 | 8b180bb | 是 | 预览与测试写入入口 |
| v2/p9/TestHost.cs | a9f37e6 | 077df2c | 是 | 独立测试宿主 |
| v2/p9/Writer.cs | a9f37e6 | 3c0ffe3 | 是 | 请求与回执 |
| v2/resident/Offline.cs | 9bea4fa | 00f758a | 否 | 离线测试宿主 |
| tools/preview2/DiagnosticHost.cs | a05f4bf | 24211f9 | 否 | 诊断测试宿主 |

这 8 份源码中的 using 指令仅指向 System、NXOpen 及本项目 Nxak 命名空间。两个测试宿主 TestHost 和 DiagnosticHost 的 AssemblyResolve 回调按 NXOpen 前缀从本机 UGII_BASE_DIR 的 NXBIN/managed 加载 DLL。名称前缀无法证明 DLL 的来源，实际运行仍需可信的本机安装。预览构建脚本引用 System.Windows.Forms、NXOpen、NXOpen.Utilities、NXOpen.UF，依赖本机 .NET 编译器。核心包中 6 份 C# 和 2 份 PowerShell 文件的 LF 归一化摘要固化在检查脚本 REVIEWED 中，后续变化需先审查实现、引用和来源。

## 复验

从可信完整检出根目录执行以下命令。使用 Python 3.12，无需安装 pip 依赖或启动 NX。

~~~powershell
py -3.12 -I -B -S licensing/check_core_independence.py
py -3.12 -I -B -S -m unittest discover -s licensing -p test_core_independence.py
~~~

可在第一条命令末尾追加标准库核心 ZIP 的路径，旁边需有同名 .zip.sha256。检查按主仓库当前内容重建并比对核心包，不能用完整试用包替代。另用 `licensing/check_scope.py` 检查完整 Git 检出中的路径和署名。

- 除授权文本、声明和清单外，每个核心包路径必须明确列入本版自研许可。旧接口数据、旧桥调用脚本、插件目录、未审查的本机二进制文件不得进入。
- 对所有随包 Python 文件检查直接及函数内部 import，禁止直接导入 MCP SDK、旧桥或未纳入包的未知模块。允许明确列出的 NXOpen 适配点和可选功能对本仓库 Python 适配器的延迟导入。后者仅在完整安装中可用，不属于独立核心可执行功能。
- 对已识别的动态加载调用执行额外检查。测试文件 test_part_measure.py 按固定内容加载两份随包 Python 文件。静态检查无法穷举别名、运行时生成的代码、外部进程或全部动态调用，仍需运行核心包的隔离功能测试。

## 07.69.0 本机验收

本分支不再携带 V1 启动器、src、third_party、resources、旧桥或原来的三个接口 JSON。旧实现和对照测试保留在 [Beta 2 源码](https://github.com/wzsgdb-gth/NX-Agent-Kit/tree/v2.0.0-beta.2)，V1 可从 [legacy/v1](https://github.com/wzsgdb-gth/NX-Agent-Kit/tree/legacy/v1) 取回。docs/tools.json 仅作完整客户端兼容性核对，不在独立核心和独立插件宿主中。旧版文档中的路径适用于其对应的归档版本。

| 对象 | 本机验证结果 |
|---|---|
| 独立核心 | 161 项，156 项列入本版许可，另 5 项为声明与清单。Python 3.12 隔离运行，禁用 site 和外部 SDK，325 项通过，未启动 UG。 |
| 独立宿主 | 46 项，86 项测试通过。包括默认拒绝、摘要绑定、同一会话切换和 Windows Job Object 验证。撤下宿主后核心激活摘要一致。 |
| 新插件管理 | 在解压的宿主包中分别对 MCP 和 Skill 运行发现、暂存、启用、停用和移除。拒绝错误摘要和过期事件号，原始候选保留。 |
| 完整开发包 | 全新目录安装和环境检查通过，四个 stdio 入口分别列出 7、45、7、7 个工具。没有注册到用户的客户端或实际修改模型。 |

第三方插件仅接受本机宿主支持的格式，使用独立目录，默认不启用。文本 Skill 和本机 Python stdio MCP 的部署步骤见[插件指南](../v2/PLUGINS.md)。具备执行权限的插件需要人工审阅，子进程资源限制不隔离文件系统或网络。需要第三方运行时、其他语言可执行文件、远程连接或凭据的服务需另行适配。核心包不负责运行这些服务。
