# 07.15 标准库核心包

核心包保留控制流程、版本管理、只读桥与预览桥的编译输入、NX 后台适配和实体测量。插件宿主、MCP 服务入口、V1 目录及客户端配置不随包分发。使用 Windows 外部 Python 3.12，无需 pip 安装。实际建模仍需本机 NX 和对应许可，实时桥编译还需 .NET Framework 编译器。

## 解压即用

从可信来源取得核心包和同名 .zip.sha256，核对发行摘要后解压至新目录。在核心包 v2 下执行。

~~~powershell
python -I -S -B core_check.py
python -I -S -B model.py plan ..\tools\preview2\mixed.json --intent create
python -I -S -B machine_plan.py
~~~

第一条执行隔离自检，阻止外部进程和网络访问，NX 调用由测试替身代替。第二条仅校验计划。第三条使用 Windows PowerShell 检查本机安装。自检通过不能证明许可证、现场会话或实际建模可用。

- [建模与任务查询](MODEL.md) 和 [后台验收](BACKGROUND_READY.md)
- [预览桥适配](MACHINE_PLAN.md) 和 [只读桥核对](BRIDGE_CHECK.md)
- [已保存零件测量](MEASURE.md) 仅使用 read 命令，serve 需完整版与 MCP 依赖。

## 独立安装及回退

从与目标核心包相同版本的可信工具目录运行。把路径替换为本机路径，报告使用尚不存在的新文件。每个步骤成功后再进行下一步。

~~~powershell
$zip = 'D:\Releases\NXAK-07.15.1-core.zip'
$report = 'D:\Releases\core-offline.json'
$store = Join-Path $env:LOCALAPPDATA 'NXAK-Releases'
python -I -S -B core_bundle.py verify $zip
python -I -S -B core_bundle.py check $zip --report $report
if ($LASTEXITCODE) { throw 'Core checks failed' }
$r = python -I -S -B core_bundle.py install $zip --store $store | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Install failed' }
python -I -S -B core_bundle.py activate $r.package_sha256 --report $report --store $store
python -I -S -B core_bundle.py status --store $store
$active = python -I -S -B core_bundle.py path --store $store | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'No verified active release' }
python -I -S -B (Join-Path $active.directory 'machine_plan.py')
~~~

verify 核对固定清单和摘要。check 还逐项比对可信工具目录的源码，在新的临时目录中运行完整核心自检。只接受对应版本的核心包。校验和本地报告都不能认证未知来源，请保护工具目录、报告和安装库。

安装在 $store 下的 nxak-core 子目录，与完整版分开。首次安装没有上一版。升级后可执行以下命令退回上一个已验收且内容未变的版本。再次调用 path 获取当前路径，已运行的进程不切换。不要在安装目录保存试验产物或生成字节码。

~~~powershell
python -I -S -B core_bundle.py rollback --store $store
~~~

## 07.15.1 与历史任务

Windows 并发创建任务目录时允许同一绝对路径带扩展长度前缀。建模入口源码摘要随修复变化，旧版准备的授权不用于新版本。已提交过的任务请保留原登记，在原版中用 status 和 --review 核对，勿因版本变化重新提交。核心版与同版完整版使用相同建模代码和用户任务目录。

## 从可信源码打包

~~~powershell
python -I -S -B core_bundle.py build $zip
~~~

输出文件和摘要必须不存在。完整版的 core_gate.py 也会隔离复测相同的核心子集，并在 standalone_core 中记录结果与核心包摘要。
