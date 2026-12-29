# 开发预览与验证记录

## 当前主线 · 2026-12-28

| 改动 | 已验证 | 仍需验证 |
|---|---|---|
| [Agent 安装流程](https://github.com/wzsgdb-gth/NX-Agent-Kit/pull/2) | Windows x64、已有 Python 3.12 的独立虚拟环境，检查依赖、生成配置、双服务握手与工具发现。官网 Python 安装包通过摘要及签名校验。 | 无 Python 的全新 Windows 端到端安装。 |
| [后台运行环境修复](https://github.com/wzsgdb-gth/NX-Agent-Kit/pull/3) | NX 1872 上通过 MCP 后台创建 100 × 60 × 20 mm 和 120 × 70 × 12 mm 长方体，保存、重开后各有 1 个实体，包围盒尺寸一致。10 项自动化测试通过。 | 其他 NX 版本、复杂特征、实时桥及各客户端的组合。 |
| WorkBuddy 配置合并与独立服务调用 | 在全新克隆目录运行 `setup.ps1` 生成 `workbuddy.json`，备份并无冲突合并至 `~/.workbuddy/mcp.json`（保留原有 7 个服务）；双服务自检通过；通过配置中的 `nx_api`（`dev_environment`）与 `nx_runtime`（`nx_background_submit`）在 NX 1872 上完成 100 × 60 × 20 mm 长方体建模，保存并重开验证通过（`geometry_verified: true`、`reopened_verified: true`、1 个实体、包围盒 `[0, 0, 0, 100, 60, 20]`）。 | 重启 WorkBuddy 客户端后直接通过原生 MCP 会话调用（修改 `mcp.json` 后需完全重启 WorkBuddy 才会加载新条目）。 |

> **实测注意事项**：若提交 `nx_background_submit` 的 MCP stdio 会话在任务完成前提前退出，后台子进程会被终止并标记为 `interrupted`；保持 MCP 会话存活直至任务终态即可正常完成。

### 复核方法

按[安装指南](AGENT-SETUP.md)完成后，在仓库根目录使用配置中的 `nx_runtime.command` 作为 `$python`。`$file` 指向刚生成并审阅的双服务 JSON。

~~~powershell
& $python -m unittest discover -s tests
& $python tests/check_services.py $file
~~~

这些检查不要求启动 UG。验证后台建模请继续执行[长方体任务](RUNTIME.md)，检查 `geometry_verified`、`reopened_verified` 和实际 PRT。验证当前窗口须另外加载桥并核对工作部件。

### 历史交互案例

早期 MVP-001.1 专用 NX 1872 会话通过草图和拉伸生成 100 × 60 × 20 mm 长方体，实测体积 120,000 mm³、表面积 18,400 mm²、6 个面和 12 条边。该记录只代表当次交互测试。当前内置后台示例没有执行质量属性测量。

---

## 历史记录 · 2026-12-16 开发预览

本版基于 UG 用户提供的 NX-Agent-Kit-API-preview.zip。保留原 LICENSE、第三方声明、实时桥、后台任务、工具注册与实现、适配管理和测试。新增安装配置、API 服务薄封装、项目技能和使用指南。原始 README 存为 PREVIEW.md。双服务安装以当前 README、SETUP 和 RUNTIME 为准。

本批仅静态整理。未安装依赖、运行模型或实测客户端。NX1872 早期独立版本的验收不能代替本包验收。126 条工具声明包括受限项，部分缺少处理器。脚本和批处理默认保持关闭。后台三工具只实现固定块示例。GUI 辅助组件可选，见 requirements-gui.txt。SetTimer 不保证所有版本安全重入，注意保存、撤销标记失效和 STEP 异步写入风险。

发布者须核对本人的代码权属与各来源许可，保留第三方许可证和修改记录。不得上传本机配置、密钥、客户零件、索引或 Siemens 文档。使用云模型时检查数据发送范围。
