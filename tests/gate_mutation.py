#!/usr/bin/env python3
"""门禁变异测试 + fuzz：验证每个抽取维度、每类受保护片段都有必 FAIL 负例。

只读、离线、仅用 Python 3.8+ 标准库。
- fidelity_check：7 个维度各 1 个负例，要求 ok=False 且差异落在预期维度；
- protected_spans：8 类受保护片段各 1 个负例，要求 ok=False 且报告出现预期 kind；
- fuzz：空文本、超长、只有数字、引号不配对、CRLF/LF/BOM 混合等，要求不崩溃且输出可 JSON 序列化。

用法：
  python tests/gate_mutation.py [--json]
退出码：0 全部杀死且 fuzz 干净；1 有漏杀或 fuzz 异常；2 文件错误。
"""

import argparse
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import fidelity_check as fc  # noqa: E402
import protected_spans as ps  # noqa: E402

FIDELITY_MUTANTS = [
    ("number", "数字被篡改", "共核对 27 份资料。", "共核对 25 份资料。", "27 份"),
    ("date", "日期被篡改", "报告于 2026-12-25 发布。", "报告于 2026-12-26 发布。", "2026-12-25"),
    ("quote", "直接引语被删", "他说「今日已补齐」。", "他说今日已补齐。", "「今日已补齐」"),
    ("negation", "否定被翻转", "所有数据均未脱敏，存在风险。", "所有数据已脱敏，存在风险。", "未"),
    ("limiter", "一律被改建议", "一律禁止导出，例外需审批。", "建议禁止导出，例外需审批。", "一律"),
    ("strength", "显著降级为有所", "命中率显著提升，列表变快。", "命中率有所提升，列表变快。", "显著"),
    ("proper", "书名号专名被删", "详见《写作原则》。", "详见相关文档。", "《写作原则》"),
]

BASE = """---
title: 记账
---
# 简易脚本
## 功能说明
正文一段，保持自然。

预算上限：800 元/月，见 [预算表](#预算表)。
配置见 id="budget" 与 #note-1 与 [[#sec2]]。
行内 `code` 与路径 D:/data/budget.json 及 https://example.com/a.md 原样。

| 项 | 值 |
|---|---|
| 上限 | 800 |

```python
budget = 800
print("x")
```
"""

PROTECTED_MUTANTS = [
    ("fence", "代码块内容被改", "budget = 800", "budget = 900"),
    ("inline_code", "行内代码被改", "`code`", "`code2`"),
    ("url", "URL 被改", "https://example.com/a.md", "https://example.com/b.md"),
    ("path", "路径被改", "D:/data/budget.json", "D:/data/budget2.json"),
    ("yaml", "front matter 被改", "title: 记账", "title: 预算"),
    ("table_row", "表格数据行被改", "| 上限 | 800 |", "| 上限 | 900 |"),
    ("id", "显式 ID 被改", 'id="budget"', 'id="budget2"'),
    ("heading", "标题层级被改", "## 功能说明", "### 功能说明"),
]

FUZZ_CASES = [
    ("空文本", "", ""),
    ("空对非空", "", "正文只有一句。"),
    ("超长文本", "数据核对 " * 4000, "数据核对 " * 3999 + "数据校核 "),
    ("只有数字", "1234567890 11.5 １２３ 0.01", "1234567890 11.5 １２３ 0.02"),
    ("引号不配对", "他说「今日已补齐，随后离开。", "他说今日已补齐，随后离开。"),
    ("书名号不配对", "详见《写作原则，随后归档。", "详见写作原则，随后归档。"),
    ("CRLF/LF/BOM 混合", "\ufeff第一段\r\n第二段\n他说「好」\r", "\ufeff第一段\n第二段\r\n他说「好」\r"),
    ("只有标点", "，。；：！？「」《》", "，。；：！？「」"),
    ("代码块不配对", "```python\nbudget = 800\n", "```python\nbudget = 900\n"),
]


def run():
    mutations, killed, details = 0, 0, []
    for dim, name, before, after, target in FIDELITY_MUTANTS:
        mutations += 1
        r = fc.compare(before, after)
        d = r["dimensions"].get(dim)
        hit = (not r["ok"]) and d is not None and (
            any(s["value"] == target for s in d["missing"]) or
            any(s["value"] == target for s in d["added"])
        )
        if hit:
            killed += 1
        else:
            details.append("漏杀 fidelity[%s] %s：期望命中维 %s 的 %r，实际 %s" % (
                dim, name, dim, target, json.dumps(r["dimensions"], ensure_ascii=False)))

    for kind, name, old, new in PROTECTED_MUTANTS:
        mutations += 1
        r = ps.compare(BASE, BASE.replace(old, new))
        hit = (not r["ok"]) and any(
            x["kind"] == kind for x in r["report"].get("removed", []) + r["report"].get("added", [])
        )
        if hit:
            killed += 1
        else:
            details.append("漏杀 protected[%s] %s：实际 %s" % (
                kind, name, json.dumps(r["report"], ensure_ascii=False)))

    fuzz_ok, fuzz_details = 0, []
    for name, before, after in FUZZ_CASES:
        try:
            rf = fc.compare(before, after)
            rp = ps.compare(before, after)
            json.dumps(rf, ensure_ascii=False)
            json.dumps(rp, ensure_ascii=False)
            assert isinstance(rf["ok"], bool) and isinstance(rp["ok"], bool)
            fuzz_ok += 1
        except Exception as e:
            fuzz_details.append("%s: %s: %s" % (name, type(e).__name__, e))

    return {
        "ok": killed == mutations and fuzz_ok == len(FUZZ_CASES),
        "kill_rate": "%d/%d" % (killed, mutations),
        "killed": killed, "mutations": mutations,
        "fidelity_dimensions": [x[0] for x in FIDELITY_MUTANTS],
        "protected_kinds": [x[0] for x in PROTECTED_MUTANTS],
        "fuzz": "%d/%d" % (fuzz_ok, len(FUZZ_CASES)),
        "fuzz_cases": [x[0] for x in FUZZ_CASES],
        "failures": details + fuzz_details,
    }


def main():
    ap = argparse.ArgumentParser(description="门禁变异测试 + fuzz")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    r = run()
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
    else:
        print("变异杀死率 %s；fuzz %s" % (r["kill_rate"], r["fuzz"]))
        for f in r["failures"]:
            print("  FAIL " + f)
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
