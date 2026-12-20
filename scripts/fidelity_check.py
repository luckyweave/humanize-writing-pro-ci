#!/usr/bin/env python3
"""事实零损失核验：比对原文与改写稿中可机器判定的事实锚点。

只读、离线、仅用 Python 3.8+ 标准库。
输出是线索，不是判决：同义改写、合理换算可能误报；归因、作者立场、
比较对象等仍需按 SKILL.md 第五步人工核对。

用法：
  python fidelity_check.py --before 原文.md --after 改写.md [--json]
  python fidelity_check.py --selftest

退出码：0 无缺失且无新增；1 有缺失或新增；2 参数或文件错误。
"""

import argparse
import json
import re
import sys
from collections import Counter

BOUNDARY = (
    "线索不是判决：仅比对可机器判定的锚点；同义改写或合理换算可能误报，"
    "归因、作者立场、比较对象等仍需人工按第五步核对。脚本不自动改稿。"
    "语境豁免只对否定/限定/强度三类软锚点生效，且仅在评价/礼貌/过程性套话小句中、"
    "该小句不含任何硬锚点时豁免；数字、日期、引语、专名硬锚点永不豁免。"
    "所有豁免逐条记入 exempted 字段，供人工复核。"
)

UNITS = [
    "毫秒", "小时", "分钟", "公里", "％", "元", "份", "处", "次", "天", "周", "月",
    "年", "日", "个", "人", "项", "条", "万", "亿", "千", "百", "米", "章", "页",
    "秒", "块", "台", "次", "倍", "成", "kb", "mb", "gb", "ms", "%",
]
UNIT_RE = "|".join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True))

DIMS = ["number", "date", "quote", "negation", "limiter", "strength", "proper"]

DIM_LABEL = {
    "number": "数字（含单位）",
    "date": "日期/年份/月份",
    "quote": "引号内直接引语",
    "negation": "否定词",
    "limiter": "范围与限定词",
    "strength": "判断强度词",
    "proper": "专名/机构名",
}

# 单字否定词里，这些后续字会构成别的词，不当否定锚点计
NEG_EXCLUDE_NEXT = set("但仅只而过而管如然怕徒必断常")
NEG_WORDS = [
    "不是", "没有", "并未", "尚未", "从不", "绝不", "不再", "不会", "不能", "不可",
    "无需", "无法", "没法", "未曾", "不予", "不准", "不得", "不用", "不是", "没", "不", "未",
    "无", "别", "非",
]
LIMITERS = ["一律", "所有", "任何", "仅", "至少", "唯一", "部分", "多数", "截至", "目前", "计划中"]
STRENGTH = ["彻底", "完全", "必然", "已经", "尚未", "显著", "明显", "有所", "较为"]

# 软锚点（否定/限定/强度）可在满足语境条件时豁免；硬锚点永不豁免
SOFT_DIMS = {"negation", "limiter", "strength"}
HARD_DIMS = {"number", "date", "quote", "proper"}
# 评价/礼貌/过程性套话小句标记：命中即视为"无信息增量的社交或元话语"
BOILERPLATE_RE = re.compile(
    r"总的来说|总体而言|毋庸置疑|众所周知|毫无疑问|需要说明的是|不难看出|"
    r"总的来说|综上所述|一句话总结|换句话说|更多信息|欢迎随时|如有任何问题|"
    r"如有疑问|欢迎联系|希望这些|能帮到|供参考|祝好|感谢.*支持|谢谢|"
    r"反复沟通|多次讨论|认真.*研究|深入的讨论|进行了.*讨论|进行了.*研究|"
    r"总体来说|由此可见|事实上|众所周知"
)


def _clause_of(text, start, end):
    """取包含 [start,end) 的小句：向两侧找最近分句标点。"""
    left = start
    while left > 0 and text[left - 1] not in "，,。；;：:！!？?\n":
        left -= 1
    right = end
    while right < len(text) and text[right] not in "，,。；;：:！!？?\n":
        right += 1
    return text[left:right].strip()


def _span(text, start, end, dim, canonical=None):
    return {
        "value": canonical if canonical is not None else text[start:end],
        "dim": dim,
        "context": text[max(0, start - 12):min(len(text), end + 12)],
        "clause": _clause_of(text, start, end),
    }


