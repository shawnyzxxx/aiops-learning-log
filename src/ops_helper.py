# ops_helper.py —— 运维助手的命令行入口
#
# 用法（注意：入口是 `python ops_helper.py`，不是 `ops-helper`）：
#   python ops_helper.py analyze --alert HighLatency --save result.json
#   python ops_helper.py exec --alert HighLatency              # dry-run，只打印
#   python ops_helper.py exec --alert HighLatency --confirm    # 真执行
import argparse
import json
import subprocess
import sys

from analyzer import analyze, fmt
from collector import collect

# 危险动作黑名单：命中即拒绝，连 dry-run 都不打印成「将执行」
DANGEROUS = (
    "rm ", "rm -rf", "reboot", "shutdown", "halt", "poweroff",
    "kill", "pkill", "killall",
    "systemctl restart", "systemctl stop", "systemctl disable",
    "drop ", "truncate", "mkfs", "dd if=",
)


def is_safe(cmd: str) -> bool:
    """黑名单过滤。注意它只管「破坏性」，不管「有副作用」——
    像 curl localhost/slow 会真的发一次慢请求，但不在黑名单里。
    这正是默认 dry-run 的理由：黑名单拦不住的，靠「不执行」兜。"""
    low = cmd.lower()
    return not any(d in low for d in DANGEROUS)


def cmd_analyze(args):
    alert = {"name": args.alert, "severity": args.severity, "summary": args.summary}

    print("[1/3] 收集上下文...")
    bundle = collect(alert)
    print("      完成，耗时 {0}s".format(bundle.get("收集耗时秒")))

    print("[2/3] 模型分析...")
    result = analyze(bundle)
    print(fmt(result))

    if args.save:
        with open(args.save, "w", encoding="utf-8") as f:
            json.dump(
                {"alert": alert, "bundle": bundle, "analysis": result},
                f, ensure_ascii=False, indent=2,
            )
        print("\n已保存到 {0}".format(args.save))

    print("\n[3/3] 建议动作安全审查")
    actions = result.get("actions", [])
    if not actions:
        print("  （本次没有可用的建议动作）")
    for a in actions:
        if is_safe(a):
            print("  [OK]   {0}".format(a))
        else:
            print("  [拦截] {0}   (危险操作，已拦截)".format(a))

    return 0 if result.get("ok") else 1


def cmd_exec(args):
    """执行建议动作 —— 默认只打印，必须显式 --confirm"""
    alert = {"name": args.alert, "severity": "manual", "summary": ""}

    print("[1/3] 收集上下文...")
    bundle = collect(alert)
    print("      完成，耗时 {0}s".format(bundle.get("收集耗时秒")))

    print("[2/3] 模型分析...")
    result = analyze(bundle)
    if not result.get("ok"):
        print("分析失败，不执行任何动作：{0}".format(result.get("error")))
        return 1

    print("[3/3] 动作审查与执行（confirm={0}）".format(args.confirm))
    ran = 0
    for a in result.get("actions", []):
        if not is_safe(a):
            print("  [拒绝] 危险操作，不执行：{0}".format(a))
            continue
        if not args.confirm:
            print("  [dry-run] 将执行：{0}".format(a))
            continue
        print("  [执行] {0}".format(a))
        try:
            r = subprocess.run(a, shell=True, capture_output=True, text=True, timeout=30)
            out = (r.stdout or "")[:1000] or (r.stderr or "")[:1000]
            print("    exit={0}".format(r.returncode))
            if out:
                print("    " + out.replace("\n", "\n    ").rstrip())
        except subprocess.TimeoutExpired:
            print("    超时 30s，已放弃")
        ran += 1

    if not args.confirm:
        print("\n以上均未真实执行。确认无误后加 --confirm")
    else:
        print("\n真实执行 {0} 条动作".format(ran))
    return 0


def main():
    p = argparse.ArgumentParser(prog="ops-helper", description="AI 运维助手")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("analyze", help="分析告警根因")
    a.add_argument("--alert", required=True, help="告警名，如 HighLatency")
    a.add_argument("--severity", default="warning")
    a.add_argument("--summary", default="")
    a.add_argument("--save", help="把完整结果存成 JSON")
    a.set_defaults(func=cmd_analyze)

    e = sub.add_parser("exec", help="执行建议的排查动作（默认 dry-run）")
    e.add_argument("--alert", required=True)
    e.add_argument("--confirm", action="store_true", help="确认真实执行")
    e.set_defaults(func=cmd_exec)

    args = p.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
