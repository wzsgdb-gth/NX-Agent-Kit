# 离线服务契约核对

在解压后的 v2 目录，使用包含 requirements.txt 所列依赖的外部 Python 3.12 运行。脚本只枚举 MCP 注册信息，不调用工具，不启动 NX，不读取 V1 目录或现有会话。

~~~powershell
$r = & .\.venv\Scripts\python.exe core_contract.py | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$r.ok) { throw ($r.errors -join ', ') }
$r | Select-Object role_count, tool_count, matched_count, parameter_change_count
$r.parameter_changes.nx_save_part
$r.roles.files.nx_save_part | ConvertTo-Json -Depth 40
~~~

命令默认把单个 JSON 对象写入标准输出。结构核查通过时退出码为 0，失败时返回非零值。第三方依赖的警告可能出现在标准错误。报告中的 ok 仅表示当前工具清单通过结构检查。behavior_verified 恒为 false。

## 如何读结果

- serve.ROLES 是服务启动命令和离线检查共用的角色清单。检查器用实际注册结果对照 [README](README.md) 的数量以及 [迁移表](MIGRATION.md) 的工具名与所属角色。V2 独有入口另列在 core_contract.ADDITIONS。未声明角色、漏项、重复名称、注册异常或输入结构异常会阻止通过。
- roles 按角色和工具名保存实际 inputSchema。v2_only 列出新增工具。parameter_changes 依据迁移表的 V1 顶层参数名列出新增、移除、以及新增且必填的参数。对照基线为 MIGRATION.md 所记录的版本，无法反映某台机器上的 V1 自定义改动。
- 07.31 可用 [实际清单复核](CORE_UPGRADE.md#v1-迁移前检查) 进一步比较输入结构。报告分别列出原生入口和独立适配入口。
- 迁移表没有完整 V1 类型、默认值和必填性信息。因此同名参数仍须人工或样件复核类型、单位、含义和必填性。结果结构、授权、生命周期、回滚及脚本限制也须分别验收。禁止把参数删减或补默认值作为自动修复。

2026-12-30 离线实测，32 个角色注册 147 个工具，V1 的 133 个名称均存在，另有 14 个 V2 新入口。70 个同名入口的顶层参数名有差异，其中 50 个出现新增必填参数，33 个移除了至少一个旧参数，两组有交集。例如 nx_save_part 新增必填 path，旧调用必须核对保存目标。此结果不能用作 V1 直接切换的批准依据。
