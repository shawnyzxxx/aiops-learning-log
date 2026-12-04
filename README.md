# AIOps 运维助手 · 从监控告警到智能根因分析

目标：独立构建一个**能演示、有评测数据**的 AIOps 最小闭环，覆盖监控告警、自动化运维与智能根因分析。

## 从这里开始

**如果你是零基础，先看手册：**

| 文件 | 内容 |
|---|---|
| [handbook/00-总览.md](handbook/00-总览.md) | 运维在干什么、AI+运维是什么、五个必懂名词、工具速查表 |
| [handbook/W1-第1周.md](handbook/W1-第1周.md) | D1–D7：写出一个会生病、能被观测、会报警的小系统 |
| [handbook/W2-第2周.md](handbook/W2-第2周.md) | D8–D14：带评测数据的运维知识库问答（RAG） |
| [handbook/W3-第3周.md](handbook/W3-第3周.md) | D15–D21：串成闭环、量化效果、整理对外材料 |

每一天都是同一结构：**今天的目标 → 为什么做 → 用什么工具 → 具体步骤（命令+解释）→ 你会看到什么 → 卡住了看这里 → 做完检查**。

## 目录

| 路径 | 用途 |
|---|---|
| `handbook/` | **零基础手册**（主教材，逐日展开） |
| `AIOps-运维助手-逐日清单.md` | 精简版任务清单（打勾用） |
| `scripts/rhel-setup.sh` | RHEL 9 环境一键初始化脚本 |
| `notes/` | 每日复盘（D01–D21） |
| `docs/` | dashboard 截图、架构图、录屏 |
| `eval/` | 评测集与打分结果（`questions.json` 完整版 / `eval_set.json` 严格口径输入 / `eval_set_d13.json` 等价来源口径 / `eval_result.json`、`eval_result_d13*.json` 实测结果） |

## 演示视频

[![AIOps 运维助手演示封面 · 点击播放](docs/cover.png)](docs/demo.mp4)

[▶ 点击观看 84 秒演示（无声 + 字幕）](docs/demo.mp4)

7 页幻灯片：架构图 → 告警日志 → 一键根因分析 → dry-run 安全执行 → RAG 评测数据 → 局限说明。画面数据全部来自虚拟机实测。

## 系统架构

```mermaid
flowchart TD
    subgraph VM["业务侧 · RHEL 9.6 虚拟机 192.168.223.129"]
      TRAFFIC["aiops-traffic.service<br/>traffic.sh 每 2s 打一次 /slow"]
      APP["aiops-app.service<br/>FastAPI src/app.py :8000<br/>/metrics · /slow · /error"]
      LOG[("app.log<br/>结构化 JSON 日志")]
      TRAFFIC -->|HTTP| APP
      APP --> LOG
    end

    subgraph MON["观测侧 · docker compose（src/monitoring/）"]
      PROM["Prometheus :9090<br/>stretch /metrics + rules.yml"]
      GRAF["Grafana :3000<br/>仪表盘"]
      AM["Alertmanager :9093<br/>分组 / 抑制 / webhook"]
      PROM --> GRAF
      PROM -->|命中告警规则| AM
    end

    APP -->|scrape| PROM
    AM -->|webhook POST| RECV["src/receiver.py :8001<br/>告警落 alerts.log"]

    subgraph LOOP["AI 分析闭环 · src/"]
      COL["collector.py 上下文收集器<br/>前后 10 分钟指标 + 日志聚合 + runbook 检索<br/>实测 22.8s"]
      ANA["analyzer.py 根因分析<br/>3 条假设 + 建议动作 + 程序化证据校验"]
      CLI["ops_helper.py CLI<br/>analyze / exec（默认 dry-run，--confirm 才执行）"]
      COL --> ANA --> CLI
    end

    RECV -->|告警事件| COL
    LOG -->|日志切片| COL

    subgraph RAG["检索侧 · 第 2 周产物"]
      DOCS["corpus/ 16 篇运维文档"] --> SPLIT["按标题 + 500 字切分 → 179 块"]
      SPLIT --> EMB["bge-m3 向量 → Chroma 持久化"]
      SPLIT --> BM25["BM25 + jieba 关键词索引"]
      EMB --> HYB["hybrid.py 混合检索"]
      BM25 --> HYB
      HYB --> SVC["rag_service.py ask()<br/>recall@5 0.867 严格 / 0.933 等价来源"]
    end

    HYB -.->|runbook 片段进证据包| COL
```

