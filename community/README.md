# NX Agent Kit 社区扩展目录

这里仅收录维护者采纳的外部扩展链接。初始清单为空。每位作者在自己的仓库维护代码，目录不存放第三方实现。用户可以只复制 catalog.json 和 catalog.py 到新目录，使用 Python 3.12 标准库离线查询。无须安装 UG、Git 或 NX Agent Kit。

~~~powershell
python -I -S -B catalog.py
python -I -S -B catalog.py --kind adapter --build 1872.1500.0.0
~~~

每次先校验整份清单，再按条件精确过滤。输出空数组表示没有匹配的收录记录，不代表该 UG 版本无法运行。校验失败返回退出码 2。工具只读取同目录的清单，不联网、不下载、不安装、不执行扩展，亦不修改 MCP 客户端或核心。

## 投稿与复核

1. 作者在自己的仓库公开有权分享的代码，提供固定提交链接和最小脱敏测试结果。可使用 V2 本机投稿工具生成草稿，或[填写社区投稿单](https://github.com/wzsgdb-gth/NX-Agent-Kit/issues/new?template=community-extension.md)。不要附带客户零件、许可证环境或原始日志。
2. 维护者核对作者意愿、来源、许可、实际权限、适用版本、测试步骤、停用方法和局限。核对链接最终指向独立公开仓库，在项目 Issue 内记录采纳结论。站外内容可能变化，离线工具无法核实远端、人工判断或实际执行结果。
3. 维护者只编辑 catalog.json 的 entries，运行上面的首条命令及 python -I -S -B test_catalog.py。确认差异后按本人意愿更新[贡献者名单](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/CONTRIBUTORS.md)。不列名时 GitHub Issue 和源码账号仍然公开。
4. 上游更新需重新审核固定提交，替换原条目。若链接失效、权限变化或维护者撤销采纳，移除条目并在原 Issue 说明。移除目录条目不会自动停用用户已安装的插件。

## 清单约定

顶层为 schema 等于整数 1 的 JSON 对象，entries 为数组。文件使用 UTF-8，最多 1 MiB。每条记录必须且只能有以下字段。

| 字段 | 含义 |
|---|---|
| id | 唯一标识，以小写字母开头，仅小写字母、数字及短横线，最多 64 字符 |
| kind | adapter、mcp、skill、knowledge 或 workflow |
| source | https://github.com/OWNER/REPO/commit/SHA 格式，SHA 为 40 位小写十六进制值。禁止核心仓库、分支、短链接、查询串和重复提交 |
| license | 简短许可标识，如 MIT、Apache-2.0 或 LicenseRef-Custom，具体条款见上游固定提交 |
| builds | 经投稿人报告实测的四段数字 UG Build 数组，适配包必须非空，其他类别可用空数组表示未测或无关 |
| permissions | 可选值组成的不重复数组。read-nx、write-nx、read-files、write-files、process、network。无权限填空数组，声明本身不授予任何权限 |
| review | 对象，包含 status 固定为 accepted、issue 为本项目采纳讨论正整数编号、date 为 YYYY-MM-DD 审核日期 |
| credit | 默认 null 表示不列名。征得同意后填写昵称或“匿名”，最多 40 个常用汉字、英文字母、数字、下划线或短横线 |

校验通过仅说明格式符合要求。第三方代码和声明请独立审阅。收录不授权运行或合并代码。
