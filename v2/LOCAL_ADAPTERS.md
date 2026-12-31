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

## 07.72 中文投稿向导

本机实测、启用并重新打开同一安装的只读 Journal 后，双击完整版根目录的 03-社区投稿.cmd。选安装和角色，选择只分享配置或将独立代码上传到本人新公开仓库。前者不需要 GitHub CLI。后者需要先核对全部文件，再输入完整的目标仓库名确认。打开 Issue 编辑页另行确认，不自动提交。回车默认取消当前动作，已经公开的内容不会被撤回。--no-pause 仅检查向导是否能启动。

## 07.72 可选的源码上传

只在完整版中提供。仅分享配置不需要 GitHub CLI。已有公开仓库用上面的 --source，链接必须以本机 HEAD 的 40 位小写提交号结尾，该模式不会推送或核实远端。

若想自动创建一个新的个人公开仓库，请先准备自己有权公开的独立 Git 项目。在本地提交要分享的文件，确认测试过的正是这份提交。只读本地 HEAD 快照，不包含工作区未提交修改、旧提交和原始作者信息。GitHub 账户和全部快照内容仍会公开。

~~~powershell
# 在上文的 v2 目录沿用 $py、$scope。替换为自己的目录和目标。
$dest = @('--repo', 'D:\my-adapter', '--target', 'OWNER/my-nx-adapter')
& $py local_adapters.py @scope share @dest
~~~

这条命令仅预览。核对 profile、local_commit、snapshot.target、visibility、文件清单和 audit。在本机逐个阅读该提交中的文件，尤其是代码注释、文档和许可。拒绝不明来源的仓库。只有明确同意公开后才执行下一步。需要 Git 和已登录 github.com 的 GitHub CLI，OWNER 必须与登录名大小写一致。使用固定安装目录中的 GitHub CLI，确保在新终端能执行 gh --version 和 gh api user --jq .login。仅本次推送需要 gh，无需修改其他仓库的凭据助手。不要向 Agent 发送令牌。

~~~powershell
& $py local_adapters.py @scope share @dest --publish '手动替换为本轮的 publish_sha256'
~~~

此步重新核对现场、提交、目标和审核摘要，再创建新公开仓库并推送单个无历史提交。目标已存在时停止，不复用仓库。连接中断或校验失败时先检查 GitHub，可能已创建空仓库或已公开源码，不要盲目重复。成功后返回固定提交链接 source 和 issue_editor。自行打开后补充实测证据，再决定是否提交 Issue。不会自动发 Issue、合并、安装或执行投稿。采纳后可按意愿署名。

### 自动审查范围

- 仅接受自己的小型适配仓库。最多 64 个普通文件，单个不超过 128 KiB，总共不超过 1 MiB。路径用 ASCII 字母、数字、连字符、下划线和扩展名，内容用 UTF-8。允许 .py、.md 和根目录非空 LICENSE、LICENSE.md 或 LICENSE.txt。禁止隐藏路径、链接和二进制模型。
- 对源码做语法树检查，只收简单数据和计算函数。禁止导入、任意调用及外部访问。扫描常见凭据标记、私人路径、邮箱和隐藏字符。含作者邮箱的许可文件等可能触发拒绝，请保留必要声明，改为人工投稿。
- 审查不会运行投稿代码，不证明其功能、许可或安全性。UG 探测仅确认当前安装与接口匹配，功能测试由投稿人报告。检查不能证明该源码参与了测试。涉及 NXOpen、建模写入、复杂依赖或其他语言的仓库走[人工投稿](../CONTRIBUTING.md)。维护者独立复核后决定是否收录。投稿与[插件启用](PLUGINS.md)互不关联。
