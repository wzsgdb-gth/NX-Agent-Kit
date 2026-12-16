---
name: nx-journal
description: 用户希望从 NX Python 操作记录学习、复用成功操作或封装本地工具时使用。
---
读取 docs/LEARNING.md。先运行 doctor 并确认目标版本。只分析用户授权的录制。通过 learn 提取候选调用，结合源代码区分视图操作、临时标签、建模依赖与异常清理。不要执行原始录制。
用 dev_api_search、dev_api_detail、dev_api_related 逐项核对。缺 Python 绑定时用只读反射，签名未知时标注未知。
查询 dev_api_examples 与 dev_api_errors，检查 Build、摘要、日志和参数差异。将有依据的步骤参数化，写入候选目录。执行前审阅脚本和用户授权。执行失败先核对输出和残留进程，禁止重放状态不明的操作。
需要 MCP 工具时先创建独立副本，增加类型化参数、边界检查和处理器，禁止直接提供任意脚本执行接口。未经验证不得自动激活。
