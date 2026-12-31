# V2 Beta 3 · 0.7.69 使用与验收

## 单机首次使用

从 [Release](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.3) 下载 Windows ZIP 与 SHA256SUMS.txt，按[安装说明](../README.md)检查并解压。运行 01 和 02 后打开 v2/Start-V2.cmd。没有 UG 可选 6 离线预览。有 UG 推荐选 8，单版本自动选定，多版本要求选择。精简配置共 13 项工具，包含后台建模。需要常规配置可用菜单 7，避免重复导入。生成配置不会写入客户端。

在解压目录用 PowerShell 做诊断和独立配置验收。示例选择 1872，如有需要可改为 2612。输出目录必须是新目录。

~~~powershell
$py = '.\v2\.venv\Scripts\python.exe'
& $py -I -B v2/auto_setup69.py --diagnose
& $py -I -B v2/auto_setup69.py --version 1872 --compact --out D:\NXAK\trial-a
& $py -I -B v2/auto_setup69.py --version 1872 --compact --check D:\NXAK\trial-a
~~~

修复时用 --repair D:\NXAK\trial-a --out D:\NXAK\trial-b 替换最后一行的 --check 及其路径。保留原配置，核对新配置后再导入。--prepare-readonly 只生成引导文件，仍需本人在目标 UG 运行并核对授权。含中文的用户目录建议另选纯英文缓存。

## 组合建模与任务恢复

先按[组合零件说明](../v2/COMPOUND.md)校验步骤和理论体积。后台会启动独立 UG 并占用许可。仅支持受限操作列表和毫米单实体。选择现场版本不授予前台写入权限。

- 固定后台入口 nxak2-background 使用 nx_background_submit，保留任务号，在同一服务查询结果。旧版任务仍用原入口及原目录。
- [可选 WorkBuddy 插件](V2-WORKBUDDY.md)的 nxak2-live 先用 nxak_live_select 选定进程，再向 nxak_model_submit 提供当前 epoch 和稳定 request_id。每个独立需求使用唯一编号，例如 plate-0001。
- 断线后保留原 jobs-home。用 nxak_model_status 传原 request_id 或 task_id，省略两者列出最近 20 条。再用 nxak_model_result 取结果。未指定编号时相同安装和相同参数可能复用已有任务。遇到编号冲突、回执缺失或状态不明，保留目录排查，禁止换号重试。
- 恢复与防重仅覆盖动态入口登记的任务。跨进程恢复用模拟任务验证，无法保证外部 NX 进程在任何故障下都能完成。

## 验证范围

在同一台 Windows 电脑的 NX 1872.1500 和 Designcenter 2612.1700 分别用独立后台进程保存并重开测试件副本，核对文件摘要、体积与边界。下表为重开后体积取至小数点后三位，单位 mm³。

| 样例 | 1872 | 2612 |
|---|---:|---:|
| bracket | 22039.248 | 22039.248 |
| plate | 55850.133 | 55850.133 |
| shaft | 30630.528 | 30630.528 |
| flange | 41186.280 | 41186.280 |
| slot | 30080.000 | 30080.000 |
| sleeve | 36756.634 | 36756.634 |

两套安装的常规与精简配置分别握手列出 16 与 13 项。工具列出不代表全部操作逐项实测。此次不包含新版本的 WorkBuddy 客户端注册、前台写入和其他 UG 版本实测。核心独立性边界见[核查记录](CORE-INDEPENDENCE-0769.md)。

## Rollback and recovery

Keep the old installation, jobs and client settings. Disable the new profile before restoring the old one. Reconnect dynamic jobs to the same jobs directory and query nxak_model_status with the original request_id before any retry. Use the original connector for older jobs.

[Beta 2](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.2) · [Beta 1](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v2.0.0-beta.1) · [V1](https://github.com/wzsgdb-gth/NX-Agent-Kit/releases/tag/v1-archive)
