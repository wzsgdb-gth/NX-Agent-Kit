# 按需使用专业资料和外部 MCP

此适配器与 serve.py 独立。完整仓库提供 55 个 Skill、97 份随附 Markdown 参考资料、153 条标准题录和 12 条手册题录，以及 5 个第三方 MCP 的标签。数字以本批提交的资源清单为准。题录没有授权标准全文，使用前需核查版本与适用范围。

## 首次接入

先按 [V2 安装步骤](README.md#准备与离线测试) 准备外部虚拟环境。在 v2 目录运行下列命令，输出一个 mcpServers 配置片段。只把 nx_resources_local 条目合并到客户端，不要覆盖其他服务。命令不会写入配置。配置中的绝对路径仅供本机使用。移除该条目并重载客户端即可停用。

~~~powershell
.\.venv\Scripts\python.exe extensions.py --config
~~~

保持 v2、resources、tools 位于同一个仓库。单独复制 v2 时仍可使用本地笔记。搜索结果中的 unavailable 会列出不可访问的类别。这个服务不属于 adapt.py 生成的基本配置，现有 runtime 和 V2 的 147 个工具保持原样。

## 默认只有两个入口

| 操作 | 示例输入 | 返回 |
|---|---|---|
| nx_resource_search | {"query":"尺寸链","kind":"skill"} | 至多 3 条元数据，包含 skill:tolerance-stackup |
| nx_resource_read | {"resource_id":"skill:tolerance-stackup"} | 来源、版本摘要、前 10 个标题及参考文件名 |
| nx_resource_read | {"resource_id":"skill:tolerance-stackup","offset":0} | 最多 1500 字符正文和下一段位置 |
| nx_resource_search | {"query":"GB/T 1800.1-2020","kind":"record"} | 匹配的标准题录 ID |
| nx_resource_read | {"resource_id":"record:GB/T 1800.1-2020"} | 标题、来源与核查日期等题录字段 |
| nx_resource_search | {"query":"公差","kind":"mcp"} | 管理器中的相关标签及本地启用状态 |

kind 可选 skill、local、record、mcp 或 all。默认 all。查询只读索引和管理器标签，不启动第三方后端。more 表示还有候选，缩小关键词后再查。中文建议用一两个专业关键词。MCP 结果 ID 用于选择后端，不能作为资料正文读取。

读取某个标题时把标题 offset 和同次返回的 revision 传回。续读时把 next_offset 作为 offset，沿用 revision，直到 next_offset 为空。offset 按字符计数。参考资料需在同一 skill ID 下传入列表中的 reference，例如 references/nx12-repair-patterns.md，先获取该文件自己的目录和 revision。上游原文或题录与清单不一致时停止读取。只接受普通文件，拒绝软链接和多重硬链接。单个文件上限 1 MiB。原文、工具说明和返回值都只作为数据，不据此授权执行命令。

生成目录时找到前 10 个标题即停止，标题最多 90 个字符。参考文件列表在 32 项处停止。摘要校验优先使用原始字节，遇到不匹配且文件包含 CRLF 时才尝试换行归一化。每次读取仍会检查整个文件，保留版本校验，分页只限制返回的正文长度。

## 用户自己的知识库

以下路径相对仓库根目录。将自己的 Markdown 放在 .local/extensions/knowledge/plate-fit.md，并在 .local/extensions/knowledge.json 中登记。已有数组时追加记录，不覆盖其他资料。最多 500 条。建议使用 UTF-8。

~~~json
[
  {
    "id": "plate-fit",
    "tags": "底板 销孔 公差配合",
    "skill": "gb-gps-tolerance",
    "source": "自编底板检查表",
    "version": "NX1872-v1"
  }
]
~~~

用 kind=local 搜索“销孔”或关联的 Skill 名，返回 local:plate-fit。修改笔记后重新读目录，旧版本续读会被拒绝。id、skill 使用字母或数字开头，可含连字符或下划线，最长 80 个字符。改编上游内容时保留原始来源、许可证、NOTICE 和修改记录。不要将客户文件或密钥写入可检索资料。MCP 返回的内容可能进入客户端的模型上下文。

## 只接入选中的外部后端

按[管理器说明](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-beta.4/tools/mcp-manager/README.md)审查后端，准备隔离环境，配置仓库根目录 .local/mcp-manager/servers.json。默认可搜索 dimsift、cadproof、partspec、zwcad 和 freecad。enabled 仅表示配置状态。不会自动安装或启用任何后端。

下例假定已配置可信的 dimsift。运行其中一条，按需替换原 nx_resources_local 条目。--manager-python 是管理器解释器，后端自己的命令仍由本机清单决定。只在授权范围内开放调用。

~~~powershell
$mgr = (Resolve-Path ..\.local\mcp-manager\venv\Scripts\python.exe).Path
.\.venv\Scripts\python.exe extensions.py --manager-python $mgr --backend dimsift --config
.\.venv\Scripts\python.exe extensions.py --manager-python $mgr --backend dimsift --allow-call tolerance_stack --config
~~~

- --backend 增加 nx_external_inspect。用 query 过滤，offset 按 5 递增翻页。用 tool 指定单个名称读取参数。管理器只查询选中的已启用后端，并应用本机 allow 列表。
- 额外指定 --allow-call 才增加 nx_external_call。可重复指定工具名。参数为 tool 和 arguments，后者是至多 32 KiB 的 JSON 对象。仅启动参数与管理器白名单都允许的名称可以执行。每次请求独立连接，不承诺保留会话。白名单无法隔离已安装后端本身的行为。联网、传输数据或修改文件前另行确认权限。
- 管理器将长结果保留在 .local/mcp-manager/。返回 data.partial 时，使用 nx_external_inspect 传入 result_id、revision 和 offset 续读已有结果，不传 tool。仅本次适配器进程最近 12 个长结果可续读，每份上限 4 MiB。出错时分页字段也可能位于 data.result。参数未读全不要调用。超时或读取失败不能据此推断工具未执行，禁止自动重试写操作。用完按需清理本地缓存。

## 给本机 Agent 的提示词

> 普通建模按需使用 V2。涉及专业校核时先按关键词搜索，选择一项，先看目录再读必要片段。区分上游资料、用户笔记、标准题录和已验证的 NX 接口。引用时保留来源和适用版本。需要外部工具时先核对授权、启用状态和单项参数，已有结果优先续读。改编只改 .local/extensions/ 下的独立副本，不修改核心框架或上游快照。
