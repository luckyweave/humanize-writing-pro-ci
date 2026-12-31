#!/usr/bin/env python3
"""MCP stdio server（stdlib JSON-RPC 2.0，换行分隔 JSON）。

暴露三个只读工具（与包内脚本同一权威实现）：
  fidelity_check   事实锚点核验（before/after 文本或文件路径）
  protected_spans  受保护片段核验（before/after 文本或文件路径）
  scan_patterns    AI 痕迹初筛（text 或 text_path）
暴露一个只读资源：
  skill://humanize-writing-pro/references/anchor-spec.md  锚点规范

只读、离线、仅标准库；不读写配置、不读环境变量、不回显凭据。
用法：
  python scripts/mcp_server.py --stdio
  python scripts/mcp_server.py --selftest [--json]
退出码：0 成功；1 校验失败；2 参数错误。
"""

import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import fidelity_check  # noqa: E402
import protected_spans  # noqa: E402
import scan_patterns  # noqa: E402

PROTOCOL_VERSION = "2025-03-26"
SERVER_NAME = "humanize-writing-pro"
SPEC_URI = "skill://humanize-writing-pro/references/anchor-spec.md"
SPEC_PATH = os.path.join(ROOT, "references", "anchor-spec.md")
PATTERNS_PATH = os.path.join(ROOT, "references", "ai_patterns.md")

TOOLS = [
    {
        "name": "fidelity_check",
        "description": "比对原文与改写稿的 7 维事实锚点（数字/日期/引语/否定/限定/强度/专名）；输出是复核线索不是判决。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "before": {"type": "string", "description": "原文文本"},
                "after": {"type": "string", "description": "改写稿文本"},
                "before_path": {"type": "string", "description": "原文文件路径（与 before 二选一）"},
                "after_path": {"type": "string", "description": "改写稿文件路径（与 after 二选一）"},
                "format": {"type": "string", "enum": ["json", "text"], "description": "输出格式，默认 json"},
            },
        },
    },
    {
        "name": "protected_spans",
        "description": "核验代码块、行内代码、URL、路径、表格、YAML、标题等受保护片段是否逐项保留。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "before": {"type": "string"},
                "after": {"type": "string"},
                "before_path": {"type": "string"},
                "after_path": {"type": "string"},
                "format": {"type": "string", "enum": ["json", "text"], "description": "输出格式，默认 json"},
            },
        },
    },
    {
        "name": "scan_patterns",
        "description": "按 references/ai_patterns.md 的 S1–S30 初筛 AI 痕迹；命中一个词不构成修改理由。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "待扫描文本"},
                "text_path": {"type": "string", "description": "待扫描文件路径（与 text 二选一）"},
                "format": {"type": "string", "enum": ["json", "text"], "description": "输出格式，默认 json"},
            },
        },
    },
]


def _resolve_pair(args):
    """从文本或路径取得一对内容；返回 (before, after) 或抛 ValueError。"""
    errors = []
    values = []
    for side in ("before", "after"):
        t = args.get(side)
        p = args.get(side + "_path")
        if t is not None and p is not None:
            raise ValueError("%s 与 %s_path 不能同时提供" % (side, side))
        if t is not None:
            if not isinstance(t, str):
                raise ValueError(side + " 必须是字符串")
            values.append(t)
        elif p is not None:
            if not isinstance(p, str):
                raise ValueError(side + "_path 必须是字符串")
            try:
                with open(p, encoding="utf-8") as f:
                    values.append(f.read())
            except (OSError, UnicodeError) as e:
                raise ValueError("读取 %s_path 失败: %s" % (side, e))
        else:
            errors.append("缺少 %s 或 %s_path" % (side, side))
    if errors:
        raise ValueError("；".join(errors))
    return values[0], values[1]


def _render(result, fmt, text_fn):
    if fmt == "text":
        return text_fn(result)
    return json.dumps(result, ensure_ascii=False, indent=2)


def call_tool(name, arguments):
    args = arguments or {}
    if not isinstance(args, dict):
        raise ValueError("arguments 必须是对象")
    fmt = args.get("format", "json")
    if fmt not in ("json", "text"):
        raise ValueError("format 仅支持 json 或 text")
    if name == "fidelity_check":
        before, after = _resolve_pair(args)
        r = fidelity_check.compare(before, after)
        return _render(r, fmt, fidelity_check.render_text)
    if name == "protected_spans":
        before, after = _resolve_pair(args)
        r = protected_spans.compare(before, after)
        return _render(r, fmt, protected_spans.render_text)
    if name == "scan_patterns":
        text, text_path = args.get("text"), args.get("text_path")
        if text is not None and text_path is not None:
            raise ValueError("text 与 text_path 不能同时提供")
        if text is None and text_path is None:
            raise ValueError("缺少 text 或 text_path")
        if text is None:
            try:
                with open(text_path, encoding="utf-8") as f:
                    text = f.read()
            except (OSError, UnicodeError) as e:
                raise ValueError("读取 text_path 失败: %s" % e)
        patterns = scan_patterns.load_patterns(PATTERNS_PATH)
        hits = scan_patterns.scan(text, patterns)
        r = {"ok": not hits, "hits": hits, "count": len(hits), "boundary": scan_patterns.BOUNDARY}
        if fmt == "text":
            return "命中 %d 处：\n%s\n%s" % (len(hits), "\n".join(
                "[%s] L%d %s …%s…" % (h["id"], h["line"], h["signal"], h["context"]) for h in hits
            ), scan_patterns.BOUNDARY)
        return json.dumps(r, ensure_ascii=False, indent=2)
    raise ValueError("未知工具: " + name)


