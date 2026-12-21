# -*- coding: utf-8 -*-
"""docx 改写结果保真落盘工具（格式零改动）。

背景：通用编辑通道的 find-and-replace 会把多 run 段落压成单 run、继承错误加粗、
吞掉高亮/字体标记、丢失 customXml 部件、重写段落样式 ID——排版被破坏。
本工具改用 OOXML 层面操作：只替换 <w:t> 的文字，其余 run 结构、rPr（加粗/高亮/
字体/字号）、段落样式、所有 zip 部件（styles.xml/customXml/theme…）逐字节原样保留。

用法：
  python apply_rewrite_docx.py apply --src 原稿.docx --dst 改写版.docx --map rewrite_map.json
  python apply_rewrite_docx.py verify --src 原稿.docx --dst 改写版.docx
  python apply_rewrite_docx.py audit --src 原稿.docx --dst 改写版.docx \
      [--lang auto|zh|en] [--risk risk.json]
  python apply_rewrite_docx.py --selftest

rewrite_map.json 格式（键=改写前段落的完整原文，值=改写后文本）：
  {"摘要：按照…": "摘要：…", "习近平总书记曾…": "习近平总书记指出…"}
  可选 "__lines__" 键给出按段号的映射（{"2": "新文本"}, …）时用段号匹配。

语言适配：apply/verify 语言无关；audit 的中文专属规则（术语标签、中文括号、
标点序列、一是二是三是高风险段）仅对 zh 生效；en 模式只做段落/编号/格式
分段/合并塞段/编号重复核验，改动率按英文词序列计算。auto 按 CJK 比例判定。

退出码：成功 0；格式快照不一致或非唯一匹配 → 非 0（停止交付）；--selftest 全过 0。

来源：移植自 humanizer-zh-pro/scripts/apply_rewrite_docx.py，MIT 许可，
Copyright (c) 2026 杰平 Agent 工作室。移植改动：新增 audit 语言分支与 selftest。
"""
import argparse
import difflib
import html
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _parts(path):
    z = zipfile.ZipFile(path, "r")
    d = {n: z.read(n) for n in z.namelist()}
    z.close()
    return d


def format_snapshot(parts):
    """抽取与文字无关的格式指纹，用于改前/改后必须一致的断言。"""
    x = parts["word/document.xml"].decode("utf-8")
    root = ET.fromstring(x)
    runs = list(root.iter(W + "r"))
    bold = highlight = fonts = sz = colors = 0
    for r in runs:
        rp = r.find(W + "rPr")
        if rp is None:
            continue
        b = rp.find(W + "b")
        if b is not None and b.get(W + "val", "1") not in ("0", "false", "off"):
            bold += 1
        highlight += len(rp.findall(W + "highlight"))
        fonts += len(rp.findall(W + "rFonts"))
        sz += len(rp.findall(W + "sz"))
        colors += len(rp.findall(W + "color"))
    pstyles = re.findall(r'<w:pStyle w:val="([^"]+)"', x)
    return {
        "parts": set(parts.keys()),
        "runs": len(runs),
        "bold": bold,
        "highlight": highlight,
        "fonts": fonts,
        "sz": sz,
        "colors": colors,
        "pstyles": pstyles,
    }


def assert_same_fmt(before, after):
    a, b = format_snapshot(before), format_snapshot(after)
    diff = {k: (a[k], b[k]) for k in a if a[k] != b[k]}
    if diff:
        raise AssertionError("格式快照不一致（禁止交付）：" + str(diff))
    return a


def _wts_in_para(seg):
    return list(re.finditer(r"<w:t[^>]*>(.*?)</w:t>", seg, re.S))


def _split_by_runs(old, new, lens):
    """按原文各 w:t 的字符长度，把新文本切到同样数量的片段里。

    用于"加粗小标题＋正文"这类多 run 段：首 run 是小标题（如"基底刚性保护（根基）"），
    后续 run 是正文（仿宋 14pt）。若把整段新文本塞进首 run，正文会被继承成加粗小字，
    视觉上整段都错。按原文 run 长度切分可让每段文字落回自己的格式 run。
    """
    n = len(lens)
    if n <= 1:
        return [new]
    # 若新文本比原文短：前面 run 尽量保持，最后一个 run 吸收剩余（可为空）
    if len(new) >= sum(lens):
        bounds = []
        acc = 0
        for L in lens[:-1]:
            acc += L
            bounds.append(acc)
        parts, pos = [], 0
        for b in bounds:
            parts.append(new[pos:b]); pos = b
        parts.append(new[pos:])
        return parts
    # 新文本更短：按原文长度比例缩放后分配
    total = sum(lens)
    scaled = [max(1, round(L * len(new) / total)) for L in lens]
    diff = len(new) - sum(scaled)
    scaled[-1] += diff
    parts, pos = [], 0
    for L in scaled:
        parts.append(new[pos:pos + L]); pos += L
    return parts


