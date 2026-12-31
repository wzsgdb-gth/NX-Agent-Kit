# V2 任务恢复前的只读诊断

适用于外部 Python 3.12。命令只查看本用户已有后台任务或 P9 本地记录，不连接 NX，不启动工作进程，不修改任务文件。无需有效的桥授权。不要把旧 profile 当成当前写入授权。命令参数来自本机已有提交记录，请勿对外分享。

在 V2 目录运行以下命令。$p 为当前外部解释器。已知原始请求编号时建议始终带上 --request-id，避免把其他提交者的成功回执当成自己的结果。

~~~powershell
& $p -I -B core_recovery.py job $taskId
& $p -I -B core_recovery.py p9 $profile $seq
& $p -I -B core_recovery.py p9 $profile $seq --request-id $requestId
~~~

任务和请求编号均为 32 位小写十六进制字符。profile 为 res 加 24 位小写十六进制字符。seq 为 0 到 255 的十进制整数，不含前导零。命令不接受任意文件路径。

## 解释结果

标准输出为单行 JSON。schema 为 1，source 为 job、p9 或 cli，state 为状态，action 为处理建议，manual_review 表示是否需要等待或人工复核。retry_allowed 恒为 false。退出码 0 表示已核对正常终态，1 表示需要继续核对，2 表示输入非法。退出码 0 也不代表可以重放、保存或恢复生产操作。

| 状态 | 查看或处理 |
|---|---|
| completed | 后台任务已核对文件摘要和回执。P9 表示对应批次曾在内存完成，后续可能撤销，不能证明目前仍存在或已保存 |
| rolled_back_preview、undone | 回执记载已撤销，若需继续操作仍应重新核对工作件 |
| queued、running | 保留任务编号，稍后只读重查。超过原后台状态有效时间会显示 unknown |
| no_publication_seen、reservation_only | 未见发布指针，或旧协议仅剩占用记录。可能有并发提交、缺失文件或发布中断，不能据此判定从未执行 |
| published、claimed、stop_requested | 等待对应终态回执。已领取不等于已完成，请求停止不等于已撤销。若持续无回执，人工核对原工作件和原任务记录 |
| different_request | 序号与给定请求不符。按原 ID 核对，不采用其他请求的回执 |
| changed、rollback_uncertain | 保留锁定，人工核对原工作件和残留。不要在另一工作件撤销，不跨件续跑 |
| rolled_back_stopped、rolled_back_failed | 已记录停止或执行错误后的回滚，核对回滚结果和原始操作 |
| legacy_unverified | 旧后台记录缺少完成时文件摘要，需要独立验证成品 |
| 其他状态 | 保留现场，检查来源、原任务、回执和模型，禁止删除占用记录或自动重发 |

诊断仅描述一次本地观察，不能保证所有文件在同一时刻冻结。P9 序号不带请求编号时描述的是该序号占用者。已核实的历史记录也不表示当前工作件与历史模型相同。后台摘要检查不替代真实 NX 重开验收。
