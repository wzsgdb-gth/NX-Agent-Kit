# 07.9 · 阶梯轴和法兰的前台预览与后台建模

在解压包 v2 目录运行，外部 Python 3.12。以下入口可在禁用第三方包的环境下工作。执行时仍需本机 NX、对应许可和写入授权。只使用自己的可信安装、计划和新输出目录。示例是几何验收件，不能作为标准件选型依据。

## 先离线看模型

~~~powershell
$plan = '..\tools\preview2\flange.json'
$nx = 'D:\Program Files\Siemens\NX1872'
python -I -S -B model.py plan $plan --intent preview
python -I -S -B model.py plan $plan --intent create
~~~

plan 不连接 NX。按[计划格式](../tools/preview2/PLAN.md)校验，输出毫米参数、请求编号和理论体积。原计划字段 preview 和 scope 用于校验，执行通道由命令显式指定。preview 支持固定 80 mm 四孔法兰和固定 30 mm 阶梯轴，阶梯轴要求新预览桥。create 支持单件或 flanges.json 这样的 1 至 12 件顺序批次，可混用英寸和毫米。

## 阶梯轴与混合批次

~~~powershell
$axis = '..\tools\preview2\shaft.json'
$mix = '..\tools\preview2\mixed.json'
python -I -S -B model.py plan $axis --intent preview
python -I -S -B model.py plan $mix --intent create
~~~

下面命令中的 $plan 可改为 $axis。后台还可以改用 $mix，依次创建三段轴、法兰和英寸输入的两段轴。每个输出目录需独立核对和批准。保存件统一为毫米制。前台只能预览单件。

## 后台创建

~~~powershell
$out = Join-Path $HOME 'nxak-078-flange'
python -I -S -B model.py create $plan --root $nx --output $out
~~~

不带 --approve 只核对目标。先核对返回的 engine、root、output、request_ids 和 params_mm，确认可以创建新件后再使用该次返回的顶层 approval。

~~~powershell
$key = '替换为已核对的64位批准指纹'
python -I -S -B model.py create $plan --root $nx --output $out --approve $key
python -I -S -B model.py status $key
python -I -S -B model.py audit $plan --output $out
~~~

创建时独立运行 NX，保存 model.prt，重开副本核对孔位或各轴段、尺寸与体积。批次在 01、02 等子目录依次生成零件。仅在批次已启动后，新建输出目录下的 STOP 空文件可请求在下一件开始前停止。检查实际回执确认停止结果。audit 不运行 NX，只核对完整成功记录、计划原始字节、保存和重开测量、标记及当前文件摘要。不能鉴定本地记录来源。

如需重新实测，可指定自己的本机非装配 PRT 和一份单件计划。inspect 会启动独立 NX 进程并占用许可，测量临时副本，不保存或覆盖原文件。退出码 0 表示几何符合，2 表示未通过，详见 inspection 字段。

~~~powershell
python -I -S -B model.py inspect $plan --root $nx --part (Join-Path $out 'model.prt')
~~~

## 前台预览

推荐先用[本机适配入口](MACHINE_PLAN.md)生成并复核支持两种样件的预览桥。手动编译方式如下。

需要单独的 [P9 预览桥](p9/README.md)。在 v2 目录使用 PowerShell 执行 `./p9/build.ps1 -Root $nx -OutDir $newFolder -PreviewOnly`，其中 $newFolder 指向新的本机编译目录。仅法兰时加载 NxakPreview037.dll。要同时支持固定阶梯轴，编译时另加 -ShaftPreview，核对后在 NX 按 Ctrl+U 加载 NxakPreview079.dll。请选择一种预览桥，不要在同一会话混用。在空闲测试会话中使用本机编译的 PreviewOnly 版，经 NX 操作者同意后仅对授权的新建未保存毫米测试件预览。07.6 只读桥不能授予写入权限。多会话可加 --profile 明确指定已确认的预览会话。准备和执行必须使用同一目标。

07.27 推荐使用 [本机 Agent](MACHINE_PLAN.md) 的预览准备报告 `$ready`。添加、更换或移除构建标识都会使批准指纹失效。兼容手动编译的旧桥时可在两次调用中同时省略该参数，此时没有构建标识校验。升级后重新准备审批，旧后台记录如提示代码变化，请用原发行包复核。

~~~powershell
python -I -S -B model.py preview $plan --root $nx --preview-key $ready.build_key
$key = '替换为前台预览独立的批准指纹'
python -I -S -B model.py preview $plan --root $nx --preview-key $ready.build_key --approve $key
~~~

预览成功返回 rolled_back，核对回执和工作件状态，不保存、不保留实体。没有可用预览桥时停止，绝不自动转到后台。

## 前后台历史几何复核

07.29 在 v2 目录使用 model_review.py 只读核对单件历史。无需启动 NX、持有当前授权或加载插件。保留原计划文件 $plan、预览时 model.py 返回的顶层 approval 和当时准备报告中的 build_key。$out 指向相同计划的既有单件后台输出目录。只核对前台时省略 --output。

~~~powershell
$previewApproval = '替换为原预览批准指纹'
$previewKey = '替换为原预览桥构建标识'
python -I -S -B model_review.py $plan --preview-approval $previewApproval --preview-key $previewKey --output $out
~~~

- preview_record_verified 只确认本用户的前台历史记录一致。检查原计划字节、批准记录、当前 model.py 与 dispatch_receipt.py 摘要、构建标识、序号和撤销测量。仅支持明确指定构建标识的固定轴或法兰预览。
- geometry_verified 还核对后台原始计划、保存体积、重开测量记录和当前 model.prt 摘要。比对前后台体积、包围盒、轴段或法兰圆柱面与孔位。报告给出两次体积及绝对差，单位为 mm³。
- unverified 或退出码 2 表示无法确认。检查 next_action，保留原文件。不要自动重做任务、覆盖记录或重新授权。换行不同也会改变摘要。代码变化时使用保留的相同代码发行物。

这是对可信本地记录的复核。无法重建已释放会话的瞬时状态、鉴定记录来源或证明两个通道使用了相同 NX 版本。未重新打开模型，也未核验后台批准人。需要独立重测时使用上文 inspect。

## 异常处理

批准指纹绑定计划原始字节、通道、安装及关键代码摘要、输出目标或预览会话状态。指纹只绑定操作内容，不能证明授权人的身份。确认后执行前先在用户目录 .nxak-v2/dispatch 下独占创建记录。同一指纹再次调用时返回 already_claimed。此约束只覆盖本入口与同一本地记录库，不能替代人工检查或防止换目录创建新任务。

status 只读本地记录，recorded 需继续看 outcome.status。无记录、结果未知、进程中断或回执不符时先核对现场，不删除记录或换新目录重试。后台核对实际进程、输出与 audit，前台另查 [P9 恢复](CORE_RECOVERY.md)。退出码 0 表示当前查询成功或达到对应阶段，2 表示拒绝或没有记录，3 表示需核查，4 表示停止。