def apply(src, dst, map_path):
    raw = json.load(open(map_path, encoding="utf-8"))
    lines = None
    if "__lines__" in raw:
        lines = raw["__lines__"]
        mapping = raw
    else:
        mapping = raw  # 键=原文

    parts = _parts(src)
    doc = parts["word/document.xml"].decode("utf-8")
    n_done = 0

    if lines is not None:
        # 段号模式：需提供 __paras__ 原文行，否则无法定位
        orig_lines = raw.get("__paras__")
        if not orig_lines:
            raise ValueError("段号模式须提供 __paras__（原文段落数组）")
        for k in sorted(lines, key=lambda x: int(x[0])):
            new = lines[k]
            old = orig_lines[int(k) - 1]
            doc = _replace_in_doc(doc, old, new)
            n_done += 1
    else:
        for old, new in mapping.items():
            doc = _replace_in_doc(doc, old, new)
            n_done += 1

    parts["word/document.xml"] = doc.encode("utf-8")
    # 写出前先做格式断言（用内存中的 parts 与源对比）
    assert_same_fmt(_parts(src), parts)
    tmp = dst + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)
    os.replace(tmp, dst)
    print("保真落盘完成：%d 段；输出 %s" % (n_done, dst))


def _replace_in_doc(doc, old, new):
    """在 document.xml 中把 old 对应的文字替换为 new，保留 run/格式结构。"""
    ox = html.escape(old, quote=False)
    nx = html.escape(new, quote=False)
    tag = "<w:t>" + ox + "</w:t>"
    c = doc.count(tag)
    if c == 1:
        return doc.replace(tag, "<w:t>" + nx + "</w:t>", 1)
    if c == 0:
        # 多 run 段：原文被 <proofErr> 等切成多个 <w:t>。
        # 不能用固定长度锚点（首 run 可能只有几个字），改用递减前缀逐个候选定位，
        # 并以「段落内全部 w:t 拼接 == 原文」为唯一校验，避免误改同开头段落。
        for n in range(min(24, len(ox)), 0, -1):
            anchor = "<w:t>" + ox[:n]
            start = 0
            while True:
                pos = doc.find(anchor, start)
                if pos < 0:
                    break
                start = pos + 1
                s = doc.rfind("<w:p ", 0, pos)
                if s < 0:
                    s = doc.rfind("<w:p>", 0, pos)
                e = doc.find("</w:p>", pos)
                if e < 0:
                    continue
                seg = doc[s:e]
                ms = _wts_in_para(seg)
                joined = "".join(html.unescape(m.group(1)) for m in ms)
                if joined != old:
                    continue
                # 按原文各 w:t 的长度把新文本切分回填，保住"加粗小标题＋正文"分段格式。
                # 关键：不能把整段新文本塞进首 run——那会让正文继承小标题的加粗小号字体。
                lens = [len(html.unescape(m.group(1))) for m in ms]
                vals = _split_by_runs(old, new, lens)
                new_seg = seg
                for i in range(len(ms) - 1, -1, -1):
                    mm = ms[i]
                    head = re.match(r"<w:t[^>]*>", mm.group(0)).group(0)
                    new_seg = (
                        new_seg[: mm.start()] + head + html.escape(vals[i], quote=False)
                        + "</w:t>" + new_seg[mm.end():]
                    )
                return doc[:s] + new_seg + doc[e:]
        raise ValueError("定位失败，原文片段：" + old[:40])
    raise ValueError("原文片段非唯一匹配（%d 处），停止：" % c + old[:40])


def verify(src, dst):
    assert_same_fmt(_parts(src), _parts(dst))
    print("PASS 格式保真：run/加粗/高亮/字体/字号/颜色/样式ID/全部部件 与原稿一致")


def _paras(path):
    """返回 [(numPr, 非空段落文本)]，用于段落/编号一一对应核验。"""
    root = ET.fromstring(_parts(path)["word/document.xml"].decode("utf-8"))
    out = []
    for p in root.iter(W + "p"):
        text = "".join(t.text or "" for t in p.iter(W + "t"))
        if not text.strip():
            continue
        num = None
        pPr = p.find(W + "pPr")
        if pPr is not None:
            np = pPr.find(W + "numPr")
            if np is not None:
                ilvl, nid = np.find(W + "ilvl"), np.find(W + "numId")
                num = (ilvl.get(W + "val") if ilvl is not None else None,
                       nid.get(W + "val") if nid is not None else None)
        out.append((num, text))
    return out


