# 来源与构建溯源（PROVENANCE）

## 1. 身份与版本

- 名称：`humanize-writing-pro`（AI语调消除大师）
- 版本：`1.8.1`（与 `SKILL.md` frontmatter、`SKILL.en.md`、`claims.json`、`CHANGELOG.md` 同步）
- 许可：MIT，见 `LICENSE`
- 作者：Luckyweave；仓库：`https://github.com/luckyweave/humanize-writing-pro-ci`

## 2. 第三方来源与归属

| 来源 | 用途 | 许可 / 归属 |
|---|---|---|
| blader/humanizer v4.0.0 | 分组与约束设计、26 条规则对照 | MIT，Copyright (c) 2026 blader |
| op7418/Humanizer-zh | 中文分组与约束设计 | MIT，Copyright (c) 2026 歸藏 |
| humanizer-zh-pro/scripts/apply_rewrite_docx.py | `scripts/apply_rewrite_docx.py` 的 OOXML 保真落盘实现 | MIT，Copyright (c) 2026 杰平 Agent 工作室 |

中文语料观察、30 条信号、14 组分文体示例、四本书与 GOV.UK 条款归纳、锚点规范与双端核验实现均为本项目独立整理，未摘录上述项目原文。版本间逐项变更见 `CHANGELOG.md`（位于发布目录，**不在本包内**）。

## 3. 可复现构建

源码树即发布内容，无构建期生成物、无网络依赖、无第三方包。`tools/release.py` 固定 zip entry 时间戳为 `1980-01-01 00:00:00`、权限为 `0644`，相同源码两次构建得到**逐字节一致**的 zip。

```text
python tools/release.py --version 1.8.1 --output dist
python tools/sbom.py --generate
python tools/sbom.py --verify dist/AI语调消除大师-v1.8.1.zip --sums dist/SHA256SUMS
```

- `skill-sbom.json` 登记包内除自身外全部文件的字节数与 SHA-256。
- `SHA256SUMS` 由 `tools/release.py` 写出，记录发布 zip 的 SHA-256。
- 平台发布门禁：zip 内只允许「根目录/二级目录/文件」两级，`.github`、`.git`、`__pycache__` 等不进包。

## 4. 校验与证据索引

| 类别 | 文件 / 命令 |
|---|---|
| 声明台账 | `claims.json`、`scripts/claims_check.py`（改错任一数字即失败并点名 `file + claim_id`） |
| 锚点规范与双端实现 | `references/anchor-spec.md`、`scripts/fidelity_check.py`、`assets/fidelity.html`、`tests/cross_impl_vectors.json`、`tests/cross_impl_check.py` |
| 门禁质量 | `tests/fixtures.json`、`tests/gate_mutation.py`、`tests/doc_check.py`、`tests/anchor_corpus.json` |
| 评测卡与对照 | `EVAL.md`；包外 `evaluation/` 下的 golden set、触发评估、离线检测器对照与差距评审 |
| CI | `.github/workflows/ci.yml`（Python 3.8/3.11/3.13 × Ubuntu/Windows 共 6 矩阵） |

## 5. 已知边界（不冒充通过）

- 不承诺通过任何 AI 检测器，不计算或提供「AI 概率 / 人味分」。
- 离线启发式检测器代理只作统计信号记录，不等于商业检测器结论。
- 真实商业检测器对照、≥5 名真实用户盲评、第三方红队审计与市场平台上架依赖外部主体或凭据，未执行时不记为通过。