def handle(msg):
    """处理单条 JSON-RPC 2.0 消息；返回响应 dict 或 None（通知）。"""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    mid = msg.get("id")
    method = msg.get("method")
    params = msg.get("params") or {}
    if method == "notifications/initialized" or (method and method.startswith("notifications/")):
        return None
    try:
        if method == "initialize":
            result = {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}, "resources": {}},
                "serverInfo": {"name": SERVER_NAME, "version": "1.7.0"},
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            name = params.get("name")
            try:
                text = call_tool(name, params.get("arguments"))
                result = {"content": [{"type": "text", "text": text}], "isError": False}
            except ValueError as e:
                result = {"content": [{"type": "text", "text": str(e)}], "isError": True}
        elif method == "resources/list":
            result = {"resources": [{
                "uri": SPEC_URI, "name": "锚点规范", "description": "事实锚点抽取与核验规范（只读）",
                "mimeType": "text/markdown",
            }]}
        elif method == "resources/read":
            uri = params.get("uri")
            if uri != SPEC_URI:
                return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "未知 resource URI"}}
            result = {"contents": [{"uri": SPEC_URI, "mimeType": "text/markdown",
                                    "text": open(SPEC_PATH, encoding="utf-8").read()}]}
        else:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "Method not found"}}
        return {"jsonrpc": "2.0", "id": mid, "result": result}
    except Exception as e:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(e)[:200]}}


def serve_stdio():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue
        resp = handle(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


def _rpc(proc, mid, method, params=None):
    msg = {"jsonrpc": "2.0", "id": mid, "method": method}
    if params is not None:
        msg["params"] = params
    proc.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
    proc.stdin.flush()
    for _ in range(20):
        line = proc.stdout.readline()
        if not line:
            raise RuntimeError("MCP 子进程意外退出")
        r = json.loads(line)
        if r.get("id") == mid:
            return r
    raise RuntimeError("未收到 id=%s 的响应" % mid)


def run_selftest():
    """内管道客户端：启动自身 --stdio，逐项验证 tools/list 与三个 tools 及资源。"""
    passed, failed, details = 0, 0, []
    proc = subprocess.Popen(
        [sys.executable, os.path.abspath(__file__), "--stdio"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace",
    )
    checks = []
    try:
        r = _rpc(proc, 1, "initialize")
        checks.append(("initialize", r.get("result", {}).get("serverInfo", {}).get("name") == SERVER_NAME))
        r = _rpc(proc, 2, "tools/list")
        names = [t["name"] for t in r.get("result", {}).get("tools", [])]
        checks.append(("tools/list 三工具", set(names) == {"fidelity_check", "protected_spans", "scan_patterns"}))

        r = _rpc(proc, 3, "tools/call", {"name": "fidelity_check", "arguments": {
            "before": "共核对 27 份资料，发现 4 处漏填。",
            "after": "这周核对了 27 份资料，查出 4 处漏填。",
        }})
        checks.append(("fidelity_check 正例", r.get("result", {}).get("content", [{}])[0].get("text", "").find('"ok": true') >= 0))
        r = _rpc(proc, 4, "tools/call", {"name": "fidelity_check", "arguments": {
            "before": "共核对 27 份资料，发现 4 处漏填。",
            "after": "共核对 25 份资料，发现 4 处漏填。",
        }})
        checks.append(("fidelity_check 篡改抓到", r.get("result", {}).get("content", [{}])[0].get("text", "").find('"ok": false') >= 0))

        base = "```python\nbudget = 800\n```\n正文一段。"
        r = _rpc(proc, 5, "tools/call", {"name": "protected_spans", "arguments": {
            "before": base, "after": base.replace("正文一段。", "正文写得自然些。"),
        }})
        checks.append(("protected_spans 正例", r.get("result", {}).get("content", [{}])[0].get("text", "").find('"ok": true') >= 0))
        r = _rpc(proc, 6, "tools/call", {"name": "protected_spans", "arguments": {
            "before": base, "after": base.replace("budget = 800", "budget = 900"),
        }})
        checks.append(("protected_spans 篡改抓到", r.get("result", {}).get("content", [{}])[0].get("text", "").find('"ok": false') >= 0))

        r = _rpc(proc, 7, "tools/call", {"name": "scan_patterns", "arguments": {
            "text": "众所周知，综上所述，奠定了坚实基础。",
        }})
        checks.append(("scan_patterns 命中", '"count": 3' in r.get("result", {}).get("content", [{}])[0].get("text", "")))

        r = _rpc(proc, 8, "tools/call", {"name": "fidelity_check", "arguments": {"before": "只有 before"}})
        checks.append(("参数缺漏 isError", r.get("result", {}).get("isError") is True))
        r = _rpc(proc, 9, "resources/list")
        checks.append(("resources/list", len(r.get("result", {}).get("resources", [])) == 1))
        r = _rpc(proc, 10, "resources/read", {"uri": SPEC_URI})
        checks.append(("resources/read 锚点规范", "事实锚点" in r.get("result", {}).get("contents", [{}])[0].get("text", "")))
    finally:
        proc.stdin.close()
        proc.wait(timeout=10)
    for name, ok in checks:
        if ok:
            passed += 1
        else:
            failed += 1
            details.append(name)
    return passed, failed, details


def main():
    ap = argparse.ArgumentParser(description="humanize-writing-pro MCP stdio server")
    ap.add_argument("--stdio", action="store_true", help="以换行分隔 JSON-RPC 2.0 运行")
    ap.add_argument("--selftest", action="store_true", help="内管道客户端自检")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        p, f, details = run_selftest()
        print(json.dumps({"passed": p, "failed": f, "details": details}, ensure_ascii=False, indent=2) if args.json
              else "selftest: %d passed, %d failed%s" % (p, f, (" " + str(details)) if details else ""))
        return 0 if f == 0 else 1
    if args.stdio:
        return serve_stdio()
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
