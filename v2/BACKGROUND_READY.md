# 07.12 后台建模实测与中断复核

在解压包 v2 目录使用外部 Python 3.12 标准库。所有路径均为本机绝对路径。沿用 [model.py 的任务登记](MODEL.md)，只在本机可信账户和可信安装中使用。测试需 Siemens 运行环境和对应许可。

## 有历史记录时先复核

使用上次 create 的 approval 和原输出目录，或者下方试验返回的同名字段。Windows 用户、安装和发行包来源须可信。多套 NX 时用 --root 明确指定其中一套。

~~~powershell
python -I -S -B machine_plan.py --root $nx --approval $key --output $out
python -I -S -B background_ready.py --root $nx --review $key --output $out
~~~

第一条在安装清单中列出 background.evidence，第二条只返回复核结果。均不启动 NX，不执行写入。历史状态只对已验证的具体任务成立，不能证明当前许可证可用，也不能授权新操作。

| 状态 | 解释与下一步 |
|---|---|
| historical_verified | 本机登记、当前 NX 安装和建模实现、原计划、输出位置、保存和重开测量记录、PRT 文件摘要相符。按 operations 和 items 确认曾实测的对象。 |
| incomplete | 有匹配任务，但最终记录不完整或不一致。按 progress.items 核对实物与日志。 |
| unverified | 无法证明是同一任务、安装或构建，或文件缺失、矛盾。先检查目标和原版本，不自动重试。 |

子项 verified 表示现有子件证据能相互印证。possibly_executed 表示可能已执行，no_record 只表示没有对应记录。两者都不能视为可以重新执行。复核只读现有文件，不会恢复写入、改写原状态或重新测量。若要另行复测几何，使用 [inspect](MODEL.md)。

## 新环境试验

~~~powershell
$plan = python -I -S -B machine_plan.py | ConvertFrom-Json
if ($plan.selection -ne 'unique' -or !$plan.installations[0].runner_present) { throw 'Choose one NX with runner' }
$nx = $plan.selected_root
$out = Join-Path $env:LOCALAPPDATA ('NXAK-trial-' + [guid]::NewGuid().ToString('N'))
$opts = @('--root',$nx,'--output',$out)
$prepared = python -I -S -B background_ready.py @opts | ConvertFrom-Json
if ($LASTEXITCODE -or $prepared.status -ne 'prepared') { throw 'Inspect preparation result' }
$key = $prepared.approval
$prepared | ConvertTo-Json -Depth 10
~~~

以上步骤不运行 NX。检查安装、输出位置及三个请求。下方命令会在后台依次创建毫米三段轴、四孔法兰、英寸两段轴，保留三份 PRT 和回执，分别重开测量。只在确认本次试验后执行一次。输出目录必须尚不存在，父目录须已存在，且位于当前 NX 和发行包目录之外。

~~~powershell
python -I -S -B background_ready.py @opts --approve $key
~~~

本命令仅用包内指定版本的 mixed.json，计划不符即停止。保留输出和 approval 供以后复核。中断后用 --review 核对，勿删除登记或换目录重复提交。运行过程中可在输出目录创建 STOP 文件请求停止后续子件，当前子件可能仍会完成。
