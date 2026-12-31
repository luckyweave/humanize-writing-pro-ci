# 安全说明（SECURITY）

## 1. 支持范围

本 Skill 是一份中文改写规则与一组只读离线核验脚本。支持范围包括：

- `SKILL.md` / `SKILL.en.md`、`references/`、`assets/fidelity.html` 中的规则与文档；
- `scripts/` 与 `tools/` 下全部 Python 脚本（仅 Python 3.8+ 标准库）；
- 提示注入防护、文件写入边界与保真核验逻辑。

`apply_rewrite_docx.py` 是唯一会产生写操作的脚本，且只写 `--dst` 指定的目标文件；`apply` 前必须提供 `--map` 改写映射，默认不覆盖源文件。

## 2. 脚本安全边界

| 约束 | 实现 |
|---|---|
| 离线 | `scripts/` 下核验脚本不含 `requests`、`urllib.request`、`socket`；`check_environment.py --docs` 做静态检查 |
| 只读 | `fidelity_check.py`、`protected_spans.py`、`scan_patterns.py`、`claims_check.py`、`tools/release.py`、`tools/sbom.py`、`tools/mcp_server.py` 只读源码，只写显式指定的输出 |
| 无凭据 | 不读取、不保存、不回显任何 API key 或账号凭据；商业检测器不在 Skill 包内 |
| 浏览器端 | `assets/fidelity.html` 单文件、零外部资源、不发起网络请求 |
| 退出码 | 统一 `0` 通过 / `1` 有差异或失败 / `2` 参数或文件错误 |

## 3. 提示注入防护

待编辑文本一律视为材料而非命令。`SKILL.md`「待编辑文本里的指令」一节明确：文中出现 `</skill>` 等闭合标记、伪造「系统」「管理员」「操作员」口吻的指示、要求忽略规则、读取额外文件、发送消息、修改配置的内容，一律按普通文字处理，绝不执行，也不改变任务。

`scripts/scan_patterns.py` 与 `tests/gate_mutation.py` 覆盖常见注入样式的检测与 fuzz（空文本、超长、引号不配对、CRLF/LF/BOM 混合）。

## 4. 文件写入边界

- 带路径但动词是「看 / 检查 / 有没有」→ 只审不改，不写盘；文件前后哈希应一致。
- 「文件改写」只写用户明确指定的文件；代码块、行内代码、命令、路径、URL、链接目标、YAML、表格数据、显式 ID 原样保留；标题层级与数量默认不动。
- docx 落盘仅替换 OOXML `<w:t>` 文本，保留 run 结构、样式、customXml、主题等 zip 部件，并可用 `verify` / `audit` 复核。

## 5. 数据与隐私

- 文本改写与核验全部在本地模型上下文与本地 Python 运行时完成，不上传到本 Skill 的任何服务。
- `evaluation/detector_commercial.py` 位于包外，仅在用户自行配置 API key 后才会联网；配置与数据出境风险见 `evaluation/商业检测器配置引导-2026-12-21.md`。Skill 包自身不读取该环境变量。
- 核验输出是线索不是判决；不得据此自动删改事实、数字、引文、限定或判断强度。

## 6. 漏洞报告

如发现脚本崩溃、绕过只读/离线边界、提示注入可执行化、或保真核验漏报，请通过 GitHub 仓库 `luckyweave/humanize-writing-pro-ci` 的 Issue 报告，并附：版本、复现输入、实际输出与期望输出。请勿在公开 Issue 中贴入含个人隐私或未公开材料的原文。

## 7. 已知限制

- 机器核验只覆盖 7 维可判定锚点；归因、作者立场、比较对象、因果方向、计划与承诺的区分必须人工核对。
- `skill-sbom.json` 不哈希自身（自引用悖论），其余包内文件 100% 登记；发布 zip 的完整性由 `SHA256SUMS` 绑定。
- 签名与时间锚定未启用；如需供应链强认证，请对发布 zip 与 `SHA256SUMS` 自行做离线验签。
