# 计算与预检工具

从总技能根目录运行。新件先复制相应的 JSON 到工作区，再逐项替换输入值、单位和来源。保留原始极限与最不利组合，不按输出小数位擅自收紧公差。默认尺寸为 mm，角度和响应量按各输入字段确认。所有示例均为教学数据。

```sh
python scripts/draw.py calc assets/tolerance/stack.json
python scripts/draw.py calc assets/advanced/tolerance_optimizer.json
python scripts/draw.py calc assets/advanced/gdt_designer.json
```

## 基础分析

| 算例 | 输入和检查重点 |
|---|---|
| [配合](../assets/tolerance/fit.json) | 孔轴极限直径、直径位置度和额外径向误差。先核对误差方向与重复计入。 |
| [尺寸链](../assets/tolerance/stack.json) · [分配](../assets/tolerance/allocate.json) · [极端组合](../assets/tolerance/witness.json) | 系数带正负号。极限叠加使用独立区间，存在约束时用小规模反例求解并核对约束。 |
| [基准](../assets/tolerance/datum.json) · [位置](../assets/tolerance/gdt.json) · [平行](../assets/tolerance/parallelism.json) · [平面](../assets/tolerance/flatness.json) | 建立理论坐标、基准接触与采样记录。离散点不代表全表面，估算结果不能替代规范规定的关联和评定。 |
| [测量区间](../assets/tolerance/measurement.json) · [能力](../assets/tolerance/capability.json) | 核对扩展不确定度、判定约定、过程稳定性、独立性、分布和组内估计。 |

## 设计方案比较

| 算例 | 使用边界 |
|---|---|
| [多链极限](../assets/advanced/tolerance_stack.json) | 同一变量保留相同标识，给每条链独立限值。统计假设要有数据依据。 |
| [公差分配](../assets/advanced/tolerance_allocator.json) | 明确哪些变量可以调整、上下偏差下限和取整步长，复算取整后的所有链。 |
| [成本组合](../assets/advanced/tolerance_optimizer.json) | 从离散候选中比较可行方案。样例成本为人为评分，报价和制造能力另查。 |
| [配合候选](../assets/advanced/fit_selector.json) | 输入已核实的孔、轴实际极限尺寸。基本尺寸仅作记录，不由代号查表。位置直径折算半径，其他误差也按径向计。 |
| [基准约束](../assets/advanced/datum_designer.json) | 核对接触点、法向、作用顺序及剩余自由度。支承模型不能代替夹紧和接触强度校核。 |
| [几何公差](../assets/advanced/gdt_designer.json) | 按功能检查公差对象、约定基准、直径符号与采样偏差，图纸箭头与真实控制要素须回图确认。 |
| [装配位姿](../assets/advanced/assembly_variation.json) | 只筛查给定站位、杆孔、平移和转角组合。未覆盖所有运动、受载变形或碰撞。 |
| [过程能力](../assets/advanced/process_capability.json) | 分开评价统计分布和单件测量区间，未经证实的过程数据不能用于放行。 |
| [已有仿真响应](../assets/advanced/fea_sensitivity.json) | 对已提供的基准和扰动工况做有限差分，区分单因素和耦合变化。不会运行有限元求解器。 |

## 版面与工序

```sh
python scripts/plan_views.py assets/preflight/proposals.json
python scripts/section_hlr.py scripts/gbmech/sample/spindle.step --origin 0 0 0 --normal 0 -1 0 --right 1 0 0 --out section.json
python scripts/allowance.py assets/preflight/allowance-pass.csv
python scripts/allowance.py assets/preflight/allowance-fail.csv
python scripts/setup.py assets/preflight/setup.json
```

[预留包络](methods/view-planning.md)使用纸面毫米，含尺寸及引线的保守边界。剖切命令的法向指向观察者，截面线与保留侧分别记录。按实际轴向和位置设置截面。余量第二份输入专门演示失败，应有非零退出码。独立复核换装矩阵及见证点。[工艺步骤](methods/machining-review.md)和[核对表](../assets/preflight/worksheet.md)用于记录判据。
