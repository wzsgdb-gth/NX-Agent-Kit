# Agent 如何查找本机接口

在仓库根目录运行，使用外部 Python 3.12。首次读取 UGII_BASE_DIR 对应安装中的 NXBIN/managed/NXOpen*.xml，以后按路径、大小和修改时间复用 .local/api 内的 SQLite。可指定 --nx 覆盖安装路径，--refresh 强制重建。只处理自己信任的安装目录。此命令不会连接 NX、访问网络、上传数据或运行模型。

~~~powershell
python agent.py api CreateExtrudeBuilder
python agent.py api SketchInPlace --limit 8
python agent.py api CreateChamferBuilder --nx "D:\Siemens\NX"
python agent.py api ExtrudeBuilder --headers --limit 6
~~~

--headers 同时扫描 UGOPEN/NXOpen，首次较慢，要求已安装头文件。缺失 XML 则报告错误。索引留在本机，更新或卸载 NX 后可按需清理 .local/api。多版本并存时确认安装目录对应当前会话，不能单凭环境变量认定版本。

## 如何判断结果

1. 从 nx_toolbox 或脱敏错误获取失败的方法。搜索方法全名，再缩短关键词，例如从 CreateSketchInPlaceBuilder2 缩到 SketchInPlace。命中按名称精确匹配优先排列，保留不同重载。
2. 查看 source、full_name、signature 和 parameters。created 指文档的引入版本。C++ 只提供按正则提取的类名线索，可能包含前置声明、误匹配或同名类。deprecated 字段只反映头文件扫描中的标记。
3. 核对 NX 内置 Python 的真实对象和参数，在 .local/variants 下修改，不能用 .NET 命中解除 Python 检查。没有结果也不能认定没有对应功能。
4. 用 verify 进行离线验证。实机验收应另用临时零件，例如 20 × 10 mm 矩形拉伸 5 mm，核对一个实体、体积 1000 mm³ 和可撤销性。未在真实 NX 运行前保持未验证。

## 2026-12-13 检查范围

NX 1872 安装文档检索实测，5 份 XML 共 108279 条成员记录。头文件提取 22560 个去重类名候选。找到 CreateExtrudeBuilder、CreateSketchInPlaceBuilder2 和 CreateChamferBuilder。未运行这些 NXOpen 方法，未验证跨版本自动修复。

源码及 MIT 声明见 ../THIRD_PARTY_NOTICES.md。仅引入两个标准库模块。未加入向量检索、云模型、第三方桥或外部测试数据。
