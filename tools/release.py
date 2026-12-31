#!/usr/bin/env python3
"""发布打包门禁：版本一致性 → 重建 zip → 杂质检查 → SHA256SUMS。

只读源码、只写输出 zip 与 SHA256SUMS。仅标准库。
发布目录层级限制：根目录/二级目录/文件（最多 2 层），.github 等 CI 文件不进包。
用法：python tools/release.py --version 1.3.0 [--output 目录]
退出码：0 成功；1 检查失败；2 参数或文件错误。
"""

import argparse
import hashlib
import os
import re
import shutil
import sys
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
EXCLUDE = {"自测记录.md", ".gitignore", ".gitattributes"}
BAD_SUFFIX = (".pyc", ".pyo")
BAD_DIRS = {"__pycache__", "__MACOSX", ".git", ".github"}
BAD_FILES = {".DS_Store", "Thumbs.db"}


def read_version():
    skill = os.path.join(ROOT, "SKILL.md")
    if not os.path.isfile(skill):
        return None
    head = open(skill, encoding="utf-8").read().split("---", 2)
    if len(head) < 2:
        return None
    m = re.search(r"^version:\s*([0-9][0-9A-Za-z.\-]*)\s*$", head[1], re.M)
    return m.group(1) if m else None


def collect():
    body = []
    for r, dirs, fs in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in BAD_DIRS]
        rel_dir = os.path.relpath(r, ROOT)
        for f in fs:
            if f in EXCLUDE or f in BAD_FILES or f.endswith(BAD_SUFFIX):
                continue
            fp = os.path.join(r, f)
            arc = "humanize-writing-pro/" + (f if rel_dir == "." else os.path.join(rel_dir, f).replace("\\", "/"))
            body.append((fp, arc))
    return sorted(body, key=lambda x: x[1])


def main():
    ap = argparse.ArgumentParser(description="发布打包门禁")
    ap.add_argument("--version", required=True)
    ap.add_argument("--output", default=os.path.join(ROOT, "dist"))
    args = ap.parse_args()

    ver = read_version()
    if ver is None:
        print("无法读取 SKILL.md version", file=sys.stderr)
        return 2
    if ver != args.version:
        print("版本不一致：SKILL.md=%s, 请求=%s" % (ver, args.version), file=sys.stderr)
        return 1

    body = collect()
    if not body:
        print("无文件可打包", file=sys.stderr)
        return 1

    os.makedirs(args.output, exist_ok=True)
    zip_path = os.path.join(args.output, "AI语调消除大师-v%s.zip" % ver)
    # 固定 zip entry 时间戳与权限，保证相同源码两次构建字节完全一致（可复现发布）。
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for fp, arc in body:
            info = zipfile.ZipInfo(arc, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, open(fp, "rb").read())

    # 复查包内杂质
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
    bad = [n for n in names if any(seg in BAD_DIRS for seg in n.split("/"))
           or n.endswith(BAD_SUFFIX) or os.path.basename(n) in BAD_FILES
           or os.path.basename(n) in EXCLUDE]
    if bad:
        print("包内杂质：%s" % bad, file=sys.stderr)
        return 1

    # 目录层级门禁：发布平台只接受 根目录/二级目录/文件（最多 2 层）。
    # 去掉顶层 humanize-writing-pro/ 后，任何文件的目录段不得超过 1 段。
    deep = []
    for n in names:
        if n.endswith("/"):
            continue
        parts = n.split("/")
        rel = parts[1:] if parts and parts[0] == "humanize-writing-pro" else parts
        if len(rel) - 1 > 1:
            deep.append(n)
    if deep:
        print("目录层级超限（平台仅支持 根目录/二级目录/文件）：%s" % deep, file=sys.stderr)
        return 1

    digest = hashlib.sha256(open(zip_path, "rb").read()).hexdigest().upper()
    sums = os.path.join(args.output, "SHA256SUMS")
    with open(sums, "w", encoding="utf-8") as f:
        f.write("%s  %s\n" % (digest, os.path.basename(zip_path)))

    print("版本：%s" % ver)
    print("文件数：%d" % len(body))
    print("包：%s" % zip_path)
    print("SHA256：%s" % digest)
    print("SHA256SUMS：%s" % sums)
    return 0


if __name__ == "__main__":
    sys.exit(main())