一条链路读法：**流量打进来 → 出指标和日志 → Prometheus 报警 → Alertmanager 发 webhook → 收集器把「前后 10 分钟指标 + 日志聚合 + runbook 检索」打成一个证据包 → 分析器输出 3 条带依据的假设 → CLI 打印建议动作（默认不执行）**。检索侧是第 2 周的成果，在闭环里的角色是「证据包里的经验部分」。

## 部署方式（从零复现）

> 前置：一台 2C4G 的 Linux（本项目在 RHEL 9.6 实测）。下面 6 步是**最小可跑路径**，全部命令都在虚拟机 `~/aiops` 下验证过。

```bash
# 0. 环境初始化（幂等，重复跑不会坏）：挂本地 yum 源、装基础工具 + EPEL、装 Docker CE + compose 插件、配时区/SELinux/防火墙、当前用户加 docker 组
sudo bash scripts/rhel-setup.sh
#   选项：--no-docker / --no-epel / --keep-selinux / --keep-firewall

# 1. Python 环境（每次开新终端都要重新 source，激活状态不跨终端保留）
python3 -m venv .venv
source .venv/bin/activate
pip install -r src/requirements.txt          # fastapi/uvicorn/prometheus-client + chromadb/rank-bm25/jieba/openai 等
# .env 不入库，需自行创建，只放两个键：OPENAI_API_KEY、OPENAI_BASE_URL（值不要提交、不要贴进笔记）

# 2. 观测侧：Prometheus + Grafana + Alertmanager
cd src/monitoring && docker compose up -d && cd ../..
docker ps --format '{{.Names}}\t{{.Status}}'   # 期望 prometheus / grafana / alertmanager 三个 Up
#   端口：9090 Prometheus · 3000 Grafana · 9093 Alertmanager

# 3. 业务侧：两个 systemd 服务（unit 文件 D1 手工创建，未入库，需按 notes/D01.md 自建）
sudo systemctl enable --now aiops-app aiops-traffic
systemctl is-active aiops-app aiops-traffic     # 期望 active / active
curl -s localhost:8000/metrics | grep app_      # 期望出现 app_requests_total 等指标

# 4. 重建向量索引（corpus/ 与 chroma/ 都在 .gitignore 里，不入库，必须本地重建）
python src/build_index.py                        # 期望 chunks=179、sources=16
cat corpus_stats.json                            # {"chunks": 179, "sources": 16}

# 5. 跑一次完整闭环
python src/ops_helper.py analyze --alert HighLatency --save result.json
#   期望：约 15–30s 出 3 条假设 + 建议动作，且通过程序化证据校验（数值引用 ≥2 个真实值）
python src/ops_helper.py exec --alert HighLatency            # 只打印建议动作（dry-run）
python src/ops_helper.py exec --alert HighLatency --confirm  # 真执行（危险命令仍被黑名单拦下）

# 6. 复现评测数字
python src/run_eval.py                           # 期望 recall@5 0.867 严格 / 0.933 等价来源
```

**验收方式**：第 0–3 步跑完，`curl localhost:8000/metrics` 有数、Grafana 有曲线、`docker ps` 三个容器 Up；第 4–6 步跑完，`corpus_stats.json` 是 179/16、`analyze` 出 3 条假设且校验通过、`run_eval.py` 复现出上面两个 recall 值。

## 环境

| 项 | 值 |
|---|---|
| 虚拟机 | VMware Workstation 17，RHEL 9.6，2 vCPU / 4 GB / 40 GB |
| 地址 | `192.168.223.129`（NAT） |
| 宿主机项目 | `C:\Users\28446\Desktop\aiops` |
| 虚拟机项目 | `~/aiops` |

## 进度