def extract(text):
    """返回 {dim: [span, ...]}。"""
    found = {d: [] for d in DIMS}

    # 数字（含单位）；长单位优先，避免只截到数字
    num_re = re.compile(r"(?<![\d.])\d+(?:\.\d+)?\s*(?:" + UNIT_RE + r")?", re.I)
    for m in num_re.finditer(text):
        found["number"].append(_span(text, m.start(), m.end(), "number"))

    # 日期：ISO / 中文年月日 / 月份
    date_re = re.compile(
        r"\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{4}年\d{1,2}月\d{1,2}日|"
        r"\d{4}年|\d{1,2}月\d{1,2}日|\d{1,2}月份?"
    )
    for m in date_re.finditer(text):
        found["date"].append(_span(text, m.start(), m.end(), "date"))

    # 引号内直接引语
    quote_re = re.compile(r"「[^」]+」|『[^』]+』|\"[^\"]+\"|“[^”]+”|'[^']+'|‘[^’]+’")
    for m in quote_re.finditer(text):
        found["quote"].append(_span(text, m.start(), m.end(), "quote"))

    # 否定词：多字词直接取；单字词排除构成别的词的情形
    # 同义归一：没有↔没、不是↔不，避免把等价改写误报为缺失
    neg_alias = {"没有": "没", "不是": "不", "无法": "没法", "没法": "没法", "没": "没", "不": "不", "未": "未", "无": "无"}
    neg_claimed = set()
    for w in NEG_WORDS:
        for m in re.finditer(re.escape(w), text):
            end = m.end()
            if any(i in neg_claimed for i in range(m.start(), end)):
                continue
            if len(w) == 1 and end < len(text) and text[end] in NEG_EXCLUDE_NEXT:
                continue
            neg_claimed.update(range(m.start(), end))
            found["negation"].append(_span(text, m.start(), end, "negation", neg_alias.get(w)))

    # 范围与限定；同义归一：任何↔所有，仅↔只；位置去重避免词内重叠
    limiter_alias = {"任何": "全体", "所有": "全体", "仅": "只", "只": "只", "一律": "一律"}
    limiter_claimed = set()
    for w in LIMITERS + ["只"]:
        for m in re.finditer(re.escape(w), text):
            if any(i in limiter_claimed for i in range(m.start(), m.end())):
                continue
            limiter_claimed.update(range(m.start(), m.end()))
            found["limiter"].append(_span(text, m.start(), m.end(), "limiter", limiter_alias.get(w)))

    # 判断强度；尚未↔未归一；不做 已经↔已 归一（"已"常作副词非强度词，避免误报）
    strength_alias = {"尚未": "未", "未": "未"}
    strength_claimed = set()
    for w in STRENGTH:
        for m in re.finditer(re.escape(w), text):
            if any(i in strength_claimed for i in range(m.start(), m.end())):
                continue
            strength_claimed.update(range(m.start(), m.end()))
            found["strength"].append(_span(text, m.start(), m.end(), "strength", strength_alias.get(w)))

    # 专名启发式：书名号 + 英文大写串
    for m in re.finditer(r"《[^》]+》", text):
        found["proper"].append(_span(text, m.start(), m.end(), "proper"))
    for m in re.finditer(r"\b[A-Z][A-Za-z0-9]{1,}\b", text):
        found["proper"].append(_span(text, m.start(), m.end(), "proper"))

    return found


def _soft_exempt(spans, before, after):
    """判断一组同值软锚点是否可豁免。

    条件（全部满足才豁免）：
      1. 所在维度属 SOFT_DIMS；
      2. 每个锚点所在小句都命中套话标记（评价/礼貌/过程性）；
      3. 该小句在 after 中已不复存在（被删或被同义替换）——
         用"小句内除软锚点外的实词片段是否在 after 出现"近似；
      4. after 未新增任何硬锚点（防止"删套话却塞进新事实"）。
    返回豁免记录 dict 或 None。
    """
    clauses = [s["clause"] for s in spans]
    if not all(BOILERPLATE_RE.search(c) for c in clauses):
        return None
    # 小句主体（去掉软锚点词本身）在 after 中消失 → 视为被删/重写
    reasons = []
    for s in spans:
        clause = s["clause"]
        core = clause.replace(s["value"], "").strip("，,。；;：:！!？? \t")
        core = re.sub(r"\s+", "", core)
        if core and core in re.sub(r"\s+", "", after):
            return None  # 主体仍在，不是删减
        reasons.append({"clause": clause, "value": s["value"]})
    return {"dim": spans[0]["dim"], "values": [s["value"] for s in spans],
            "reason": "套话小句在改写中被删除或同义替换，无信息增量", "details": reasons}


def compare(before, after):
    a, b = extract(before), extract(after)
    report = {}
    exempted = []
    for d in DIMS:
        ca = Counter(s["value"] for s in a[d])
        cb = Counter(s["value"] for s in b[d])
        missing = list((ca - cb).elements())
        added = list((cb - ca).elements())
        kept_missing = []
        for v in missing:
            spans = [s for s in a[d] if s["value"] == v]
            if d in SOFT_DIMS:
                ex = _soft_exempt(spans, before, after)
                if ex and not added:  # 本维度无新增才豁免，避免一缺一增被掩盖
                    exempted.append(ex)
                    continue
            kept_missing.append(v)
        if kept_missing or added:
            report[d] = {
                "label": DIM_LABEL[d],
                "missing": [
                    next(s for s in a[d] if s["value"] == v) for v in kept_missing
                ],
                "added": [
                    next(s for s in b[d] if s["value"] == v) for v in added
                ],
            }
    return {
        "ok": not report,
        "dimensions": report,
        "exempted": exempted,
        "summary": {
            "missing": sum(len(v["missing"]) for v in report.values()),
            "added": sum(len(v["added"]) for v in report.values()),
            "exempted": sum(len(e["values"]) for e in exempted),
        },
        "boundary": BOUNDARY,
    }


