# 核验脚本环境说明

本技能的核心文本改写不需要任何安装，粘贴文本即可用。只有当你主动要求「机器可复算的保真核验」时，才需要依赖 `python-runtime`（Python 3.8+）。

- 依赖标识：`python-runtime`（可选，非核心流程必需）
- 官方主页：https://www.python.org/
- 官方文档：https://docs.python.org/3/
- 官方下载：https://www.python.org/downloads/

## 什么时候需要

- 想在交付前机器比对原文与改写稿的数字、引文、限定、强度词是否丢失。
- 想在文件改写后机器核对代码块、表格、链接、标题是否原样保留。
- 想按 S1–S30 做一次痕迹初筛，拿到行号命中清单。

不做这些时，按 SKILL.md 第五步人工核对即可，不需要装任何东西。

## 安装与验证

- 官方主页：https://www.python.org/
- 官方下载：https://www.python.org/downloads/
- 最低版本：3.8
- 验证命令：`python --version`
- 无需登录、无需账号、无需 Token、无需联网。

安装后运行只读检查：

```text
python scripts/check_environment.py --docs
```

- `ready`：脚本可用，直接进入核验。
- `needs_setup`：Python 不满足，文本改写仍可用，核验按人工核对降级。
- `unavailable`：包内文件缺失或文档自检未过，按输出的原因处理。

## 脚本命令

```text
python scripts/fidelity_check.py --before 原文.md --after 改写.md --json
python scripts/protected_spans.py --before 原文件.md --after 新文件.md --json
python scripts/scan_patterns.py --text 待查.md --json
python scripts/fidelity_check.py --selftest
python scripts/protected_spans.py --selftest
python scripts/scan_patterns.py --selftest
python scripts/evidence_kit.py --selftest
```

`scripts/evidence_kit.py` 是统一结果/错误结构与 fixture runner 的轻量内核，供声明台账与文档自检复用；`--sha256 文件路径` 可单独算文件哈希，只读离线、仅标准库。

退出码：`0` 无问题；`1` 发现差异；`2` 参数或文件错误。

## 离线与隐私边界

- `fidelity_check` / `protected_spans` / `scan_patterns` 三个核验脚本只读输入文件，不写盘、不联网、不起子进程、不读环境变量中的凭据。
- 不收集、不上传你的文本。所有比对在本机完成。
- 输出是线索，不是判决：同义改写、合理换算可能误报；归因、作者立场、比较对象仍需人工核对。脚本误报不得自动改稿。

## 无 Python 时怎么降级

按 SKILL.md 第五步十项门槛逐项人工核对：数字日期、人名机构名、引文、否定词、比较对象、范围条件、时间状态、归因、判断强度与范围、作者立场；再做双向语义核对。文件改写按交付形态一节的受保护清单逐项核对。核对不到的一律标注「未机器验证」，不宣称通过。

## 可选：MCP stdio 接入

需要让其他 Agent 运行时直接调用核验能力时，可启动内置 MCP server（仅标准库、离线、只读）：

```text
python scripts/mcp_server.py --stdio
python scripts/mcp_server.py --selftest
```

MCP 客户端配置示例（把路径替换为解压后的实际目录）：

```json
{
  "mcpServers": {
    "humanize-writing-pro": {
      "command": "python",
      "args": ["D:/path/to/humanize-writing-pro/scripts/mcp_server.py", "--stdio"]
    }
  }
}
```

工具：`fidelity_check`、`protected_spans`、`scan_patterns`；只读资源：`skill://humanize-writing-pro/references/anchor-spec.md`。传输为换行分隔 JSON-RPC 2.0；输出为复核线索不是判决，误报不得自动改稿。
