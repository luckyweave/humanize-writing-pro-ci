#!/usr/bin/env python3
"""测试总入口：跑 fixtures 正向/负向用例 + 文档一致性自检。

只读、离线、仅用 Python 3.8+ 标准库。
用法：python tests/doc_check.py [--json]
退出码：0 全过；1 有失败；2 参数或文件错误。
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SCRIPTS = os.path.join(ROOT, "scripts")
TESTS = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(TESTS, "fixtures.json")
CORPUS = os.path.join(TESTS, "anchor_corpus.json")
sys.path.insert(0, SCRIPTS)
import fidelity_check as fc  # noqa: E402


def run_script(script, args):
    cmd = [sys.executable, os.path.join(SCRIPTS, script)] + args
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout, p.stderr


def apply_replace(base, spec):
    if spec == "SAME":
        return base
    if spec.startswith("REMOVE:"):
        return base.replace(spec[len("REMOVE:"):] + "\n", "")
    if "→" in spec:
        old, new = spec.split("→", 1)
        return base.replace(old, new)
    return spec


def run_fidelity(cases):
    results = []
    for group in ("negative", "positive"):
        for c in cases[group]:
            with tempfile.TemporaryDirectory() as d:
                bf = os.path.join(d, "before.md")
                af = os.path.join(d, "after.md")
                open(bf, "w", encoding="utf-8").write(c["before"])
                open(af, "w", encoding="utf-8").write(c["after"])
                code, out, err = run_script("fidelity_check.py", ["--before", bf, "--after", af, "--json"])
                ok = code == c["expected_exit"]
                results.append({"id": c["id"], "name": c["name"], "group": group,
                                "expected": c["expected_exit"], "got": code, "pass": ok})
    return results


def run_protected(cases):
    base = cases["base"]
    results = []
    for group in ("positive", "negative"):
        for c in cases[group]:
            with tempfile.TemporaryDirectory() as d:
                bf = os.path.join(d, "before.md")
                af = os.path.join(d, "after.md")
                open(bf, "w", encoding="utf-8").write(base)
                open(af, "w", encoding="utf-8").write(apply_replace(base, c["after"]))
                code, out, err = run_script("protected_spans.py", ["--before", bf, "--after", af, "--json"])
                ok = code == c["expected_exit"]
                results.append({"id": c["id"], "name": c["name"], "group": group,
                                "expected": c["expected_exit"], "got": code, "pass": ok})
    return results


def run_docs():
    code, out, err = run_script("check_environment.py", ["--docs", "--json"])
    try:
        data = json.loads(out)
    except Exception:
        return {"pass": False, "status": "parse_error", "raw": out[:200], "stderr": err[:200]}
    return {"pass": data.get("status") == "ready" and data.get("docs", {}).get("ok", False),
            "status": data.get("status"), "issues": data.get("docs", {}).get("issues", [])}


def run_corpus(corpus):
    """锚点语料库校验：14 组正例按预期通过/失败 + 20 条陷阱必 FAIL。"""
    results = []
    for c in corpus["positive"]:
        r = fc.compare(c["before"], c["after"])
        ea, eb = fc.extract(c["before"]), fc.extract(c["after"])
        dims_a = {d: [s["value"] for s in v] for d, v in ea.items()}
        dims_b = {d: [s["value"] for s in v] for d, v in eb.items()}
        anchor_ok = all(
            dims_a.get(m["dim"], []) and m["before"] in dims_a[m["dim"]]
            and dims_b.get(m["dim"], []) and m["after"] in dims_b[m["dim"]]
            for m in c["anchor_map"]
        )
        ok = (r["ok"] == c["expected_ok"]) and anchor_ok
        results.append({"id": c["id"], "name": c["genre"], "group": "corpus_positive",
                        "expected": "pass" if c["expected_ok"] else "diff",
                        "got": "pass" if r["ok"] else "diff", "pass": ok,
                        "anchor_map_ok": anchor_ok})
    for c in corpus["traps"]:
        r = fc.compare(c["before"], c["after"])
        got_missing = {d: [s["value"] for s in v["missing"]] for d, v in r["dimensions"].items() if v["missing"]}
        got_added = {d: [s["value"] for s in v["added"]] for d, v in r["dimensions"].items() if v["added"]}
        ok = (not r["ok"]) and sorted(r["dimensions"]) == c["expected_dimensions"] \
            and got_missing == c["expected_missing"] and got_added == c["expected_added"]
        results.append({"id": c["id"], "name": c["description"], "group": "corpus_trap",
                        "expected": "fail", "got": "pass" if r["ok"] else "fail", "pass": ok})
    return results


def main():
    ap = argparse.ArgumentParser(description="fixtures 与文档一致性总入口")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        fx = json.load(open(FIXTURES, encoding="utf-8"))
    except (OSError, ValueError) as e:
        print("读取 fixtures 失败: %s" % e, file=sys.stderr)
        return 2

    try:
        corpus = json.load(open(CORPUS, encoding="utf-8"))
    except (OSError, ValueError) as e:
        print("读取锚点语料库失败: %s" % e, file=sys.stderr)
        return 2

    fid = run_fidelity(fx["fidelity_check"])
    pro = run_protected(fx["protected_spans"])
    cor = run_corpus(corpus)
    docs = run_docs()
    all_results = fid + pro + cor
    passed = sum(1 for r in all_results if r["pass"]) + (1 if docs["pass"] else 0)
    total = len(all_results) + 1
    result = {
        "ok": passed == total,
        "passed": passed,
        "total": total,
        "fidelity_check": fid,
        "protected_spans": pro,
        "anchor_corpus": cor,
        "docs": docs,
        "failed": [r for r in all_results if not r["pass"]],
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("fixtures+锚点语料库+文档自检: %d/%d 通过" % (passed, total))
        for r in result["failed"]:
            print("  FAIL %s %s: 期望 %s 得到 %s" % (r["id"], r["name"], r["expected"], r["got"]))
        if not docs["pass"]:
            print("  FAIL 文档自检: %s %s" % (docs["status"], docs.get("issues")))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