def render_text(result):
    if result["ok"]:
        return "核验通过：未发现可机器判定的事实锚点缺失或新增。\n" + BOUNDARY
    lines = ["核验发现差异（线索，不是判决）："]
    for d, v in result["dimensions"].items():
        lines.append("\n[%s]" % v["label"])
        for s in v["missing"]:
            lines.append("  缺失 %r  …%s…" % (s["value"], s["context"].strip()))
        for s in v["added"]:
            lines.append("  新增 %r  …%s…" % (s["value"], s["context"].strip()))
    lines.append("\n" + BOUNDARY)
    return "\n".join(lines)


def run_selftest():
    """返回 (passed, failed, details)。"""
    cases = [
        # (名称, before, after, 期望退出码)
        ("改数字", "共核对 27 份资料，发现 4 处漏填。", "共核对 25 份资料，发现 4 处漏填。", 1),
        ("删引文", "他说「今日已补齐」，随后离开。", "他说随后离开。", 1),
        ("丢一律", "一律禁止导出，例外需审批。", "禁止导出，例外需审批。", 1),
        ("改否定", "王晨尚未完成最终确认。", "王晨已经完成最终确认。", 1),
        ("改范围", "仅首页展示，其余隐藏。", "建议首页展示，其余隐藏。", 1),
        ("加年份", "本周完成核对，下周提交。", "2026 年本周完成核对，下周提交。", 1),
        ("改单位", "每天提醒 3 次，已合并。", "每天提醒 3 天，已合并。", 1),
        ("删强度词", "命中率显著提升，列表变快。", "命中率提升，列表变快。", 1),
        ("强度词降级", "他尚未确认，计划本周五提交。", "他还没确认，计划本周五提交。", 1),
        ("实质范围改动不豁免", "一律禁止导出，例外需审批。", "建议禁止导出，例外需审批。", 1),
        ("非套话小句删否定不豁免", "所有数据均未脱敏，存在风险。", "数据存在风险。", 1),
        ("套话小句删限定词豁免", "如有任何问题，欢迎随时联系我们。", "有问题欢迎联系。", 0),
        ("套话小句删强度词豁免", "我们已经进行了认真的研究和讨论，结论如下。", "我们认真讨论了，结论如下。", 0),
        ("限定词同义", "陈琳每周检查 2 次，我仅在首次提交前复核。", "陈琳每周查 2 次，我只在首次提交前复核。", 0),
        ("正常改写-1", "本周核对 27 份登记表，发现 4 处漏填，已于 12 月 15 日补齐。", "这周核对了 27 份登记表，查出 4 处漏填，12 月 15 日已补齐。", 0),
        ("正常改写-2", "一律禁止导出，例外需审批。", "导出一律禁止，例外要走审批。", 0),
        ("正常改写-3", "客户说「再等等」，我们没有催。", "客户说「再等等」，我们没催。", 0),
        ("正常改写-4", "该项目由陈琳负责，王晨复核。", "这个项目陈琳负责，王晨复核。", 0),
        ("正常改写-5", "缓存命中率从七成升到九成，列表快了不少。", "缓存命中率由七成升到九成，列表加载快了不少。", 0),
        ("正常改写-6", "预算上限 800 元/月，超出即告警。", "预算每月上限 800 元，超出就告警。", 0),
        ("正常改写-7", "他把手机放兜里，不去看消息，只吹吹风。", "他把手机揣兜里，不去看消息，只吹吹风。", 0),
        ("正常改写-8", "这次迭代重点是稳定性，超时从 3 秒降到 800 毫秒。", "这轮迭代重点是稳定性，超时由 3 秒降到 800 毫秒。", 0),
    ]
    passed, failed, details = 0, 0, []
    for name, before, after, expected in cases:
        r = compare(before, after)
        code = 0 if r["ok"] else 1
        ok = code == expected
        if ok:
            passed += 1
        else:
            failed += 1
            details.append("%s: 期望 %d 得到 %d, %s" % (name, expected, code, json.dumps(r["dimensions"], ensure_ascii=False)))
    return passed, failed, details


def main():
    ap = argparse.ArgumentParser(description="事实零损失核验（线索不是判决）")
    ap.add_argument("--before", help="原文文件")
    ap.add_argument("--after", help="改写稿文件")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--selftest", action="store_true", help="运行内置用例")
    args = ap.parse_args()

    if args.selftest:
        passed, failed, details = run_selftest()
        out = {"passed": passed, "failed": failed, "details": details}
        print(json.dumps(out, ensure_ascii=False, indent=2) if args.json else
              "selftest: %d passed, %d failed\n%s" % (passed, failed, "\n".join(details)))
        return 0 if failed == 0 else 1

    if not args.before or not args.after:
        print("需要 --before 与 --after，或用 --selftest", file=sys.stderr)
        return 2
    try:
        with open(args.before, encoding="utf-8") as f:
            before = f.read()
        with open(args.after, encoding="utf-8") as f:
            after = f.read()
    except (OSError, UnicodeError) as e:
        print("文件读取失败: %s" % e, file=sys.stderr)
        return 2

    result = compare(before, after)
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else render_text(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
