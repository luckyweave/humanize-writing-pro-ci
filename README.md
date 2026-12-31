# AI语调消除大师（humanize-writing-pro）

把模板化、套话密集、机械过渡明显的中文改得自然、具体，同时保留作者风格。核心承诺是**保真**：事实、数字、引文、限定、判断强度、责任主体不丢不改。不承诺通过 AI 检测，不做检测规避。

**不想装 Python？直接用浏览器核验**：打开 `assets/fidelity.html`，粘贴改写前后文本，当场高亮缺失、新增、变动的事实锚点；单文件离线、不联网，与 Python 核验脚本同口径（54/54 向量一致）。

## 五种模式

| 模式 | 什么时候用 | 产出 |
|---|---|---|
| 快速清理（默认） | 去 AI 味、改自然点、太官方 | 改写稿 |
| 增强改写 | 给了数据、经历、材料，要求写具体 | 改写稿 + 事实来源 |
| 只审不改 | 看看哪里像 AI、先别改 | 问题清单，无正文、无评分 |
| 文件改写 | 明确要求改文件 | 写回文件 + 简短说明 |
| 深度重写 | 改结构、换开头、重排论证 | 结构方案 → 改写稿 |

动词决定动作，路径只决定材料从哪来。带文件路径但动词是"看"，按只审处理，不写盘。

## 30 秒用法

```text
帮我把这段的 AI 味去掉，别加内容
—— 粘贴文本，直接给改写稿

看看哪里像 AI，先别改
—— 只给问题清单，不动原文

把 稿件.md 里的话术改改
—— 改文件，代码块/表格/链接/标题原样保留
```

## 保真边界

- 不新增原文与授权材料里没有的数字、人名、日期、事件。
- 限定词、否定、时间、范围、归因、判断强度原样保留。
- 原文空泛又没材料时，只做安全删减，不硬凑具体。
- 风格样本只用于对照表达习惯，不迁移其中的人物、经历、观点。
- 输出是改写，不是 AI 鉴定；不说"能过检测"。

## 可选核验脚本

核心改写不需要安装。只有要机器可复算的保真核验时才需要 Python 3.8+。

```text
python scripts/fidelity_check.py --before 原文.md --after 改写.md --json
python scripts/protected_spans.py --before 原文件.md --after 新文件.md --json
python scripts/scan_patterns.py --text 待查.md --json
python scripts/fidelity_check.py --selftest
python tests/doc_check.py
```

docx 文件改写的格式保真落盘（只改 OOXML `<w:t>` 文字，其余部件逐字节保留；移植自 humanizer-zh-pro，MIT）：

```text
python scripts/apply_rewrite_docx.py apply --src 原稿.docx --dst 改写版.docx --map rewrite_map.json
python scripts/apply_rewrite_docx.py verify --src 原稿.docx --dst 改写版.docx
python scripts/apply_rewrite_docx.py audit --src 原稿.docx --dst 改写版.docx --lang zh
python scripts/apply_rewrite_docx.py --selftest
```

`audit --lang en` 跳过中文专属规则、按英文词级计改动率；非零退出即停止交付。脚本只写 `--dst` 指定文件。

退出码：`0` 无问题；`1` 发现差异；`2` 参数或文件错误。脚本只读、离线、仅标准库；输出是线索不是判决，误报不得自动改稿。无 Python 时按第五步人工核对。详见 `references/setup-guide.md`。

## 实测与未测范围

- 已测：10 个脚本/工具 selftest 全过（含 MCP 10/10、SBOM 2/2、证据内核 8/8、跨 Agent 打包 4/4）；声明台账 `claims.json` 包内 41/41 一致、仓库内 3 条 CI 声明在发布包中跳过（源码仓库 44/44）；fixtures + 锚点语料库 + 文档自检 62/62；变异测试 15/15 全杀、fuzz 9/9；跨端一致性 Python 54/54、浏览器 JS 54/54（`assets/fidelity.html` 离线可用）；静态校验 `validate` 0 issues；preflight 0 high；触发 eval v2 24/24 × 2 轮一致（TP=16 FP=0 FN=0 TN=8）；golden set 锚点保留率 96.97%（32/33）、0 新增数字、反证用例全过；离线启发式检测器对照（4 信号方向不一致，1/8 全同向，即 G06 四信号全降）——验证「不承诺通过检测」立场；H-X09 离线代理消融（反馈环拦住 20/20 构造陷阱、初筛命中 5/8 组 11 处）；`SKILL.md` 压至 101 行 / 11,867 B（≤12,000 B 门禁，原 180 行 / 18,424 B）；同题盲评与真人试用执行包脚本自测通过（`evaluation/blind_eval/` 11/11、`evaluation/trial_kit/` 5/5）；两次构建逐字节一致、`SBOM` 与发布包逐项对上。
- 锚点口径与双端实现见 `references/anchor-spec.md`、`tests/cross_impl_vectors.json`、`tests/anchor_corpus.json`；14 组示例在机器口径下 8 组通过、6 组有复核线索（含 2 组真实信息删减），如实记录不冒充全过。评测卡见 `EVAL.md`，治理与溯源见 `PROVENANCE.md`、`SECURITY.md`、`skill-sbom.json`。
- 可选 MCP stdio 接入见 `references/setup-guide.md`：`python scripts/mcp_server.py --stdio`，暴露 `fidelity_check` / `protected_spans` / `scan_patterns` 三个只读工具与锚点规范只读资源。跨 Agent 分发包用 `python tools/cross_agent_pack.py --version 1.9.0 --output <目录>` 单独生成，不混入平台两级目录发布包。
- 修辞与读者层补充清单见 `references/rhetoric-reader-supplement.md`：R1–R5 五条缺口、9 条可留边界、5 类非正式语体保护；命中时按需读，快速清理不读。
- 未测：真实新会话触发率（离线判读不是模型会话证据）；同题盲评真人评分（8 题匿名对照包已就绪，待评分人填表）；3 名真人试用（任务包已就绪，待回收 0/3）；≥5 名真实用户盲评与第三方审计；H-X09 真实模型对照消融；商业检测器对照；≥2 个 Agent 运行时实载 demo。
- 检测器对照只用标准库离线信号代理，非商业检测器，不给 AI 概率/人味分/过检率，不构成过检测承诺。这些未测项不冒充通过，详见 `evaluation/` 下基线与评测报告（`evaluation/` 位于项目目录，**不在本包内**）。

## 归属

改写框架参考 blader/humanizer v4.0.0 与 歸藏/Humanizer-zh（MIT）。语料观察与中文规则为独立整理。详见 `LICENSE` 与 `SKILL.md` 的"来源"。
