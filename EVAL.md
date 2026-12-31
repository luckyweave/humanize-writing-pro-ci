# 评测卡（EVAL）

版本：`1.9.0`
口径：全部数字来自包内脚本或 `evaluation/` 离线核验，可复算；**离线静态判读不是真实模型会话证据**。不写「检测器通过率」作为卖点。

## 1. 触发

| 评测 | 用例 | 两轮乱序 | 混淆矩阵（每轮） | 门槛 |
|---|---|---|---|---|
| H-T07 基线 | 16（8 应触发 + 8 near-miss），seed `20261220` | 16/16 × 2 一致 | — | 达标 |
| H-X08 v2 | 24（8 正例 + 8 near-miss + 8 长尾），seed `20261231` | 24/24 × 2 一致，模式一致 24/24 × 2 | TP=16 FP=0 FN=0 TN=8 | 达标，与 H-T07 门槛一致不降 |

复算：`python evaluation/offline_eval.py --task all`（包外 `evaluation/`）。
真实新会话触发率：**未测**，不以离线目录路由模拟代替。

## 2. 保真与锚点

| 项目 | 结果 |
|---|---|
| H-T08 golden set（8 组） | 锚点保留率 **96.97%（32/33）**，组通过 7/8，**新增数字 0**，两轮确定性一致 |
| 已知差异 | G06 知乎回答缺失否定词「没」，属人工复核线索（脚本是线索不是判决） |
| 14 组示例锚点语料库 | 机器口径 8/14 通过，6 组有复核线索（示意性扩写、真实信息删减、规则误报线索），如实保留不篡改示例 |
| 跨端一致性 | `tests/cross_impl_vectors.json` 54 条 / 12 类；Python 54/54、浏览器 JS 54/54 一致 |
| 变异测试 / fuzz | 7 维 + 8 类受保护片段 = 15/15 全杀；fuzz 9/9 无崩溃 |
| 受保护片段与 fixtures 数 | `tests/fixtures.json`：fidelity 负向 11、正向 8；protected 正向 4、负向 4；`doc_check.py` 62/62 |
| 声明台账 | `claims.json` 44 条逐项绑定版本、信号数、引用数、fixtures 数、示例组数、体积基线（SKILL.md 101 行 / 11,867 B）；`claims_check.py` 改错任一数字即失败并点名 `file + claim_id`；包内 41/41 一致、3 条 `scope=repo` 的 CI 声明在源码仓库校验，发布包跳过 |
| MCP / SBOM / 证据内核 / 跨 Agent 自检 | `scripts/mcp_server.py --selftest` 10/10；`tools/sbom.py --selftest` 2/2；`scripts/evidence_kit.py --selftest` 8/8；`tools/cross_agent_pack.py --selftest` 4/4 |
| 修辞与读者层补充清单 | `references/rhetoric-reader-supplement.md`：R1–R5 五条真实缺口 + 9 条可留边界 + 5 类非正式语体保护；`check_environment.py --docs` 校验编号与五要素 |

## 3. 检测器对照（如实记录，不作卖点）

- 离线启发式检测器代理 4 个统计信号：**1/8 全同向**（G06 四信号全降），其余组信号方向不一致；分号同时计入结构标记与分句切分，存在轻微耦合（仅 G01/G07 各 1 个分号）。
- 结论：不支持「改写后更像人」或「能过检测」的断言；与核心指令 5「不做检测规避」一致。
- 商业检测器对照：**未执行**（未配置 API key，不虚构分数）。

## 4. 盲评与消融

| 项目 | 状态 | 说明 |
|---|---|---|
| 同题盲评（本 skill vs humanizer，8 题匿名对照） | 执行包就绪，真人评分**未测** | `evaluation/blind_eval/`：`blind_eval.py --selftest` 11/11；空模板汇总只报「待真人评分」，不生成任何分数；`answer_key.json` 与评分包分离 |
| 3 名真实用户试用（任务 A/B/C） | 任务包就绪，**待回收 0/3**（**未测**） | `evaluation/trial_kit/`：3 份任务 + 反馈表 + 汇总脚本（`--selftest` 5/5）；未收到反馈前不生成结论 |
| ≥5 名真实用户盲评 + 第三方红队审计 | **未测** | 外部主体，不可代做 |
| H-X09 消融（有/无 fidelity 反馈环、读 1 vs 2 份 reference、有/无 scan_patterns 初筛） | 离线代理已测，真实模型对照**未测** | 见下方 4.1；构造陷阱例与静态命中不能替代真实模型实验 |

### 4.1 H-X09 离线可测消融（复算：`python evaluation/ablation_offline.py`）

| 消融项 | 离线实测结果 | 边界 |
|---|---|---|
| A1 有/无 `fidelity_check` 反馈环 | 20/20 构造陷阱被拦截（无反馈环则 20/20 放行）；14 组示例提示复核 6 组、golden 提示复核 1 组（G06） | 构造负例，不等于真实模型锚点保留率提升 |
| A2 读 1 份 vs 2 份 reference | 1 份 30 条信号 / 17,769 B；2 份增 5 条缺口 + 9 条边界 + 5 类口语保护 / +11,775 B | 质量与耗时**未测**；据此不调整加载规则 |
| A3 有/无 `scan_patterns` 初筛 | 5/8 组命中、11 处（改写后 5 处），覆盖 S5/S6/S8/S21/S23/S27/S28 | 只测命中覆盖，不推断成稿质量 |

## 5. 门禁与构建

- `check_environment.py --docs` ready；`SKILL.md` ≤180 行 / ≤12,000 B（实际 101 行 / 11,867 B）；Python 3.8 语法 PASS。
- CI 6 矩阵（Python 3.8/3.11/3.13 × Ubuntu 22.04 / Ubuntu latest / Windows latest）全绿。
- `tools/release.py` 固定 zip 时间戳与权限，两次构建逐字节一致；`tools/sbom.py --verify` 逐项核对 SBOM 与发布 zip。
