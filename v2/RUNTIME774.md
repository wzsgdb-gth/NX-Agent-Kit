# 07.74 · UG 后台建模兼容性检查

先检查运行环境，再决定是否提交。V2 服务使用独立的 Python 3.12，UG 运行 Python Journal 时使用自己的解释器。安装外部 Python 不会升级 UG。不要替换 UG 的 DLL、修改系统 PATH 或往 UG 目录安装 Python 包。

## 给本机 Agent 的只读检查提示词

```text
只做 UG 环境检查，不打开 UG、不提交模型、不改系统设置。
调用 nxak2_adapt 的 dev_discover_nx，分别列出每个安装的 build、box_runtime.external_python、embedded_python、python_state、supported_shapes、csharp_shapes、reason 和 next_action。
如果已选定安装，可以用 nxak2_api 的 dev_environment 核对该安装的 box_runtime。
请区分静态候选和实机验证。版本不明、多个安装无法区分或文件异常时停止并说明原因。没有 box_runtime 时先核对是否加载 07.74。不要发送本机路径和许可信息。
```

无 MCP 时，从解压根目录运行以下命令。将示例路径改成本机目标安装根目录。

```powershell
py -3.12 -I -B v2/runtime774.py --root "D:\Program Files\Siemens\NX1872" --shape cylinder
```

## 后台如何选路

独立服务 nxak2_background 的 nx_background_submit 默认使用 engine=auto。安装器和发现工具显示的 box_runtime.channel 仅针对长方体，后台会按实际形状重新选择。

| 本机条件 | 自动处理 |
|---|---|
| 检出 Python 3.7 及更高的 3.x | 默认 Python，仍须核对 NXOpen、配方和许可 |
| Python 3.5、3.6 | 仅支持基础形状候选，有对应托管组件时优先 C#，否则使用兼容 Python Journal |
| 更早的解释器 | 仅允许检测到托管组件的 C# 基础形状候选 |
| 多个版本 DLL、路径不安全、缺少运行器 | 停止，检查目标安装 |
| 未找到版本化 DLL | 标记 python_unverified。为保留原有特殊目录兼容性，旧调用仍可走 Python。Agent 应先停止并核对环境 |

基础形状为长方体 box、球体 sphere、圆柱 cylinder 和圆锥或圆台 cone。supported_shapes 中的星号只表示运行环境层不限制形状。文件名用于推断版本，无法证明 NXOpen 能加载、许可可用或旧版 UG 支持 C# Journal。

## 授权后的验证

只在获准新建隔离零件后提交一次。长方体示例参数为 `{"shape":"box","length":20,"width":12,"height":5}`。显式测试 C# 时，先确认形状在 csharp_shapes 中，再将 `"engine":"csharp"` 加入同一次提交。其他形状使用 params 对象。

保留 task_id，用同一服务查询 nx_background_status 和 nx_background_result。成功时核对 channel、artifact_integrity 和相对路径。C# 还需 reopened=true 和实测体积，示例预期为 1200 mm³。若请求失败、超时或状态不明，保留记录并停止，不能自动换通道重提。旧任务可能没有 channel 字段。

本轮范围仅限独立后台建模。前台实时桥、图纸 Journal、检查与编辑等操作有各自要求。复杂零件不能自动改成基础形状。
