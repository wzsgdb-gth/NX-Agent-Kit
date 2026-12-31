# WorkBuddy 本机插件 0.7.67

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
