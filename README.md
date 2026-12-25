# arxiv-latex-preflight

[![CI](https://github.com/yibai2175-ai/arxiv-latex-preflight/actions/workflows/ci.yml/badge.svg)](https://github.com/yibai2175-ai/arxiv-latex-preflight/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Pure-Python CLI, library, and composite GitHub Action for **10-check arXiv LaTeX submission preflight validation**. Zero runtime dependencies (Python 3.9+ standard library only).

Built by **Yibai Studio** / **ActionBridge Labs** · MIT Licensed.

- **Free Browser Checker:** [EN `/tools/arxiv-preflight-checker/`](https://yibai2175-ai.github.io/tools/arxiv-preflight-checker/) · [JP `/jp/tools/arxiv-preflight-checker/`](https://yibai2175-ai.github.io/jp/tools/arxiv-preflight-checker/)
- **Interactive 24-Model Physics Lab (`/lab v6.5`):** [actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab#lab-featured-strip](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab#lab-featured-strip) *(with `#lab-featured-strip` & `?model=` permalinks)*
- **Repository:** [github.com/yibai2175-ai/arxiv-latex-preflight](https://github.com/yibai2175-ai/arxiv-latex-preflight)

---

## Visual Preview & Case Study

![9 Deterministic LaTeX Checks + SymPy Lindblad & Euler Proofs in GitHub Actions](https://yibai2175-ai.github.io/assets/devto/fig_5333160.png)

> **See this verification & visual pipeline in production:** [SymPy-Verified STEM Physics Explainer Reel Case Study](https://yibai2175-ai.github.io/case-studies/stem-physics-explainer-reel/)

---

## The 10 Preflight Checks

Every check is worth 10 points (starting at `100/100`). Errors deduct `10` points (`FAIL`); warning-only findings deduct `3` points (`WARN`).

| # | Check Code | What It Catches |
| :-: | :--- | :--- |
| 1 | `MISSING_DOCUMENTCLASS` | No active `\documentclass{...}` declaration in any `.tex` file |
| 2 | `MISSING_PDFOUTPUT` | `pdflatex` / `hyperref` / PDF-or-raster graphic workflow missing `\pdfoutput=1` in the first 5 lines (`WARN` if present after line 5) |
| 3 | `FORBIDDEN_SHELL_ESCAPE_PKG` | `minted`, `svg`, `gnuplottex`, `epstopdf`, `--shell-escape`, `\write18` / `\immediate\write18`, `\input{|...}` (and `\include{|...}` / quoted or unbraced pipe forms), or `\openout` targeting absolute (`/` / `C:\`), home (`~/`), pipe (`|`), or parent (`../`) paths in active `.tex` sources (ignoring `%` comments and verbatim blocks) or build configs (`Makefile`, `latexmkrc`, `00README.XXX`) |
| 4 | `UNSAFE_INCLUDEGRAPHICS_PATH` | Absolute POSIX (`/`), Windows drive (`C:\`), home (`~/`), backslash (`\`), or parent traversal (`../`) paths in `\includegraphics`, plus local-path / PII / SSRF URL leaks (`file://`, `http(s)://169.254.169.254`, `http(s)://metadata.google.internal`, `http(s)://localhost`, `http(s)://127.0.0.1`, `/Users/...`, `/home/...`, `C:\...`) inside `\url{}`, `\href{}`, `\includegraphics{}`, or active `.tex` text |
| 5 | `MISSING_BBL_FILE` | `\bibliography{...}` or `\addbibresource{...}` present without a matching `.bbl` file |
| 6 | `BROKEN_REF_OR_CITE` | `\ref`, `\eqref`, `\pageref`, `\autoref`, `\cref`, `\Cref`, `\vref`, or `\cite*` targeting a missing `\label`, `\bibitem`, or `.bib` key |
| 7 | `DUPLICATE_LABEL` | Repeated `\label{...}` keys within a file or across included `.tex` files |
| 8 | `RAW_NON_ASCII_LEAK` | Raw CJK (`U+2E80..U+2EFF`, `U+3000..U+30FF`, `U+3400..U+4DBF`, `U+4E00..U+9FFF`, `U+AC00..U+D7AF`, `U+F900..U+FAFF`, `U+FF00..U+FFEF`, `U+20000..U+2A6DF`), emoji/dingbats (`U+2600..U+27BF`, `U+1F000..U+1FAFF`), replacement char `U+FFFD`, NBSP `U+00A0`, zero-width/bidi/BOM controls (warnings for other non-ASCII, or errors with `--strict-ascii`) |
| 9 | `MATH_DELIMITER_OR_COMMENT_PITFALL` | Unmatched `$`, `$$`, `\(`, `\)`, `\[`, `\]`, unescaped `%` after digits (`95%`), or unescaped `%` swallowing a closing math delimiter on the same line |
| 10 | `OVERSIZED_ASSET_BUNDLE` | Single asset exceeding `10 MiB` or total submission bundle exceeding `50 MiB` (configurable via `--max-file-mb` / `--max-bundle-mb`) |

---

## Installation

```bash
# Zero-dependency stdlib install
pip install .

# Or run straight from a checkout
python3 -m arxiv_preflight --version
```

---

## CLI Usage

```bash
# Validate a clean submission bundle (100/100 PASS, exit 0)
python3 -m arxiv_preflight check examples/clean_paper

# Validate a rejected draft (FAIL, exit 1)
python3 -m arxiv_preflight check examples/rejected_paper

# Shorthand without the `check` subcommand (GitHub PR-comment Markdown + shields.io badge)
python3 -m arxiv_preflight examples/clean_paper --markdown

# Non-mutating unified diff preview of safe arXiv LaTeX repairs (never edits input files)
python3 -m arxiv_preflight check examples/rejected_paper --fix-preview

# Combine PR-comment Markdown report with embedded diff preview
python3 -m arxiv_preflight check examples/rejected_paper --markdown --fix-preview

# Write machine-readable JSON report (also embeds `fix_preview` when combined with --fix-preview)
python3 -m arxiv_preflight check examples/clean_paper --format json --output preflight-report.json

# Strict CI mode: fail on warnings and any non-ASCII (> U+007F)
python3 -m arxiv_preflight check . --fail-on-warn --strict-ascii

# Custom size limits (MiB)
python3 -m arxiv_preflight check . --max-file-mb 5 --max-bundle-mb 30
```

### Verbatim `--markdown` Output (`examples/rejected_paper`, exit `1`)

```markdown
## arXiv LaTeX Preflight Report — `FAIL` (20/100)

![arXiv Preflight: FAIL 20/100](https://img.shields.io/badge/arXiv%20Preflight-FAIL%2020%2F100-red)

- **Target:** `examples/rejected_paper`
- **Checks Passed:** 2/10
- **Errors:** 11 | **Warnings:** 0
- **Bundle Size:** 0.001 MiB (2 file(s))

### Rule Summary

| Rule | Status | Severity | Errors | Warnings | Details | Delta |
| :--- | :---: | :---: | :---: | :---: | :--- | :---: |
| `MISSING_DOCUMENTCLASS` | **PASS** | `PASS` | 0 | 0 | OK | 0 |
| `MISSING_PDFOUTPUT` | **FAIL** | `ERROR` | 1 | 0 | 1 error(s) | -10 |
| `FORBIDDEN_SHELL_ESCAPE_PKG` | **FAIL** | `ERROR` | 1 | 0 | 1 error(s) | -10 |
| `UNSAFE_INCLUDEGRAPHICS_PATH` | **FAIL** | `ERROR` | 2 | 0 | 2 error(s) | -10 |
| `MISSING_BBL_FILE` | **FAIL** | `ERROR` | 1 | 0 | 1 error(s) | -10 |
| `BROKEN_REF_OR_CITE` | **FAIL** | `ERROR` | 2 | 0 | 2 error(s) | -10 |
| `DUPLICATE_LABEL` | **FAIL** | `ERROR` | 1 | 0 | 1 error(s) | -10 |
| `RAW_NON_ASCII_LEAK` | **FAIL** | `ERROR` | 1 | 0 | 1 error(s) | -10 |
| `MATH_DELIMITER_OR_COMMENT_PITFALL` | **FAIL** | `ERROR` | 2 | 0 | 2 error(s) | -10 |
| `OVERSIZED_ASSET_BUNDLE` | **PASS** | `PASS` | 0 | 0 | OK | 0 |

### Findings

| Severity | Rule | Location | Message |
| :---: | :--- | :--- | :--- |
| `ERROR` | `BROKEN_REF_OR_CITE` | `main.tex:17` | Citation key 'ghost2026' not found in any .bbl \bibitem or .bib entry. |
| `ERROR` | `BROKEN_REF_OR_CITE` | `main.tex:17` | Cross-reference targets undefined label 'eq:missing'. |
| `ERROR` | `DUPLICATE_LABEL` | `sections/appendix.tex:7` | Duplicate \label{eq:ham} defined 2 times (main.tex:22, sections/appendix.tex:7). |
| `ERROR` | `FORBIDDEN_SHELL_ESCAPE_PKG` | `main.tex:5` | Package 'minted' requires shell-escape or external conversion disallowed on arXiv. |
| `ERROR` | `MATH_DELIMITER_OR_COMMENT_PITFALL` | `main.tex:16` | Unescaped '%' immediately follows a digit and comments out the rest of the line. |
| `ERROR` | `MATH_DELIMITER_OR_COMMENT_PITFALL` | `main.tex:18` | Unmatched '$' inline math delimiter (never closed before end of file). |
| `ERROR` | `MISSING_BBL_FILE` | `main.tex:34` | Bibliography command referencing 'refs' found, but no .bbl file is present in the bundle. |
| `ERROR` | `MISSING_PDFOUTPUT` | `main.tex:1` | PDF/hyperref workflow detected without \pdfoutput=1 in the first 5 lines. |
| `ERROR` | `RAW_NON_ASCII_LEAK` | `sections/appendix.tex:11` | Non-breaking space detected at U+00A0. |
| `ERROR` | `UNSAFE_INCLUDEGRAPHICS_PATH` | `main.tex:26` | Unsafe \includegraphics path '/Users/author/plots/fig1.pdf': Absolute POSIX path is forbidden in arXiv bundles. |
| `ERROR` | `UNSAFE_INCLUDEGRAPHICS_PATH` | `main.tex:27` | Unsafe \includegraphics path '../external/fig2.pdf': Parent directory traversal ('..') is unsafe in arXiv bundles. |

_Generated by [arxiv-latex-preflight](https://github.com/yibai2175-ai/arxiv-latex-preflight) by Yibai Studio / ActionBridge Labs · Browser checker: [EN](https://yibai2175-ai.github.io/tools/arxiv-preflight-checker/) / [JP](https://yibai2175-ai.github.io/jp/tools/arxiv-preflight-checker/)._
```

### Verbatim `--fix-preview` Output (`examples/rejected_paper`, non-mutating, exit `1`)

```diff
# arxiv-latex-preflight --fix-preview (non-mutating, target: examples/rejected_paper)
# Files scanned: 2 | Files with safe repairs: 2
# Safe repairs: MATH_DELIMITER_OR_COMMENT_PITFALL=1, MISSING_PDFOUTPUT=1, RAW_NON_ASCII_LEAK=1
# Manual review still required: BROKEN_REF_OR_CITE, DUPLICATE_LABEL, FORBIDDEN_SHELL_ESCAPE_PKG, MATH_DELIMITER_OR_COMMENT_PITFALL, MISSING_BBL_FILE, UNSAFE_INCLUDEGRAPHICS_PATH
--- a/main.tex
+++ b/main.tex
@@ -1,3 +1,4 @@
+\pdfoutput=1
 \documentclass[11pt]{article}
 \usepackage{amsmath}
 \usepackage{graphicx}
@@ -13,7 +14,7 @@
 \section{Overview}
 \label{sec:intro}
 
-We observe 95% agreement with the synthetic baseline.
+We observe 95\% agreement with the synthetic baseline.
 This contradicts Eq.~\eqref{eq:missing} and prior work~\cite{ghost2026}.
 The unclosed inline math expression is $E = mc^2.
 
--- a/sections/appendix.tex
+++ b/sections/appendix.tex
@@ -8,4 +8,4 @@
 \end{equation}
 
 Problematic invisible NBSP/BOM check token below:
-Value: 42 units.
+Value: 42~units.
```

Safe automatic previews cover: inserting/moving `\pdfoutput=1` to line 1, escaping unescaped `%` immediately following digits (outside `\verb|...|` and verbatim blocks), normalizing relative backslash separators (`\`) to `/` inside `\includegraphics`, and normalizing `U+00A0` (`~`) / stripping invisible zero-width, bidi, and BOM code points. Ambiguous or semantic issues (shell-escape packages, missing `.bbl`, unclosed math delimiters, absolute paths, raw CJK/emoji) are left untouched for manual review.

### Exit Codes

- `0` — `PASS` (or `WARN` when `--fail-on-warn` is not set)
- `1` — `FAIL` (or `WARN` when `--fail-on-warn` is set)
- `2` — Usage error, missing path, or invalid limit argument

---

## Python Library API

```python
from arxiv_preflight import check_bundle, check_latex_text

report = check_bundle("examples/clean_paper")
print(report.verdict, report.score)  # PASS 100

snippet = check_latex_text(r"\begin{document}95% confidence\end{document}")
print([f.code for f in snippet.findings])
```

---

## GitHub Action Usage

```yaml
name: arXiv Preflight

on: [push, pull_request]

jobs:
  preflight:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: yibai2175-ai/arxiv-latex-preflight@v1.0.0
        with:
          path: .
          format: markdown
          fail-on-warn: "false"
          strict-ascii: "false"
          max-file-mb: "10"
          max-bundle-mb: "50"
```

Outputs: `status` (`pass` / `warn` / `fail`), `score` (`0`–`100`), `report-json` (path to JSON artifact).

---

## Examples

- [`examples/clean_paper/`](examples/clean_paper/) — Passes all 10 checks (`100/100 PASS`).
- [`examples/rejected_paper/`](examples/rejected_paper/) — Triggers 8 common source/bundle failures (`20/100 FAIL`). Oversized asset thresholds are verified in [`tests/test_preflight.py`](tests/test_preflight.py) to keep the repository lightweight.

---

## Running Tests

```bash
python3 -W error::RuntimeWarning -m unittest -v tests/test_preflight.py
```

---

## Companion Tools & Research Suites

Take your manuscript from clean arXiv packaging to symbolic proof verification and interactive simulations:

| Resource | Details | Link |
| :--- | :--- | :--- |
| **`sympy-physics-verifier`** | Companion symbolic verification CLI & tests (`main` at `c08d273`) | [github.com/yibai2175-ai/sympy-physics-verifier](https://github.com/yibai2175-ai/sympy-physics-verifier) |
| **`physics-latex-referee`** | Companion LaTeX physics referee checker (`main` at `2c7a730`) | [github.com/yibai2175-ai/physics-latex-referee](https://github.com/yibai2175-ai/physics-latex-referee) |
| **arXiv Preflight Checker (Browser)** | Instant zero-install browser preflight check (`30/30` EN/JP free browser tools, `60` localized pages, `135` sitemap routes, `60/60` reciprocal `hreflang`) | [Open `/tools/arxiv-preflight-checker/`](https://yibai2175-ai.github.io/tools/arxiv-preflight-checker/) |
| **Pack 02 `v3.0`** | AI Physics Referee Cross-Audit & SymPy Verification Suite | [View Pack 02 `v3.0` (`lekie`)](https://yibai4.gumroad.com/l/lekie) |
| **Pack 04 `v2.0`** | AP/IB/Olympiad Math & Physics Kit — code `CALC14` | [View Pack 04 `v2.0` (`CALC14`)](https://yibai4.gumroad.com/l/evgdqu) |
| **All-Access Bundle `v6.5` (Packs 01–06)** | Complete Yibai Studio / ActionBridge Labs STEM & MCP pack bundle (`BUNDLE45`) | [View All-Access Bundle `v6.5` (`BUNDLE45`)](https://yibai4.gumroad.com/l/hrtmnw) |
| **24-Model Interactive Physics Lab (`/lab v6.5`)** | Live 60fps browser physics sandbox (`#lab-featured-strip` & `?model=` permalinks) | [Open `/lab#lab-featured-strip`](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab#lab-featured-strip) |
| **Live MCP Playground (`actionbridge-mcp` `v2.2.0`)** | `22` live read-only `/mcp` tools (`44` presets, `5,883` tok / `95/100 PASS`, `BURIED_NORMATIVE_CONSTRAINT`, `HTTPS_DOWNGRADE_REDIRECT`, `BROWSER_ORIGIN_BLOCKED`) | [Open `/playground`](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/playground) · [Dogfood preset](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/playground?tool=audit_mcp_token_budget&preset=dogfood) |
| **Glama MCP Connector (`TDQS 4.2/5.0`)** | ActionBridge MCP remote connector directory listing | [Glama MCP Connector](https://glama.ai/mcp/connectors/io.github.yibai2175-ai/actionbridge-mcp) |

More open-source tools: [github.com/yibai2175-ai](https://github.com/yibai2175-ai) · Contact: `yibai2175@gmail.com`

---

## Live 24-Model Interactive Physics Lab & STEM Kits

Explore 24 deterministic, browser-native 60fps physics and math simulations (zero install, dark cinema & lecture paper themes, `#lab-featured-strip` & `?model=` permalinks, `1920x1080` PNG & WebM export) alongside our production STEM kits:

| Resource | Link |
| :--- | :--- |
| **Live 24-Model Interactive Physics Lab (`/lab v6.5`)** | [actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab#lab-featured-strip](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab#lab-featured-strip) |
| **Live 1080p Showcase (`/showcase`)** | [actionbridge-mcp-hf3mflzhvq-de.a.run.app/showcase](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/showcase) |
| **Live MCP Playground (`actionbridge-mcp` `v2.2.0`, `22` `/mcp` tools, `5,883` tok / `95/100 PASS`)** | [Dogfood Audit (`?tool=audit_mcp_token_budget&preset=dogfood`)](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/playground?tool=audit_mcp_token_budget&preset=dogfood) |
| **Glama MCP Connector (`TDQS 4.2/5.0`)** | [glama.ai/mcp/connectors/io.github.yibai2175-ai/actionbridge-mcp](https://glama.ai/mcp/connectors/io.github.yibai2175-ai/actionbridge-mcp) |
| **Free Browser Tools (`30/30` EN/JP, `60` localized pages, `135` sitemap routes)** | [EN `/tools/`](https://yibai2175-ai.github.io/tools/) · [JP `/jp/tools/`](https://yibai2175-ai.github.io/jp/tools/) |
| **All-Access Bundle `v6.5` (Packs 01–06, `BUNDLE45`)** | [yibai4.gumroad.com/l/hrtmnw](https://yibai4.gumroad.com/l/hrtmnw) |

---

## License

[MIT License](LICENSE) © 2026 Yibai Studio