def _run_styles(path):
    """返回每段非空 run 的格式标记序列，用于核验"文字落到正确格式的 run 里"。"""
    root = ET.fromstring(_parts(path)["word/document.xml"].decode("utf-8"))
    out = []
    for p in root.iter(W + "p"):
        text = "".join(t.text or "" for t in p.iter(W + "t"))
        if not text.strip():
            continue
        styles = []
        for r in p.iter(W + "r"):
            rt = "".join(t.text or "" for t in r.iter(W + "t"))
            if not rt:
                continue
            rp = r.find(W + "rPr")
            sig = ()
            if rp is not None:
                b = rp.find(W + "b")
                fonts = rp.find(W + "rFonts")
                sz = rp.find(W + "sz")
                sig = (b is not None,
                       fonts.get(W + "eastAsia") if fonts is not None else None,
                       sz.get(W + "val") if sz is not None else None)
            styles.append(sig)
        out.append(styles)
    return out


def detect_lang(text):
    """auto 语言判定：CJK 字符占比 >= 0.15 判 zh，否则 en。"""
    if not text:
        return "en"
    cjk = sum(1 for c in text if "\u4e00" <= c <= "\u9fff")
    return "zh" if cjk / len(text) >= 0.15 else "en"


def _lang_of(src, lang):
    if lang in ("zh", "en"):
        return lang
    try:
        txt = "".join(t for _, t in _paras(src))
        return detect_lang(txt)
    except Exception:
        return "zh"  # 读不出时保守按中文规则，避免漏检


def audit(src, dst, risk_high=None, lang="auto"):
    """结构核验：段落/编号一一对应、run 格式分段一致，防合并塞段与格式继承错乱。

    risk_high: 高风险段号集合（来自 scan_risk_segments.py --json）。
    高风险段为拆解强信号结构（一是二是三是/箭头链/三级分区/拔高尾巴）允许
    结构性标点调整、改动率≤40%、净增≤30%；但术语标签/括号/事实/段落结构
    仍是绝对禁区，与普通段一视同仁。
    """
    risk_high = set(risk_high or [])
    lang = _lang_of(src, lang)
    a, b = _paras(src), _paras(dst)
    problems = []
    if len(a) != len(b):
        problems.append("非空段落数 %d→%d 不一致" % (len(a), len(b)))
    if [x[0] for x in a] != [x[0] for x in b]:
        problems.append("numPr 编号序列不一致")
    # run 格式分段：同一段内各 run 的(加粗/字体/字号)序列必须一致，
    # 否则"加粗小标题＋正文"会被塞进首 run，正文继承错误格式。
    sa, sb = _run_styles(src), _run_styles(dst)
    for i, (x, y) in enumerate(zip(sa, sb), 1):
        if x != y:
            problems.append("段%d run 格式分段不一致（%s→%s，文字可能落到错误格式 run）"
                            % (i, x[:2], y[:2]))
    for i, ((na, ta), (nb, tb)) in enumerate(zip(a, b), 1):
        if len(tb) > len(ta) * 1.6 and len(tb) - len(ta) > 30:
            problems.append("段%d 疑似合并塞段（长度 %d→%d）" % (i, len(ta), len(tb)))
        if nb:
            for j in range(i + 1, min(i + 8, len(b))):
                nj, tj = b[j]
                if nj and a[j][1][:12] in tb and tj == a[j][1]:
                    problems.append("段%d 文本含后续编号段%d 原文开头（重复错乱）" % (i, j + 1))
                    break
        if ta == tb:
            continue
        # 改动率：中文按字符，英文按词。英文改写天然换词，不能用中文字符阈值。
        is_high = i in risk_high
        if lang == "en":
            wa, wb = ta.split(), tb.split()
            sm = difflib.SequenceMatcher(None, wa, wb, autojunk=False)
            changed = sum(i2 - i1 for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != 'equal')
            ratio = changed / max(1, len(wa))
            limit = 0.40 if is_high else 0.20
            growth = 1.30 if is_high else 1.15
            if ratio > limit:
                problems.append("段%d 词级改动率%.0f%%＞%.0f%%（英文%s）"
                                % (i, ratio * 100, limit * 100, "高风险段" if is_high else "普通段"))
            if len(wb) > len(wa) * growth:
                problems.append("段%d 词数净增超%.0f%%（英文只做必要改动）"
                                % (i, (growth - 1) * 100))
            continue
        # 以下为 zh 专属规则：术语标签、中文括号、标点序列。
        la = ta.split('：', 1)[0] if '：' in ta else ''
        lb = tb.split('：', 1)[0] if '：' in tb else ''
        if la != lb:
            problems.append("段%d 标签被改（如『制度保障→制度上』，绝对禁止）" % i)
        pa = re.findall(r'（[^）]{1,12}）', ta)
        pb = re.findall(r'（[^）]{1,12}）', tb)
        if pa != pb:
            problems.append("段%d 括号表述被改（绝对禁止）" % i)
        sm = difflib.SequenceMatcher(None, ta, tb, autojunk=False)
        changed = sum(i2 - i1 for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != 'equal')
        ratio = changed / max(1, len(ta))
        # 标点：普通段零改；高风险段为拆结构（一是二是三是/箭头链/三级分区）允许调整。
        p = '：:；;，,。、＋+→（）()“”"《》'
        sa_p = ''.join(c for c in ta if c in p)
        sb_p = ''.join(c for c in tb if c in p)
        if sa_p != sb_p and not is_high:
            problems.append("段%d 标点序列被改（非高风险段，最小改动原则禁止）" % i)
        if is_high:
            if ratio > 0.40:
                problems.append("段%d 改动率%.0f%%＞40%%（高风险段亦不得大改）" % (i, ratio * 100))
            if len(tb) > len(ta) * 1.30:
                problems.append("段%d 净增字超30%%（高风险段只做结构拆解，不注水）" % i)
        else:
            if ratio > 0.15:
                problems.append("段%d 改动率%.0f%%＞15%%（非高风险段过度改写）" % (i, ratio * 100))
            if len(tb) > len(ta) * 1.05:
                problems.append("段%d 净增字超5%%（非高风险段只删不增）" % i)
    if problems:
        raise AssertionError("结构核验未通过（禁止交付）：" + "；".join(problems))
    print(f"PASS 结构核验（{lang}）：段落数一致、numPr 编号序列一致、run 格式分段一致、无合并塞段、无编号项重复；"
          + ("术语标签/括号绝对零改；非高风险段标点零改、改动率≤15%、净增≤5%；"
             f"高风险段({sorted(risk_high) or '无'})允许结构性标点调整、改动率≤40%、净增≤30%"
             if lang == "zh" else
             f"英文词级改动率≤{'40' if risk_high else '20'}%、词数净增≤{'30' if risk_high else '15'}%"))