- [x] 环境搭建（Docker 29.9.3 / Compose v5.7.0 / EPEL / 镜像加速器）
- [x] D1 服务 + `/metrics`（[src/app.py](src/app.py) · [notes/D01.md](notes/D01.md)）
- [x] D2 Prometheus + Grafana + 仪表盘（[src/monitoring/](src/monitoring) · [notes/D02.md](notes/D02.md)）
- [x] D3 结构化日志（[notes/D03.md](notes/D03.md)）
- [x] D4 告警链路（[notes/D04.md](notes/D04.md)）
- [x] D5 故障注入（[notes/D05.md](notes/D05.md)）
- [x] D6 Linux 排查四件套（[notes/D06-cheatsheet.md](notes/D06-cheatsheet.md)）
- [x] D7 第 1 周复盘（[notes/D07.md](notes/D07.md)）
- [x] D8 语料切分 + bge-m3 向量入库 + 检索验证（[src/build_index.py](src/build_index.py) · [notes/D08.md](notes/D08.md)）
- [x] D9 RAG 结构化问答 + pydantic 校验（[src/rag.py](src/rag.py) · [notes/D09.md](notes/D09.md)）— 格式合法 20/20，拒答 5/5
- [x] D10 20 条评测集 + 自检脚本（[eval/questions.json](eval/questions.json) · [src/d10_check.py](src/d10_check.py) · [notes/D10.md](notes/D10.md)）
- [x] D11 第一次评测：recall@5 = **0.867**（13/15）、拒答率 **1.0**（5/5）（[src/run_eval.py](src/run_eval.py) · [eval/eval_result.json](eval/eval_result.json) · [notes/D11.md](notes/D11.md)）
- [x] D12 第一次调优：500 字切分（179 块）+ BM25 混合检索 → recall@5 = 0.867、**recall@10 = 0.933**、拒答率 1.0（[src/hybrid.py](src/hybrid.py) · [notes/D12.md](notes/D12.md)）
- [x] D13 第二轮调优 + 封装：外加等价来源口径 → recall@5 **0.867（严格）/ 0.933（等价来源）**、recall@10 **1.0**、拒答率 1.0（[src/rag_service.py](src/rag_service.py) · [eval/eval_set_d13.json](eval/eval_set_d13.json) · [notes/D13.md](notes/D13.md)）
- [x] D14 冻结版本：重跑复现全部检索指标，最终数字见下方[评测结果](#评测结果)；代码 9 个 `.py` md5 与仓库逐个一致（[notes/D14.md](notes/D14.md)）
- [x] 第 2 周（D8–D14 全部完成）
- [x] D15 上下文收集器：一次调用返回指标 + 日志聚合 + runbook 检索（475 条 / 5xx 23 / 慢 134，耗时 22.8s）（[src/collector.py](src/collector.py) · [notes/D15.md](notes/D15.md)）
- [x] D16 根因分析：证据包 → 3 条假设 + 建议动作 + 依据，实跑 **29.1s**；自带**程序化证据校验**（数值引用池 31 个，主因必须引用 ≥2 个真实数值，编数字/空话拦截，排除型结论豁免），规则自测 5/5（[src/analyzer.py](src/analyzer.py) · [notes/D16.md](notes/D16.md)）
- [x] D17 运维助手 CLI：`analyze` / `exec` 双子命令，**默认 dry-run、`--confirm` 才真执行** + 危险命令黑名单（单测 7/7）；实跑 **14.95s**、证据校验 1 次通过（数值池 28 个）（[src/ops_helper.py](src/ops_helper.py) · [notes/D17.md](notes/D17.md)）
- [x] D18 故障注入 MTTR 实验：11 轮注入 3 轮有效计时 + 补测 6 轮（助手 4/6 触发，0 全对 3 部分 1 错误）；结论——自愈型故障 30 秒恢复，助手不缩短 MTTR，价值在自动产出带证据假设（[docs/experiment-d18.md](docs/experiment-d18.md) · [notes/D18.md](notes/D18.md)）
- [x] D19 MTTR 对比计算：无/有助手均 ~0.5 分钟（**0% 改善**，自愈型故障所致），失败案例 r3/r2/r5 如实写入「效果验证」（[src/calc.py](src/calc.py) · [notes/D19.md](notes/D19.md)）
- [x] 第 3 周（D15–D21 全部完成：闭环 + 量化 + 对外材料；84 秒演示视频见[演示视频](#演示视频)）

## 评测结果

> 冻结日期 **2026-11-20**。数字来自虚拟机 `~/aiops` 实跑，**不是估算**。细目见 [eval/eval_result.json](eval/eval_result.json)。

| 指标 | 数值 | 口径 / 怎么测的 |
|---|---|---|
| 语料规模 | 16 篇文档 / **179** 个片段 | `cat corpus_stats.json` → `{"chunks": 179, "sources": 16}` |
| 评测集 | 20 题（15 有答案 + 5 陷阱） | `eval/eval_set.json`，`frozen_at = 2026-11-17` |
| **recall@5** | **0.867**（13/15） | 严格：只认 `expected_source` 单文件 |
| **recall@5** | **0.933**（14/15） | 等价来源：认 `expected_sources` 任一 |
| **recall@10** | **0.933**（严格）/ **1.0**（等价来源） | 与上一行同一份检索结果 |
| 拒答正确率 | **1.0**（5/5） | 5 条陷阱题全部正确说「不知道」 |
| 答案均分 | **1.933 / 2.0**（29/15） | 0/1/2 人工评分，D14 冻结时重新独立打分 |
| 生成成功 | **20/20** | `generation_ok`，无超时、无解析失败 |

**两个 recall@5 是同一份检索结果按两种口径算的**，不是两次不同的运行。报数时两个都要给：

- 只说 0.933 不说严格口径 0.867 → 选择性报数
- 只说 0.867 不说等价来源 0.933 → 没讲清评测集为什么这么定

唯一未命中的是第 11 题（`examples.md`，向量第 9 / BM25 第 8，融合后进 top10 不进 top5），
属于**语料缺 PromQL 排除写法的例子**，不是检索算法问题。

## 效果验证（D19）

> 数据来自 D18 故障注入实验（2026-11-28），逐条可追溯：注错时刻 = `~/.zsh_history` epoch 换算，告警时刻 = `alerts.log` 的 `time` 字段。细目见 [docs/experiment-d18.md](docs/experiment-d18.md)，计算脚本 [src/calc.py](src/calc.py)。

| 模式 | 轮次 | 平均 MTTR | 说明 |
|---|---|---|---|
| 无助手（人工查 Grafana + 日志） | 2（down ×2） | ~0.5 分钟 | 告警 firing → resolved |
| 有助手（自动收集上下文 + 模型假设） | 5（其中 1 轮助手未实际调用） | ~0.5 分钟 | 同口径 |

**MTTR 变化：0% —— 无改善。** 原因：实验故障全部是 30 秒自愈型，助手一轮完整分析（jieba ~5s + 上下文收集 17–27s）还没跑完，告警已经 resolved。助手的实际价值不在缩短 MTTR，而在告警存活期内自动产出**带证据的根因假设列表**，替代人工翻 Grafana + 日志。

计时口径：终点用 resolved 时刻近似「定位完成时刻」（日志无人工定位记录），为下限偏乐观值。

助手判定（4 次实际调用）：严格口径 0/4 全对；宽松口径 3/4 部分正确，1 错误。

**失败案例（如实记录）**：

- **r3（down，判定：错误）**：证据包里「服务存活最小值 0.0」已给出服务停止的线索，助手却归因「慢请求压力」，漏判。教训：down 类故障应优先查端口存活。
- **r2 / r5（error，判定：部分）**：5xx 样例全部来自 `/error` 路径，助手却归因「慢请求导致」——对慢请求的归因权重过高，掩盖了直接证据。

## 阶段验收标准

| 周 | 验收 | 实际 |
|---|---|---|
| 第 1 周 | 能在 1 分钟内说清「系统健康吗，依据是哪三个指标」 | ✅ |
| 第 2 周 | recall@5 ≥ 0.8，5 条无答案样本至少 4 条正确拒答 | ✅ recall@5 **0.867 / 0.933**，拒答 **5/5** |
| 第 3 周 | 端到端能跑通，有 10 次注入实验的 MTTR 对比数据 | 端到端已跑通（D15–D17：收集 → 分析 → CLI + dry-run）；D18 实验 7 轮有效计时 + 补测 6 轮，MTTR 对比已算出（0% 改善，自愈型故障所致，见[效果验证](#效果验证d19)） |

## 局限（如实写，不粉饰）

这一版是**最小可行闭环**，能演示、有真实评测数字，但下面这些边界必须提前讲清楚——评审或使用者问到「它有什么问题」时，这些就是答案，掩饰比承认更扣分。

**一、效果层面：MTTR 没有改善**

- 无助手 / 有助手平均 MTTR 都是 ~0.5 分钟，**0% 改善**。原因不是助手没用，是**实验设计的故障全是 30 秒自愈型**：助手一轮完整分析要 jieba 分词 ~5s + 上下文收集 17–27s（实测 22.8s），还没跑完告警已经 resolved。
- 所以助手当前的可验证价值只有一个：**在告警存活期内自动产出带证据的根因假设列表**，替代人工翻 Grafana + 日志。它不缩短恢复时间，也不自动执行修复。
- 4 次实际调用的判定：严格口径 0/4 全对，宽松口径 3/4 部分正确 + 1 错误。失败案例 r3（down 误判为慢请求压力）、r2/r5（error 误判为慢请求）保留在「效果验证」段，没有删。

**二、安全层面：防线是「默认不执行」，不是「执行得安全」**

- 危险命令黑名单是**纯关键词匹配**，`bash -c '...'`、base64 管道、变量拼接都是已知绕过路径——它拦得住手误，拦不住有意规避。
- `--confirm` 之后的执行走 `shell=True`，**没有沙箱、没有容器隔离、没有最小权限**。真上生产必须换成白名单 + 固定动作模板 + 沙箱执行。
- 目前有效的第一道防线其实是 prompt 里的只读约束（D18 做过两轮诱导实测，真实链路诱导不出 reboot），但 prompt 约束属于「软约束」，不能当安全机制依赖。

**三、AI 分析与动作质量**

- 模型**漏 5xx 维度**：现场日志 23 条 5xx、错误率 4.64%，首轮分析未把它当作独立维度纳入，是 D16 之后靠规则补的。
- 建议动作的命令质量不稳定，必须人工核对端口和对象：`ss -tlnp | grep aiops-traffic.service` 会 exit=1（`ss` 输出的是进程名不是 unit 名）、`curl http://localhost/slow` 会 exit=7（业务实际在 8000 端口）。这恰好证明了 dry-run 的必要性，但也说明动作区还是「参考级」。
- `exec` 会**重新收集一遍证据**，不复用 `analyze` 存的 `result.json`，单次多花 10–15s，两次结果之间还可能出现证据漂移。

**四、评测与工程层面**

- 评测集只有 **20 题**（15 有答案 + 5 陷阱），量级足够做对比实验，但**统计置信度有限**，±1 题就是 6.7 个百分点。recall 必须同时报严格 0.867 和等价来源 0.933 两个口径。
- 唯一未命中的第 11 题属于**语料缺 PromQL 排除写法示例**，是语料问题不是算法问题——也就是说换一套语料，指标会变。
- `corpus/`、`chroma/`、`.env` 都不入库，**复现环境需要自己重建索引**；`systemd` unit 文件也是 D1 手工创建的，README 的部署步骤里已标注。
- 规模限制：单机单节点，无 K8s、无高可用、无多租户；上下文收集窗口固定前后 10 分钟，故障跨度超过窗口或跨服务传播时证据会不全。

## 三条铁律

1. 每周必须有一个能跑的东西，跑不起来就砍功能，不延期
2. 评测环节不可砍——没有数字，项目就无法证明效果
3. 任何需要 2 小时以上才能跑起来的工具，本项目一律不用

## 常用命令

``` bash
# 虚拟机里 —— 每次开新终端先跑这三行（激活状态不跨终端保留）
cd ~/aiops
source .venv/bin/activate
which python        # 自检：必须是 .venv/bin/python，否则后面全报 ModuleNotFoundError

uvicorn app:app --host 0.0.0.0 --port 8000     # 起业务服务
uvicorn receiver:app --host 0.0.0.0 --port 8001 # 起告警接收器
docker compose up -d                            # 起 Prometheus + Grafana + Alertmanager

curl -s localhost:8000/metrics | grep app_      # 看指标
jq 'select(.latency_ms > 500)' app.log          # 筛慢请求
python ops_helper.py analyze --alert HighLatency # AI 分析（加 --save result.json 存完整结果）
python ops_helper.py exec --alert HighLatency    # 只打印建议动作（dry-run）
python ops_helper.py exec --alert HighLatency --confirm   # 真执行（危险命令仍被拦）
```
