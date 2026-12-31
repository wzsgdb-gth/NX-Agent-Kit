# 本机适配方案 · P4.5 至 P4.7

用独立 CLI 管理某套安装下一个服务的候选配置。服务可选 model、sketch、direct、assembly，附加选项为 guide。工具根据诊断列出排查步骤，记住手工测试反馈。它不会重写 NXOpen 签名、加载外部代码、自动重试建模或修改现有 MCP 客户端。

## 从一次拉伸故障开始

在 v2 目录用 PowerShell 执行。先换成可信的实际安装路径。

~~~powershell
$py = '.\.venv\Scripts\python.exe'
$nx = 'D:\Siemens\NX1872'
$scope = @('--root', $nx, '--role', 'sketch')
& $py local_adapters.py @scope plan
~~~

plan 不创建数据库。steps 分别列出所需成员、Python 探测状态和下一步。missing 时用 lookup 在本机 API 索引查找同名成员，核对 Python 所属对象和参数。unknown 时核查授权和会话。可选加 --compare-root 指向第二套 NX 安装，显示文档差异。参考安装不参与启用决策。

打开空白毫米测试件，在 NX 播放 nxak2_journal.py。在只读窗口内运行以下命令，如窗口结束则重新播放。

~~~powershell
& $py local_adapters.py @scope save --live
& $py local_adapters.py @scope status
~~~

save 记录方案指纹和选项。相同环境证据与选项复用版本号，--guide 生成包含帮助服务的版本。无 --live 时仅保存离线记录。candidate 为 false 时禁止标记成功，请先修复 findings 中的问题。候选资格只证明关键属性可见。

## 测试与启用

启用前使用原有 adapt.py 独立生成待测试配置。若 save 时用了 --guide，此处也加上。导入隔离客户端，按 [实机验收说明](NX1872_ACCEPTANCE.md) 准备测试环境，依据 [四孔底板示例](README.md) 在测试件验证所选功能。下例假定 save 返回版本 1，请按实际版本替换。

~~~powershell
& $py adapt.py --root $nx --enable sketch --verify --write sketch.trial.local.json
~~~

**仅在人工核实成功后**记录 success。重新播放只读 Journal，enable 和 profile 都会重新检查现场。profile 将新生成的 mcpServers JSON 输出至标准输出，含本机路径，勿上传。

~~~powershell
& $py local_adapters.py @scope record 1 success
& $py local_adapters.py @scope enable 1
& $py local_adapters.py @scope profile
~~~

若实测失败，改为记录 failure。--reason 可选 binding、license、session、geometry、client 或 other。下列示例代表绑定问题。失败会停用相应活动版本。再次运行 plan --live 时，experience 只展示相同证据下的反馈次数、最近结果、原因和建议。

~~~powershell
& $py local_adapters.py @scope record 1 failure --reason binding
& $py local_adapters.py @scope plan --live
~~~

## 切换与限制

- status 显示活动版本、上一个版本和最近 20 个版本。enable 在两个不同版本间切换时保留前一版本。rollback 需有前一版本、其最近结果为成功且现场仍匹配。失败时不改变当前选择。disable 关闭活动选择。这些操作不会撤回已导入客户端的配置或撤销模型操作。
- 数据保存在个人主目录 .nxak-v2/adapters/profiles.sqlite。按安装路径摘要与角色隔离。环境指纹包括可见的 NX Build、Python 版本、MCP 版本、文档扫描状态和成员探测结果。目录原地升级且证据不变时无法检测，升级后应重新实测。参考文档差异和详细诊断按需重新生成。
- success 来自人工报告，execution_verified 始终为 false。启用只影响本 CLI 生成的独立配置。没有 API 绑定替换、常驻插件注入或自动写件权限。仅在可信用户目录运行，默认不收集原始错误、零件名、命令或脚本。

## 自愿分享 UG 适配

沿用上面的 $py 和 $scope。请先完成 save --live、实际功能测试、record success 和 enable。保持同一安装的只读 Journal 可用。只想本机使用时无需做任何事。

~~~powershell
$extra = @()
# 如有独立 Python 适配源码，取消下一行注释，换成自己的仓库和完整提交地址
# $extra = @('--repo','D:\my-adapter','--source','https://github.com/OWNER/REPO/commit/FULL_SHA')
& $py local_adapters.py @scope share @extra
~~~

本步仅在本地预览。复核返回的 title、body 和可选源码地址。只分享版本、角色、guide 选项和所需接口，不附带本机路径、日志、图纸、凭据或完整 MCP 配置。这里的接口探测和人工测试记录不能证明第三方实现正确。

如愿意把预览内容发送给 GitHub，将下方占位符换成此次输出的 preview_sha256。工具再次检查现场和预览，匹配才请求浏览器打开公开 Issue 编辑页。打开即会把内容放入网址，浏览器可能记录。补充测试过程、权限、署名偏好等，确认后自行提交。不想投稿直接关闭。

~~~powershell
& $py local_adapters.py @scope share @extra --open '替换为预览摘要'
~~~

可选源码检查仅面向自己的独立小型 Git 仓库。核对当前 HEAD 与链接末尾的 40 位小写提交号，检查该提交的文件类型、根目录非空 LICENSE、LICENSE.md 或 LICENSE.txt，以及 Python 语法。仅接受最多 64 个 UTF-8 普通文件，每个至多 128 KiB，仅限 .py、.md 和上述许可文件，不含隐藏路径。工具不执行适配代码，不推送仓库。可以先用计划公开的提交地址做本机检查，再自行发布该提交，投稿前确认链接公开可访问。

请自己复查全部源码与历史，确保有权分享且没有敏感内容。工具不检查未提交文件和历史，不核实远端、许可有效性或代码行为。其他语言或更复杂的仓库走[人工投稿](../CONTRIBUTING.md)。维护者独立复核后决定是否收录和署名，投稿不会改动核心。
