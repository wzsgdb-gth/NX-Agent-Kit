---
name: nx-local
description: 用户要求连接 Siemens NX、配置 MCP、初始化 NXOpen API、创建或修改 UG 模型、测量或导出 PRT 和 STEP 时使用。
---

## 1 发现与配置

先读 docs/AGENT-SETUP.md 和 docs/SETUP.md。审阅脚本后先运行 .\setup.ps1 -CheckOnly，再按检测结果配置双服务。检查 UGII_BASE_DIR、注册表和常见路径，用户指定目录用 -NX。多版本列出目录、版本、Build 并等用户选择。核实 NXBIN 下 ugraf.exe、run_journal.exe、Managed XML 和 UGOPEN/NXOpen HXX。DLL 文件名只是线索，运行只读 Journal 记录 sys.version 和 NXOpen 导入结果，未运行标未知。按所选安装生成配置并合并，必要时请求客户端重载。需要检索接口时，首次建库由 dev_api_index 完成。调用 dev_environment 核对 selected_id、根和 Build，再执行 dev_api_index 与一次实际搜索。只报告成功的环节。

## 2 检索与适配

依 docs/api-reuse.md 拆分建模步骤。对创建、草图、拉伸、旋转、倒角、圆角、布尔、阵列、测量、保存、导出中实际需要的操作逐个调用 dev_api_search。保存完整限定名、全部相关重载、参数顺序和类型、返回值、绑定、来源路径及可得行号。只将本机 Python 反射、对应版本 Python 文档或同版本已验证调用作为 Python 用法依据。缺参数时先补证据，不猜测。脚本按实测解释器语法生成，保留在对应 Build 的任务目录，不改共享核心。

## 3 路由

当前打开或未保存的部件必须走交互桥。确认 nx_status、目标部件和用户修改范围，工具不足时停止并说明。新件优先 run_journal，批量每件独立目录。处理磁盘已有文件时使用用户授权副本。桥不可用仍可独立后台运行。Runner 不可用时只在确认可用的专用交互会话内回退。两者都不可用时交付检索结果和阻塞原因。

## 4 执行与核验

按 docs/RUNTIME.md 执行。生成前确定单位、坐标、尺寸、输出路径和验收条件。检查脚本只含本次授权操作。先验证小样，失败保留日志，检查副作用再调整，禁止盲重试。检查实体数、包围尺寸、体积及容差。保存后重新读取本次文件验证，按需检查 STEP 完成。100×60×20 mm 示例应为一个实体、体积 120000 mm³，理论值须与 NX 实测分列。

## 5 交付

返回 PRT、可选 STEP、执行路径、安装 Build、操作摘要、几何实测与偏差、日志位置、失败和未执行项。区分文档、反射、实际调用与重开验证。不得以脚本生成或进程退出码代替完成。
