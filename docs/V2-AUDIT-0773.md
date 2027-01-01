# 07.73 · V1 与 V2 的 MCP 能力复审

**核查日期 2026-12-31，Windows 离线实测**。基线为 0.7.72 Beta 5。V1 归档分支 `origin/legacy/v1` 与本次开发分支的 [运行时目录](tools.json) 内容一致，Git 对象为 `d5b32b9faaab0f64f9f5c98949ef69629a48675b`。另有 [7 个 API 查询签名](../tools/preview7/verify_workbuddy.py)，单独统计。复审只在内存中注册工具，未启动 UG、读取用户零件、调用工具或更改客户端。

## 怎么判断用户遇到的问题

1. **工具搜不到**　旧版精简配置在四项服务都生成时最多列出 13 个工具。其中只有 4 个与 V1 运行时同名，即 `nx_status` 和后台提交、状态、结果。检查客户端实际加载的配置、服务名和工具列表。安装脚本自检通过无法证明客户端已导入这些服务。
2. **工具有了却只能做长方体**　查看所属连接器及输入。WorkBuddy 兼容运行时的 `nx_background_submit` 只有长宽高。独立后台服务同名入口声明 23 个 `shape` 值和 `params`。提交前核对参数。保存任务号，在同一服务和任务目录内查询，查不到时停止，切勿重提。
3. **前台只读报错**　`runtime` 只注册 `nx_status` 和 `nx_part_info`。这两项依赖已授权、与当前安装匹配的 Journal。独立后台任务不依赖这个前台连接。另装同名 MCP 无法替代 UG 内授权。
4. **服务有响应但行为不同**　检查下表和输入差异。草图草稿、预览、文本注释和本地计算各有范围，不能根据同名工具推断可直接修改工作件。

## 复核数字

| 范围 | 离线注册或输入结构相同的数量 |
| --- | --- |
| V2 原生 `serve.py` | 32 个独立角色共 147 个注册项，覆盖 V1 的 126 + 7 个名称，另有 14 项新增 |
| V2 原生输入与 V1 相同 | 运行时 38 / 126，API 1 / 7 |
| WorkBuddy 兼容服务输入与 V1 相同 | 运行时 97 / 126，API 7 / 7，包括需要授权才能显示的注册项 |
| 所有受审入口按名称去重 | 运行时 108 / 126 至少有一个输入匹配，剩下的 18 项也有同名注册 |

以上各行重叠，不能相加。签名比较忽略描述等注解，检查字段类型、必填项和默认值。只声明独立适配器合同不计为注册。**108 不是能直接运行的工具数量。** 实际能否执行还取决于配置、客户端、UG 版本、授权、工作件和操作参数。

### 07.73 标准版配置（本机 NX 1872 环境实测）

当安装环境同时具备文档、后台 Runner 且未排除任何扩展时，标准版提供 8 个服务、36 个工具。原有 4 个服务使用完整菜单（2 + 2 + 5 + 7），新增本地指南（2）、内存草图（12）、离线预检（2）和图纸规划与提交（4）。内存草图不会创建 UG 特征，图纸提交仍需相应的前台授权。标准版只选独立后台服务。客户端若留有历史安装，仍要核对服务前缀。

这 36 项与 32 个角色的 147 项统计口径不同。后者供受控组合使用，包含跨角色分散的 API、文件与会话工具，前者选取部分角色，加上独立扩展。请以实际生成的配置和 MCP 探测报告为准。

## 18 项输入不兼容的边界

| 角色 | 工具 | 现有语义与限制 |
| --- | --- | --- |
| drafting | `nx_create_projected_view`、`nx_create_dimension`、`nx_create_diameter_dimension`、`nx_create_radius_dimension` | 需重新核对视图和几何引用。线性尺寸要求快照，限水平或垂直，不含公差 |
| drawings | `nx_create_roughness`、`nx_create_title_block`、`nx_delete_annotation` | 粗糙度和标题栏使用文本表示。删除限已核对快照的文字注释 |
| motion | `nx_motion_setup`、`nx_motion_link`、`nx_motion_joint`、`nx_motion_driver`、`nx_motion_solve` | 本地开链正运动学计算，未接入 NX Motion |
| scripts、batch | `nx_exec`、`nx_gui_script`、`nx_script_execute`、`nx_batch` | 脚本限受控指令，批处理限 1–12 项指定实体操作。保留限制 |
| session | `nx_undo`、`nx_legacy_undo` | 需要当前预览任务号，仅撤销该任务一步 |

## 复跑方法

在可信源码仓库根目录使用已安装依赖的 Python。第一条输出汇总，第二条按 133 项列出原生角色、精简菜单收录情况、参数变化以及 V1 运行时匹配入口。第三条验证离线审计基线。旧迁移表中的描述仅供历史对照，当前可选参数以对应连接器的实际 schema 为准。

~~~powershell
v2\.venv\Scripts\python.exe -I -B tools\preview7\audit773.py
v2\.venv\Scripts\python.exe -I -B tools\preview7\audit773.py --full
v2\.venv\Scripts\python.exe -I -B tools\preview7\test_audit773.py
~~~
