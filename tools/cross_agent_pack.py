#!/usr/bin/env python3
"""H-X14 跨 Agent 打包：生成 .agents/skills、skills 双布局与 plugin.json 的独立分发包。

只读源码、只写输出目录；不污染平台两级目录发布包（.github 等 CI 文件不进包）。
固定 zip 时间戳与权限，两次构建逐字节一致。仅标准库。

用法：
  python tools/cross_agent_pack.py --version 1.9.0 --output <目录>
  python tools/cross_agent_pack.py --selftest
退出码：0 成功；1 校验失败；2 参数或文件错误。
"""

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
NAME = "humanize-writing-pro"
EXCLUDE = {"自测记录.md", ".gitignore", ".gitattributes"}
BAD_SUFFIX = (".pyc", ".pyo")
BAD_DIRS = {"__pycache__", "__MACOSX", ".git", ".github", ".agents", "skills", "dist"}
BAD_FILES = {".DS_Store", "Thumbs.db"}


def read_version():
    head = open(os.path.join(ROOT, "SKILL.md"), encoding="utf-8").read().split("---", 2)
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
            rel = f if rel_dir == "." else os.path.join(rel_dir, f).replace("\\", "/")
            body.append((fp, rel))
    return sorted(body, key=lambda x: x[1])


def plugin_manifest(ver):
    return {
        "name": NAME,
        "displayName": "AI语调消除大师",
        "version": ver,
        "license": "MIT",
        "description": "改写模板化、套话密集的中文文本，保留事实、数字、引文、限定、判断强度与适用范围。",
        "skillPaths": [
            ".agents/skills/%s/SKILL.md" % NAME,
            "skills/%s/SKILL.md" % NAME,
        ],
        "mcp": {
            "command": "python",
            "args": ["scripts/mcp_server.py", "--stdio"],
            "cwd": "skills/%s" % NAME,
        },
        "note": "处理对象为中文文本；英文 SKILL.en.md 为英文表述的规则说明。不承诺通过 AI 检测。",
    }


def build(ver, output):
    if read_version() != ver:
        return None, "SKILL.md version 与请求版本不一致"
    body = collect()
    if not body:
        return None, "无可打包文件"
    os.makedirs(output, exist_ok=True)
    out = os.path.join(output, "AI语调消除大师-v%s-跨Agent包.zip" % ver)
    manifest = json.dumps(plugin_manifest(ver), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for prefix in (".agents/skills/%s" % NAME, "skills/%s" % NAME):
            for fp, rel in body:
                arc = prefix + "/" + rel
                info = zipfile.ZipInfo(arc, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                z.writestr(info, open(fp, "rb").read())
        info = zipfile.ZipInfo("plugin.json", date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        z.writestr(info, manifest.encode("utf-8"))
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
    required = [".agents/skills/%s/SKILL.md" % NAME, "skills/%s/SKILL.md" % NAME, "plugin.json"]
    if any(p not in names for p in required):
        return None, "缺少跨 Agent 必需路径: %s" % [p for p in required if p not in names]
    if any(".github" in n.split("/") for n in names):
        return None, "包内出现 .github"
    digest = hashlib.sha256(open(out, "rb").read()).hexdigest().upper()
    return {"zip": out, "files": len(names), "sha256": digest}, None


def selftest():
    ver = read_version()
    if not ver:
        return 1, "无法读取版本", ["无法读取 SKILL.md version"]
    with tempfile.TemporaryDirectory() as d:
        a, err = build(ver, os.path.join(d, "a"))
        if err:
            return 1, err, [err]
        b, err = build(ver, os.path.join(d, "b"))
        if err:
            return 1, err, [err]
        with zipfile.ZipFile(a["zip"]) as z:
            plugin = json.loads(z.read("plugin.json").decode("utf-8"))
        checks = [
            ("两次构建字节一致", a["sha256"] == b["sha256"]),
            ("plugin 版本一致", plugin["version"] == ver),
            ("双布局路径齐备", len(plugin["skillPaths"]) == 2),
            ("文件数符合双布局", a["files"] == 2 * len(collect()) + 1),
        ]
        details = ["%s: %s" % (k, "PASS" if ok else "FAIL") for k, ok in checks]
        failed = [k for k, ok in checks if not ok]
        return (0 if not failed else 1), "selftest: %d passed, %d failed" % (
            len(checks) - len(failed), len(failed)), details


def main():
    ap = argparse.ArgumentParser(description="跨 Agent 打包")
    ap.add_argument("--version", help="目标版本，须与 SKILL.md 一致")
    ap.add_argument("--output", default=os.path.join(ROOT, "dist"))
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        code, summary, details = selftest()
        print(summary)
        for d in details:
            print("  " + d)
        return code
    if not args.version:
        ap.print_help()
        return 2
    res, err = build(args.version, args.output)
    if err:
        print(err, file=sys.stderr)
        return 1
    print("跨 Agent 包：%s\n文件数：%d\nSHA256：%s" % (res["zip"], res["files"], res["sha256"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
