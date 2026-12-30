# P4.8 · 独立包装函数的 Python 参数修复

仅处理一种可机械核对的故障。已知方法路径、参数个数和顺序，包装函数使用关键字，但本机 Python 签名只接受位置参数，或参数名仅大小写有别。工具会生成传位置参数的候选函数，保留参数顺序，不改原件、核心、客户端或活动配置。

[07.4 本机检查](LOCAL_CHECK.md)可在隔离后台进程检查七个方法，逐项报告并仅对可用签名演练候选回退。

## 在本机取得证据

从可信 V2 副本加载 binding_repair.py。在目标 NX 中打开测试件，用 Alt+F8 播放自己编写的简短 Journal。把路径替换为实际文件。只在本机查看证据文件位置。

~~~python
import importlib.util
import NXOpen

spec = importlib.util.spec_from_file_location(
    "nxak_capture", r"D:\NX-Agent-Kit\v2\binding_repair.py"
)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
location = module.capture("Features.CreateBlockFeatureBuilder")
window = NXOpen.Session.GetSession().ListingWindow
window.Open()
window.WriteLine(location)
~~~

capture 只读取工作件的指定方法及 inspect.signature，不调用该建模方法。需要 UGII_BASE_DIR 指向带 ugraf.exe 的 NX 安装。内置扩展可能不公开签名，遇到异常、变长参数、隐式 self、仅限关键字参数或无法确定顺序时停止。不得用 XML、HXX、其他版本或推测的参数名补填。证据文件由本机用户管理，没有数字签名。只用本人本次捕获的原件，升级后重新捕获，路径摘要不能识别原地升级。

## 离线生成候选

假设本机确认取得名为 feature 的仅位置参数。以下输入仅用于解释转换，不代表 NX 1872 真实声明。把待修复的单个函数另存为 UTF-8 编码 wrapper.py，不能包含导入、装饰器、默认值、注解、求值表达式或其他语句。

~~~python
def build(part, item):
    return part.Features.CreateBlockFeatureBuilder(feature=item)
~~~

在 v2 目录执行以下命令，proof 取上一步输出的路径。预览生成 `return part.Features.CreateBlockFeatureBuilder(item)`，核对结果后才执行 save。

~~~powershell
$py = '.\.venv\Scripts\python.exe'
$nx = 'D:\Siemens\NX1872'
$proof = '替换为实际证据文件路径'
& $py binding_repair.py preview wrapper.py $proof --root $nx
& $py binding_repair.py save wrapper.py $proof --root $nx --id '替换为预览返回的 id'
~~~

修复要求原调用无法绑定，所有参数全部提供，按捕获顺序转为位置形式后可以绑定。离线只做临时 AST、语法编译和参数绑定检查，不执行用户源码，也不验证参数实际类型、返回结果或许可。注释及格式不会进入重新生成的代码。

候选保存在用户主目录下的 .nxak-v2/binding-repairs/预览标识/candidate.py，旁边的 original.bin 和 evidence.json 仅供本机回退和审查。目录已存在时拒绝重复写入。确认独立测试件上的实际 NX 行为前不要启用或合并。构造器对象的后续使用及 Destroy 仍由调用方负责。

如需放弃未修改的候选，执行 `python binding_repair.py rollback 预览标识`。仅将该目录内的 candidate.py 恢复为原始包装函数字节。候选、备份或证据已变化时拒绝覆盖。原始输入文件不受影响。
