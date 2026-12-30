# 自研核心与可选插件

2026-12-30 · 本地原型，不随 RC2 分发。以仓库根为工作目录。

## 架构目标和验收顺序

1. 自研控制层管理任务状态、授权、恢复、版本、插件描述和路由。控制层只引用标准库及审核过的本项目模块。先在无 site-packages、无第三方资源的干净目录验证关键流程，再核对所有动态加载和子进程入口。当前测试只覆盖部分模块导入。
2. 把 MCP SDK、Pydantic 留在协议适配层，把 NXOpen、.NET 和 NX 版本依赖留在执行层。现有 serve.py、task_tools.py、background.py 等仍需逐项拆分和验证。禁用扩展后要能独立执行核心任务。NX 实机执行仍需 Siemens 环境。
3. 插件宿主独立部署。当前原型通过固定入口按请求读取本机清单，Skill 只读文本，外部 MCP 通过现有管理器启动独立进程。下一步为后端绑定可验证的安装快照，补充并发切换、超时、回退和进程权限隔离。之后再迁移存量扩展。
4. 自研替代按能力逐项进行。记录公开需求、输入输出、单位、错误语义及独立测试样例，另建源文件实现，比较结果并保留来源和审查记录。复制、翻译、改名、包装和衍生修改均按原授权跟踪。验收后切换路由，旧插件可以停用和单独卸载。
5. 新发行物使用独立文件清单，按文件记录权利人、来源、版本、摘要、授权和所需声明。来源不明的材料暂停分发。现有仓库保留 MIT 和第三方声明。只有确认有权重新授权的部分才进入自定义许可候选。进程隔离和相似度扫描都不能证明权属。

## 试用

使用已经安装项目 MCP 依赖的 Python 3.12。运行测试不会读取现有服务器配置，测试目录自动清理。

~~~powershell
$py = 'D:\NXAK-Core-Lab-01\runtime\Scripts\python.exe'
& $py -I -B tools/hot-plugins/test_hot.py -v
~~~

可单独注册 stdio 程序，命令为上述解释器，参数为 -I -B、gateway.py 的绝对路径和可重复的 --allow demo/echo。默认没有 MCP 调用权限。仅在可信本机由操作者维护配置。不要把控制文件的写权限交给插件。

示例清单位于 .local/extensions/hot/active.json。下面的示例默认关闭，示例来源、许可和摘要需按实际核查结果填写。将审核过的文本放在 .local/extensions/hot/fit/SKILL.md，摘要按原始文件字节计算。外部 demo 另按 [管理器说明](../mcp-manager/README.md) 配置，服务名与清单键一致。

~~~json
{
  "fit": {"kind":"skill","version":"1","source":"local-example","license":"MIT","enabled":false,"sha256":"0000000000000000000000000000000000000000000000000000000000000000"},
  "demo": {"kind":"mcp","version":"1","source":"local-example","license":"MIT","enabled":false,"tools":["echo"]}
}
~~~

在同目录写好完整新清单再原子替换。下次请求自动读取，删除清单即全部下线，格式错误时拒绝服务。hot_list 列出清单和会话授权交集，不探测后端是否在线。hot_skill 按摘要分页。hot_schema、hot_call 还需通过管理器启用状态和工具授权。hot_page 读取本会话长结果。变更后端时递增 version，旧版本调用会被拒绝。新增超出启动授权的工具需要重启宿主并明确授权。

停用只控制后续请求，不强杀已接收的任务，不清除结果文件。管理器配置和后端代码依然是本机信任边界，版本字段由操作者维护，未验证后端二进制。独立子进程没有系统沙箱。来源和许可字段只检查格式，不能自动确认授权。插件返回内容均视为不可信数据。

许可核查依据见 [MIT](https://opensource.org/license/mit)、[Apache-2.0 第 4 条](https://www.apache.org/licenses/LICENSE-2.0)、[GPLv3 第 5 条](https://opensource.org/license/gpl-3-0) 和[仓库声明](../../THIRD_PARTY_NOTICES.md)。
