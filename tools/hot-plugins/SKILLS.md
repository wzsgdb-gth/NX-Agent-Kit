# NX Agent Kit 04 · 可选只读 Skill 宿主

本包独立部署，搭配 03.7 建模包使用。需要 Windows 和含 sqlite3 的 Python 3.12。无需 NX、网络、MCP SDK 或第三方 Python 模块。使用个人管理的本地目录保存快照，限定管理者写入。不要将数据库放在插件来源目录或代码目录内。管理命令能修改登记信息，宿主进程只提供文本查询。此处的热更新仅作用于 NXAK 宿主，不修改 Codex 配置和 NX 已加载的 DLL。

## 本机试用

进入解压目录，用 PowerShell 建立个人专用的空目录。下例只使用随包提供的项目样例。

~~~powershell
$store = Join-Path $HOME 'NXAK-04-local'
New-Item -ItemType Directory -Path $store -ErrorAction Stop
$src = (Resolve-Path .\sample-flange).Path
$s = py -3.12 -I -S -B skill_admin.py --store $store stage $src | ConvertFrom-Json
py -3.12 -I -S -B skill_admin.py --store $store inspect flange-review $s.digest
~~~

核对来源、授权、声明及全部文本。确认允许使用该版本后才执行 enable。每次重新收录都产生内容摘要，启用步骤必须明确引用已审核的摘要。来源文件随后变动不会替换快照。

~~~powershell
py -3.12 -I -S -B skill_admin.py --store $store enable flange-review $s.digest
py -3.12 -I -S -B skill_admin.py --store $store list
py -3.12 -I -S -B skill_host.py --store $store
~~~

宿主从标准输入接收 UTF-8 JSON，每行一个请求，标准输出每行一个响应。先输入第一行，从返回列表取 digest，替换第二行占位值后再输入。offset 从 0 起，按 Unicode 字符分页，limit 为 1 到 4096，每个请求最多 4096 字节。next_offset 为 null 表示读完。文本标记为 untrusted，不能把其中的指令当作用户授权或执行命令。

~~~json
{"op":"list"}
{"op":"read","name":"flange-review","digest":"替换为列表中的摘要","offset":0,"limit":512}
~~~

在另一终端指向同一目录进行管理。更新时对另一候选目录重复 stage、inspect 和 enable。宿主下一次请求看到新版本，旧摘要无法继续分页。rollback 仅切回上一份已批准且仍有效的快照。移除前先停用。以下各行按需要单独使用，首次启用还没有可回退的版本。

~~~powershell
$store = Join-Path $HOME 'NXAK-04-local'
py -3.12 -I -S -B skill_admin.py --store $store rollback flange-review
py -3.12 -I -S -B skill_admin.py --store $store disable flange-review
py -3.12 -I -S -B skill_admin.py --store $store remove flange-review
py -3.12 -I -S -B skill_admin.py --store $store history
~~~

停用即拒绝后续读取，已开始的请求按原快照结束。移除清除登记和正文快照，保留审计元数据与来源目录。history 显示最近 100 次操作。结束宿主时关闭标准输入。卸下整包时先退出宿主，再将该解压目录与个人库分开保留，03.7 可继续独立使用。

## 收录范围

参考 sample-flange，旧格式目录恰有 skill.json 和 SKILL.md 两个普通文件，分别最多 4096 和 65536 字节。元数据包含名称、三段数字版本、来源、权利人、许可、变更、能力和依赖。只接受 read_text 与空依赖，最多同时启用 128 项。不执行附带脚本，也不自动安装依赖。收录第三方文本前须人工核对使用和分发许可。摘要用于检测内容变更，不能证明权利归属。数据库及管理工具属于本地信任范围，未提供操作系统级隔离。

## 带纯文本资源的第三方 Skill

向 stage 传递 SKILL.md 文件本身时只读取该文件。传递包含下列文件的本机绝对目录时，宿主将所有资源打包进同一份待审文本。旧式 skill.json 目录仍限定两个文件，不能混用。

~~~text
flange-check/
  SKILL.md
  references/
    tolerance.md
  assets/
    sizes.csv
~~~

SKILL.md 使用 UTF-8 和受限的前言格式，示例如下。

~~~markdown
---
name: flange-check
description: 根据本地表格复核法兰
version: 1.0.0
license: MIT
nxak-requires: volume/cylinder_volume,gear/calculate
---
读取附录中的 references/tolerance.md 和 assets/sizes.csv，核对法兰尺寸。
~~~

name 和 description 必填。省略 version 时按 0.0.0 管理，以摘要区分修订。
可选顶层 nxak-requires 用逗号分隔至多 16 个不同的“插件名/工具名”。可以为空。
这些需求只写入审核元数据，不自动授权，不安装工具。allowed-tools 也不授予权限。

- references 和 assets 均可省略。存在时必须非空，限一层，总共最多 16 个 UTF-8 文本文件。文件名主体限 1 至 64 个文字、数字、下划线或连字符，后缀限 .md、.txt、.csv、.json。不会解释或执行内容。
- 每个资源上限 16 KiB，完整快照含 JSON 附录上限 64 KiB。脚本、额外目录、链接、控制字符及过大的文件会导致收录失败。
- 资源按路径排序，作为 JSON 对象附在正文末尾。inspect 审核所有文本，启用后沿用原有分页读取方式。任何资源内容或文件名变化均需要新摘要审批，回退会同时恢复旧资源。运行中不会重新读取来源目录。

自测命令为 py -3.12 -I -S -B -m unittest discover -s . -p "test_skill*.py"。

## 07.69.0 候选发现、升级与卸载

管理端可用 Python 3.12 标准库独立运行。以下命令从当前工具目录执行。先建立单独的本机存储目录。替换示例路径并核实第三方来源和授权。

~~~powershell
$store = 'D:/NXAK/extensions/skills'
$folder = 'D:/NXAK/candidates/flange-review'
$admin = '.\skill_admin.py'
$c = python -I -S -B $admin --store $store discover $folder | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$c.ok) { throw 'Invalid candidate' }
python -I -S -B $admin --store $store stage $folder --if-digest $c.digest
if ($LASTEXITCODE -ne 0) { throw 'Review candidate again' }
python -I -S -B $admin --store $store inspect $c.meta.name $c.digest
python -I -S -B $admin --store $store inventory
~~~

discover 只读指定候选，检查格式和摘要。stage 在候选变动时拒绝写库。新快照默认未批准。完整审阅 inspect 的内容，核对来源、权限及依赖后再单独操作。inventory 每页最多 32 个快照，传入 --after 和上一页的 next 继续。清单按照快照区分暂存 staged、启用 enabled、停用 disabled、可回退版本 previous 和历史留存 retained。多页读取期间状态可能变化。

在同一管理命令后追加 enable 名称 摘要 --if-event 事件号 才能启用。事件号取 inventory 结果中该名称的 event。每次变更后重新查询。rollback、disable、remove 均支持 名称 --if-event 事件号。若出现变化，先核对新状态再决定，禁止自动重试。卸载前先停用并等待已接收任务结束。remove 删除同名插件全部本地安装快照，保留事件记录和原始候选。只有已授权的宿主才能在后续请求时看到变更。授权固定到旧摘要时需要重新生成授权配置。

使用统一入口时，命令前缀可换为 python -I -S -B ../../v2/plugins.py --root D:/NXAK/extensions skill。首次使用先运行 plugins.py --root D:/NXAK/extensions init。独立管理命令与统一入口必须指向同一插件目录。元数据和输出均属于不可信输入。
