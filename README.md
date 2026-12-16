# NX-Agent-Kit

**让你的编程 Agent 在本机发现 Siemens NX、查阅 NXOpen、生成适配代码并交付模型。**

Windows 开发预览版 · Python 3.10+ · 本地 MCP · NXOpen Journal

## 从这里开始

下载 ZIP 并解压到可写目录，例如 D:\NX-Agent-Kit。用 Codex、Claude Code 或 Cursor 打开包含 setup.ps1 的仓库根目录。把下面这段话发给 Agent。

> 请阅读 AGENTS.md 和 .agents/skills/nx-local/SKILL.md，帮我连接本机 Siemens NX，完成环境配置和 API 检索初始化。发现多个版本时先让我选。自动配置当前客户端，保留已有设置。告诉我哪些功能已经实测，哪些还需要适配。

准备好已授权的 NX、外部 64 位 CPython 3.10+（优先 3.12） 和具备本地终端及文件访问权限的 Agent。首次安装需要可用的 Python 依赖源。检索需要本机 NXOpen 开发文档。仓库不提供模型推理或 NX 许可证。

|你要做什么|可以直接发给 Agent 的需求|运行方式|
|---|---|---|
|独立新件|创建 100×60×20 mm 长方体，保存 PRT，重开核验尺寸和体积。|优先后台，不需要打开 NX 窗口|
|当前零件|读取当前工作部件，列出实体和包围尺寸，先不要修改。|实时桥，需要用户播放 Journal|
|批量任务|按尺寸表每行生成一个新零件，分别保存和记录失败原因。|独立 Journal 任务|
|补齐工具|查本机 API，在独立副本适配缺失工具，用测试件验证。|本机 Agent 编辑和验证|

## 安装与技术路线

1. [安装、客户端配置与首次连接](docs/SETUP.md)
2. [技术路线、后台和实时建模](docs/RUNTIME.md)
3. [工具箱声明](docs/tools.json) · [自适应机制](docs/adaptive.md) · [API 来源与检索](docs/api-reuse.md)
4. [Agent 工作约定](AGENTS.md) · [本机适配技能](.agents/skills/nx-local/SKILL.md)
5. [第三方来源](THIRD_PARTY_NOTICES.md) · [许可原文](LICENSE) · [发布说明](docs/RELEASE.md)

完整工具箱包含 126 项声明。实际列表随版本、会话、依赖和处理器变化。首次使用请在独立测试环境验证。不要直接处理唯一的生产零件。

## 许可与来源

完整项目沿用[原基线](BASELINE.md)的 [GPL-3.0](LICENSE-GPL-3.0)。仓库初始化时的 [MIT 文本](LICENSE)仅适用于权利人以 MIT 授权的独立部分，不覆盖整个工具箱或第三方代码。各组件请查阅[第三方声明](THIRD_PARTY_NOTICES.md)。Siemens NX 和开发文档由用户自行提供。
