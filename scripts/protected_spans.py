#!/usr/bin/env python3
"""文件改写保护核验：比对原文件与改写文件中受保护片段是否原样保留。

只读、离线、仅用 Python 3.8+ 标准库。
保护对象：围栏代码块、行内代码、路径/URL、YAML front matter、表格数据行、
显式 ID、标题的文字/层级/数量。
输出是线索不是判决；脚本不自动改稿。

用法：
  python protected_spans.py --before 原文件.md --after 新文件.md [--json]
  python protected_spans.py --selftest

退出码：0 无变化；1 有受保护片段被改/删/增；2 参数或文件错误。
"""

import argparse
import json
import re
import sys
from collections import Counter

BOUNDARY = (
    "线索不是判决：仅比对可机器判定的受保护片段；脚本不判断正文改写质量，"
    "也不自动改稿。标题数量/层级按文本汲取值比对，语义等价的重写需人工复核。"
)


def _mk(kind, value, context=""):
    return {"kind": kind, "value": value, "context": context}


def _norm(s):
    return s.replace("\r\n", "\n").strip("\n")


def extract(text):
    t = _norm(text)
    out = []

    # 围栏代码块（含语言标记与内部全文）
    for m in re.finditer(r"(?ms)^```[^\n]*\n.*?^```[ \t]*$", t):
        out.append(_mk("fence", m.group(0), ""))

    # 行内代码
    for m in re.finditer(r"`[^`\n]+`", t):
        out.append(_mk("inline_code", m.group(0), ""))

    # URL
    for m in re.finditer(r"https?://[^\s<>)\"']+", t):
        out.append(_mk("url", m.group(0), ""))

    # 路径（含常见扩展名或显式斜杠）
    for m in re.finditer(r"(?<![\w/])(?:[A-Za-z]:[\\/]|/|\.\/|~\/)[\w./\\-]+\.[A-Za-z0-9]{1,6}\b", t):
        out.append(_mk("path", m.group(0), ""))

    # YAML front matter
    if t.startswith("---\n"):
        end = t.find("\n---", 4)
        if end != -1:
            out.append(_mk("yaml", t[:end + 4], ""))

    # 表格数据行（| 开头且含 | 分隔，排除分隔行）
    for line in t.splitlines():
        s = line.strip()
        if s.startswith("|") and s.endswith("|") and not re.fullmatch(r"[|\-: ]+", s):
            out.append(_mk("table_row", s, ""))

    # 显式 ID
    for m in re.finditer(r"(?:\bid\s*=\s*[\"'][^\"']+[\"']|#\{#[A-Za-z0-9_-]+\}|\[#[A-Za-z0-9_-]+\])", t):
        out.append(_mk("id", m.group(0), ""))

    # 标题：文字 + 层级
    for m in re.finditer(r"(?m)^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$", t):
        out.append(_mk("heading", "%s %s" % (len(m.group(1)), m.group(2).strip()), ""))

    return out


def compare(before, after):
    a, b = extract(before), extract(after)
    ca = Counter((x["kind"], x["value"]) for x in a)
    cb = Counter((x["kind"], x["value"]) for x in b)
    removed = list((ca - cb).elements())
    added = list((cb - ca).elements())

    # 标题数量变化单独提示
    ha = [x for x in a if x["kind"] == "heading"]
    hb = [x for x in b if x["kind"] == "heading"]
    heading_delta = len(hb) - len(ha)

    report = {}
    if removed:
        report["removed"] = [{"kind": k, "value": v} for k, v in removed]
    if added:
        report["added"] = [{"kind": k, "value": v} for k, v in added]
    if heading_delta:
        report["heading_count_delta"] = heading_delta

    return {
        "ok": not report,
        "report": report,
        "summary": {
            "protected_spans_before": len(a),
            "protected_spans_after": len(b),
            "removed": len(removed),
            "added": len(added),
            "heading_count_delta": heading_delta,
        },
        "boundary": BOUNDARY,
    }


def render_text(result):
    if result["ok"]:
        return "保护核验通过：受保护片段逐项保留。\n" + BOUNDARY
    lines = ["保护核验发现差异（线索，不是判决）："]
    for x in result["report"].get("removed", []):
        lines.append("  被改/删除 [%s] %r" % (x["kind"], x["value"]))
    for x in result["report"].get("added", []):
        lines.append("  新增 [%s] %r" % (x["kind"], x["value"]))
    if "heading_count_delta" in result["report"]:
        lines.append("  标题数量变化: %+d" % result["report"]["heading_count_delta"])
    lines.append("\n" + BOUNDARY)
    return "\n".join(lines)


def run_selftest():
    base = """---
title: 记账
---
# 简易脚本
## 功能说明
正文一段，保持自然。

预算上限：800 元/月，见 [预算表](#预算表)。

| 项 | 值 |
|---|---|
| 上限 | 800 |

```python
budget = 800
print("x")
```
行内 `code` 与 https://example.com/a.md 原样。
"""
    cases = [
        ("正-无变化", base, base, 0),
        ("正-仅改正文", base, base.replace("正文一段，保持自然。", "正文写得自然些。"), 0),
        ("正-正文增删", base, base.replace("正文一段，保持自然。\n", ""), 0),
        ("正-标点调整", base, base.replace("预算上限：", "预算上限:"), 0),
        ("负-URL 被改", base, base.replace("https://example.com/a.md", "https://example.com/b.md"), 1),
        ("负-代码块被改", base, base.replace("budget = 800", "budget = 900"), 1),
        ("负-标题层级变", base, base.replace("## 功能说明", "### 功能说明"), 1),
        ("负-表格行被改", base, base.replace("| 上限 | 800 |", "| 上限 | 900 |"), 1),
        ("负-行内代码被改", base, base.replace("`code`", "`code2`"), 1),
        ("负-标题被删", base, base.replace("## 功能说明\n", ""), 1),
    ]
    passed, failed, details = 0, 0, []
    for name, before, after, expected in cases:
        r = compare(before, after)
        code = 0 if r["ok"] else 1
        if code == expected:
            passed += 1
        else:
            failed += 1
            details.append("%s: 期望 %d 得到 %d, %s" % (name, expected, code, json.dumps(r["report"], ensure_ascii=False)))
    return passed, failed, details


def main():
    ap = argparse.ArgumentParser(description="文件改写保护核验（线索不是判决）")
    ap.add_argument("--before")
    ap.add_argument("--after")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        passed, failed, details = run_selftest()
        out = {"passed": passed, "failed": failed, "details": details}
        print(json.dumps(out, ensure_ascii=False, indent=2) if args.json else
              "selftest: %d passed, %d failed\n%s" % (passed, failed, "\n".join(details)))
        return 0 if failed == 0 else 1

    if not args.before or not args.after:
        print("需要 --before 与 --after，或用 --selftest", file=sys.stderr)
        return 2
    try:
        with open(args.before, encoding="utf-8") as f:
            before = f.read()
        with open(args.after, encoding="utf-8") as f:
            after = f.read()
    except (OSError, UnicodeError) as e:
        print("文件读取失败: %s" % e, file=sys.stderr)
        return 2

    result = compare(before, after)
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else render_text(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
