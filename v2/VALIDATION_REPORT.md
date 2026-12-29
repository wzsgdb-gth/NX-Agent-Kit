# NX 1872 本地验收记录

配合 [A–L 实机验收单](NX1872_ACCEPTANCE.md) 使用。工具只生成表格并核对填报内容，不会连接 NX、读取模型、采集凭据或验证截图真实性。全部规则满足时仍需人工复核原始证据。

## 在 v2 目录执行

~~~powershell
$report = Join-Path $env:USERPROFILE 'nx1872-validation.local.json'
.\.venv\Scripts\python.exe validation_report.py --init $report
.\.venv\Scripts\python.exe validation_report.py --check $report
~~~

--init 只新建文件，12 项均为 untested，不填任何实测值。每套安装、提交和验收批次各用一个新文件。把记录与原始材料留在本机，勿提交到仓库。修改 JSON 后可重复运行 --check，仅在终端显示状态、待补字段名、条目编号和数值偏差。

## 填写环境

在 environment 中填写实际环境。保留 schema、项目字母和字段名。

| 字段 | 格式 |
|---|---|
| source | 只有使用真实 Windows NX 1872 时才填 windows_nx1872_live。CI、模拟或预览数据不能用此值 |
| date | 实测日期 YYYY-MM-DD |
| commit | 测试代码的 40 位小写 Git 提交号 |
| windows | Windows 版本和系统 Build，例如 Windows 11 26100.6899 |
| nx_build | 从 NX 关于界面抄录实际完整数字 Build，以 1872. 开头，勿只填目录名 |
| external_python、embedded_python | 外部和 NX 内部 Python 各自的主、次和修订版本，用点分隔 |
| client | 脱敏客户端简称及版本，最多 60 个字符，勿填用户名、主机名、路径或密钥 |

只在操作者核对数据确实来自上述实机后，把顶层 operator_confirmed_live 改为 true。CI 或 GITHUB_ACTIONS 环境变量指示离线运行时，即使填写了此值，也只会显示 incomplete。

## 分项记录

| 项目 | 核对内容 |
|---|---|
| A、B | 本机文档文件数、符号数，实际零件的实体与特征数，复连和清理情况 |
| C、D | 后台长方体、前台拒绝与获批的阶梯轴，独立测量和撤销 |
| E、F | 前台法兰，以及分别在后台创建并重开的轴、法兰 |
| G、H | 常驻会话、授权边界、实际停止和回执 |
| I、J | 串行批次的三项完成记录和停止结果，接口签名与回退 |
| K、L | 管理器预览四项，独立重开并测量 [四件套](examples/profile-parts.json) |

- status 可填 untested、blocked、failed 或 passed。每个已处理项目在 evidence_ids 中填 1 到 16 个脱敏编号，例如 `["EV-C-001","EV-C-002"]`。编号以 EV- 开头，之后为一到两段大写字母或数字，每段最多 12 位。实际截图、日志、受阻原因和后续处理按编号另存本地。
- checks 中核实成功填 true，明确失败填 false，尚未检查保留 null。停止测试必须核对实体和回执，不能仅看停止请求已发出。
- measurements 只填 JSON 数字。计数必须是整数，长度单位为 mm，体积单位为 mm³。resolution_mm 和 resolution_mm3 填写同项目相应读数的最粗分辨率，不要照抄理论值。未知值保留 null。
- 为筛出需人工复查的数值，本工具对长度采用一个读数分辨率、最高 0.1 mm 的检查阈值。体积采用相对 0.1% 阈值，分辨率也不能超过该阈值。此处将 L 的体积偏差标准同步用于 C–F 做一致性检查，不能据此认定加工公差或合格精度。deviation_actual_minus_expected 为实际值减理论值。

## 如何判读

返回码 0 表示模板已创建或材料已齐备，1 表示 incomplete，2 表示格式、文件访问或创建失败。reported_states 汇总操作者填报的状态，case_issues 列出仍需处理的项目。只有环境和全部项目都完整、勾选和数值一致时才返回 ready_for_review。hardware_verified 永远为 false，表明程序没有独立验证实机。请人工核对每个脱敏证据编号对应的原件后再作发布决策。
