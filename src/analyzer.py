# analyzer.py —— 把证据包交给模型，输出结构化的根因假设
import json
import os
import re

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, ValidationError

from collector import collect

load_dotenv()
client = OpenAI(api_key=os.environ["API_KEY"], base_url=os.environ["BASE_URL"])
client = client.with_options(max_retries=2)   # 网络抖动自动重试 2 次，别一次失败就崩
CHAT_MODEL = os.environ.get("CHAT_MODEL")

NL = os.linesep          # 换行符，避免源码里出现反斜杠转义
MIN_CITED = 2            # 每条依据至少要引用几个「证据包里真实存在的」数值
NUM_RE = re.compile(r"-?[0-9]+(?:[.][0-9]+)?")
SKIP_KEYS = {"ts", "触发时间", "trace_id"}   # 时间戳/trace_id 里的数字不算证据

# 没有数字的形容词，出现即视为空话
VAGUE_WORDS = ("较多", "显著", "明显", "大量", "普遍", "一些", "若干", "很高", "很低")
# 排除型结论：明确说「没有这项证据」，本身就是有效判断，可以不带数字
EXCLUDE_WORDS = ("无", "未见", "没有", "未发现", "排除", "不支持", "未出现", "缺乏")

# 危险动作黑名单：命中即丢弃，不给「建议」变成「事故」的机会
DANGER_WORDS = (
    "reboot", "shutdown", "halt", "poweroff",
    "rm -rf", "rm -r ", "mkfs", "dd if=",
    "kill -9", "killall", "pkill",
    "systemctl restart", "systemctl stop", "systemctl disable",
    "drop table", "truncate",
)

SYSTEM = """你是资深 SRE。根据给定的告警和证据，做根因分析。

必须遵守：
1. 只依据给出的证据推理，证据不足就降低 confidence，禁止凭常识编造
2. hypotheses 必须按可能性从高到低排序，最多 3 条
3. 每条 hypothesis 的 evidence 字段必须原样引用证据包里的具体数值，至少 2 个
   （例如 0.9056、121、23、4.64）；禁止使用「较多」「显著」「明显」「大量」
   这类没有数字的模糊描述
4. 如果某条假设是「排除某原因」，可以直接说明没有相关证据（例如「日志未见连接超时」）
5. actions 必须是只读的排查命令（如 df -h、ss -tlnp），不要给重启/删除这类危险操作
6. 输出纯 JSON，不要 markdown 代码块

格式：
{
  "summary": "一句话结论",
  "hypotheses": [
    {"cause": "可能原因", "likelihood": 0.7, "evidence": "支持它的具体证据"}
  ],
  "actions": ["只读排查命令1", "只读排查命令2"],
  "confidence": 0.6
}"""


class Hypothesis(BaseModel):
    cause: str
    likelihood: float
    evidence: str


class Analysis(BaseModel):
    summary: str
    hypotheses: list[Hypothesis]
    actions: list[str]
    confidence: float


# ── 程序化验收：不信模型的自我评价，自己数它引用了几个真数值 ──
def pool_numbers(bundle: dict) -> set:
    """把证据包里所有数值抽成一个集合，作为「合法引用池」"""
    found = set()

    def walk(x):
        if isinstance(x, bool):
            return
        if isinstance(x, (int, float)):
            found.add(float(x))
        elif isinstance(x, dict):
            for k, v in x.items():
                if k in SKIP_KEYS:
                    continue
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, str):
            for m in NUM_RE.findall(x):
                found.add(float(m))

    walk(bundle)
    return found


def num_cited(num_str: str, pool: set) -> bool:
    """模型写的数字是否真在证据包里；允许百分比与小数互换，容差 2%"""
    try:
        v = float(num_str)
    except ValueError:
        return False
    for cand in (v, v / 100.0, v * 100.0):
        for p in pool:
            if abs(cand - p) <= max(abs(p) * 0.02, 1e-9):
                return True
    return False


def is_exclusion(evidence: str) -> bool:
    """排除型依据：明确说「没有这项证据」，本身就是有效判断"""
    return any(w in evidence for w in EXCLUDE_WORDS)


