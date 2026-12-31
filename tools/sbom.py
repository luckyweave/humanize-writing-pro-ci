#!/usr/bin/env python3
"""发布清单（SBOM）生成与校验：把包内每个文件的字节数与 SHA256 绑定到版本。

只读源码、只写 skill-sbom.json 与 SHA256SUMS；仅标准库、离线。
自引用处理：skill-sbom.json 不哈希自身，其余包内文件 100% 覆盖；发布 zip 的
SHA256 由 tools/release.py 写入 SHA256SUMS，由本脚本 --verify 一起核对。

用法：
  python tools/sbom.py --generate [--root 目录] [--out 文件]
  python tools/sbom.py --verify <zip> [--sums SHA256SUMS]
  python tools/sbom.py --selftest
退出码：0 通过；1 校验失败；2 参数或文件错误。
"""

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
import release  # noqa: E402  —— 复用发布排除规则，保证 SBOM 与 zip 集合一致

SELF_NAME = "skill-sbom.json"
PREFIX = "humanize-writing-pro/"


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest().upper()


def collect_entries(root):
    """返回 [(包内相对路径, 绝对路径)]，与 release.collect() 使用同一排除规则。"""
    out = []
    for r, dirs, fs in os.walk(root):
        dirs[:] = [d for d in dirs if d not in release.BAD_DIRS]
        rel_dir = os.path.relpath(r, root)
        for f in fs:
            if f in release.EXCLUDE or f in release.BAD_FILES or f.endswith(release.BAD_SUFFIX):
                continue
            if f == SELF_NAME and rel_dir == ".":
                continue  # 自引用不参与哈希
            rel = f if rel_dir == "." else os.path.join(rel_dir, f).replace("\\", "/")
            out.append((rel, os.path.join(r, f)))
    return sorted(out, key=lambda x: x[0])


def read_version(root):
    path = os.path.join(root, "SKILL.md")
    if not os.path.isfile(path):
        return None
    head = open(path, encoding="utf-8").read().split("---", 2)
    if len(head) < 2:
        return None
    m = re.search(r"^version:\s*([0-9][0-9A-Za-z.\-]*)\s*$", head[1], re.M)
    return m.group(1) if m else None


def build_sbom(root):
    entries = collect_entries(root)
    files = []
    for rel, fp in entries:
        data = open(fp, "rb").read()
        files.append({"path": rel, "bytes": len(data), "sha256": sha256_bytes(data)})
    return {
        "schema_version": "1.0",
        "name": "humanize-writing-pro",
        "version": read_version(root),
        "hash_algorithm": "SHA-256",
        "generated_by": "tools/sbom.py --generate",
        "self_exclusion": SELF_NAME + " 不哈希自身；发布 zip 的 SHA256 见 SHA256SUMS",
        "file_count": len(files),
        "total_bytes": sum(f["bytes"] for f in files),
        "files": files,
    }


def verify_sbom(sbom, zip_path, sums_path=None):
    """逐项比对 SBOM 与 zip；返回 issues 列表（空列表表示通过）。"""
    issues = []
    if not os.path.isfile(zip_path):
        return ["zip 不存在: " + zip_path]
    with zipfile.ZipFile(zip_path) as z:
        actual = {}
        for info in z.infolist():
            if info.is_dir():
                continue
            name = info.filename
            if name.startswith(PREFIX):
                name = name[len(PREFIX):]
            actual[name] = (len(z.read(info)), sha256_bytes(z.read(info)))
    expected = {f["path"]: (f["bytes"], f["sha256"]) for f in sbom["files"]}
    for name in sorted(set(expected) - set(actual)):
        issues.append("zip 缺失: " + name)
    for name in sorted(set(actual) - set(expected)):
        if name == SELF_NAME:
            continue
        issues.append("zip 多出未登记文件: " + name)
    for name in sorted(set(expected) & set(actual)):
        if expected[name] != actual[name]:
            issues.append("内容不一致: " + name)
    if SELF_NAME not in actual:
        issues.append("zip 缺少 " + SELF_NAME)
    if sbom.get("file_count") != len(sbom["files"]):
        issues.append("file_count 与 files 长度不符")
    if sbom.get("total_bytes") != sum(f["bytes"] for f in sbom["files"]):
        issues.append("total_bytes 与 files 汇总不符")

    if sums_path:
        if not os.path.isfile(sums_path):
            issues.append("SHA256SUMS 不存在: " + sums_path)
        else:
            want = sha256_bytes(open(zip_path, "rb").read())
            line = open(sums_path, encoding="utf-8").read().strip().splitlines()
            matched = any(l.upper().startswith(want + " ") for l in line if l.strip())
            if not matched:
                issues.append("zip 的 SHA256 与 SHA256SUMS 不一致")
    return issues


def run_selftest():
    issues = []
    with tempfile.TemporaryDirectory() as td:
        src = os.path.join(td, "src")
        os.makedirs(os.path.join(src, "tools"))
        open(os.path.join(src, "SKILL.md"), "w", encoding="utf-8").write("---\nversion: 9.9.9\n---\n# demo\n")
        open(os.path.join(src, "tools", "sbom.py"), "w", encoding="utf-8").write("print('ok')\n")
        sb = build_sbom(src)
        zp = os.path.join(td, "demo.zip")
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            for rel, _fp in collect_entries(src):
                z.writestr(PREFIX + rel, open(os.path.join(src, rel), "rb").read())
            z.writestr(PREFIX + SELF_NAME, "{}")
        if verify_sbom(sb, zp):
            issues.append("selftest 正例未通过")
        # 篡改负例
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            for rel, _fp in collect_entries(src):
                data = open(os.path.join(src, rel), "rb").read()
                if rel == "SKILL.md":
                    data += b" "
                z.writestr(PREFIX + rel, data)
            z.writestr(PREFIX + SELF_NAME, "{}")
        if not verify_sbom(sb, zp):
            issues.append("selftest 篡改负例未被抓到")
    return 2 - len(issues), len(issues), issues


def main():
    ap = argparse.ArgumentParser(description="SBOM 生成与发布校验")
    ap.add_argument("--generate", action="store_true")
    ap.add_argument("--verify", metavar="ZIP")
    ap.add_argument("--sums", metavar="FILE")
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--out", default=os.path.join(ROOT, SELF_NAME))
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        p, f, details = run_selftest()
        print(json.dumps({"passed": p, "failed": f, "details": details}, ensure_ascii=False) if args.json
              else "selftest: %d passed, %d failed%s" % (p, f, (" " + str(details)) if details else ""))
        return 0 if f == 0 and not details else 1

    if args.generate:
        sb = build_sbom(args.root)
        with open(args.out, "w", encoding="utf-8", newline="\n") as f:
            json.dump(sb, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print("SBOM 已生成：%s（%d 文件，%d 字节）" % (args.out, sb["file_count"], sb["total_bytes"]))
        return 0

    if args.verify:
        sb_path = os.path.join(args.root, SELF_NAME)
        if not os.path.isfile(sb_path):
            print("SBOM 不存在: " + sb_path, file=sys.stderr)
            return 2
        sb = json.load(open(sb_path, encoding="utf-8"))
        issues = verify_sbom(sb, args.verify, args.sums)
        if issues:
            for i in issues:
                print("FAIL " + i, file=sys.stderr)
            return 1
        print("SBOM 校验通过：%d 文件逐项一致%s" % (
            sb["file_count"], "，zip SHA256 与 SHA256SUMS 一致" if args.sums else ""))
        return 0

    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
