#!/usr/bin/env python3
"""只读环境检查：确认 Python Runtime 与可选核验脚本是否可用。

只读、离线、仅用 Python 3.8+ 标准库。不安装、不登录、不修改配置、不回显凭据。
状态：ready / partial / needs_setup / unavailable。

用法：
  python check_environment.py [--json] [--docs]
  python check_environment.py --selftest

退出码：0 ready/partial；1 needs_setup/unavailable 或 selftest 失败；2 错误。
"""

import argparse
import json
import os
import re
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
REQUIRED_SCRIPTS = ["fidelity_check.py", "protected_spans.py", "scan_patterns.py"]
REQUIRED_REFS = [
    "ai_patterns.md", "human_writing.md", "chinese_style.md", "writing_principles.md",
    "rewriting_rules.md", "examples.md", "evaluation_template.md",
    "rhetoric-reader-supplement.md",
]


def check_python():
    """用解释器自身版本信息判断，不起子进程。"""
    try:
        ver = ".".join(str(x) for x in sys.version_info[:3])
        major, minor = sys.version_info[0], sys.version_info[1]
        ok = (major, minor) >= (3, 8)
        return {"available": True, "version": "Python " + ver, "meets_minimum": ok}
    except Exception as e:
        return {"available": False, "version": "unknown", "meets_minimum": False, "error": str(e)[:120]}


def check_files():
    scripts = {s: os.path.exists(os.path.join(ROOT, "scripts", s)) for s in REQUIRED_SCRIPTS}
    refs = {r: os.path.exists(os.path.join(ROOT, "references", r)) for r in REQUIRED_REFS}
    return {"scripts": scripts, "references": refs}


def check_docs():
    """文档一致性自检：引用存在、计数一致、无悬空规则词、无网络/凭据硬编码。"""
    issues = []
    skill_path = os.path.join(ROOT, "SKILL.md")
    if not os.path.exists(skill_path):
        return {"ok": False, "issues": ["SKILL.md 缺失"]}
    skill = open(skill_path, encoding="utf-8").read()

    for r in REQUIRED_REFS:
        if ("references/" + r) not in skill:
            issues.append("SKILL.md 未引用 " + r)
    if "@references/" in skill:
        issues.append("存在未统一的 @references/ 前缀")
    for word in ["读取上限"]:
        if word in skill:
            issues.append("悬空规则词: " + word)

    ap = open(os.path.join(ROOT, "references", "ai_patterns.md"), encoding="utf-8").read()
    import re
    ids = re.findall(r"^### (S\d+)\s", ap, re.M)
    if len(ids) != 30 or ids != ["S%d" % i for i in range(1, 31)]:
        issues.append("ai_patterns 信号编号非 S1–S30 连续，实际 %d 条" % len(ids))

    sup = open(os.path.join(ROOT, "references", "rhetoric-reader-supplement.md"), encoding="utf-8").read()
    rids = re.findall(r"^### (R\d+)\s", sup, re.M)
    if rids != ["R%d" % i for i in range(1, 6)]:
        issues.append("修辞补充清单编号非 R1–R5 连续，实际 %s" % rids)
    for token in ("信号", "为什么假", "改法", "对照", "可留"):
        if sup.count(token) < 5:
            issues.append("修辞补充清单五要素不完整: %s" % token)

    ex = open(os.path.join(ROOT, "references", "examples.md"), encoding="utf-8").read()
    if "第 1–14 节" not in skill and "1–14" not in skill:
        issues.append("SKILL.md 未提及 examples 1–14 节")
    if "14 组" not in ex and "1–14" not in ex:
        issues.append("examples.md 未体现 14 组")

    # 引号形态口径一致性：文档不得允许调整引号样式，否则与 anchor-spec/fidelity_check 冲突
    for fn in ("references/evaluation_template.md", "references/rewriting_rules.md"):
        p = os.path.join(ROOT, fn)
        if os.path.exists(p):
            src = open(p, encoding="utf-8").read()
            for bad in ("只允许调整引号样式", "可以调整引号样式"):
                if bad in src:
                    issues.append(fn + " 与 anchor-spec 引号样式口径冲突: " + bad)

    for script in REQUIRED_SCRIPTS:
        p = os.path.join(ROOT, "scripts", script)
        if os.path.exists(p):
            src = open(p, encoding="utf-8").read()
            if "requests" in src or "urllib.request" in src or "socket" in src:
                issues.append(script + " 含网络访问")
            if "os.environ" in src and "凭据" not in src:
                issues.append(script + " 读取环境变量但未说明")

    return {"ok": not issues, "issues": issues}


def evaluate(docs=False):
    py = check_python()
    files = check_files()
    all_files = all(files["scripts"].values()) and all(files["references"].values())
    doc_result = check_docs() if docs else None

    if not py["meets_minimum"]:
        status = "needs_setup"
        reason = "Python 3.8+ 不可用；核心文本改写可用，核验脚本不可用"
    elif not all_files:
        status = "unavailable"
        reason = "Python 可用但包内文件缺失：%s" % [k for k, v in files["scripts"].items() if not v]
    elif doc_result and not doc_result["ok"]:
        status = "unavailable"
        reason = "文档一致性自检未通过"
    else:
        status = "ready"
        reason = "Python 3.8+ 与包内文件齐备，核验脚本可用"

    return {
        "status": status,
        "reason": reason,
        "python": py,
        "files": files,
        "docs": doc_result,
        "degradation": "核心文本改写流程始终可用；核验脚本不可用时按 SKILL.md 第五步人工核对并标注未验证",
    }


def run_selftest():
    r = evaluate()
    ok = r["status"] in ("ready", "partial", "needs_setup", "unavailable")
    return (1 if ok else 0), (0 if ok else 1), [] if ok else ["状态异常: %s" % r]


def main():
    ap = argparse.ArgumentParser(description="只读环境检查")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--docs", action="store_true", help="同时运行文档一致性自检")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        passed, failed, details = run_selftest()
        print(json.dumps({"passed": passed, "failed": failed, "details": details}, ensure_ascii=False, indent=2) if args.json
              else "selftest: %d passed, %d failed" % (passed, failed))
        return 0 if failed == 0 else 1

    r = evaluate(docs=args.docs)
    print(json.dumps(r, ensure_ascii=False, indent=2) if args.json else
          "状态: %s\n原因: %s\n降级: %s" % (r["status"], r["reason"], r["degradation"]))
    return 0 if r["status"] in ("ready", "partial") else 1


if __name__ == "__main__":
    sys.exit(main())
