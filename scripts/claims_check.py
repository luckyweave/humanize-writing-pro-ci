#!/usr/bin/env python3
"""声明台账校验：核对版本号、信号数、引用数、示例组数、fixtures 数、体积基线等。

只读、离线、仅用 Python 3.8+ 标准库。改错任一数字即失败并点名 file + claim_id。
每条声明可带 scope：package（默认，发布包内必需）或 repo（仅源码仓库有效，发布包内缺失时跳过并标注）。
用法：
  python scripts/claims_check.py [--json] [--selftest]
退出码：0 全部一致；1 有漂移；2 参数或文件错误。
"""

import argparse
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
CLAIMS = os.path.join(ROOT, "claims.json")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import evidence_kit as ek  # noqa: E402


def read_text(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return f.read()


def json_value(rel, path):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        data = json.load(f)
    cur = data
    for seg in path.split("."):
        if seg == "length" and isinstance(cur, (list, dict, str)):
            cur = len(cur)
        elif isinstance(cur, dict) and seg in cur:
            cur = cur[seg]
        else:
            raise KeyError(path)
    return cur


def actual_of(c):
    rel, kind = c["file"], c["kind"]
    if kind == "frontmatter_version":
        head = read_text(rel).split("---", 2)
        if len(head) < 2:
            return None
        m = re.search(r"^version:\s*([0-9][0-9A-Za-z.\-]*)\s*$", head[1], re.M)
        return m.group(1) if m else None
    if kind == "contains":
        return c["needle"] in read_text(rel)
    if kind == "regex_count":
        return len(re.findall(c["pattern"], read_text(rel)))
    if kind == "dir_file_count":
        d = os.path.join(ROOT, rel)
        suffix = c.get("suffix", "")
        return len([f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f)) and f.endswith(suffix)])
    if kind == "file_lines":
        return read_text(rel).count("\n")
    if kind == "file_bytes":
        return len(read_text(rel).encode("utf-8"))
    if kind == "json_value":
        return json_value(rel, c["path"])
    raise ValueError("未知校验类型: %s" % kind)


def check_one(c):
    try:
        got = actual_of(c)
    except Exception as e:
        return False, "file=%s claim_id=%s 读取失败: %s" % (c["file"], c["id"], e)
    if got != c["expected"]:
        return False, "file=%s claim_id=%s (%s) 期望 %r，实际 %r" % (
            c["file"], c["id"], c["name"], c["expected"], got)
    return True, None


def check_one_scoped(c):
    """返回 (pass|fail|skip, 说明)。repo 声明在文件缺失时跳过，不冒充通过。"""
    if c.get("scope") == "repo" and not os.path.exists(os.path.join(ROOT, c["file"])):
        return "skip", "file=%s claim_id=%s 仓库内声明，发布包跳过" % (c["file"], c["id"])
    ok, msg = check_one(c)
    return ("pass" if ok else "fail"), msg


def run_selftest():
    doc = json.load(open(CLAIMS, encoding="utf-8"))
    passed, failed, details = 0, 0, []
    for c in doc["claims"]:
        status, msg = check_one_scoped(c)
        if status in ("pass", "skip"):
            passed += 1
        else:
            failed += 1
            details.append(msg)
    # 负例：篡改一个期望值，必须报错且点名 file + claim_id
    target = doc["claims"][6]
    mutated = dict(target, expected=target["expected"] + 1)
    ok, msg = check_one(mutated)
    selftest_negative = (not ok) and (target["file"] in (msg or "")) and (target["id"] in (msg or ""))
    if selftest_negative:
        passed += 1
    else:
        failed += 1
        details.append("负例未拦住篡改: %s" % msg)
    # 负例：包内必需声明缺文件必须失败；repo 声明缺文件必须跳过
    missing_pkg = dict(target, file="__不存在的文件__.md", scope="package")
    missing_repo = dict(target, file="__不存在的文件__.md", scope="repo")
    s1, _ = check_one_scoped(missing_pkg)
    s2, _ = check_one_scoped(missing_repo)
    if s1 == "fail" and s2 == "skip":
        passed += 1
    else:
        failed += 1
        details.append("scope 负例未通过: package=%s repo=%s" % (s1, s2))
    return passed, failed, details


def main():
    ap = argparse.ArgumentParser(description="声明台账校验")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        passed, failed, details = run_selftest()
        out = {"passed": passed, "failed": failed, "details": details}
        print(json.dumps(out, ensure_ascii=False, indent=2) if args.json
              else "selftest: %d passed, %d failed\n%s" % (passed, failed, "\n".join(details)))
        return 0 if failed == 0 else 1

    try:
        doc = json.load(open(CLAIMS, encoding="utf-8"))
    except (OSError, ValueError) as e:
        print("读取 claims.json 失败: %s" % e, file=sys.stderr)
        return 2

    failures, skipped = [], []
    for c in doc["claims"]:
        status, msg = check_one_scoped(c)
        if status == "fail":
            failures.append(msg)
        elif status == "skip":
            skipped.append(msg)
    checked = len(doc["claims"]) - len(skipped)
    result = {
        "ok": not failures,
        "checked": checked,
        "skipped": len(skipped),
        "total": len(doc["claims"]),
        "failed": len(failures),
        "failures": failures,
        "skipped_details": skipped,
        "errors": [ek.fail(f)[1]["error"] for f in failures],
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print("声明台账校验: %d/%d 一致（仓库内跳过 %d 条）" %
              (checked - len(failures), checked, len(skipped)))
        for s in skipped:
            print("  SKIP " + s)
        for f in failures:
            print("  FAIL " + f)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
