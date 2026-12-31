# 自动选版、核验与候选配置修复

Windows 下安装 V2 依赖后，在解压目录的 `v2` 下运行。仅使用可信来源的完整 V2 和本机安装。示例输出目录必须是本机的全新绝对路径，父目录已存在。使用 V2 的外部 Python 3.12。

~~~powershell
$py = '.\.venv\Scripts\python.exe'
$first = Join-Path $env:TEMP ('nxak-test-' + [guid]::NewGuid())
& $py -I -B nx_profile_candidate.py --require background --version 1872 --out $first
& $py -I -B nx_profile_candidate.py --require background --version 1872 --check $first
~~~

用 `--root <安装目录>` 代替 `--version` 可显式锁定安装。若没有版本偏好，可以省略二者。
要求同时满足多个条件可重复使用 `--require`。遇到多个匹配结果时请查看 candidates 并明确指定版本或安装根目录。
选择失败时会报告各安装缺少的组件，也可能给出 alternate_roots。不会自动改用不符合版本偏好的安装。

修复时用相同的能力与版本要求，指定原候选目录和另一个新目录。下列命令会把结果保存在新目录。

~~~powershell
$next = Join-Path $env:TEMP ('nxak-fixed-' + [guid]::NewGuid())
& $py -I -B nx_profile_candidate.py --require background --version 1872 --repair $first --out $next
& $py -I -B nx_profile_candidate.py --require background --version 1872 --check $next
~~~

- 返回码 0 对应 staged 或 verified。新目录中的 `nxak-profile.json` 仅含本次生成的 V2 服务，`nxak-binding.json` 记录安装标识、构建号、要求和配置摘要。API 索引路径单独放在新目录。两份配置以字节比对，排版变化也会报告 drift。
- 返回码 2 时查看 status、next_action、differences 或 verification。若遇到写入中断，请丢弃不完整目录并选用新目录。修复会重建干净的 V2 配置，不复制旧服务、用户字段或额外权限。其他配置请单独保管。
- 只对重新生成的自研 V2 MCP 命令做初始化和工具清单握手。生成后需由用户或其 Agent 决定是否在测试客户端使用，切换前须重新核验。没有覆盖客户端、启动 NX、加载桥、连接官方 MCP、验证许可或调用建模工具。
- `background` 会加入后台服务。检测到 API 文档时加入文档服务。要求 `readonly`、`preview` 和 `official-mcp` 只检查对应本地组件，保留原有授权流程。官方组件默认不启用。
