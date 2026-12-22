# arxiv-latex-preflight

[![CI](https://github.com/yibai2175-ai/arxiv-latex-preflight/actions/workflows/ci.yml/badge.svg)](https://github.com/yibai2175-ai/arxiv-latex-preflight/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Pure-Python CLI, library, and composite GitHub Action for **10-check arXiv LaTeX submission preflight validation**. Zero runtime dependencies (Python 3.9+ standard library only).

Built by **Yibai Studio** / **ActionBridge Labs** · MIT Licensed.

- **Free Browser Checker:** [yibai2175-ai.github.io/tools/arxiv-preflight-checker/](https://yibai2175-ai.github.io/tools/arxiv-preflight-checker/)
- **Interactive Physics Lab (`/lab v5.5`):** [actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab)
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
| 3 | `FORBIDDEN_SHELL_ESCAPE_PKG` | `minted`, `svg`, `gnuplottex`, `epstopdf`, `--shell-escape`, or `\write18` in `.tex` sources or build configs (`Makefile`, `latexmkrc`, `00README.XXX`) |
| 4 | `UNSAFE_INCLUDEGRAPHICS_PATH` | Absolute POSIX (`/`), Windows drive (`C:\`), home (`~/`), backslash (`\`), or parent traversal (`../`) paths in `\includegraphics` |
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

# Shorthand without the `check` subcommand
python3 -m arxiv_preflight examples/clean_paper --format markdown

# Write machine-readable JSON report
python3 -m arxiv_preflight check examples/clean_paper --format json --output preflight-report.json

# Strict CI mode: fail on warnings and any non-ASCII (> U+007F)
python3 -m arxiv_preflight check . --fail-on-warn --strict-ascii

# Custom size limits (MiB)
python3 -m arxiv_preflight check . --max-file-mb 5 --max-bundle-mb 30
```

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
| **arXiv Preflight Checker (Browser)** | Instant zero-install browser preflight check | [Open `/tools/arxiv-preflight-checker/`](https://yibai2175-ai.github.io/tools/arxiv-preflight-checker/) |
| **Pack 02 `v2.0`** | AI Physics Referee Cross-Audit & SymPy Verification Suite | [View Pack 02 `v2.0` (`lekie`)](https://yibai4.gumroad.com/l/lekie) |
| **Pack 04 `v2.0`** | Symbolic Calculus & Derivation Verification Kit — code `CALC14` | [View Pack 04 `v2.0` (`CALC14`)](https://yibai4.gumroad.com/l/evgdqu) |
| **Mega-Bundle `v4.0`** | Complete all-access STEM & verification bundle — code `BUNDLE45` | [View Mega-Bundle `v4.0` (`BUNDLE45`)](https://yibai4.gumroad.com/l/hrtmnw) |
| **Interactive Physics Lab `/lab v5.5`** | Live browser-based physics simulation sandbox | [Open `/lab v5.5`](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab) |

More open-source tools: [github.com/yibai2175-ai](https://github.com/yibai2175-ai) · Contact: `yibai2175@gmail.com`

---

## Live 24-Model Interactive Physics Lab & STEM Kits

Explore 24 deterministic, browser-native 60fps physics and math simulations (zero install, dark cinema & lecture paper themes, `1920x1080` PNG & WebM export) alongside our production STEM kits:

| Resource | Link |
| :--- | :--- |
| **Live 24-Model Interactive Physics Lab (`/lab`)** | [actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/lab) |
| **Live 1080p Showcase (`/showcase`)** | [actionbridge-mcp-hf3mflzhvq-de.a.run.app/showcase](https://actionbridge-mcp-hf3mflzhvq-de.a.run.app/showcase) |
| **All-Access STEM & MCP Mega-Bundle (Packs 01-06)** | [yibai4.gumroad.com/l/hrtmnw](https://yibai4.gumroad.com/l/hrtmnw) |

---

## License

[MIT License](LICENSE) © 2026 Yibai Studio
