#!/usr/bin/env python3
"""轻量证据工具集（evidence_kit-lite）：统一结果/错误结构、fixture runner 与校验和辅助。

只读、离线、仅用 Python 3.8+ 标准库。供 claims_check.py 与 tests/doc_check.py 复用，
不引入重结构、不联网、不起子进程、不读凭据。

用法：
  python scripts/evidence_kit.py --selftest [--json]
  python scripts/evidence_kit.py --sha256 文件路径

退出码：0 全过；1 失败；2 参数或文件错误。
"""

import argparse
import hashlib
import json
import os
import sys

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_ERROR = 2


def ok(data=None):
    """统一成功结构。"""
    payload = {"ok": True}
    if data is not None:
        payload["data"] = data
    return EXIT_OK, payload


def fail(message, code=EXIT_FAIL, file=None, claim_id=None):
    """统一失败结构：始终带 code / message，可选 file / claim_id 便于定位。"""
    error = {"code": code, "message": message}
    if file:
        error["file"] = file
    if claim_id:
        error["claim_id"] = claim_id
    return code, {"ok": False, "error": error}


def run_fixtures(cases, runner):
    """复用 fixture runner：runner(case) 返回 (exit_code, detail)。

    case 需含 id / name / expected_exit；期望退出码与实际一致记为通过。
    """
    results = []
    for c in cases:
        try:
            code, detail = runner(c)
        except Exception as e:
            code, detail = EXIT_ERROR, str(e)
        if code not in (EXIT_OK, EXIT_FAIL, EXIT_ERROR):
            code, detail = EXIT_ERROR, "非法退出码 %r" % (code,)
        results.append({
            "id": c.get("id", ""),
            "name": c.get("name", ""),
            "expected": c.get("expected_exit"),
            "got": code,
            "pass": code == c.get("expected_exit"),
            "detail": detail,
        })
    passed = sum(1 for r in results if r["pass"])
    return {"passed": passed, "failed": len(results) - passed,
            "total": len(results), "results": results}


def sha256_file(path):
    """逐块读取并返回大写 SHA256；读取失败返回 None。"""
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            while True:
                chunk = f.read(65536)
                if not chunk:
                    break
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest().upper()


def verify_sums(sums_path, base_dir=None):
    """校验 SHA256SUMS 中每行 `HASH  FILENAME`，返回统一结构。"""
    base = base_dir if base_dir is not None else os.path.dirname(os.path.abspath(sums_path))
    try:
        with open(sums_path, encoding="utf-8") as f:
            lines = [ln.rstrip("\r\n") for ln in f if ln.strip()]
    except OSError as e:
        return fail("读取校验和文件失败: %s" % e, EXIT_ERROR, file=sums_path)
    checked, bad = 0, []
    for ln in lines:
        parts = ln.split("  ", 1)
        if len(parts) != 2:
            bad.append({"line": ln, "reason": "格式错误"})
            continue
        expected, name = parts[0].upper(), parts[1]
        got = sha256_file(os.path.join(base, name))
        checked += 1
        if got != expected:
            bad.append({"line": ln, "expected": expected, "got": got})
    if bad:
        code, payload = fail("校验和不匹配 %d/%d" % (len(bad), checked), EXIT_FAIL, file=sums_path)
        payload["error"]["mismatches"] = bad
        return code, payload
    return ok({"checked": checked})


def run_selftest():
    passed, failed, details = 0, 0, []

    def check(name, cond, msg=""):
        nonlocal passed, failed
        if cond:
            passed += 1
        else:
            failed += 1
            details.append("%s: %s" % (name, msg))

    code, payload = ok({"n": 1})
    check("ok 结构", code == EXIT_OK and payload["ok"] is True and payload["data"]["n"] == 1, str(payload))
    code, payload = fail("差异", EXIT_FAIL, file="a.md", claim_id="C01")
    check("fail 结构", code == EXIT_FAIL and payload["error"]["file"] == "a.md"
          and payload["error"]["claim_id"] == "C01" and payload["ok"] is False, str(payload))
    code, payload = fail("参数错误", EXIT_ERROR)
    check("错误码 2", code == EXIT_ERROR and payload["error"]["code"] == EXIT_ERROR, str(payload))

    cases = [
        {"id": "P1", "name": "正例", "expected_exit": 0, "exit": 0},
        {"id": "N1", "name": "负例", "expected_exit": 1, "exit": 1},
    ]
    r = run_fixtures(cases, lambda c: (c["exit"], ""))
    check("fixture runner 计数", r["passed"] == 2 and r["failed"] == 0 and r["total"] == 2, str(r))
    r_bad = run_fixtures([dict(cases[0], expected_exit=1)], lambda c: (c["exit"], ""))
    check("fixture runner 负例", r_bad["failed"] == 1 and r_bad["results"][0]["pass"] is False, str(r_bad))
    r_exc = run_fixtures([dict(cases[0], expected_exit=2)], lambda c: (_ for _ in ()).throw(ValueError("x")))
    check("fixture runner 异常收敛", r_exc["passed"] == 1 and r_exc["results"][0]["got"] == EXIT_ERROR, str(r_exc))

    self_path = os.path.abspath(__file__)
    check("sha256 稳定", sha256_file(self_path) == sha256_file(self_path), "")
    check("sha256 缺文件", sha256_file(self_path + ".not-exist") is None, "")

    return passed, failed, details


def main():
    ap = argparse.ArgumentParser(description="轻量证据工具集")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--sha256", metavar="FILE", help="输出单个文件的 SHA256")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        passed, failed, details = run_selftest()
        out = {"passed": passed, "failed": failed, "details": details}
        print(json.dumps(out, ensure_ascii=False, indent=2) if args.json
              else "selftest: %d passed, %d failed%s" % (
                  passed, failed, ("\n" + "\n".join(details)) if details else ""))
        return EXIT_OK if failed == 0 else EXIT_FAIL

    if args.sha256:
        d = sha256_file(args.sha256)
        if d is None:
            code, payload = fail("文件不存在或不可读", EXIT_ERROR, file=args.sha256)
        else:
            code, payload = ok({"sha256": d, "file": args.sha256})
        print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else
              (d if code == EXIT_OK else "ERROR: " + payload["error"]["message"]))
        return code

    ap.print_help()
    return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
