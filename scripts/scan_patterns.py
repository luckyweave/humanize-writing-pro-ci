#!/usr/bin/env python3
"""AI 痕迹初筛：按 references/ai_patterns.md 的 S1–S30 信号词定位候选位置。

只读、离线、仅用 Python 3.8+ 标准库。
输出必须标注「线索不是判决」：命中一个词不构成修改理由，不评分，不改稿。
只审不改 / 快速清理可选用它辅助定位。

用法：
  python scan_patterns.py --text 文件.md [--patterns ai_patterns.md] [--json]
  python scan_patterns.py --selftest

退出码：0 正常完成（无论是否命中）；2 参数或文件错误。
"""

import argparse
import json
import re
import sys

BOUNDARY = "线索不是判决：命中一个词不构成修改理由，需看上下文是否空泛、重复、有歧义、不合文体。本脚本不评分、不改稿。"


def load_patterns(path):
    """从 ai_patterns.md 的 '### S编号 名称' 与 '**信号**：...' 行抽取信号词。"""
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()
    patterns = []
    cur = None
    for line in lines:
        m = re.match(r"^### (S\d+)\s+(.+)$", line)
        if m:
            cur = {"id": m.group(1), "name": m.group(2).strip(), "signals": []}
            patterns.append(cur)
            continue
        if cur and line.startswith("**信号**"):
            payload = line.split("：", 1)[-1] if "：" in line else line.split(":", 1)[-1]
            payload = payload.strip().strip("。")
            for part in re.split(r"[、,，；;]", payload):
                part = part.strip()
                # 去掉省略号占位，保留可字面匹配片段
                if not part:
                    continue
                if "……" in part or "..." in part:
                    continue
                part = part.replace("「", "").replace("」", "")
                if len(part) >= 2:
                    cur["signals"].append(part)
    return patterns


def scan(text, patterns):
    hits = []
    for p in patterns:
        for sig in p["signals"]:
            for m in re.finditer(re.escape(sig), text):
                hits.append({
                    "id": p["id"],
                    "name": p["name"],
                    "signal": sig,
                    "line": text.count("\n", 0, m.start()) + 1,
                    "context": text[max(0, m.start() - 10):min(len(text), m.end() + 10)].replace("\n", " "),
                })
    hits.sort(key=lambda x: (x["line"], x["id"]))
    return hits


def run_selftest():
    patterns = [
        {"id": "S1", "name": "意义拔高", "signals": ["奠定了坚实基础", "重要一笔"]},
        {"id": "S2", "name": "万能开场", "signals": ["众所周知", "在当今时代"]},
        {"id": "S23", "name": "综上所述", "signals": ["综上所述"]},
    ]
    text = "众所周知，这次迭代很重要。综上所述，奠定了坚实基础。"
    hits = scan(text, patterns)
    ids = {h["id"] for h in hits}
    ok = ids == {"S1", "S2", "S23"} and all(h["line"] == 1 for h in hits)
    details = [] if ok else ["命中集合=%s, 期望 S1/S2/S23" % ids]
    return (3 if ok else 2), (0 if ok else 1), details


def main():
    ap = argparse.ArgumentParser(description="AI 痕迹初筛（线索不是判决）")
    ap.add_argument("--text", help="待扫描文本文件")
    ap.add_argument("--patterns", help="ai_patterns.md 路径；默认取包内 references/ai_patterns.md")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        passed, failed, details = run_selftest()
        out = {"passed": passed, "failed": failed, "details": details}
        print(json.dumps(out, ensure_ascii=False, indent=2) if args.json else
              "selftest: %d passed, %d failed\n%s" % (passed, failed, "\n".join(details)))
        return 0 if failed == 0 else 1

    if not args.text:
        print("需要 --text，或用 --selftest", file=sys.stderr)
        return 2
    patterns_path = args.patterns
    if not patterns_path:
        import os
        patterns_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "references", "ai_patterns.md")
    try:
        with open(args.text, encoding="utf-8") as f:
            text = f.read()
        patterns = load_patterns(patterns_path)
    except (OSError, UnicodeError) as e:
        print("读取失败: %s" % e, file=sys.stderr)
        return 2

    hits = scan(text, patterns)
    result = {
        "ok": True,
        "pattern_count": len(patterns),
        "signal_count": sum(len(p["signals"]) for p in patterns),
        "hits": hits,
        "boundary": BOUNDARY,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("扫描 %d 条信号，命中 %d 处：" % (result["signal_count"], len(hits)))
        for h in hits:
            print("  第%d行 [%s %s] %r …%s…" % (h["line"], h["id"], h["name"], h["signal"], h["context"].strip()))
        print(BOUNDARY)
    return 0


if __name__ == "__main__":
    sys.exit(main())
