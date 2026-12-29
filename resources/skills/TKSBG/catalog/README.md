# 机械设计、制图与工艺资料库 · GB/T、JB/T 与手册索引

[返回项目](../README.md) · [机器可读数据](sources.json)

**2026 年 12 月 23 日核对。** 本页收录 146 项推荐性国家标准（GB/T）、7 项推荐性机械行业标准（JB/T）和 4 种手册的 12 个分卷或单册。153 项标准中，144 项现行、6 项即将实施、3 项已废止。各链接指向标准主管机构题录或出版社书目。按 Ctrl+F 搜索标准号、作者、图面问题或加工关键词。

This dated index lists official metadata and original review prompts. Use the edition required by the contract and check the live record before release. A handbook entry identifies a book or volume. No licensed tables, full standards or textbook chapters are redistributed.

## 从图上的疑问查到依据

| 图上遇到的情况 | 先查什么 | 对应的复核方法 |
|---|---|---|
| 局部放大占满纸面，剖视仍缺一条孔底线 | [图纸布置](#图纸布置)、[视图与剖切](#视图与剖切) | [比较带标注的视图包络与保留体投影](https://github.com/TKSBG/DimSift/blob/main/docs/view-planning.md) |
| 一条引线碰到轮廓，却指向了相邻面 | [几何公差](#几何公差)、[表面结构](#表面结构) | [找出符号的实际目标面](../docs/surface-review.md) |
| 两个支承面单独检查合格，装配仍有问题 | [尺寸与配合](#尺寸与配合)、[测量与验收](#测量与验收) | [独立与共同公差带计算](../docs/tolerance-walkthrough.md) |
| 槽宽齐全，却没有定位和复测依据 | [工艺规划](#工艺规划)、[工艺与检验手册](#工艺与检验手册) | [从槽两壁的坐标追到首件记录](../docs/process.md) |

[网页按关键词筛选](https://tksbg.github.io/GB-Mechanical-Skills/) · [复现六个审图实验](https://tksbg.github.io/GB-Mechanical-Skills/lab.html)

## 怎么查

- **从特征查**　槽宽已知但位置不明确时，先查尺寸注法，再核对定位基准、加工坐标与测量方法。把槽宽和槽位置分行登记。
- **从交付物查**　工艺卡先找工艺规程与文件完整性，装夹图另查定位与夹紧符号，首检卡再关联具体的测量方法。
- **从手册查**　先按书名、主编和版次找到对应分卷。需要数值时回到合法取得的原书，记下表号、适用范围、单位和引用版本。
- **从版本查**　先确认合同和图样指定版本，再按计划签发、加工和验收日期核对实施日、替代关系、修改单及公告。年份更近的文件可能尚未实施。新旧标准的主题相似不能单独证明替代关系。

## 容易混淆的版本

- **表面粗糙度**　[GB/T 131-1993](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=FD99B0E982857E1371A9385F333AA40E) 已废止。[GB/T 131-2006](https://std.samr.gov.cn/gb/search/gbDetailed?id=d4TgI8ZvHQA%3D&mode=p) 在核对日仍现行。[GB/T 48124.1-2026](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=9AB9864FDEDE55FF447B49E3BFD87FE2) 及同系列第 2、3 部分公布的实施日为 2027 年 1 月 1 日。跨年交付须重新确认适用体系。
- **铸件加工余量**　[GB/T 6414-2017](https://std.samr.gov.cn/gb/search/gbDetailed?id=71F772D829B3D3A7E05397BE0A0AB82A) 已废止。核对现行 [GB/T 42124.3-2025](https://std.samr.gov.cn/gb/search/gbDetailed?id=36DE96AA3EC2CD71E06397BE0A0A23D9) 和适用的修改公告，再确定毛坯公差与加工余量。
- **工艺图符号**　已废止的 JB/T 9170-1998 仅留作历史追溯。流程图、定位夹紧和工艺方法分别检索 24742、24740 和 12393。

## 分题浏览

[三维产品定义](#三维产品定义) · [图纸布置](#图纸布置) · [视图与剖切](#视图与剖切) · [尺寸与配合](#尺寸与配合) · [几何公差](#几何公差) · [表面结构](#表面结构) · [孔槽与连接](#孔槽与连接) · [材料与毛坯](#材料与毛坯) · [热处理与试验](#热处理与试验) · [工艺规划](#工艺规划) · [加工与设备](#加工与设备) · [清洗与防护](#清洗与防护) · [测量与验收](#测量与验收) · [设计手册](#设计手册) · [工艺与检验手册](#工艺与检验手册)

## 三维产品定义

| 官方记录 | 标准名称 | 核对日状态与实施日期 | 查用建议 |
|---|---|---|---|
| [GB/T 24734.1-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=F7DD65D1160CA952DC31BC1D7409BF64) | 技术产品文件 数字化产品定义数据通则 第1部分：术语和定义 | 现行 · 2010-09-01 | 统一模型、注释和数据集的术语，区分几何信息与设计语义。 |
| [GB/T 24734.2-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=7011C55CE8D6E79C72798B4D0249F61D) | 技术产品文件 数字化产品定义数据通则 第2部分：数据集识别与控制 | 现行 · 2010-09-01 | 关联模型、工程图和工艺卡的版次与来源标识。 |
| [GB/T 24734.3-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=324401089FB7865666CA6A9E5A09F791) | 技术产品文件 数字化产品定义数据通则 第3部分：数据集要求 | 现行 · 2010-09-01 | 清点模型、关联注释及配套文件，检查交换后有无遗漏。 |
| [GB/T 24734.4-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=AEB6DFE43AE3F85ADBEEBEE086BDC5E6) | 技术产品文件 数字化产品定义数据通则 第4部分：设计模型要求 | 现行 · 2010-09-01 | 检查模型单位、坐标方向和实体范围，核对用于投影的设计模型。 |
| [GB/T 24734.5-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=72D62A2DDF999CCFC7F8CD8766800E67) | 技术产品文件 数字化产品定义数据通则 第5部分：产品定义数据通用要求 | 现行 · 2010-09-01 | 明确模型与图样各自承载的要求，记录冲突时的裁决依据。 |
| [GB/T 24734.6-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=59943EE804A1FAE479D062C036CD2D56) | 技术产品文件 数字化产品定义数据通则 第6部分：几何建模特征规范 | 现行 · 2010-09-01 | 核查模型特征与目标制造几何的对应关系。 |
| [GB/T 24734.7-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=D7ED6D8B1F3C615908A154763637B63D) | 技术产品文件 数字化产品定义数据通则 第7部分：注释要求 | 现行 · 2010-09-01 | 读取模型注释及其关联对象，检查派生二维视图中的遗漏。 |
| [GB/T 24734.8-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=71792BA307EC0D7BA25AACF9B1AC3115) | 技术产品文件 数字化产品定义数据通则 第8部分：模型数值与尺寸要求 | 现行 · 2010-09-01 | 对照模型测量值与图样名义值，区分显示舍入和真实几何差异。 |
| [GB/T 24734.9-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=0E0B388C350539BBF91F2C85B185C100) | 技术产品文件 数字化产品定义数据通则 第9部分：基准的应用 | 现行 · 2010-09-01 | 核实模型基准与二维符号是否指向同一要素。 |
| [GB/T 24734.10-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=8F43F7E008C4AC73822B6871E5C04B60) | 技术产品文件 数字化产品定义数据通则 第10部分：几何公差的应用 | 现行 · 2010-09-01 | 核对三维标注与图样中的被控要素、基准和公差带。 |
| [GB/T 24734.11-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=5D9F3A28845A38A6127442EF35B53F58) | 技术产品文件 数字化产品定义数据通则 第11部分：模型几何细节层级 | 现行 · 2010-09-01 | 识别模型省略的圆角、倒角和螺纹，避免从简化几何推断制造要求。 |

## 图纸布置

| 官方记录 | 标准名称 | 核对日状态与实施日期 | 查用建议 |
|---|---|---|---|
| [GB/T 14689-2008](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=6C3BD0FCD8FFFE7CEC6404FB0180EA96) | 技术制图 图纸幅面和格式 | 现行 · 2009-01-01 | 按纸幅和装订方式留出图框，校对 PDF 的物理尺寸和打印方向。 |
| [GB/T 10609.1-2008](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=0F8577CB9AB82D5819048A87920CABAB) | 技术制图 标题栏 | 现行 · 2009-01-01 | 检查图号、修订、材料和幅面，保持多页与派生工序图的来源可追溯。 |
| [GB/T 14690-1993](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=C111329A862219BCCCAAF32E14FF4CD0) | 技术制图 比例 | 现行 · 1994-07-01 | 从实长和纸面长度核算比例，单独检查每个局部放大图的比例标注。 |
| [GB/T 14691-1993](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=44F8A8E5B9D37004AB8445B42992B1BC) | 技术制图 字体 | 现行 · 1994-07-01 | 核对字符、上下偏差和符号在最终纸幅上的可读性，关注缺字和替代字体。 |
| [GB/T 14692-2008](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=1072044E4F129FBC0423C354C2D6FE51) | 技术制图 投影法 | 现行 · 2009-01-01 | 先确定投影法，再用一个不对称特征检查视图左右、上下和观察方向。 |
| [GB/T 14665-2012](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=70754D508B84180E47F16754F19E13CE) | 机械工程 CAD制图规则 | 现行 · 2012-12-01 | 从机械 CAD 文件追到打印结果，逐层核实线宽、字形及输出可见性。 |
| [GB/T 18229-2000](https://std.samr.gov.cn/gb/search/gbDetailed?id=rnruUegaeHw%3D&mode=p) | CAD工程制图规则 | 现行 · 2001-05-01 | 约定图层、绘图环境与交换格式，重开交换文件核对实际显示。 |
| [GB/T 18686-2002](https://std.samr.gov.cn/gb/search/gbDetailed?id=71F772D7BE73D3A7E05397BE0A0AB82A) | 技术制图 CAD系统用图线的表示 | 现行 · 2002-08-01 | 同一线型在各视口分别试印，检查短中心线与虚线节距。 |

## 视图与剖切

| 官方记录 | 标准名称 | 核对日状态与实施日期 | 查用建议 |
|---|---|---|---|
| [GB/T 17450-1998](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=ED5D794A6EFCD039618233C957C058DB) | 技术制图 图线 | 现行 · 1999-07-01 | 建立通用图线分工，检查不同性质的线重合时能否正确辨识。 |
| [GB/T 4457.4-2002](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=5B789BF5B537CF6F89B5D743DA71D883) | 机械制图 图样画法 图线 | 现行 · 2003-04-01 | 复核轴线、对称线和断裂边界的图线选用，检查打印后线型是否仍可辨。 |
| [GB/T 4457.2-2003](https://std.samr.gov.cn/gb/search/gbDetailed?id=71F772D7C32DD3A7E05397BE0A0AB82A) | 技术制图 图样画法 指引线和基准线的基本规定 | 现行 · 2003-12-01 | 沿箭头逆向追查标注所指的要素，判断转折处是否可能误读到邻面。 |
| [GB/T 17451-1998](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=67A24B951CEF91989FE8DB3D95283155) | 技术制图 图样画法 视图 | 现行 · 1999-07-01 | 比较基本视图和补充视图，优先保留能独立说明特征的视图。 |
| [GB/T 4458.1-2002](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=1B3AE836354647D640A592D775EDB683) | 机械制图 图样画法 视图 | 现行 · 2003-04-01 | 定位放大图的取区、代号和对应比例，检查母图与详图指向同一结构。 |
| [GB/T 17452-1998](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=06E5A0FCC09804941A558A9757815E14) | 技术制图 图样画法 剖视图和断面图 | 现行 · 1999-07-01 | 核对母图剖切位置、投射方向和代号，确认剖视和断面表达的范围。 |
| [GB/T 4458.6-2002](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=98FC4489987C8309C89CC2816AFFCE9C) | 机械制图 图样画法 剖视图和断面图 | 现行 · 2003-04-01 | 对照实际切平面检查孔腔、切后可见棱边及剖切转折，核实省略标记的条件。 |
| [GB/T 17453-2005](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=53CBA855629E05F0ACF4FF2C67184521) | 技术制图 图样画法 剖面区域的表示法 | 现行 · 2005-12-01 | 界定被切材料区域，检查空腔留白及剖面线对文字的影响。 |
| [GB/T 4457.5-2013](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=7E48457ABE06799AEBFB9E7C8651BF63) | 机械制图 剖面区域的表示法 | 现行 · 2014-10-01 | 区分同一零件的多块剖面和相邻零件剖面，复核狭小区域的可读性。 |
| [GB/T 16675.1-2012](https://std.samr.gov.cn/gb/search/gbDetailed?id=71F772D7E333D3A7E05397BE0A0AB82A) | 技术制图 简化表示法 第1部分：图样画法 | 现行 · 2012-12-01 | 简画前列出被隐藏的信息，确认数量、分布、方向仍能唯一恢复。 |

## 尺寸与配合

| 官方记录 | 标准名称 | 核对日状态与实施日期 | 查用建议 |
|---|---|---|---|
| [GB/T 4458.4-2003](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=08588A5F3FE19F16B9EE8D5D87E064D5) | 机械制图 尺寸注法 | 现行 · 2003-12-01 | 逐项追踪特征大小和定位依据，特别检查槽两侧、台阶、孔深及圆角的尺寸归属。 |
| [GB/T 4458.5-2003](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=B3D186FBD9E19A097724C5BB61AB2C4C) | 机械制图 尺寸公差与配合注法 | 现行 · 2003-12-01 | 对照孔轴代号和偏差值，检查标注相对于尺寸线的读向及公称尺寸的一致性。 |
| [GB/T 16675.2-2012](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=B417261FEA72D7DFA7511F436BCC5344) | 技术制图 简化表示法 第2部分：尺寸注法 | 现行 · 2012-12-01 | 简写孔组或重复特征时，检查数量、起始位置和分布范围能否唯一确定。 |
| [GB/T 1800.1-2020](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=B2EA3A6454B903DCF466A0CE16F2ED26) | 产品几何技术规范（GPS） 线性尺寸公差ISO代号体系 第1部分：公差、偏差和配合的基础 | 现行 · 2020-11-01 | 由装配功能判断配合类型，分别计算最小和最大间隙，保留极值组合。 |
| [GB/T 1800.2-2020](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=8450464EA932756AE6C10593E68AA1AF) | 产品几何技术规范（GPS） 线性尺寸公差ISO代号体系 第2部分：标准公差带代号和孔、轴的极限偏差表 | 现行 · 2020-11-01 | 按基本尺寸分段查孔和轴的偏差，核实边界归属及微米到毫米的换算。 |
| [GB/T 1803-2003](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=8688E04E05F9BD4C307C3F42E165DC95) | 极限与配合 尺寸至18 mm孔、轴公差带 | 现行 · 2003-11-01 | 对小尺寸孔轴先核实适用直径范围，再对照推荐公差带及配套件。 |
| [GB/T 1804-2000](https://std.samr.gov.cn/gb/search/gbDetailed?id=71F772D783B2D3A7E05397BE0A0AB82A) | 一般公差 未注公差的线性和角度尺寸的公差 | 现行 · 2000-12-01 | 区分单独标注与未注公差，核实图样是否给出适用等级和排除项。 |
| [GB/T 38762.1-2020](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=117A85CE67B39598A602E0737521A157) | 产品几何技术规范（GPS） 尺寸公差 第1部分：线性尺寸 | 现行 · 2020-11-01 | 先明确两相对面或圆柱的尺寸定义，再选择与该定义匹配的测量方法。 |
| [GB/T 38762.2-2020](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=5F9CB98FE9113DE3ECC38E4707A8B798) | 产品几何技术规范（GPS） 尺寸公差 第2部分：除线性、角度尺寸外的尺寸 | 现行 · 2020-11-01 | 识别线性和角度尺寸以外的尺寸特性，明确评价范围与几何定义。 |
| [GB/T 38762.3-2020](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=3660570844ABB0B6F815D62DC84BE0AC) | 产品几何技术规范（GPS） 尺寸公差 第3部分：角度尺寸 | 现行 · 2020-11-01 | 区分角度大小与相对方向约束，说明构成角度的两个要素。 |

## 几何公差

| 官方记录 | 标准名称 | 核对日状态与实施日期 | 查用建议 |
|---|---|---|---|
| [GB/T 4249-2018](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=8D7C03CEEAEFD814F076237539C36BBE) | 产品几何技术规范（GPS） 基础 概念、原则和规则 | 现行 · 2019-04-01 | 列明图样调用的通用规则，识别各个要求之间是否另有明确关联。 |
| [GB/T 1182-2018](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=C87A687A21B36E2F2D3A09BDF03DCA01) | 产品几何技术规范（GPS） 几何公差 形状、方向、位置和跳动公差标注 | 现行 · 2019-04-01 | 沿公差框格的引线核查被控要素，区分轴线与表面，再核对公差带形状和基准次序。 |
| [GB/T 1184-1996](https://std.samr.gov.cn/gb/search/gbDetailed?id=71F772D79A9FD3A7E05397BE0A0AB82A) | 形状和位置公差 未注公差值 | 现行 · 1997-07-01 | 旧图指定该体系时核对等级、受控项目和例外，避免与其他一般规范重复覆盖。 |
| [GB/T 45683-2025](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=110972F9CD4731502E904D0BC60B49A1) | 产品几何技术规范（GPS） 几何公差 一般几何规范和一般尺寸规范 | 现行 · 2025-09-01 | 为未单独标注的要素列适用清单，检查通用要求、例外和检验方法是否一致。 |
| [GB/T 17851-2022](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=973BAB43EA924E8FCBA2982B9DE5BCE4) | 产品几何技术规范（GPS） 几何公差 基准和基准体系 | 现行 · 2023-04-01 | 从实际接触要素建立基准，逐级记录已限制的自由度和剩余运动。 |
| [GB/T 17852-2018](https://std.samr.gov.cn/gb/search/gbDetailed?id=ZepZzSVznPY%3D&mode=p) | 产品几何技术规范（GPS） 几何公差 轮廓度公差标注 | 现行 · 2019-04-01 | 核对轮廓控制的理论几何、受控区段、截取方向及所选基准。 |
| [GB/T 13319-2020](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=D4EF86D4334B8AB21F7E76EC86C84759) | 产品几何技术规范（GPS） 几何公差 成组（要素）与组合几何规范 | 现行 · 2020-11-01 | 判断孔组需共同满足的相对位置与各孔独立要求，避免漏掉组间约束。 |
| [GB/T 16671-2018](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=A349C853439A0C123FBE1FDA73B12753) | 产品几何技术规范（GPS） 几何公差 最大实体要求（MMR）、最小实体要求（LMR）和可逆要求（RPR） | 现行 · 2019-04-01 | 区分被测要素与基准上的修饰符，结合实际尺寸和作用边界核算可用公差。 |
| [GB/T 39645-2020](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=683FCF1C4A0C608E391CDD52C7614AC1) | 技术制图 几何公差符号的比例和尺寸 | 现行 · 2021-04-01 | 检查几何公差符号、框格和字高比例，复核缩放出图后的可读性。 |
| [GB/T 16892-2022](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=CC015522D5FBF6359A49B9499DD157EE) | 产品几何技术规范（GPS） 尺寸和公差标注 非刚性零件 | 现行 · 2022-10-12 | 明确测量时的支承与约束，分别记录松夹前后的几何变化。 |
| [GB/T 24630.1-2024](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=C81DEFE01D4331E42841D9B0B8490768) | 产品几何技术规范（GPS） 平面度 第1部分：词汇和参数 | 现行 · 2024-09-29 | 先明确平面度所指参数，核实检验报告中误差值的几何含义。 |
| [GB/T 24630.2-2024](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=5AAE3FCF008BA66A5E8878430BBF1B8E) | 产品几何技术规范（GPS） 平面度 第2部分：规范操作集 | 现行 · 2024-09-29 | 核实提取、滤波和拟合选择，检查不同评定设置造成的结果差异。 |

## 表面结构

| 官方记录 | 标准名称 | 核对日状态与实施日期 | 查用建议 |
|---|---|---|---|
| [GB/T 131-2006](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=E83E2264601B94071763C2D0537B927A) | 产品几何技术规范（GPS） 技术产品文件中表面结构的表示法 | 现行 · 2007-02-01 | 区分多数表面与例外标注，检查参数名、数值位置和纹理方向。跨版交付时复核约定体系。 |
| [GB/T 131-1993](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=FD99B0E982857E1371A9385F333AA40E) | 机械制图 表面粗糙度符号、代号及其注法 | 废止 · 1994-07-01 | 保留作旧图追溯。核查旧符号含义，再按批准的版本更新，避免只替换标准号。 |
| [GB/T 1031-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=66E973C5E04B389708207C2F28DE6A1F) | 产品几何技术规范（GPS） 表面结构 轮廓法 表面粗糙度参数及其数值 | 现行 · 2009-11-01 | 按功能与加工能力选定参数和目标值，记录选择理由和检测条件。 |
| [GB/T 3505-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=3D3294FA33B6CD5330E49AB4466071A6) | 产品几何技术规范（GPS） 表面结构 轮廓法 术语、定义及表面结构参数 | 现行 · 2009-11-01 | 辨别不同轮廓参数的定义，校验图纸参数与仪器输出是否一致。 |
| [GB/T 10610-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=EAEE8D7BF5C16AE80A088D2C4981076E) | 产品几何技术规范（GPS） 表面结构 轮廓法 评定表面结构的规则和方法 | 现行 · 2009-11-01 | 确认测量方向、有效行程和评价条件，面宽不足时先明确替代方法。 |
| [GB/T 6062-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=FC3A63C07B9DF2BE03CFFB5986AB4EE0) | 产品几何技术规范（GPS） 表面结构 轮廓法 接触(触针)式仪器的标称特性 | 现行 · 2009-11-01 | 核查触针参数及仪器适用性，确认能否进入小孔、短面和窄槽。 |
| [GB/T 33523.1-2020](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=CAF833495A8234656ED5530F74AEA5FB) | 产品几何技术规范（GPS） 表面结构 区域法 第1部分：表面结构的表示法 | 现行 · 2021-07-01 | 识别区域表面要求及其表示方法，避免把区域参数直接换成线轮廓参数。 |
| [GB/T 15757-2002](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=4C1B80697DC0CFA27CF0EFA5862DDE32) | 产品几何量技术规范(GPS) 表面缺陷 术语、定义及参数 | 现行 · 2003-01-01 | 按缺陷种类和范围建记录，单独约定接收界限，以免粗糙度检查掩盖损伤。 |
| [GB/T 48124.1-2026](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=9AB9864FDEDE55FF447B49E3BFD87FE2) | 产品几何技术规范（GPS） 表面结构：轮廓法 第1部分：表面结构的表示法 | 即将实施 · 2027-01-01 | 换版时逐项核实轮廓法标注和默认条件，确认合同发生效力的日期。 |
| [GB/T 48124.2-2026](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=97653AAE698981132D65FABFCDAC9D06) | 产品几何技术规范（GPS） 表面结构：轮廓法 第2部分：术语、定义及表面结构参数 | 即将实施 · 2027-01-01 | 换版前核对轮廓参数的定义与仪器支持，识别新旧报告中的同名参数。 |
| [GB/T 48124.3-2026](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=46B102BF929D27DCB6F0BDACB521B74E) | 产品几何技术规范（GPS） 表面结构：轮廓法 第3部分：规范操作集 | 即将实施 · 2027-01-01 | 比较新旧评定流程，记录滤波、取样和默认操作对验收的影响。 |
| [GB/T 24637.1-2020](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=5CDA4E844C037B81C6CB8D320EF438F1) | 产品几何技术规范（GPS） 通用概念 第1部分：几何规范和检验的模型 | 现行 · 2020-11-01 | 明确理论几何、实际表面和提取要素之间的对应关系。 |
| [GB/T 24637.2-2020](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=610CB7D822BC2744F35B4AD4F478C295) | 产品几何技术规范（GPS） 通用概念 第2部分：基本原则、规范、操作集和不确定度 | 现行 · 2020-11-01 | 比对规范操作与实际检测操作，记录两者差异。 |

## 孔槽与连接

| 官方记录 | 标准名称 | 核对日状态与实施日期 | 查用建议 |
|---|---|---|---|
| [GB/T 3-1997](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=007F25E9058BABD32B772AE20CC707C5) | 普通螺纹收尾、肩距、退刀槽和倒角 | 现行 · 1998-01-01 | 核算完整螺纹长度，逐项检查刀具收尾、肩距和装配空间。 |
| [GB/T 192-2025](https://std.samr.gov.cn/gb/search/gbDetailed?id=36DE96AA3F72CD71E06397BE0A0A23D9) | 普通螺纹 牙型 | 现行 · 2025-12-01 | 核实普通螺纹牙型与配套对象。 |
| [GB/T 193-2003](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=2C17754B6D36AC9F46877E92221A3166) | 普通螺纹 直径与螺距系列 | 现行 · 2004-01-01 | 确认直径和螺距组合可配套，细牙螺距须明确。 |
| [GB/T 196-2025](https://std.samr.gov.cn/gb/search/gbDetailed?id=31DA5F377C388F08E06397BE0A0A4CFB) | 普通螺纹 基本尺寸 | 现行 · 2025-10-01 | 查询螺纹基本尺寸，区分公称尺寸与底孔加工尺寸。 |
| [GB/T 197-2018](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=4B9C1010476FF8385A59AD3076EC3A68) | 普通螺纹 公差 | 现行 · 2018-10-01 | 按旋合要求核查内外螺纹的公差带和旋合长度。 |
| [GB/T 3934-2025](https://std.samr.gov.cn/gb/search/gbDetailed?id=42BA7D06A2B8E936E06397BE0A0ACDC9) | 普通螺纹量规技术条件 | 现行 · 2026-05-01 | 确认量规与螺纹规格、公差带和检验对象匹配。 |
| [GB/T 4459.1-1995](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=026B5C6659F37FBE052E85E8C4C9D83E) | 机械制图 螺纹及螺纹紧固件表示法 | 现行 · 1996-07-01 | 核查内外螺纹画法，区分有效螺纹长度、钻深和钻尖。 |
| [GB/T 5277-1985](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=7C6B6039F8E5FB5FD8F318E06BAFB0B5) | 紧固件 螺栓和螺钉通孔 | 现行 · 1986-06-01 | 根据螺栓规格和装配间隙选择通孔，另核孔群定位。 |
| [GB/T 5782-2025](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=5606A1174F2C9E19408EB30FB323B25E) | 紧固件 六角头螺栓 | 现行 · 2026-02-01 | 选用六角头螺栓时核实规格、连接厚度和扳手空间。 |
| [GB/T 1568-2008](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=0591CB151044684D00F6D500488E0D6D) | 键 技术条件 | 现行 · 2009-05-01 | 核实键的技术条件，另查轴槽和毂槽配合。 |
| [GB/T 1569-2005](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=963497897B758EE475D53C269FF9B038) | 圆柱形轴伸 | 现行 · 2005-12-01 | 核对轴伸尺寸与外部连接件的安装界面。 |
| [GB/T 158-1996](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=9EFA4991C4E64D03DE0D6173C8F8AD98) | 机床工作台 T形槽和相应螺栓 | 现行 · 1997-02-01 | 检查工作台槽形、螺栓头和压板配套性。 |
| [GB/T 6403.2-2008](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=7BE92BF7E20C0416708030BE1518108B) | 润滑槽 | 现行 · 2009-05-01 | 检查润滑槽形状、进油方向及出口连续性。 |
| [GB/T 6403.3-2008](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=48121026A35833C256B13AA8939CDD15) | 滚花 | 现行 · 2009-05-01 | 明确滚花范围、纹形和成形后外径要求。 |
| [GB/T 6403.4-2008](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=997B7465B0D3FB9FA5365C1E86BFC521) | 零件倒圆与倒角 | 现行 · 2009-05-01 | 区分功能圆角和普通倒角，检查相邻件避让及刀尖可达性。 |
| [GB/T 6403.5-2008](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=F4BA79FCD2F52A313B409787962E365F) | 砂轮越程槽 | 现行 · 2009-05-01 | 检验砂轮靠近轴肩时的越程空间及槽底剩余强度。 |
| [GB/T 19096-2003](https://std.samr.gov.cn/gb/search/gbDetailed?id=8Yamnmhw4%2Bs%3D&mode=p) | 技术制图 图样画法 未定义形状边的术语和注法 | 现行 · 2003-12-01 | 界定边缘材料增减范围，避免把去毛刺扩大成指定倒角。 |

## 材料与毛坯

| 官方记录 | 标准名称 | 核对日状态与实施日期 | 查用建议 |
|---|---|---|---|
| [GB/T 699-2015](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=9F80F33DB9597FB0C628094B1525042F) | 优质碳素结构钢 | 现行 · 2016-11-01 | 核实牌号、规格和交货条件，分开记录来料与成品要求。 |
| [GB/T 3077-2015](https://std.samr.gov.cn/gb/search/gbDetailed?id=LWoKmnMVfLA%3D&mode=p) | 合金结构钢 | 现行 · 2016-11-01 | 核实合金钢材的适用规格和供货状态，分别记录试样和零件指标。 |
| [GB/T 11251-2025](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=027B14160F67C488AEFCCACDFB654232) | 合金结构钢钢板和钢带 | 现行 · 2026-05-01 | 对照材质证明确认钢板的牌号、厚度及交货状态。 |
| [GB/T 709-2019](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=089C7EC46B1D7E8883F70C03595AB65D) | 热轧钢板和钢带的尺寸、外形、重量及允许偏差 | 现行 · 2020-02-01 | 按来料极限尺寸估算各加工面的最小余量。 |
| [GB/T 1220-2007](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=7C88197FD1C028E60E96B808D5D83FAC) | 不锈钢棒 | 现行 · 2007-12-01 | 查不锈钢棒材供货和检验条件。 |
| [GB/T 3280-2015](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=D70887EA9D2E0DEDA308A4177EE4B81C) | 不锈钢冷轧钢板和钢带 | 现行 · 2016-06-01 | 核对板材厚度、表面状态和采购条件。 |
| [GB/T 3190-2020](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=0E66ACED31283E3F3D7C0638D9BBC407) | 变形铝及铝合金化学成分 | 现行 · 2021-02-01 | 核查变形铝合金化学成分，另按产品形式核对性能。 |
| [GB/T 3880.2-2024](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=C8F4FC40AD8234BD4A230560E9780142) | 一般工业用铝及铝合金板、带材 第2部分：力学性能 | 现行 · 2024-11-01 | 结合板厚与热处理状态确认需要验证的性能。 |
| [GB/T 42124.3-2025](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=751A28CF58CFE964324E6495A22A93FA) | 产品几何技术规范（GPS） 模制件的尺寸和几何公差 第3部分：铸件尺寸公差、几何公差与机械加工余量 | 现行 · 2025-12-01 | 按铸造方法和毛坯形状核定尺寸、几何公差与余量，检查修改单状态。 |
| [GB/T 6414-2017](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=5056A69D6D8EB3C89D692C5D32C3334B) | 铸件 尺寸公差、几何公差与机械加工余量 | 废止 · 2017-12-29 | 仅作历史追溯。新任务核查 GB/T 42124.3-2025。 |
| [GB/T 12362-2016](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=21DA10C89BA268AC118A824F82B06FD5) | 钢质模锻件 公差及机械加工余量 | 现行 · 2017-07-01 | 核实钢质模锻毛坯的适用等级、尺寸公差和各面加工余量。 |
| [GB/T 2970-2016](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=28491C745D56C9C1ADFEB96A6739E745) | 厚钢板超声检测方法 | 现行 · 2016-09-01 | 查验厚钢板超声检测范围、等级及检测记录，关注换版时间。 |
| [GB/T 2970-2026](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=44C04018C3C0E40BE28E19DA0510F24B) | 厚钢板超声检测方法 | 即将实施 · 2027-02-01 | 核对新版实施日和合同指定版本，再调整来料检验依据。 |

## 热处理与试验

| 官方记录 | 标准名称 | 核对日状态与实施日期 | 查用建议 |
|---|---|---|---|
| [GB/T 16923-2008](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=E1CD2D8504FD9EBDED99D1E0F6C1610C) | 钢件的正火与退火 | 现行 · 2009-01-01 | 复核钢材状态、热处理顺序和处理后的检验要求。 |
| [GB/T 16923-2026](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=DEBDA9D1D5C97FED2E1D3BAFC5DDB011) | 钢件的正火与退火 | 即将实施 · 2027-02-01 | 跨年交货时核查新版生效日及旧工艺文件的变更。 |
| [GB/T 16924-2008](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=3365D24A75FFB1D4C403E49878F38E64) | 钢件的淬火与回火 | 现行 · 2009-01-01 | 明确处理前后状态、变形控制及后续精加工余量。 |
| [GB/T 32541-2016](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=F23F12F3929D3D1EBA88D8E2C18B2297) | 热处理质量控制体系 | 现行 · 2016-09-01 | 建立炉批追溯和过程记录，关联试样与工件。 |
| [GB/T 34895-2017](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=A9DBD76C27CA5E383659EAE329B41D29) | 热处理金相检验通则 | 现行 · 2018-05-01 | 确认取样位置、观察区域与组织判定依据。 |
| [GB/T 2975-2018](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=2687DA56E2AC937347FC99A8AA067CBA) | 钢及钢产品 力学性能试验取样位置及试样制备 | 现行 · 2019-02-01 | 核实试样取向及代表性，记录制备条件。 |
| [GB/T 228.1-2021](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=199802936CD7F87F7E148344384BD6EE) | 金属材料 拉伸试验 第1部分:室温试验方法 | 现行 · 2022-07-01 | 审查室温拉伸报告及试样信息。 |
| [GB/T 230.1-2018](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=2A13F096746F6831F3B07F9021F03233) | 金属材料 洛氏硬度试验 第1部分: 试验方法 | 现行 · 2018-12-01 | 核查标尺、测区和厚度能否满足试验条件。 |
| [GB/T 231.1-2018](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=7DAB268C1B1B5265C36A2F1D1330E87D) | 金属材料 布氏硬度试验 第1部分: 试验方法 | 现行 · 2019-02-01 | 核对球径、载荷与压痕位置，标明试验条件。 |
| [GB/T 16672-1996](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=AD2C0F2E8E9A8E3D6499AA48C3B0D5DF) | 焊缝 工作位置 倾角和转角的定义 | 现行 · 1997-07-01 | 审查焊缝工作位置所依据的角度定义。 |
| [GB/T 16672-2026](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=0D63938E90B6115F166A4C831737A211) | 焊接及相关工艺 焊接位置 | 即将实施 · 2027-04-01 | 更新工艺卡前核查新版的实施日及焊接位置定义。 |

## 工艺规划

| 官方记录 | 标准名称 | 核对日状态与实施日期 | 查用建议 |
|---|---|---|---|
| [GB/T 4863-2008](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=2E3A0DEBA3FC791DACFBB70AEFDD32D8) | 机械制造工艺基本术语 | 现行 · 2009-02-01 | 统一工序卡与现场文件中的工步、定位和工位用语。 |
| [GB/T 24737.1-2012](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=177B2858731AD511F977D288200943CA) | 工艺管理导则 第1部分：总则 | 现行 · 2012-12-01 | 界定各阶段输入、输出及评审责任。 |
| [GB/T 24737.2-2012](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=2E51320A4BD311F01E95797C12D14D65) | 工艺管理导则 第2部分：产品工艺工作程序 | 现行 · 2012-12-01 | 安排设计移交、工艺准备和试制验证的顺序。 |
| [GB/T 24737.3-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=2D6A8EC0F807CD6C3171EB7CC39FEF79) | 工艺管理导则 第3部分：产品结构工艺性审查 | 现行 · 2010-09-01 | 检查退刀、装夹、测量和毛坯条件，形成结构改进清单。 |
| [GB/T 24737.4-2012](https://std.samr.gov.cn/gb/search/gbDetailed?id=71F772D800E5D3A7E05397BE0A0AB82A) | 工艺管理导则 第4部分：工艺方案设计 | 现行 · 2012-12-01 | 比较可选加工路线、资源需求和质量风险。 |
| [GB/T 24737.5-2009](https://std.samr.gov.cn/gb/search/gbDetailed?id=cBxAYg0KmtA%3D&mode=p) | 工艺管理导则 第5部分：工艺规程设计 | 现行 · 2010-09-01 | 把工艺路线展开到装夹、工步、工序要求和检验记录。 |
| [GB/T 24737.6-2012](https://std.samr.gov.cn/gb/search/gbDetailed?id=71F772D7F4C2D3A7E05397BE0A0AB82A) | 工艺管理导则 第6部分：工艺优化与工艺评审 | 现行 · 2012-12-01 | 对照试制结果复核工艺变更及连带影响。 |
| [GB/T 24737.7-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=E93A04BD07115EF2060D74A5D5451562) | 工艺管理导则 第7部分：工艺定额编制 | 现行 · 2010-09-01 | 记录工时、材料等定额的依据和适用批量。 |
| [GB/T 24737.8-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=86062B5C1FA335C289F22C211AB8CEC7) | 工艺管理导则 第8部分：工艺验证 | 现行 · 2010-09-01 | 列出试制条件、样件、待验证项目和问题关闭证据。 |
| [GB/T 24737.9-2012](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=905F486CAB7E0E1E7DED70D871FAE79E) | 工艺管理导则 第9部分：生产现场工艺管理 | 现行 · 2012-12-01 | 核对现场使用的工艺版本、转序记录和偏差处理。 |
| [GB/T 24738-2009](https://std.samr.gov.cn/gb/search/gbDetailed?id=71F772D7D448D3A7E05397BE0A0AB82A) | 机械制造工艺文件完整性 | 现行 · 2010-09-01 | 对照交付清单检查图样、工艺卡和检验文件是否齐全。 |
| [JB/T 9165.1-1998](https://std.samr.gov.cn/hb/search/stdHBDetailed?id=8B1827F1DD15BB19E05397BE0A0AB44A) | 工艺文件完整性 | 现行 · 1998-12-01 | 核实行业约定下各类工艺资料的配套关系。 |
| [JB/T 9165.2-1998](https://std.samr.gov.cn/hb/search/stdHBDetailed?id=8B1827F176E3BB19E05397BE0A0AB44A) | 工艺规程 格式 | 现行 · 1998-12-01 | 按适用卡片格式组织工序、设备、工装和质量要求。 |
| [GB/T 24740-2009](https://std.samr.gov.cn/gb/search/gbDetailed?id=71F772D7D2C4D3A7E05397BE0A0AB82A) | 技术产品文件 机械加工定位、夹紧符号表示法 | 现行 · 2010-09-01 | 在工序图对应实物接触处复核定位与夹紧符号。 |
| [JB/T 5061-2006](https://std.samr.gov.cn/hb/search/stdHBDetailed?id=8B1827F1EA68BB19E05397BE0A0AB44A) | 机械加工定位、夹紧符号 | 现行 · 2006-10-01 | 查用行业定位夹紧图例，协调项目指定的符号体系。 |
| [GB/T 24742-2009](https://std.samr.gov.cn/gb/search/gbDetailed?id=71F772D7D0E4D3A7E05397BE0A0AB82A) | 技术产品文件 工艺流程图表用图形符号的表示法 | 现行 · 2010-09-01 | 明确加工、搬运、检验及其他环节在流程图中的关系。 |
| [JB/T 9170-1998](https://std.samr.gov.cn/hb/search/stdHBDetailed?id=8B1827F1A0C1BB19E05397BE0A0AB44A) | 工艺流程图表用图形符号 | 废止 · 1998-12-01 | 仅识别历史图例。另查 GB/T 24742-2009 的适用范围。 |
| [JB/T 12393-2015](https://std.samr.gov.cn/hb/search/stdHBDetailed?id=8B1827F23CF0BB19E05397BE0A0AB44A) | 机械加工工艺方法图形符号 | 现行 · 2016-03-01 | 选择工艺方法符号时与定位、夹紧符号分开核查。 |
| [GB/T 24736.1-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=4DC47D3BA6CC6F1422A4025C4A5CEED3) | 工艺装备设计管理导则 第1部分：术语 | 现行 · 2010-09-01 | 统一刀具、夹具和辅助装备的名称。 |
| [GB/T 24736.2-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=047FA0443231DFB7460FC7FF6B5552E7) | 工艺装备设计管理导则 第2部分：工艺装备设计选择规则 | 现行 · 2010-09-01 | 比较已有工装和专用工装的定位精度、空间与批量适应性。 |

## 加工与设备

| 官方记录 | 标准名称 | 核对日状态与实施日期 | 查用建议 |
|---|---|---|---|
| [GB/T 19660-2005](https://std.samr.gov.cn/gb/search/gbDetailed?id=zdwfA9hLvU8%3D&mode=p) | 工业自动化系统与集成 机床数值控制 坐标系和运动命名 | 现行 · 2005-06-01 | 记录机床正方向与装夹原点，独立复核图纸坐标转换。 |
| [JB/T 8828-2025](https://std.samr.gov.cn/hb/search/stdHBDetailed?id=4F67245D1CACB8C2E06397BE0A0A909B) | 切削加工件 通用技术要求 | 现行 · 2026-07-01 | 核实通用加工要求与零件专用条款的覆盖范围。 |
| [GB/T 25376-2010](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=1990149958ED9961F1D5039CE19F3C1C) | 金属切削机床 机械加工件通用技术条件 | 现行 · 2011-03-01 | 仅对适用的金属切削机床机械加工件核查技术条件。 |
| [GB/T 37400.9-2019](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=73950FF5B72E2D4395DB4AD797F6E1CD) | 重型机械通用技术条件 第9部分：切削加工件 | 现行 · 2019-10-01 | 核查重型机械切削加工件的适用条件与验收约定。 |
| [GB/T 37400.1-2019](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=423D1B07F3FEBAB9AC9C32E4291B96FF) | 重型机械通用技术条件 第1部分：产品检验 | 现行 · 2020-03-01 | 对照产品范围组织检验与记录，核实合同限定。 |
| [GB/T 19361-2021](https://std.samr.gov.cn/gb/search/gbDetailed?id=CE1E6A1DD49B58F6E05397BE0A0A68DF) | 电火花线切割机床（单向走丝型） 精度检验 | 现行 · 2022-05-01 | 对照单向走丝设备的检验记录，另验证实际轮廓精度。 |
| [GB/T 7926-2015](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=D2A64D2A90C13F5096497FF15FEBD416) | 数控往复走丝电火花线切割机床 精度检验 | 现行 · 2016-07-01 | 核查往复走丝设备的精度检验条件。 |
| [JB/T 10082-2025](https://std.samr.gov.cn/hb/search/stdHBDetailed?id=4F67245D1BA1B8C2E06397BE0A0A909B) | 往复走丝电火花线切割机床 技术规范 | 现行 · 2026-07-01 | 评审设备技术条件与拟定加工路线的匹配性。 |
| [GB/T 5291.1-2023](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=F7988EE32B8815DDF198B34670727E5F) | 电火花成形机床 精度检验 第1部分：单立柱机床（十字工作台型和固定工作台型） | 现行 · 2023-10-01 | 先确认机床结构，再核查成形加工的精度依据。 |
| [GB/T 40804-2021](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=973EBFEF884662B05D926AB9D9EEA783) | 金属切削机床加工过程的短期能力评估 | 现行 · 2022-05-01 | 为指定机床和工序设计短期试验，另行评价批产稳定性。 |

## 清洗与防护

| 官方记录 | 标准名称 | 核对日状态与实施日期 | 查用建议 |
|---|---|---|---|
| [GB/T 35759-2017](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=44ABECA848AB02844BA21430083B0E22) | 金属清洗剂 | 现行 · 2018-07-01 | 选用清洗剂时评估材质兼容性与后续表面处理。 |
| [GB/T 21526-2025](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=0B2B53FA7D7247E47F76624A3BBB77FD) | 结构胶粘剂 粘接前金属和塑料表面处理导则 | 现行 · 2026-03-01 | 核实结构胶粘接前的清洁、表面制备与工艺验证。 |
| [GB/T 13992-2010](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=738DA6C85444570441DD898A78DBD121) | 金属粘贴式电阻应变计 | 现行 · 2011-05-01 | 选用金属粘贴式应变计时查产品要求及配套信息。 |
| [GB/T 4879-2016](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=5E9BD3585B7527D147CD55E7601471F0) | 防锈包装 | 现行 · 2016-05-24 | 按储运周期核对包装、防潮及启封要求。 |
| [GB/T 14188-2025](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=E49741F1C8FE62B165DFEB60C2CD49A0) | 气相防锈包装材料选用通则 | 现行 · 2026-01-01 | 选择保护材料并验证与后续清洗、粘接工艺的相容性。 |

## 测量与验收

| 官方记录 | 标准名称 | 核对日状态与实施日期 | 查用建议 |
|---|---|---|---|
| [GB/T 1958-2017](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=7E583F4C34EDA084FBEADF506B26ECDD) | 产品几何技术规范（GPS） 几何公差 检测与验证 | 现行 · 2018-05-01 | 为每项公差指定定位、检测和误差评定方法。 |
| [GB/T 3177-2009](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=837BDE7E17D34AAAC1B82A35277497D6) | 产品几何技术规范（GPS） 光滑工件尺寸的检验 | 现行 · 2009-11-01 | 检查光滑工件的尺寸测量与极限判定方案。 |
| [GB/T 1957-2006](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=19CD017560D9E213D73150AC76C10DE4) | 光滑极限量规 技术条件 | 现行 · 2006-08-01 | 确认光滑量规型式与工件极限尺寸相符。 |
| [GB/T 11337-2004](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=3EB9458F0BBAC9DE0C78CD60776E1D3F) | 平面度误差检测 | 现行 · 2005-07-01 | 核实平面检测覆盖范围、支承方式和数据评定。 |
| [GB/T 18779.1-2022](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=31282F9BD33688E01A8DFF87DF802900) | 产品几何技术规范（GPS） 工件与测量设备的测量检验 第1部分：按规范验证合格或不合格的判定规则 | 现行 · 2022-10-12 | 约定边界结果的判定规则及无法确定时的处理方式。 |
| [GB/T 18779.2-2023](https://std.samr.gov.cn/gb/search/gbDetailed?id=F78920660FA1B223E05397BE0A0AE533) | 产品几何技术规范（GPS） 工件与测量设备的测量检验 第2部分：GPS测量、测量设备校准和产品验证中的测量不确定度评估指南 | 现行 · 2023-10-01 | 追踪测量结果的不确定度来源并保留评估依据。 |
| [GB/T 24634-2026](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=C43ECF1D6435A509D8D50F75BBE0B3ED) | 产品几何技术规范（GPS） 测量设备通用概念和要求 | 现行 · 2026-11-01 | 检查仪器适用范围、计量特性和校准状态。 |
| [GB/T 24635.1-2020](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=2E91EDFE47906A5EDC4313EA5B7B9B6E) | 产品几何技术规范（GPS） 坐标测量机（CMM） 确定测量不确定度的技术 第1部分：概要和计量特性 | 现行 · 2021-07-01 | 核实坐标测量机的计量特性和测量不确定度来源。 |
| [GB/T 34881-2017](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=E03D4C4C6CA5B35A68082C96C30C6F02) | 产品几何技术规范（GPS） 坐标测量机的检测不确定度评估指南 | 现行 · 2018-05-01 | 按实际测量任务复核不确定度评估。 |
| [GB/T 16857.2-2017](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=52427C2EFDC443A3A9605F37ACFCD29A) | 产品几何技术规范（GPS） 坐标测量机的验收检测和复检检测 第2部分: 用于测量线性尺寸的坐标测量机 | 现行 · 2018-05-01 | 检查用于线性尺寸测量的坐标机验收与复检证据。 |
| [GB/T 40742.1-2021](https://std.samr.gov.cn/gb/search/gbDetailed?id=CE1E6A1DD3F258F6E05397BE0A0A68DF) | 产品几何技术规范（GPS） 几何精度的检测与验证 第1部分：基本概念和测量基础 符号、术语、测量条件和程序 | 现行 · 2022-05-01 | 明确检验环境、测量步骤和原始数据记录。 |
| [GB/T 40742.2-2021](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=3E202F55F1EB840B88E2B765CA137E2A) | 产品几何技术规范（GPS） 几何精度的检测与验证 第2部分：形状、方向、位置、跳动和轮廓度特征的检测与验证 | 现行 · 2022-05-01 | 按被测几何特征安排基准模拟、采点和验证。 |
| [GB/T 40742.4-2021](https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=1B91E958C510F2BFAFC978C7B017767B) | 产品几何技术规范（GPS） 几何精度的检测与验证 第4部分：尺寸和几何误差评定、最小区域的判别模式 | 现行 · 2022-05-01 | 检查拟合结果是否符合所需的最小区域判别条件。 |

## 设计手册

化学工业出版社按分卷提供同一页面。若浏览器未跳到具体卷次，请在分卷介绍中查找相应卷号。

| 出版社书目 | 作者或主编 | 主题词 | 查用建议 |
|---|---|---|---|
| [机械设计手册 第七版 第1卷](https://mhbook.cipece.com/Html/detail.html#:~:text=%E7%AC%AC1%E5%8D%B7) | 成大先 | 机械制图、几何公差、选材、工艺性 | 查图样表示、孔轴配合和材料选择，先记录载荷与配合条件，再回查对应标准。 |
| [机械设计手册 第七版 第2卷](https://mhbook.cipece.com/Html/detail.html#:~:text=%E7%AC%AC2%E5%8D%B7) | 成大先 | 轴、轴承、连接、紧固件 | 从轴肩、键及轴承处检查配合、装配空间和拆卸路径。 |
| [机械设计手册 第七版 第3卷](https://mhbook.cipece.com/Html/detail.html#:~:text=%E7%AC%AC3%E5%8D%B7) | 成大先 | 齿轮、弹簧、润滑、密封 | 核查传动与密封接触面，补齐润滑路径和相关配套件要求。 |
| [机械设计手册 第七版 第4卷](https://mhbook.cipece.com/Html/detail.html#:~:text=%E7%AC%AC4%E5%8D%B7) | 成大先 | 带传动、减速器、机架、振动 | 从传动布局追到机架安装位置和检修空间，检查图纸中的接口定义。 |
| [机械设计手册 第七版 第5卷](https://mhbook.cipece.com/Html/detail.html#:~:text=%E7%AC%AC5%E5%8D%B7) | 成大先 | 液压、阀、油路、密封 | 梳理液压接口、内部油路、堵头及清洗要求，逐个对应到图面。 |
| [机械设计手册 第七版 第6卷](https://mhbook.cipece.com/Html/detail.html#:~:text=%E7%AC%AC6%E5%8D%B7) | 成大先 | 气动、机器人、智能制造 | 检查执行元件安装、运动包络、管线和工装接口。 |

## 工艺与检验手册

| 出版社书目 | 作者或主编 | 主题词 | 查用建议 |
|---|---|---|---|
| [机械加工工艺手册 第3版 第1卷 加工工艺基础卷](https://ebooks.cmpbook.com/detail?id=25300) | 王先逵 | 工艺规程、毛坯、余量、夹具 | 按来料状态比较毛坯与夹具方案，整理各工序定位基准、加工余量和误差来源。 |
| [机械加工工艺手册 第3版 第2卷 常规加工技术卷](https://ebooks.cmpbook.com/detail?id=25355) | 王先逵 | 车削、镗削、铣削、钻削、铰削、磨削、螺纹 | 按孔、轴、槽的精度要求比较加工方法，核查刀具进入、退出和排屑空间。 |
| [机械加工工艺手册 第3版 第3卷 现代加工技术卷](https://ebooks.cmpbook.com/detail?id=25324) | 王先逵 | 电火花、特种加工、微细加工、精密加工 | 比较贯通槽和盲槽的加工路线，记录起切条件、表面影响与试切验证项目。 |
| [机械加工工艺手册 第3版 第4卷 工艺系统技术卷](https://ebooks.cmpbook.com/detail?id=25356) | 王先逵 | 数控、CAM、成组技术、柔性制造 | 对照批量、设备和工装约束，评审工序组合及数控加工验证方案。 |
| [实用机械加工工艺手册 第5版](https://ebooks.cmpbook.com/detail?id=27426) | 陈宏钧，单立红 | 工装、切削、磨削、量具 | 按特征核查换装顺序、加工可达性、检测空间和末道工序的影响。 |
| [制造业质量检验员手册 第3版](https://ebooks.cmpbook.com/detail?id=18938) | 梁国明，高洪军，魏巍 | 首件、质检、公差、粗糙度、量具 | 把关键特征对应到量具、测向、抽样位置和测量记录，复查误差与判定依据。 |

## 数据与维护

标准条目逐项通过[全国标准信息公共服务平台](https://std.samr.gov.cn/)或[国家标准全文公开系统](https://openstd.samr.gov.cn/)的官方详情页核对标准号、中文名称、状态、发布日期和实施日期。手册按[化学工业出版社分卷介绍](https://mhbook.cipece.com/Html/detail.html)及[机械工业出版社数字图书馆](https://ebooks.cmpbook.com/)书目核对。书目仅说明该版已出版。核对范围限于公开题录，未对全文逐条作合规评定，也未穷尽所有适用标准。

各表的查用建议是工程审查提示。图纸的实际尺寸、公差、热处理、粗糙度和验收限值应能追溯到功能分析、受控设计文件及项目协议。索引本身不规定验收限值。详细条文和手册参数请查阅适用的授权文本。

在 [sources.json](sources.json) 中，标准以完整标准号区分版本，手册用书名、版次与卷次定位。字段 checked 是查证日，effective 是标准实施日期，published 是标准发布日期。手册的 effective 留空，单列作者、出版社及已核实的 ISBN。状态是查证日快照，不会在实施日自动改写。

更新时重新打开官方记录，检查公告和替代关系，逐项修订数据、索引与统计，并在仓库根目录运行下列离线测试。测试仅检查数据一致性，不会联网代替复核。

    python -m unittest discover -s tests -p "test_sources.py" -v