def check_hypotheses(data: "Analysis", pool: set) -> list:
    """返回不合格依据的说明；空列表 = 全部通过

    规则：
    - 第 1 条是主因假设，必须引用 >= MIN_CITED 个证据数值，不给豁免
    - 其余假设：引用 >= MIN_CITED 个数值，或者明确是排除型结论（且不含模糊词）
    """
    problems = []
    for i, h in enumerate(data.hypotheses, 1):
        cited = [n for n in NUM_RE.findall(h.evidence) if num_cited(n, pool)]
        vague = [w for w in VAGUE_WORDS if w in h.evidence]

        if i == 1:
            if len(cited) < MIN_CITED:
                problems.append(
                    "假设1（主因）只引用了 {0} 个证据数值（要求 >= {1}）：{2}".format(
                        len(cited), MIN_CITED, h.evidence
                    )
                )
            continue

        if len(cited) >= MIN_CITED:
            continue
        if is_exclusion(h.evidence) and not vague:
            continue
        if vague:
            problems.append(
                "假设{0} 用了模糊词「{1}」却没有引用任何证据数值：{2}".format(
                    i, "、".join(vague), h.evidence
                )
            )
        else:
            problems.append(
                "假设{0} 只引用了 {1} 个证据数值（要求 >= {2}），也不是排除型结论：{3}".format(
                    i, len(cited), MIN_CITED, h.evidence
                )
            )
    return problems


def filter_actions(actions: list) -> tuple:
    """危险动作直接丢弃，并记录丢了什么（面试可讲：这是我的护栏）"""
    kept, dropped = [], []
    for a in actions:
        low = a.lower()
        if any(w in low for w in DANGER_WORDS):
            dropped.append(a)
        else:
            kept.append(a)
    return kept, dropped


# ── 调用模型 ────────────────────────────────────────────
def call_model(bundle: dict, extra: str = "") -> str:
    payload = json.dumps(bundle, ensure_ascii=False)
    user = "【证据包】" + NL + payload + NL + NL + "请分析根因。"
    if extra:
        user += NL + NL + "上一次输出不合格，必须修正：" + NL + extra
    resp = client.chat.completions.create(
        model=CHAT_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": user},
        ],
        response_format={"type": "json_object"},
        temperature=0.2,
        timeout=60.0,
    )
    return resp.choices[0].message.content


def analyze(bundle: dict, retries: int = 1) -> dict:
    """证据校验不通过就带纠正提示重试；两次都不过就诚实返回失败"""
    pool = pool_numbers(bundle)
    attempts = []
    extra = ""
    raw = ""

    for attempt in range(retries + 1):
        raw = call_model(bundle, extra)

        try:
            data = Analysis(**json.loads(raw))
        except (json.JSONDecodeError, ValidationError) as e:
            attempts.append({"attempt": attempt + 1, "stage": "parse", "detail": str(e)[:300]})
            extra = "输出不是合法 JSON 或字段缺失：" + str(e)[:200]
            continue

        problems = check_hypotheses(data, pool)
        kept, dropped = filter_actions(data.actions)

        if problems:
            attempts.append({"attempt": attempt + 1, "stage": "evidence", "detail": problems})
            extra = NL.join(problems)
            continue

        attempts.append({"attempt": attempt + 1, "stage": "pass", "detail": "证据校验通过"})
        return {
            "ok": True,
            **data.model_dump(),
            "actions": kept,
            "dropped_actions": dropped,
            "cited_pool_size": len(pool),
            "attempts": attempts,
            "raw": raw,
        }

    return {
        "ok": False,
        "error": "重试后仍未通过证据校验",
        "attempts": attempts,
        "raw": raw,
    }


def fmt(result: dict) -> str:
    """把结果排成人能读的样子"""
    if not result.get("ok"):
        lines = ["分析失败：" + str(result.get("error"))]
        for a in result.get("attempts", []):
            if a["stage"] == "evidence":
                for p in a["detail"]:
                    lines.append("    " + p)
            else:
                lines.append("    第 {0} 次（{1}）：{2}".format(a["attempt"], a["stage"], a["detail"]))
        lines.append("原始输出：" + str(result.get("raw", ""))[:300])
        return NL.join(lines)

    lines = [NL + "结论：" + result["summary"] + "   (置信度 {0:.2f})".format(result["confidence"]) + NL]
    for i, h in enumerate(result["hypotheses"], 1):
        lines.append("假设{0}（可能性 {1:.2f}）：{2}".format(i, h["likelihood"], h["cause"]))
        lines.append("    依据：" + h["evidence"])
    if result["actions"]:
        lines.append(NL + "建议排查动作：")
        for a in result["actions"]:
            lines.append("    $ " + a)
    if result.get("dropped_actions"):
        lines.append(NL + "已过滤的危险动作：")
        for a in result["dropped_actions"]:
            lines.append("    x " + a)
    lines.append(
        NL + "证据校验：通过（共尝试 {0} 次，可引用数值池 {1} 个）".format(
            len(result["attempts"]), result["cited_pool_size"]
        )
    )
    return NL.join(lines)


if __name__ == "__main__":
    alert = {"name": "HighLatency", "severity": "warning", "summary": "P95 延迟超过 500ms"}
    bundle = collect(alert)
    print(fmt(analyze(bundle)))
