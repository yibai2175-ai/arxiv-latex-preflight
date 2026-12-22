"""Command-line interface for arxiv-latex-preflight (stdlib only)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import List, Optional, Sequence

from . import __version__
from .checks import (
    DEFAULT_MAX_BUNDLE_BYTES,
    DEFAULT_MAX_FILE_BYTES,
    PreflightReport,
    check_bundle,
)
from .fix_preview import FixPreviewResult, preview_safe_fixes

STATUS_BADGE = {
    "PASS": "[PASS]",
    "WARN": "[WARN]",
    "FAIL": "[FAIL]",
}

SHIELDS_COLOR = {
    "PASS": "brightgreen",
    "WARN": "yellow",
    "FAIL": "red",
}


def format_text(report: PreflightReport) -> str:
    """Format a PreflightReport as human-readable terminal text."""
    lines: List[str] = []
    lines.append(
        f"{STATUS_BADGE[report.verdict]} {report.target} "
        f"— {report.verdict} ({report.score}/100)"
    )
    stats = report.stats
    lines.append(
        f"Files: {stats.get('tex_files', 0)} .tex, {stats.get('bib_files', 0)} .bib, "
        f"{stats.get('bbl_files', 0)} .bbl, {stats.get('asset_files', 0)} total "
        f"({stats.get('bundle_mb', 0)} MiB)"
    )
    lines.append("")
    lines.append("Checks (10):")
    for check in report.checks:
        badge = STATUS_BADGE[check.status]
        delta = f" ({check.score_delta})" if check.score_delta else ""
        lines.append(f"  {badge} {check.id}: {check.summary}{delta}")

    if report.findings:
        lines.append("")
        lines.append(f"Findings ({len(report.findings)}):")
        for finding in report.findings:
            sev = finding.severity.upper()
            lines.append(
                f"  - [{sev}] {finding.code} at {finding.file}:{finding.line}: "
                f"{finding.message}"
            )
            if finding.hint:
                lines.append(f"      Hint: {finding.hint}")
    return "\n".join(lines) + "\n"


def format_fix_preview(preview: FixPreviewResult) -> str:
    """Format a non-mutating safe auto-fix unified diff preview."""
    lines: List[str] = [
        f"# arxiv-latex-preflight --fix-preview (non-mutating, target: {preview.target})",
        f"# Files scanned: {preview.files_scanned} | Files with safe repairs: {preview.files_changed}",
    ]
    if preview.changes_by_rule:
        breakdown = ", ".join(
            f"{rule}={count}" for rule, count in sorted(preview.changes_by_rule.items())
        )
        lines.append(f"# Safe repairs: {breakdown}")
    if preview.skipped_rules:
        lines.append(
            f"# Manual review still required: {', '.join(preview.skipped_rules)}"
        )
    if preview.diff:
        lines.append(preview.diff)
    else:
        lines.append("# No safe automatic repairs needed (input files untouched).")
    return "\n".join(lines) + "\n"


def format_markdown(
    report: PreflightReport,
    fix_preview: Optional[FixPreviewResult] = None,
) -> str:
    """Format a PreflightReport as a GitHub PR-comment Markdown audit report."""
    data = report.to_dict()
    summary = data["summary"]
    color = SHIELDS_COLOR.get(report.verdict, "lightgrey")
    badge_url = (
        f"https://img.shields.io/badge/arXiv%20Preflight-"
        f"{report.verdict}%20{report.score}%2F100-{color}"
    )
    lines: List[str] = [
        f"## arXiv LaTeX Preflight Report — `{report.verdict}` ({report.score}/100)",
        "",
        f"![arXiv Preflight: {report.verdict} {report.score}/100]({badge_url})",
        "",
        f"- **Target:** `{report.target}`",
        f"- **Checks Passed:** {summary['passed_checks']}/{summary['total_checks']}",
        f"- **Errors:** {summary['error_count']} | **Warnings:** {summary['warning_count']}",
        f"- **Bundle Size:** {report.stats.get('bundle_mb', 0)} MiB "
        f"({report.stats.get('asset_files', 0)} file(s))",
        "",
        "### Rule Summary",
        "",
        "| Rule | Status | Severity | Errors | Warnings | Details | Delta |",
        "| :--- | :---: | :---: | :---: | :---: | :--- | :---: |",
    ]
    for check in report.checks:
        if check.error_count > 0:
            sev_label = "ERROR"
        elif check.warning_count > 0:
            sev_label = "WARNING"
        else:
            sev_label = "PASS"
        lines.append(
            f"| `{check.id}` | **{check.status}** | `{sev_label}` | "
            f"{check.error_count} | {check.warning_count} | {check.summary} | {check.score_delta} |"
        )

    if report.findings:
        lines.extend(
            [
                "",
                "### Findings",
                "",
                "| Severity | Rule | Location | Message |",
                "| :---: | :--- | :--- | :--- |",
            ]
        )
        for finding in report.findings:
            msg = finding.message.replace("|", "\\|")
            lines.append(
                f"| `{finding.severity.upper()}` | `{finding.code}` | "
                f"`{finding.file}:{finding.line}` | {msg} |"
            )

    if fix_preview is not None:
        lines.extend(
            [
                "",
                "### Safe Auto-Fix Preview (Non-Mutating)",
                "",
                f"- **Files with safe repairs:** {fix_preview.files_changed}/{fix_preview.files_scanned}",
            ]
        )
        if fix_preview.skipped_rules:
            skipped = ", ".join(f"`{r}`" for r in fix_preview.skipped_rules)
            lines.append(f"- **Manual review required:** {skipped}")
        if fix_preview.diff:
            lines.extend(["", "```diff", fix_preview.diff, "```"])
        else:
            lines.append("- No safe automatic repairs needed (input files untouched).")

    lines.append("")
    lines.append(
        "_Generated by [arxiv-latex-preflight](https://github.com/yibai2175-ai/arxiv-latex-preflight) "
        "by Yibai Studio / ActionBridge Labs · Browser checker: "
        "[EN](https://yibai2175-ai.github.io/tools/arxiv-preflight-checker/) / "
        "[JP](https://yibai2175-ai.github.io/jp/tools/arxiv-preflight-checker/)._"
    )
    return "\n".join(lines) + "\n"


def format_json(
    report: PreflightReport,
    fix_preview: Optional[FixPreviewResult] = None,
) -> str:
    """Format a PreflightReport as pretty-printed JSON."""
    payload = report.to_dict()
    if fix_preview is not None:
        payload["fix_preview"] = fix_preview.to_dict()
    return json.dumps(payload, indent=2, sort_keys=False) + "\n"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="arxiv-preflight",
        description="Pure-Python 10-check arXiv LaTeX submission preflight validator.",
    )
    parser.add_argument(
        "--version",
        "-V",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(dest="command")

    check_parser = subparsers.add_parser(
        "check",
        help="Validate an arXiv LaTeX submission directory or single .tex file.",
    )
    check_parser.add_argument(
        "path",
        help="Path to the submission directory or main .tex file.",
    )
    check_parser.add_argument(
        "--format",
        "-f",
        choices=("text", "json", "markdown"),
        default="text",
        help="Output format (default: text).",
    )
    check_parser.add_argument(
        "--markdown",
        action="store_true",
        help="Output a GitHub PR-comment Markdown report with shields.io badge (alias for --format markdown).",
    )
    check_parser.add_argument(
        "--fix-preview",
        action="store_true",
        help="Output a non-mutating unified diff preview of safe arXiv LaTeX repairs.",
    )
    check_parser.add_argument(
        "--output",
        "-o",
        default=None,
        help="Optional file path to write the rendered report instead of stdout.",
    )
    check_parser.add_argument(
        "--fail-on-warn",
        action="store_true",
        help="Exit with code 1 when warning-only findings are present.",
    )
    check_parser.add_argument(
        "--strict-ascii",
        action="store_true",
        help="Treat any non-ASCII code point (> U+007F) as an error.",
    )
    check_parser.add_argument(
        "--max-file-mb",
        type=float,
        default=DEFAULT_MAX_FILE_BYTES / (1024 * 1024),
        help="Single-asset size limit in MiB (default: 10.0).",
    )
    check_parser.add_argument(
        "--max-bundle-mb",
        type=float,
        default=DEFAULT_MAX_BUNDLE_BYTES / (1024 * 1024),
        help="Total bundle size limit in MiB (default: 50.0).",
    )
    return parser


def _normalize_argv(argv: Sequence[str]) -> List[str]:
    """Allow both `arxiv-preflight check <path>` and shorthand `arxiv-preflight <path>`."""
    args = list(argv)
    if not args:
        return args
    first = args[0]
    if first in {"check", "-h", "--help", "-V", "--version"}:
        return args
    return ["check", *args]


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    raw_args = list(sys.argv[1:] if argv is None else argv)
    try:
        args = parser.parse_args(_normalize_argv(raw_args))
    except SystemExit as exc:
        code = exc.code
        if code is None:
            return 0
        return int(code) if isinstance(code, int) else 2

    if args.command != "check":
        parser.print_help(sys.stderr)
        return 2

    if args.max_file_mb <= 0 or args.max_bundle_mb <= 0:
        print("Error: --max-file-mb and --max-bundle-mb must be positive.", file=sys.stderr)
        return 2

    max_file_bytes = int(args.max_file_mb * 1024 * 1024)
    max_bundle_bytes = int(args.max_bundle_mb * 1024 * 1024)

    try:
        report = check_bundle(
            args.path,
            max_file_bytes=max_file_bytes,
            max_bundle_bytes=max_bundle_bytes,
            strict_ascii=args.strict_ascii,
        )
        preview: Optional[FixPreviewResult] = None
        if args.fix_preview:
            preview = preview_safe_fixes(
                args.path,
                max_file_bytes=max_file_bytes,
                max_bundle_bytes=max_bundle_bytes,
                strict_ascii=args.strict_ascii,
            )
    except (FileNotFoundError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    fmt = "markdown" if args.markdown else args.format
    if fmt == "json":
        rendered = format_json(report, fix_preview=preview)
    elif fmt == "markdown":
        rendered = format_markdown(report, fix_preview=preview)
    elif preview is not None:
        rendered = format_fix_preview(preview)
    else:
        rendered = format_text(report)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)

    if report.verdict == "FAIL":
        return 1
    if report.verdict == "WARN" and args.fail_on_warn:
        return 1
    return 0
