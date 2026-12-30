# V2 离线候选版本管理

核查日期 2026-12-30。适用于可信本机 Python 3.12 环境。此工具管理源码候选和本地选择记录，不切换实际客户端、不迁移 V1 的配置或会话、不启动 NX，不安装依赖。仅在可信的本地用户目录中使用。保留旧入口，实际切换需另做功能与权限验收。

## 操作

在已审核的 V2 工具目录执行。准备 package_v2.py 生成的 ZIP 及同名 .zip.sha256 文件。选择新的绝对路径或空目录，勿使用项目、用户配置或现有软件目录。将示例中的包和报告路径替换为本机路径。

~~~powershell
$store = Join-Path $HOME 'NXAK-Candidates'
$python = (Resolve-Path '.\.venv\Scripts\python.exe').Path
$zip = 'D:\Releases\candidate.zip'
$report = 'D:\Reports\offline.json'
$installed = & $python -I -B core_versions.py --store $store install $zip | ConvertFrom-Json
if ($LASTEXITCODE) { throw 'Install refused' }
& $python -I -B core_versions.py --store $store status
& $python -I -B core_versions.py --store $store activate $installed.package_sha256 --report $report
if ($LASTEXITCODE) { throw 'Activation refused' }
& $python -I -B core_versions.py --store $store status
~~~

install 先校验源码白名单、归档内容与摘要，解包至新目录，复核后同卷重命名。相同摘要不能覆盖。每个安装目录位于 versions/完整摘要/，其中的 .package.zip 保存入库时已校验的原包。新版本新增或删除文件时，已入库旧版仍按自身原包复核。首次入库必须使用与包文件清单一致的安装工具。不要把虚拟环境、日志、报告和 Python 字节码放入安装树。运行 Python 时使用 -B。安装目录缺文件、多文件、内容变化或重定向都会导致复核失败。

activate 只接受本机可信验收流程出具的 UTF-8 JSON 报告。schema 必须为整数 1，package_sha256 必须与包的完整小写摘要一致，offline_passed 必须为布尔真。报告最大 2 MiB，附加字段不会复制进版本目录。安装时的 SHA-256 用于比对内容，验收记录用于本机流程控制，均不能替代来源核查或签名验证。保存完整报告以备复查。

## 切换与恢复

成功切换另一候选后，selection.json 记录 current 和 previous。重复激活当前版本保留回退点。切换使用同目录临时文件和原子替换，不会搬动源代码。只有已有上一个候选时才可执行以下操作。

~~~powershell
& $python -I -B core_versions.py --store $store rollback
& $python -I -B core_versions.py --store $store status
~~~

rollback 复核上一候选，然后恢复到该版本并清空 previous。损坏的当前版本不会阻止回退到完整的上一版。再次切换可用原验收报告显式激活仍完整的版本。首次激活没有上一候选，此时继续使用原有 V1 入口。active_root(store) 获取经复核的当前 v2 目录，未激活或当前目录不完整时抛错。

若操作被拒绝，先核查原包、报告和目录。并发修改由 .operation 排他目录阻止。进程异常结束时可能保留该目录，确认无其他操作并检查 selection.json 与残留暂存区后再处理，禁止覆盖原安装。工具不自动删除旧版本。
