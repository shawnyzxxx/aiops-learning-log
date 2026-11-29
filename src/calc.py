#!/usr/bin/env python3
# calc.py —— D19：把 D18 实验数据算成 MTTR 对比表
#
# 数据来源：虚拟机 ~/aiops/alerts.log（2026-11-28），逐条可追溯：
#   无助手：
#     #6  down   firing 15:25:12 -> resolved 15:25:42 = 30s
#     #10 down   firing 16:25:27 -> resolved 16:25:57 = 30s
#   有助手：
#     #9  error  firing 16:19:57 -> resolved 16:20:27 = 30s（助手未实际调用）
#     r2  error  firing 17:47:27 -> resolved 17:47:57 = 30s（判定：部分正确）
#     r3  down   firing 17:48:57 -> resolved 17:49:27 = 30s（判定：错误）
#     r5  error  firing 17:53:12 -> resolved 17:53:42 = 30s（判定：部分正确）
#     r6  down   firing 17:54:27 -> resolved 17:54:57 = 30s（判定：部分正确）
#
# 口径：MTTR 终点用 resolved 时刻近似「定位完成时刻」（日志无人工定位记录），
#       为下限偏乐观值。所有轮次均为 30 秒自愈恢复。

import statistics

MIN = 60.0  # 秒 -> 分钟

no_helper = [30 / MIN, 30 / MIN]      # #6, #10（down x2）
with_helper = [30 / MIN] * 5          # #9, r2, r3, r5, r6

m_no = statistics.mean(no_helper)
m_with = statistics.mean(with_helper)
delta_pct = (1 - m_with / m_no) * 100

print("=== D19 MTTR 对比（数据日期 2026-11-28）===")
print(f"无助手 MTTR: {m_no:.1f} 分钟（n={len(no_helper)}，down x2）")
print(f"有助手 MTTR: {m_with:.1f} 分钟（n={len(with_helper)}，#9 未实际调用助手）")
print(f"MTTR 变化: {delta_pct:+.0f}%")
print()
print("助手判定（4 次实际调用）：严格口径全对 0/4；宽松口径部分正确 3/4、错误 1（r3）")
print()
print("结论：故障均为 30 秒自愈型，助手分析（jieba ~5s + 上下文收集 17-27s）")
print("跑不赢告警存活期 -> MTTR 无改善；助手价值在自动产出带证据的根因假设列表。")