def selftest():
    """纯逻辑自检：不读写 docx 文件，只测语言判定与 run 切分。"""
    assert detect_lang("本研究深入探讨了机制，具有重要意义。") == "zh"
    assert detect_lang("The results show a significant effect on the outcome.") == "en"
    assert detect_lang("") == "en"
    assert _split_by_runs("abcdef", "XYZ", [3, 3]) == ["XY", "Z"]
    assert _split_by_runs("abcdef", "XYZ123", [3, 3]) == ["XYZ", "123"]
    assert _split_by_runs("abc", "XYZ123", [3]) == ["XYZ123"]
    print("selftest 6/6 通过")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true", help="运行纯逻辑自检")
    sub = ap.add_subparsers(dest="cmd")
    p1 = sub.add_parser("apply")
    p1.add_argument("--src", required=True)
    p1.add_argument("--dst", required=True)
    p1.add_argument("--map", required=True)
    p2 = sub.add_parser("verify")
    p2.add_argument("--src", required=True)
    p2.add_argument("--dst", required=True)
    p3 = sub.add_parser("audit")
    p3.add_argument("--src", required=True)
    p3.add_argument("--dst", required=True)
    p3.add_argument("--risk", help="scan_risk_segments.py 生成的 risk.json；高风险段允许结构性标点调整")
    p3.add_argument("--lang", choices=["auto", "zh", "en"], default="auto",
                    help="auto 按 CJK 比例判定；en 跳过中文专属规则，改动率按词计")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if args.cmd == "apply":
        apply(args.src, args.dst, args.map)
    elif args.cmd == "verify":
        verify(args.src, args.dst)
    elif args.cmd == "audit":
        high = None
        if args.risk:
            high = [r['para'] for r in json.load(open(args.risk, encoding='utf-8'))
                    if r.get('grade') == '高']
        audit(args.src, args.dst, high, args.lang)
    else:
        ap.print_help()
        sys.exit(1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
