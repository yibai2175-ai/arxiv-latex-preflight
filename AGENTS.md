# AGENTS.md — arxiv-latex-preflight

## 1. Architecture & Key Paths
- `arxiv_preflight/checks.py`: 10 deterministic arXiv LaTeX submission preflight checks (`0–100` score).
- `arxiv_preflight/fix_preview.py`: deterministic `--fix-preview` patch preview generator.
- `arxiv_preflight/cli.py`, `arxiv_preflight/__main__.py`: CLI entry points (`arxiv-preflight`, `python3 -m arxiv_preflight`).
- `tests/test_preflight.py`, `examples/clean_paper/`, `examples/rejected_paper/`: stdlib `unittest` suite and fixtures.
- `action.yml`, `pyproject.toml`, `.github/workflows/ci.yml`: composite GitHub Action, packaging (`>=3.9`), and CI matrix.

## 2. Verification Commands
```bash
python3 -m pip install .
python3 -W error::RuntimeWarning -m unittest discover -s tests -v
arxiv-preflight --version
python3 -m arxiv_preflight check examples/clean_paper --markdown && python3 -m arxiv_preflight check examples/clean_paper --fix-preview
```

## 3. Non-Negotiable Invariants
- **Zero runtime dependencies**: Python `>=3.9` standard library only (`dependencies = []` in `pyproject.toml`).
- **Deterministic offline checks**: Keep all 10 checks and `--fix-preview` deterministic, offline, and free of `RuntimeWarning`.
- **Interface stability**: Preserve `arxiv-preflight` CLI flags, check codes, exit codes, and `action.yml` contracts.
- **No retired subscription copy**: Never introduce retired monthly subscription wording in docs, metadata, or CLI output.
- **Public OPSEC hygiene**: Never commit internal Drive IDs, private emails/drafts, local paths, secrets, or personal identifying info.
