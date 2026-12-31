# AI Tone Eraser Master (humanize-writing-pro)

Makes templated, filler-heavy, mechanically transitional **Chinese** prose read naturally and specifically while preserving the author's voice. The core promise is **fidelity**: facts, numbers, quotations, qualifiers, judgment strength, and responsible parties are not lost or changed. It does not promise passing AI detection and does not do detection evasion.

This is an English description of a skill that rewrites Chinese text. The English file does not change the skill into an English-language rewriter.

**No Python needed to check fidelity**: open `assets/fidelity.html` in a browser, paste the before/after text, and see missing, added, or changed factual anchors highlighted immediately. Single offline file, no network, same rules as the Python checker (54/54 shared vectors).

## Five modes

| Mode | When to use | Output |
|---|---|---|
| Quick cleanup (default) | remove the AI tone, make it natural, too official | Rewritten text |
| Enhanced rewrite | the user gave data, experiences, or material and asks for specificity | Rewritten text + fact sources |
| Review only | see where it looks like AI, do not change it yet | Issue list; no text, no scores |
| File edit | the user explicitly asks to edit a file | Write back to file + brief note |
| Deep rewrite | change structure, swap the opening, reorder the argument | Structure plan → rewritten text |

The verb decides the action; a path only decides where the material comes from. A path with a "look" verb is review-only and does not write to disk.

## 30-second usage

```text
Strip the AI-ish tone from this passage, do not add content
—— paste text, get the rewritten text directly

See where it looks like AI, do not change it yet
—— issue list only; the original is untouched

Reword the phrasing in draft.md
—— edit the file; code blocks, tables, links, and headings are preserved verbatim
```

## Fidelity boundary

- No numbers, names, dates, or events absent from the original or authorized material are added.
- Negation, qualifiers, time, scope, attribution, and judgment strength are preserved as they are.
- When the original is vague and there is no material, only safe cuts are made; no specifics are padded in.
- Style samples are only for comparing expression habits. Never move their people, experiences, or opinions into the user's text.
- The output is a rewrite, not AI detection. It never says it can pass detection.

## Optional verification scripts

Core rewriting needs no installation. Machine-recomputable fidelity checks need Python 3.8+ only.

```text
python scripts/fidelity_check.py --before original.md --after rewritten.md --json
python scripts/protected_spans.py --before original_file.md --after new_file.md --json
python scripts/scan_patterns.py --text to-check.md --json
python scripts/fidelity_check.py --selftest
python scripts/claims_check.py
python tests/doc_check.py
python tests/gate_mutation.py
python tests/cross_impl_check.py
```

For a browser-based, offline second implementation of the same anchor rules (paste before/after, highlight differences, export Markdown/JSON), open `assets/fidelity.html` locally. The authoritative specification is `references/anchor-spec.md`.

For `.docx` file edits, format-preserving landing (OOXML `<w:t>` only, all other parts byte-identical):

```text
python scripts/apply_rewrite_docx.py apply --src original.docx --dst rewritten.docx --map rewrite_map.json
python scripts/apply_rewrite_docx.py verify --src original.docx --dst rewritten.docx
python scripts/apply_rewrite_docx.py audit --src original.docx --dst rewritten.docx --lang en
python scripts/apply_rewrite_docx.py --selftest
```

`rewrite_map.json` maps original paragraphs to rewritten text. `audit --lang en` skips Chinese-only rules and measures change at word level. Any non-zero exit stops delivery. The script writes only the `--dst` file you specify.

Exit codes: `0` no issue; `1` difference found; `2` argument or file error. Scripts are read-only, offline, and standard-library only. Output is a clue, not a verdict; a false positive never auto-changes the text. Without Python, check manually per step 5. See `references/setup-guide.md`.

## Tested and untested scope

- Tested: all 10 script/tool selftests (including MCP 10/10, SBOM 2/2, evidence kit 8/8, cross-agent pack 4/4); claims ledger 41/41 inside the package with 3 repo-only CI claims skipped (44/44 in the source repository); fixtures, anchor corpus and doc check 62/62; mutation testing 15/15 killed and fuzz 9/9; Python/browser cross-implementation vectors 54/54 on both sides; static validation 0 issues; preflight 0 high; trigger eval v2 24/24 × 2 rounds (TP=16 FP=0 FN=0 TN=8); golden set anchor retention 96.97% (32/33), 0 added numbers, with adversarial cases; offline heuristic detector comparison on the golden set (see `evaluation/`, outside the package); offline proxy ablations for H-X09; `SKILL.md` compressed to 101 lines / 11,867 B (<=12,000 B gate, previously 180 lines / 18,424 B); blind-eval and trial-kit scripts selftested (11/11 and 5/5); byte-identical reproducible builds and SBOM-to-zip verification. See `EVAL.md`, `PROVENANCE.md`, `SECURITY.md`, and `skill-sbom.json`.
- Optional MCP stdio server (`python scripts/mcp_server.py --stdio`) exposes `fidelity_check`, `protected_spans`, and `scan_patterns` as read-only tools plus the anchor specification as a read-only resource; see `references/setup-guide.md`. Cross-agent distribution (`python tools/cross_agent_pack.py --version 1.9.0 --output <dir>`) is a separate zip so the platform two-level package stays clean.
- Rhetoric and reader-layer supplement: `references/rhetoric-reader-supplement.md` adds 5 gap rules, 9 keep-boundary rows, and 5 informal-register protections; loaded on demand, never in quick clean.
- Untested: real new-session trigger rate (offline routing is not model-session evidence); blind-eval human scores (8-case anonymous pack ready, awaiting raters); 3 real-user trials (task pack ready, 0/3 collected); >=5 real-user blind evaluations and third-party audit; H-X09 model-session ablations; commercial detector comparison; live demo loading in >=2 agent runtimes.
- Untested items are not claimed as passed. Commercial detector scores and real-user trials are outside this package. See baselines and reports under `evaluation/`.

## Detection boundary

The detector comparison is an offline heuristic proxy built with the standard library, not a commercial detector. It is used only to verify the honesty of the "no promise to pass detection" stance: detectors disagree with each other and rewrite scores have no stable direction. It is never used to optimize a detection score, and it produces no "AI probability" or "human-likeness score" as a skill feature.

## Attribution

The rewriting framework references blader/humanizer v4.0.0 and Humanizer-zh by 歸藏 (MIT). Corpus observations and Chinese rules were compiled independently. See `LICENSE` and the "Sources" section in `SKILL.md`.
