# 贡献指南 · Contributing to NX-Agent-Kit

欢迎所有 Siemens NX（UG）用户与 AI Agent 开发者参与多版本共测、工具适配与文档改进！

## 最受欢迎的贡献方向

1. **多版本 NX 实机兼容性反馈**：使用 [NX 兼容性反馈模板](.github/ISSUE_TEMPLATE/compatibility.yml) 提交你在 NX 12 / 1872 / 1926 / 2007 / 2206 / 2306 等版本上的实测结果。
2. **工具接口适配与修复**：针对特定 NX 版本的 Builder 差异提交最小化兼容分支，并附可独立运行的单元测试。
3. **机械零件、工程图与仿真案例**：补充可复核尺寸的测试零件脚本与验收标准。
4. **客户端接入验证**：补充 WorkBuddy、Codex、Claude Code、Cursor 等客户端的端到端实测记录。

## 分享独立扩展或增强版

先在本机副本中整理改动，再将可分发的部分单独导出到干净目录。不要直接打包工作区或整个 `.local/`。向本项目投稿时，请说明新增能力、原作者及版本、修改内容、依赖和许可，并附一组可复现的脱敏输入、预期输出、验证状态及停用方法。第三方服务默认不注册。

独立发布增强版时请清楚标明维护者、上游链接、对应提交和区别，并遵循适用的许可与声明。不要把第三方版本标为本仓库的官方发布。框架修改请单独提案，勿混入普通扩展提交。

**Sharing an extension?** Export only redistributable files from a clean directory. Include upstream licenses, your changes, a sanitized example, test status and removal steps. Keep credentials, generated client configs, commercial designs and the entire local workspace out of the archive. Submit framework changes separately.

## 提交代码规范

- 请从 `main` 创建独立功能分支并提交 Pull Request。
- PR 说明中请注明：
  - 测试用的 **NX 版本与完整 Build**、Windows 版本、外部 Python 版本与 NX 内置 Python 版本；
  - 执行路径（后台 `run_journal.exe` 还是实时桥 `setimer_host.py`）；
  - 预期与实测几何结果（实体数、包围盒/尺寸），未运行项请明确标注「未测」。
- 提交前请确保离线自动化测试通过：
  ```powershell
  python -m unittest discover -s tests -v
  ```

## 安全与许可红线

- 只提交你有权分发的源码与最小测试参数，注明上游来源与许可。
- **严禁提交**：`.local/` 目录、本机生成的 MCP 配置文件、客户商业零件（`.prt` / `.stp`）、许可证服务器地址、令牌、`nx.log` 原始完整日志、Siemens NX 二进制文件或官方文档。
- 不要自动注册或执行他人提交的未经审查的适配器候选。

更多本机适配细节见 [AGENTS.md](AGENTS.md) 与 [Journal 学习指南](docs/LEARNING.md)。
