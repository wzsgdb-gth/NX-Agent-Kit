# 07.5 · 前台验收辅助工具

以下命令从独立包根目录运行，外部 Python 3.12，只使用标准库。配合 [NX 1872 验收单](NX1872_ACCEPTANCE.md) 使用。所有记录留在本机。

## D、E 逐步测量

在专用、毫米制、非装配测试件中执行验收单。每次确认写入任务结束后再播放只读 Journal。不要在等待审批或已有 Journal 运行时播放。Alt+F8 选择 tools/preview7/front_readback.py。它只测量当前显示且正在工作的零件，不启动建模、不保存模型。结果写到用户主目录 .nxak-v2/front-readback 下的新 JSON 文件。按信息窗口提示记下每次的文件名。

- D 同一空测试件依次记录四次。先记录基线，再记录拒绝建轴后的状态、批准建轴后的状态、操作者在 NX 中手动撤销后的状态。要求基线与两次空件的特征数相同。
- E 在另一个新测试件记录五次。先记录圆环，随后依次记录 +X、+Y、−X、−Y 位置各完成一个通孔后的状态。输出阶段为 ring_0 至 ring_3，最后为 flange。

用实际记录文件路径替换下列变量。必须按发生顺序明确传入，程序不会自动挑选最新记录。

~~~powershell
python -I -S -B tools/preview7/front_sequence.py D $before $rejected $shaft $undone
python -I -S -B tools/preview7/front_sequence.py E $ring $east $north $west $south
~~~

检查进程、工作件标识、单调时钟、实体、面、边、包围盒、轴向、内外壁、孔中心、直径、轴向范围、面积和体积。面直径及中心容差 0.001 mm，包围盒允许向外多 0.01 mm，面积和体积记录到三位小数。目标限于验收单规定的固定参数。程序只检查记录之间的几何一致性，无法证明记录来源、审批动作、MCP 回读或撤销方式。仍需核对原始回执与操作者记录。

## G 当前只读桥

推荐使用 [07.6 只读桥本机适配](BRIDGE_CHECK.md)核对安装、进程和独立编译编号。下列命令是兼容旧桥的入口。

按 [只读桥说明](resident/README.md) 在专用会话中加载并由操作者决定授权。指定已确认的安装根目录与真实 NX 进程号。以下三条命令分别用于双读、主动撤权、自然到期检查。主动撤权与自然到期需使用两次不同的新授权。

~~~powershell
python -I -S -B v2/resident/lifecycle.py --root $nx --pid $nxPid --action check
python -I -S -B v2/resident/lifecycle.py --root $nx --pid $nxPid --action release
python -I -S -B v2/resident/lifecycle.py --root $nx --pid $nxPid --action expiry
~~~

仅用于协议 2 常驻只读桥。无工作件时只读状态，不报告计数。匹配多条、会话变化或计数变化时停止。到期检查需尽早启动，保持测试件不变，在端点文件创建约 875 秒时复读，904 秒时核对端点已消失且原客户端配置无法再发起查询。只能证明客户端观察结果，不能证明精确到期时刻。仍需单独核对首次拒绝时无端点及 NX 操作响应。

## 历史回归

仅适用于原历史验收目录布局。以下命令不会启动 NX 或重放任务。旧目录、用户回执和审批文件不随包发布。

~~~powershell
python -I -S -B tools/preview7/audit_front.py --source $history --receipts $receipts
python -I -S -B tools/preview7/audit_sessions.py --folder $history
~~~

历史 D/E 的程序撤销与历史 H 的隔离进程审批回调均不能代替当前版交互验收。
