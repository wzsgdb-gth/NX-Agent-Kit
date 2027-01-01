# 贡献指南 · Contributing to NX-Agent-Kit

维护者专注于核心框架、版本识别、执行与恢复、安装及插件接口。专业工具、知识库与自定义流程由社区作者自行开发、发布和维护。

完整版用户可以双击 **03-社区投稿.cmd**，先预览，再分别决定是否公开源码和打开 Issue。维护者只将通过复核的外部链接写入[独立社区目录](community/README.md)。公司内部配置、未经授权的代码和真实生产数据请勿投稿。

UG 版本适配可以先在本机运行 [local_adapters.py 的 share 命令](v2/LOCAL_ADAPTERS.md#自愿分享-ug-适配)，复查现场并预览脱敏投稿，可附独立 Python 仓库的固定提交链接。Beta 5也支持[检查通过并明确确认后创建个人公开快照](v2/LOCAL_ADAPTERS.md#0772-可选的源码上传)。只接受简单适配代码，复杂实现仍按下方流程人工投稿。

## 分享自己的扩展

1. 将独立实现放在自己的仓库，写明适用版本、依赖、许可、安装与停用方法。参考 [V2 插件接口](v2/PLUGINS.md)、[本机 Python stdio MCP 结构](tools/hot-plugins/sample-volume/)和[文本 Skill 结构](tools/hot-plugins/sample-flange/)。只参考接口和格式，注意[各组件许可](LICENSE-SCOPE.json)及[代码复用限制](LICENSE-PERSONAL.md)。
2. 在独立环境验证。涉及写入时只用可丢弃的测试件。记录一组输入、预期结果、实际结果和未测范围。
3. [填写投稿单](https://github.com/wzsgdb-gth/NX-Agent-Kit/issues/new?template=community-extension.md)或提交仅更新[社区目录](community/README.md)的 PR。无需把实现复制进本仓库。后续问题由上游作者处理。

## 收录和署名

维护者核对来源、权限、适用范围与复现说明后决定是否收录。收录仅提供外部链接，不自动下载、运行或随安装包分发。未经实测的版本请标注未测。

采纳扩展、兼容性复测、可复现的缺陷报告、修复或文档改进时，维护者按本人意愿同步更新[贡献者名单](CONTRIBUTORS.md)，记录署名、贡献内容和对应 Issue 或 PR。第三方推荐须区分推荐者与原作者。仅提交 Issue 也可以获得项目署名。GitHub 的代码贡献统计另按[平台规则](https://docs.github.com/en/repositories/viewing-activity-and-data-for-your-repository/viewing-a-projects-contributors)生成。

## 反馈与框架修复

- [反馈 UG 兼容性](https://github.com/wzsgdb-gth/NX-Agent-Kit/issues/new?template=compatibility.yml)时说明完整 Build、执行方式、脱敏步骤和实际结果。
- 核心接口改动请单独提案。代码 PR 从 main 创建独立分支，附最小回归测试。已安装开发依赖后，在 v2 目录运行 `python -I bootstrap.py test`。只提交扩展链接或文档无需运行 UG。

**Independent extensions** · Keep source and maintenance in your own repository. Share a link, license, permissions, tested versions and a reproducible example. Accepted contributions can receive manual credit even without a code commit.

## 安全与许可红线

- 只提交你有权分发的源码与最小测试参数，注明上游来源与许可。
- **严禁提交**：`.local/` 目录、本机生成的 MCP 配置文件、客户商业零件（`.prt` / `.stp`）、许可证服务器地址、令牌、`nx.log` 原始完整日志、Siemens NX 二进制文件或官方文档。
- 不要自动注册或执行他人提交的未经审查的适配器候选。

更多本机适配细节见源码仓库中的 [AGENTS.md](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/AGENTS.md) 与 [Journal 学习指南](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/main/docs/LEARNING.md)。
