---
name: nxak-v2-modeling
description: 用户在 UG 或 Siemens NX 中要求用 V2 建模、生成法兰或阶梯轴、查询后台进度、检查工作件或查 NXOpen 接口时使用。区分 V2 的独立后台任务与需要 NX 审阅的当前工作件操作。
---

# UG 建模

仅使用 NX 智能体工具包 V2 的连接器。优先按连接器名和工具名一起检索，同名工具不得切到其他插件。需要授权时停止，向用户说明需要连接的服务，等待本人确认。找不到工具时报告缺少的入口，不改用终端、脚本或其他版本重试。

## 先确定目标

- 用 nxak2-api 的 dev_environment 核对安装与版本。用户指定的版本不同则停止。查询 NXOpen 文档只用该连接器，不把检索结果当成实机验证。
- 新建独立零件用 nxak2-background。它会启动独立的许可进程并保存新文件。确认用户要求生成零件并明确尺寸、单位和孔位。不要将不支持的形状简化成长方体。
- 操作当前工作件用 nxak2-runtime。先调用 nx_toolbox，检查连接、安装标识、工作件和可用工具。offline 时不能判断 UG 已关闭，也不能将当前工作件操作改成后台新件。

## 后台新件

在 nxak2-background 上调用 nx_background_submit 一次。长度为毫米，角度为度。长方体使用 length、width、height，其余形状使用 shape 和 params。可选形状及必填参数以该连接器的工具说明为准。nxak2-runtime 的同名兼容入口只支持长方体。

四孔法兰示例，外径 80，内径 30，厚 10，孔径 8，孔中心圆直径 60，均布 4 孔。只有用户明确要求这些尺寸时才使用这组参数。

```json
{"shape":"flange","params":{"od":80,"id":30,"h":10,"pcd":60,"hole_d":8,"count":4}}
```

保存 task_id，在同一连接器用 nx_background_status 查进度。queued 或 running 时等待并适度轮询。超时、未知、失败或中断时保留任务编号并报告状态，不重复提交。completed 后用 nx_background_result 查同一编号，检查 artifact_integrity 为 matched，核对尺寸、摘要和 relative_path。文件位于用户主目录的 .nxak-v2 下。仅凭完成回执不能宣称已重开核验。提供任务编号和实际产物路径。

## 前台操作

仅使用 nxak2-runtime 当前可用的工具。检查目标工作件，读取最新对象标识，工作件切换后重新获取。按步骤提交，需在 UG 中审阅时等待用户确认，用 nx_task_status 核对原任务。不要重发状态不明的写入。保存、覆盖、导出和关闭均按用户明确要求执行。不要以已暂存或预览结果代替最终零件。
