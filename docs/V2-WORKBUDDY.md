# WorkBuddy 本机插件

## 0.7.68 开发版

面向本机的四连接器插件。0.7.67 的 beta.1 安装说明仍适用于对应发布标签。0.7.68 必须配合匹配的候选引擎与受管 Python 3.12 环境，不能混用旧 ZIP。构建器 tools/preview7/workbuddy_plugin768.py 会校验固定摘要和 Python 源码。保留上一个插件目录、引擎与任务数据供回退。

1. 在独立纯英文目录下准备 engine.zip、解压后的 engine 和同级 background-home。使用 engine 内的 v2/bootstrap.py install --workbuddy 安装受管依赖。以下命令在源码仓库根目录运行，替换本机路径。
2. 四个本地 stdio 服务均无需令牌，首次启用可能需要确认本机进程。插件含绝对路径，仅供当前电脑使用。新增连接器后通过 WorkBuddy 本地校验与注册脚本升级，确认已安装版本后用新任务检查工具列表。
3. 固定入口 nxak2-api、nxak2-runtime、nxak2-background 离线分别 7、45、7 项。动态入口 nxak2-live 共 7 项。用 nxak_live_select 核对版本和 model_ready，再按需使用独立后台或只读引导。后台任务在 background-home 下，桥使用同级 bridge-cache。勿将动态选择当成已授权前台写入。

~~~powershell
$base = 'D:\NXAK-V2\0.7.68'
$nx = 'D:\Program Files\Siemens\NX1872'
& "$base\engine\v2\.venv\Scripts\python.exe" -I -B tools/preview7/workbuddy_plugin768.py --package "$base\engine" --archive "$base\engine.zip" --root $nx --out "$base\plugin"
~~~

## 0.7.67 已发布版本

通用 stdio MCP 配置见 [快速开始](../README.md)。以下是可选的 Windows 本机插件构建流程，适合能使用 WorkBuddy 本地插件注册工具的用户。开发机的插件和配置文件不随包发布。

1. 把 Beta 安装包解压到独立的纯英文目录，例如 D:\NXAK\beta1\engine。请先按 [主页](../README.md) 校验下载文件并完成依赖安装。源码用户先在仓库根目录运行 `py -3.12 -I -B tools/preview7/build_beta1.py dist`，再解压生成的 NX-Agent-Kit-V2-source.zip。源码构建与已发布的 Beta 1 分开校验，授权范围见 [许可审计](LICENSE-AUDIT.md)。
2. 在解压根目录打开 PowerShell。将下面的示例路径换成本机 UG 安装根目录，核对目标版本。后台目录为同级的 background-home，使用新建的专用父目录，避免混用其他版本的任务。
3. 使用安装好的解释器构建。生成器会验证随包的 engine.zip 及已解压的引擎文件，构建到新目录，并独立检查 API、运行时和后台三个连接器。

~~~powershell
$engine = (Get-Location).Path
$base = Split-Path $engine -Parent
$nx = 'D:\Program Files\Siemens\NX1872'
New-Item -ItemType Directory -Path "$base\background-home" -ErrorAction Stop
& .\v2\.venv\Scripts\python.exe -I -B .\tools\preview7\workbuddy_plugin767.py --package $engine --archive "$engine\engine.zip" --root $nx --out "$base\plugin"
~~~

4. 成功时应看到 7、45、7 个工具。输出的 nx-agent-kit-v2 目录与 ZIP 仅供当前电脑使用。通过所在版本 WorkBuddy 的本地插件注册流程添加该目录，再在「发现 → 我的」中启用。若当前版本没有本地注册入口，请使用主页的通用 MCP 配置。生成器不修改客户端，不会接管旧服务或授予权限。
5. 新建任务，指定 nxak2-api 调用 dev_environment，核对版本。用 nxak2-runtime 的 nx_toolbox 核对可见清单。未连接 Journal 时 offline 属于正常状态。若仍是旧清单，在空闲时从托盘退出 WorkBuddy 后重开。后台任务由 nxak2-background 独立管理，查询时保留同一服务及任务号。
6. 切换 UG 安装或移动引擎目录时，先等待已有任务结束，用新目录重新构建并核对版本。不要覆盖正在运行的插件或任务目录，不要上传生成的本地配置。

[English instructions](../README.en.md) · The optional plugin is generated locally after installation. Use a dedicated ASCII path, replace the example NX root and register the generated folder with your client. Do not distribute the generated files. The generic MCP profile is available independently.
