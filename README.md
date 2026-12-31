# NX-Agent-Kit

## [V2 公开预览 2 · 07.54](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-preview.2)

[下载 Windows 完整包](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-preview.2/NXAK-07.54-V2.zip) · [试用指南](https://github.com/wzsgdb-gth/NX-Agent-Kit/blob/v2.0.0-preview.2/v2/FIRST_RUN.md) · [校验文件](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/download/v2.0.0-preview.2/SHA256SUMS.txt) · [反馈问题](https://github.com/wzsgdb-gth/NX-Agent-Kit/issues)

让本机 AI Agent 通过 MCP 使用 Siemens NX（UG）。V2 提供独立核心、可选插件宿主和后台建模。已在 Windows 上用 NX 1872.1500 与 Designcenter 2612.1700 测试创建长方体、保存并重开 PRT、导出 STEP 和测量样件。

1. 准备 Windows、外部 Python 3.12（带 py 启动器和 Tcl/Tk）。完整解压 ZIP 到可写目录。
2. 打开 `v2/Start-V2.cmd`，选 **2** 创建环境并安装依赖。需要联网或本地依赖源。
3. 重新打开选 **6**，点击「一键预览四件套」。未安装 NX 也能核对参数和理论体积。生成实际零件需要本机 NX 和有效许可。

**试用范围**　请用独立客户端配置和测试件副本。尚未完成生产验收，不能保证 V1 工具全部兼容。2612 官方 MCP 已验证连接和工具发现，实际模型读取仍待验证。已有 V1 可继续使用，无需覆盖安装。

[中文](README.md) · [English](README.en.md) · [V1](https://github.com/wzsgdb-gth/NX-Agent-Kit/tree/main) · [GPL-3.0](LICENSE-GPL-3.0)
