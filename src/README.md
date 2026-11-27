# 服务代码（D1 起）

对应手册：[W1-第1周.md](../handbook/W1-第1周.md)

## 当前进度

| 天 | 内容 | 状态 |
|---|---|---|
| D1 | FastAPI 服务 + `/metrics` 指标 | ✅ |
| D2 | Prometheus + Grafana + 仪表盘 | ✅ |
| D3 | 结构化日志 + trace_id | ✅ |
| D4 | 告警（规则 + Alertmanager + 接收器） | ✅ |
| D5 | 故障注入 | ✅ |
| D8 | 语料切分 + bge-m3 向量入库 + top-5 检索验证 | ✅ |
| D9 | RAG 结构化问答（JSON + pydantic 校验） | ✅ |
| D10 | 20 条评测集（15 有答案 + 5 陷阱）+ 自检脚本 | ✅ |
| D11 | 评测脚本 `run_eval.py`（recall@5 = 0.867、拒答率 1.0） | ✅ |
| D12 | 切分 500 字（179 块）+ BM25 混合检索（recall@5 = 0.867、recall@10 = 0.933） | ✅ |
| D13 | 等价来源评测口径 + `ask()` 统一入口（recall@5 = 0.867 严格 / **0.933** 等价来源、recall@10 = 1.0） | ✅ |
| D14 | 冻结版本：重跑复现全部检索指标，答案均分重新独立评分为 **1.933**（29/15）；代码无变更 | ✅ |
| D15 | 上下文收集器 `collect(alert)`：指标（query_range 压缩）+ 日志聚合 + runbook 检索 | ✅ |
| D16 | 根因分析 `analyze(bundle)`：3 条假设 + 建议动作 + 依据；**程序化证据校验**（数值池比对 / 主因强制引用 / 排除型豁免 / 危险动作过滤） | ✅ |

## 目录

```
src/
├── app.py                  # D1：业务服务，暴露 /metrics
├── receiver.py             # D4：接收 Alertmanager 的告警
├── build_index.py          # D8：切块 + 转向量 + 存 Chroma
├── search_test.py          # D8：检索 top-5，验证召回
├── rag.py                  # D9：检索 + 生成，输出 {answer, citations, confidence}
├── d10_check.py             # D10：评测集自检（数量/文件名/标题/frozen_at）
├── run_eval.py              # D11/D13：跑评测，输出严格与等价来源两套 recall + reject_rate；支持 --eval-file / --output / --retrieval-only
├── hybrid.py                # D12：BM25 工具函数（build_bm25 / bm25_search / merge_hits）
├── rag_service.py           # D13：对外统一入口 ask(question) -> {answer, citations, confidence, ok}
├── collector.py              # D15：上下文收集器 collect(alert) -> {告警, 指标, 日志, 相关文档, 耗时}
├── analyzer.py               # D16：根因分析 analyze(bundle) -> 3 条假设 + 动作 + 证据校验
├── requirements.txt
├── README.md
└── monitoring/             # D2 起：Prometheus + Grafana + Alertmanager
    ├── docker-compose.yml
    ├── prometheus.yml
    ├── rules.yml           # D4：3 条告警规则
    ├── alertmanager.yml    # D4：告警路由
    ├── provisioning/
    └── dashboards/
```

## 怎么跑

```bash
cd ~/aiops
python3 -m venv .venv
source .venv/bin/activate
which python                                    # 自检：必须是 .venv/bin/python
pip config set global.index-url https://pypi.tuna.tsinghua.edu.cn/simple
pip install -r requirements.txt

uvicorn app:app --host 0.0.0.0 --port 8000
```

监控栈另一个终端：

```bash
cd ~/aiops
docker compose up -d
```

## 接口

| 路径 | 作用 | 返回 |
|---|---|---|
| `/` | 正常接口 | `{"msg":"ok"}` |
| `/slow` | 故意慢 0.1–1 秒，制造延迟 | `{"msg":"slow"}` |
| `/error` | 故意返回 500，制造错误率 | `{"msg":"boom"}` + 500 |
| `/metrics` | Prometheus 抓取入口 | 纯文本指标 |

## 暴露的指标

| 指标 | 类型 | 含义 |
|---|---|---|
| `app_requests_total{path,status}` | Counter | 请求总数，按路径和状态码分组 |
| `app_latency_seconds{path}` | Histogram | 请求耗时分布，用来算 P95 |

## 访问地址

| 服务 | 地址 |
|---|---|
| 业务服务 | http://192.168.223.129:8000 |
| Prometheus | http://192.168.223.129:9090 |
| Grafana | http://192.168.223.129:3000 |

## D8：RAG 检索（第 2 周）

> 对应笔记：[notes/D08.md](../notes/D08.md) · 手册：[handbook/W2-第2周.md](../handbook/W2-第2周.md)

这两个脚本要放在虚拟机 `~/aiops` 根目录跑（脚本里用的是相对路径 `corpus/` 和 `chroma/`）：

```bash
cd ~/aiops
source .venv/bin/activate
which python            # 必须是 .venv/bin/python，否则 python build_index.py 会报 ModuleNotFoundError
pip install -r requirements.txt        # 已含 openai / chromadb / pysqlite3-binary

python build_index.py                  # corpus/*.md → 130 块 → chroma/
python search_test.py                  # 检索 top-5，打印距离
```

**这条必须记住**：RHEL 9 自带 sqlite 3.34.1，低于 chromadb 要求的 3.35.0，
所以两个脚本开头都有这段补丁，且**必须在 `import chromadb` 之前**：

```python
__import__('pysqlite3')
sys.modules['sqlite3'] = sys.modules.pop('pysqlite3')
```

`corpus/` 和 `chroma/` 都不进仓库（.gitignore）；语料来源见 [notes/D08.md](../notes/D08.md)。

## D16：根因分析（第 3 周）

> 对应笔记：[notes/D16.md](../notes/D16.md) · 手册：[handbook/W3-第3周.md](../handbook/W3-第3周.md)

```bash
cd ~/aiops
source .venv/bin/activate && which python     # 必须先激活
python analyzer.py                            # 收证据包 → 调模型 → 校验 → 打印
```

与手册示例的差别：手册只做 `pydantic` 格式校验，实测原样跑出来「依据」里 0 个数字、两条假设依据重复。
`analyzer.py` 因此多了一层**程序化证据校验**：

| 规则 | 说明 |
|---|---|
| 数值池 | 证据包里所有数值（含字符串内的）+ 时间戳/trace_id 剔除 |
| 主因（第 1 条假设） | 必须引用 ≥2 个池里真实存在的数值，无豁免 |
| 其余假设 | 引用 ≥2 个真实数值，或为排除型结论（未见/没有/排除…）且不含模糊词 |
| 不通过 | 带问题清单重试 1 次；仍不过返回 `ok=False`，不假装成功 |
| 动作过滤 | `DANGER_WORDS` 黑名单（reboot / rm -rf / kill -9 …）命中即丢弃并打印 |

实跑：29.1s，1 次通过，数值池 31 个；规则自测 5 条（真数值通过 / 空话拦 / 排除型通过 / 模糊词拦 / 编数字拦）全部符合预期。

