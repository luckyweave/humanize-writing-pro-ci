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
FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures.json")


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


def main():
    ap = argparse.ArgumentParser(description="fixtures 与文档一致性总入口")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        fx = json.load(open(FIXTURES, encoding="utf-8"))
    except (OSError, ValueError) as e:
        print("读取 fixtures 失败: %s" % e, file=sys.stderr)
        return 2

    fid = run_fidelity(fx["fidelity_check"])
    pro = run_protected(fx["protected_spans"])
    docs = run_docs()
    all_results = fid + pro
    passed = sum(1 for r in all_results if r["pass"]) + (1 if docs["pass"] else 0)
    total = len(all_results) + 1
    result = {
        "ok": passed == total,
        "passed": passed,
        "total": total,
        "fidelity_check": fid,
        "protected_spans": pro,
        "docs": docs,
        "failed": [r for r in all_results if not r["pass"]],
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("fixtures+文档自检: %d/%d 通过" % (passed, total))
        for r in result["failed"]:
            print("  FAIL %s %s: 期望 %d 得到 %d" % (r["id"], r["name"], r["expected"], r["got"]))
        if not docs["pass"]:
            print("  FAIL 文档自检: %s %s" % (docs["status"], docs.get("issues")))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
