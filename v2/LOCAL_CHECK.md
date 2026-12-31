# 07.4 · 本机配置和 Python 接口验收

Windows，外部 Python 3.12。在已解压的可信包 v2 目录执行。scan 和 signatures 可禁用第三方包。setup 和 review 使用已安装项目依赖的环境。管理器需要可用的 Tk。

~~~powershell
$nx = 'D:\Program Files\Siemens\NX1872'
$profile = Join-Path $HOME 'nxak-check-074'
$proof = Join-Path $HOME 'nxak-signatures-074'
python -I -S -B local_check.py scan
python -I -B local_check.py setup --root $nx --out $profile
python -I -B local_check.py review --root $nx --out $profile
python -I -S -B local_check.py signatures --root $nx --out $proof --allow-journal
~~~

## 选择和复查

scan 只读本机安装信息，输出包含本地路径。setup、review 可以省略 --root，此时必须恰好发现一套安装。多套时按需明确指定，禁止猜测。执行与复查分别核对安装目录、版本、启动器、受检的 NXOpen 及 Python 运行文件摘要。发现差异应在新目录重新检查。只使用可信本地绝对路径。

setup 在隐藏的 Tk 管理器中扫描、诊断、两次验证只读服务握手、另存 nxak2.local.json、回读并核对四件套离线预览。记录 report.json 和已有本地配置文件的核对结果。不启动 NX，不提交任务，不替换客户端配置。输出目录必须不存在。配置含本机路径，应留在本机。

review 读取已有目录，比较安装、受检服务代码、外部 Python 与 MCP 版本、配置字节和当前预期服务声明。matched 仅表示上述检查一致。不会启动配置中的程序或重新握手，不证明当前许可或连接可用。文件摘要不抵御有本机写权限的人同时篡改记录。

## 接口适配边界

signatures 单独启动隔离 NX 进程，可能占用许可。只在新建的未保存毫米件上读取七个允许方法的 inspect.signature，不调用对应建模方法。需显式选择安装和 --allow-journal。仅对可确认的同版本 Python 参数，用临时包装函数验证同序转换、源文件未变及候选副本回退。不会执行用户代码或启用候选。结果仅适用于本次捕获与受检安装，不能自动迁移到其他 Build。

返回码 0 表示扫描正常或取得可复核结果，2 表示运行或参数异常，3 表示受阻。请逐项看 methods。no_signature 表示 inspect.signature 未能取得签名，access_failed 表示无法访问成员，unavailable 表示其他内省异常，unsupported 表示签名超出允许范围。缺少确定签名时不生成候选，不以 .NET 或 C++ 文档代填。2026-12-30 本机 NX 1872.1500 内置 Python 3.7.1 的七项均未取得可用签名，J 仍受阻。K 管理器实测三个服务握手和四项预览通过。
