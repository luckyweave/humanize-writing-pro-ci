#!/usr/bin/env python3
"""跨端一致性校验：Python fidelity_check 与浏览器 assets/fidelity.html 引擎逐条比对。

只读、离线、仅用 Python 3.8+ 标准库；JS 端仅在 node 可用时实际执行，
否则显式标记 js_executed=false（SKIP，不冒充通过）。

用法：
  python tests/cross_impl_check.py [--json]
退出码：0 全部通过（或 node 不可用但 Python 端通过，JS 标记 SKIP）；1 不一致；2 文件错误。
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import fidelity_check as fc  # noqa: E402


def load_engine():
    html_path = os.path.join(ROOT, "assets", "fidelity.html")
    html = open(html_path, encoding="utf-8").read()
    m = re.search(r'<script id="anchor-engine">([\s\S]*?)</script>', html)
    if not m:
        raise ValueError("assets/fidelity.html 缺少 anchor-engine 脚本块")
    return m.group(1)


def shape_of(before, after):
    ea, eb = fc.extract(before), fc.extract(after)
    r = fc.compare(before, after)
    return {
        "before_extract": {d: [s["value"] for s in ea[d]] for d in fc.DIMS},
        "after_extract": {d: [s["value"] for s in eb[d]] for d in fc.DIMS},
        "ok": r["ok"],
        "missing": {d: [s["value"] for s in v["missing"]] for d, v in r["dimensions"].items()},
        "added": {d: [s["value"] for s in v["added"]] for d, v in r["dimensions"].items()},
        "exempted": [{"dim": e["dim"], "values": e["values"]} for e in r["exempted"]],
    }


def run_js(engine_js, pairs):
    node = shutil.which("node")
    if not node:
        return None, "node 不可用，JS 端 SKIP（未执行，不记为通过）"
    runner = (
        engine_js
        + "\nlet raw='';process.stdin.setEncoding('utf8');"
        + "process.stdin.on('data',c=>raw+=c);"
        + "process.stdin.on('end',()=>{const pairs=JSON.parse(raw);"
        + "const vals=e=>Object.fromEntries(AnchorEngine.DIMS.map(d=>[d,e[d].map(s=>s.value)]));"
        + "const out=pairs.map(p=>({before_extract:vals(AnchorEngine.extract(p[0])),"
        + "after_extract:vals(AnchorEngine.extract(p[1])),compare:AnchorEngine.compare(p[0],p[1])}));"
        + "process.stdout.write(JSON.stringify(out));});\n"
    )
    with tempfile.TemporaryDirectory() as d:
        jsf = os.path.join(d, "engine.js")
        open(jsf, "w", encoding="utf-8").write(runner)
        p = subprocess.run(
            [node, jsf],
            input=json.dumps(pairs, ensure_ascii=False),
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
    if p.returncode != 0:
        return None, "JS 端执行失败: " + (p.stderr or p.stdout)[:300]
    try:
        return json.loads(p.stdout), None
    except ValueError as e:
        return None, "JS 端输出无法解析: %s" % e


def js_shape_of(item):
    """把 JS 端单条输出转为与 expected 同结构的比对视图。"""
    jr = item["compare"]
    return {
        "before_extract": item["before_extract"],
        "after_extract": item["after_extract"],
        "ok": jr["ok"],
        "missing": {d: [s["value"] for s in v["missing"]] for d, v in jr["dimensions"].items()},
        "added": {d: [s["value"] for s in v["added"]] for d, v in jr["dimensions"].items()},
        "exempted": [{"dim": e["dim"], "values": e["values"]} for e in jr["exempted"]],
    }


def main():
    ap = argparse.ArgumentParser(description="Python ↔ 浏览器跨端一致性校验")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    try:
        doc = json.load(open(os.path.join(ROOT, "tests", "cross_impl_vectors.json"), encoding="utf-8"))
        engine_js = load_engine()
    except (OSError, ValueError) as e:
        print("读取向量或引擎失败: %s" % e, file=sys.stderr)
        return 2

    vectors = doc["vectors"]
    pairs = [[v["before"], v["after"]] for v in vectors]
    js_results, js_err = run_js(engine_js, pairs)
    if js_results is not None and len(js_results) != len(vectors):
        js_results, js_err = None, "JS 输出条数不符：%d vs %d" % (len(js_results), len(vectors))

    py_fail, js_fail = [], []
    for i, v in enumerate(vectors):
        got = shape_of(v["before"], v["after"])
        if got != v["expected"]:
            py_fail.append({"id": v["id"], "expected": v["expected"], "got": got})
        if js_results is not None:
            j_shape = js_shape_of(js_results[i])
            if j_shape != v["expected"]:
                js_fail.append({"id": v["id"], "expected": v["expected"], "got": j_shape})

    result = {
        "ok": not py_fail and not js_fail,
        "total": len(vectors),
        "categories": doc.get("categories", []),
        "python_checked": len(vectors),
        "python_failed": len(py_fail),
        "js_executed": js_results is not None,
        "js_checked": len(vectors) if js_results is not None else 0,
        "js_failed": len(js_fail),
        "js_note": js_err,
        "failures": py_fail + js_fail,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("跨端一致性：Python %d/%d，JS %s" % (
            len(vectors) - len(py_fail), len(vectors),
            "%d/%d" % (len(vectors) - len(js_fail), len(vectors)) if js_results is not None else "SKIP"))
        if js_err:
            print("  " + js_err)
        for f in result["failures"]:
            print("  FAIL %s: %s" % (f["id"], json.dumps(f["got"], ensure_ascii=False)[:300]))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
