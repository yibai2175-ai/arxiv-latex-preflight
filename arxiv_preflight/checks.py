"""Core 10-check arXiv LaTeX submission preflight engine (stdlib only)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import os
from pathlib import Path
import re
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

DEFAULT_MAX_FILE_BYTES = 10 * 1024 * 1024  # 10 MiB
DEFAULT_MAX_BUNDLE_BYTES = 50 * 1024 * 1024  # 50 MiB

ALL_CHECK_CODES: Tuple[str, ...] = (
    "MISSING_DOCUMENTCLASS",
    "MISSING_PDFOUTPUT",
    "FORBIDDEN_SHELL_ESCAPE_PKG",
    "UNSAFE_INCLUDEGRAPHICS_PATH",
    "MISSING_BBL_FILE",
    "BROKEN_REF_OR_CITE",
    "DUPLICATE_LABEL",
    "RAW_NON_ASCII_LEAK",
    "MATH_DELIMITER_OR_COMMENT_PITFALL",
    "OVERSIZED_ASSET_BUNDLE",
)

FORBIDDEN_PACKAGES: Tuple[str, ...] = (
    "minted",
    "svg",
    "gnuplottex",
    "epstopdf",
)

SHELL_ESCAPE_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(?:^|[\s\"'=])-{1,2}shell-escape\b"), "--shell-escape flag"),
    (re.compile(r"\\immediate\s*\\write\s*18\b"), r"\immediate\write18 command"),
    (re.compile(r"\\write\s*18\b"), r"\write18 command"),
    (re.compile(r"\\(?:input|include)\s*\{\s*\|[^}]*\}"), r"\input{|...} pipe execution"),
    (re.compile(r'\\input\s*"\|[^"]*"'), r'\input "|..." pipe execution'),
    (re.compile(r"\\input\s+\|[^\s{}%]+"), r"\input |... pipe execution"),
)

# Numeric Unicode ranges for non-ASCII leak checks (zero raw CJK in source).
CJK_RANGES: Tuple[Tuple[int, int, str], ...] = (
    (0x2E80, 0x2EFF, "CJK Radicals Supplement"),
    (0x3000, 0x303F, "CJK Symbols and Punctuation"),
    (0x3040, 0x309F, "Hiragana"),
    (0x30A0, 0x30FF, "Katakana"),
    (0x31C0, 0x31EF, "CJK Strokes"),
    (0x3400, 0x4DBF, "CJK Unified Ideographs Extension A"),
    (0x4E00, 0x9FFF, "CJK Unified Ideographs"),
    (0xAC00, 0xD7AF, "Hangul Syllables"),
    (0xF900, 0xFAFF, "CJK Compatibility Ideographs"),
    (0xFF00, 0xFFEF, "Halfwidth and Fullwidth Forms"),
    (0x20000, 0x2A6DF, "CJK Unified Ideographs Extension B"),
)

EMOJI_RANGES: Tuple[Tuple[int, int, str], ...] = (
    (0x2600, 0x27BF, "Symbols/Dingbats"),
    (0x1F000, 0x1FAFF, "Emoji/Pictographs"),
)

INVISIBLE_OR_PROBLEM_RANGES: Tuple[Tuple[int, int, str], ...] = (
    (0x00A0, 0x00A0, "Non-breaking space"),
    (0x200B, 0x200F, "Zero-width/directional mark"),
    (0x202A, 0x202E, "Bidi control character"),
    (0x2060, 0x206F, "Invisible formatting character"),
    (0xFEFF, 0xFEFF, "Byte order mark (BOM)"),
    (0xFFFD, 0xFFFD, "Unicode replacement character"),
)

IGNORED_DIRS: Set[str] = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    "node_modules",
}

BUILD_CONFIG_NAMES: Set[str] = {
    "makefile",
    "gnumakefile",
    "latexmkrc",
    ".latexmkrc",
    "00readme.xxx",
    "00readme.json",
    "build.sh",
}

RE_DOCUMENTCLASS = re.compile(r"\\documentclass(?:\s*\[[^\]]*\])?\s*\{([^}]+)\}")
RE_PDFOUTPUT = re.compile(r"\\pdfoutput\s*=\s*1\b")
RE_USEPACKAGE = re.compile(
    r"\\(?:usepackage|RequirePackage)(?:\s*\[([^\]]*)\])?\s*\{([^}]+)\}"
)
RE_INCLUDEGRAPHICS = re.compile(
    r"\\includegraphics\*?(?:\s*\[[^\]]*\])?\s*\{([^}]+)\}"
)
RE_URL_CMD = re.compile(r"\\url\s*\{([^}]+)\}")
RE_HREF_CMD = re.compile(r"\\href(?:\s*\[[^\]]*\])?\s*\{([^}]+)\}")
RE_OPENOUT = re.compile(
    r"(?:\\immediate[ \t]*)?\\openout[ \t]*(?:\\[A-Za-z@]+|\d+)[ \t]*=?[ \t]*"
    r'(?:"([^"]+)"|\'([^\']+)\'|\{([^}]+)\}|([^\s{}%;]+))'
)
RE_SSRF_OR_FILE_URL = re.compile(
    r"(?i)(?:"
    r"\bfile://[^\s\"'}\])>]*"
    r"|https?://169\.254\.169\.254(?::\d+)?(?=[/?#\s\"'}\])>,;]|$|\.(?:\s|$))"
    r"|https?://metadata\.google\.internal(?::\d+)?(?=[/?#\s\"'}\])>,;]|$|\.(?:\s|$))"
    r"|https?://localhost(?::\d+)?(?=[/?#\s\"'}\])>,;]|$|\.(?:\s|$))"
    r"|https?://127\.0\.0\.1(?::\d+)?(?=[/?#\s\"'}\])>,;]|$|\.(?:\s|$))"
    r")"
)
RE_LOCAL_USER_PREFIX = re.compile(r"^/(?:Users|home)(?:/|$)")
RE_BIBLIOGRAPHY = re.compile(r"\\bibliography\s*\{([^}]+)\}")
RE_ADDBIBRESOURCE = re.compile(r"\\addbibresource(?:\s*\[[^\]]*\])?\s*\{([^}]+)\}")
RE_LABEL = re.compile(r"\\label\s*\{([^}]+)\}")
RE_BIBITEM = re.compile(r"\\bibitem(?:\s*\[[^\]]*\])?\s*\{([^}]+)\}")
RE_BIB_ENTRY = re.compile(r"^\s*@([A-Za-z]+)\s*\{\s*([^,\s}]+)\s*,", re.MULTILINE)
RE_REF = re.compile(
    r"\\(?:eq|page|auto|c|C|v)?ref\*?\s*\{([^}]+)\}"
)
RE_CITE = re.compile(
    r"\\(?:no|paren|text|auto)?cite(?:p|t|alp|alt|author|year)?\*?"
    r"(?:\s*\[[^\]]*\]){0,2}\s*\{([^}]+)\}"
)
RE_MATH_ENV_BEGIN = re.compile(
    r"\\begin\s*\{(equation|align|gather|multline|flalign|eqnarray|alignat)\*?\}"
)
RE_MATH_ENV_END = re.compile(
    r"\\end\s*\{(equation|align|gather|multline|flalign|eqnarray|alignat)\*?\}"
)
RE_VERBATIM_BEGIN = re.compile(
    r"\\begin\s*\{(verbatim|verbatim\*|lstlisting|comment)\}"
)
RE_VERB_INLINE = re.compile(r"\\verb\*?([^A-Za-z0-9\s])(.*?)\1")
RE_WIN_ABS_PATH = re.compile(r"^[A-Za-z]:[\\/]")
RE_PDF_RASTER_EXT = re.compile(r"\.(?:pdf|png|jpe?g)$", re.IGNORECASE)
RE_CLOSING_DELIM = re.compile(r"(?:\$|\\\)|\\\]|\\end\s*\{(?:equation|align|gather|multline|flalign|eqnarray|alignat)\*?\})")


@dataclass
class Finding:
    """Single preflight diagnostic finding."""

    code: str
    severity: str  # "error" or "warning"
    file: str
    line: int
    message: str
    hint: str = ""

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


@dataclass
class CheckSummary:
    """Aggregate status for one of the 10 preflight checks."""

    id: str
    status: str  # "PASS", "WARN", or "FAIL"
    score_delta: int
    error_count: int
    warning_count: int
    summary: str

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


@dataclass
class PreflightReport:
    """Complete preflight report for an arXiv LaTeX submission bundle."""

    tool: str
    version: str
    target: str
    verdict: str  # "PASS", "WARN", or "FAIL"
    score: int
    passed: bool
    checks: List[CheckSummary] = field(default_factory=list)
    findings: List[Finding] = field(default_factory=list)
    stats: Dict[str, object] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, object]:
        return {
            "tool": self.tool,
            "version": self.version,
            "target": self.target,
            "verdict": self.verdict,
            "score": self.score,
            "passed": self.passed,
            "summary": {
                "total_checks": len(self.checks),
                "passed_checks": sum(1 for c in self.checks if c.status == "PASS"),
                "warned_checks": sum(1 for c in self.checks if c.status == "WARN"),
                "failed_checks": sum(1 for c in self.checks if c.status == "FAIL"),
                "error_count": sum(1 for f in self.findings if f.severity == "error"),
                "warning_count": sum(1 for f in self.findings if f.severity == "warning"),
            },
            "stats": self.stats,
            "checks": [c.to_dict() for c in self.checks],
            "findings": [f.to_dict() for f in self.findings],
        }


def _is_escaped(text: str, index: int) -> bool:
    """Return True if the character at `index` is preceded by an odd number of backslashes."""
    backslashes = 0
    pos = index - 1
    while pos >= 0 and text[pos] == "\\":
        backslashes += 1
        pos -= 1
    return (backslashes % 2) == 1


def _find_unescaped_percent(line: str) -> int:
    """Return index of first unescaped `%` in `line`, or -1 if none."""
    idx = 0
    length = len(line)
    while idx < length:
        if line[idx] == "%" and not _is_escaped(line, idx):
            return idx
        idx += 1
    return -1


def _mask_verbatim_and_comments(text: str) -> Tuple[str, str]:
    """Return (active_code_without_comments_or_verbatim, verbatim_masked_raw).

    Both strings preserve line count and line breaks exactly so line numbers stay accurate.
    """
    lines = text.splitlines()
    raw_no_verb_lines: List[str] = []
    active_lines: List[str] = []
    in_env: Optional[str] = None

    for line in lines:
        if in_env is not None:
            end_pat = re.compile(rf"\\end\s*\{{{re.escape(in_env)}\}}")
            if end_pat.search(line):
                in_env = None
            raw_no_verb_lines.append("")
            active_lines.append("")
            continue

        # Check for start of verbatim/comment-like environment outside comments.
        pct = _find_unescaped_percent(line)
        code_part = line if pct == -1 else line[:pct]
        m_begin = RE_VERBATIM_BEGIN.search(code_part)
        if m_begin:
            env_name = m_begin.group(1)
            end_pat = re.compile(rf"\\end\s*\{{{re.escape(env_name)}\}}")
            # Mask from \begin{env} to \end{env} (if on same line) or rest of line.
            if not end_pat.search(code_part, m_begin.end()):
                in_env = env_name
            prefix = code_part[: m_begin.start()]
            raw_no_verb_lines.append(prefix)
            active_lines.append(prefix)
            continue

        # Replace inline \verb|...| with spaces to avoid false positives on math/refs/percents.
        def _blank_verb(match: re.Match[str]) -> str:
            return " " * len(match.group(0))

        raw_masked = RE_VERB_INLINE.sub(_blank_verb, line)
        pct_masked = _find_unescaped_percent(raw_masked)
        code_masked = raw_masked if pct_masked == -1 else raw_masked[:pct_masked]
        raw_no_verb_lines.append(raw_masked)
        active_lines.append(code_masked)

    return "\n".join(active_lines), "\n".join(raw_no_verb_lines)


def _line_number_at(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _classify_non_ascii(codepoint: int) -> Optional[Tuple[str, str]]:
    """Classify a non-ASCII code point as (severity, category) or None if allowed."""
    if codepoint <= 0x7F:
        return None
    for start, end, label in CJK_RANGES:
        if start <= codepoint <= end:
            return ("error", label)
    for start, end, label in EMOJI_RANGES:
        if start <= codepoint <= end:
            return ("error", label)
    for start, end, label in INVISIBLE_OR_PROBLEM_RANGES:
        if start <= codepoint <= end:
            return ("error", label)
    return ("warning", "Non-ASCII character")


def _extract_bib_keys(bib_text: str) -> Set[str]:
    keys: Set[str] = set()
    ignored_types = {"comment", "string", "preamble"}
    for match in RE_BIB_ENTRY.finditer(bib_text):
        entry_type = match.group(1).lower()
        if entry_type in ignored_types:
            continue
        keys.add(match.group(2).strip())
    return keys


def _is_unsafe_graphics_path(raw_path: str) -> Optional[str]:
    path = raw_path.strip()
    if not path:
        return "Empty \\includegraphics path"
    if path.startswith("/"):
        return "Absolute POSIX path is forbidden in arXiv bundles"
    if RE_WIN_ABS_PATH.match(path):
        return "Absolute Windows drive path is forbidden in arXiv bundles"
    if path.startswith("~/") or path == "~":
        return "Home-directory path (~/) is not portable on arXiv"
    if "\\" in path:
        return "Backslash path separator is not portable on arXiv; use '/'"
    normalized = path.replace("\\", "/")
    segments = [seg for seg in normalized.split("/") if seg]
    if ".." in segments:
        return "Parent directory traversal ('..') is unsafe in arXiv bundles"
    return None


def _is_unsafe_openout_path(raw_path: str) -> Optional[str]:
    path = raw_path.strip()
    if not path:
        return None
    if path.startswith("|"):
        return "Pipe execution ('|') in \\openout is forbidden on arXiv"
    if path.startswith("/"):
        return "Absolute POSIX path in \\openout is forbidden on arXiv"
    if RE_WIN_ABS_PATH.match(path):
        return "Absolute Windows drive path in \\openout is forbidden on arXiv"
    if path.startswith("~/") or path == "~":
        return "Home-directory path (~/) in \\openout is forbidden on arXiv"
    segments = [seg for seg in path.replace("\\", "/").split("/") if seg]
    if ".." in segments:
        return "Parent directory traversal ('..') in \\openout is forbidden on arXiv"
    return None


def _classify_ssrf_or_file_url(url: str) -> Optional[str]:
    lowered = url.lower()
    if lowered.startswith("file://"):
        return "Local file:// URL leak is forbidden in arXiv submissions"
    if "169.254.169.254" in lowered or "metadata.google.internal" in lowered:
        return "Cloud metadata / SSRF URL leak is forbidden in arXiv submissions"
    if "localhost" in lowered or "127.0.0.1" in lowered:
        return "Loopback URL leak (localhost / 127.0.0.1) is forbidden in arXiv submissions"
    return None


def _is_unsafe_url_or_local_path(raw_value: str) -> Optional[str]:
    val = raw_value.strip()
    if not val:
        return None
    m_url = RE_SSRF_OR_FILE_URL.search(val)
    if m_url:
        return _classify_ssrf_or_file_url(m_url.group(0))
    if RE_LOCAL_USER_PREFIX.match(val):
        return "Absolute local user path leak (/Users/ or /home/) is forbidden in arXiv submissions"
    if RE_WIN_ABS_PATH.match(val):
        return "Absolute Windows drive path leak is forbidden in arXiv submissions"
    if val.startswith("~/") or val == "~":
        return "Home-directory path (~/) leak is forbidden in arXiv submissions"
    return None


def _check_math_and_comments(
    rel_path: str,
    active_text: str,
    raw_no_verb_text: str,
) -> List[Finding]:
    findings: List[Finding] = []
    raw_lines = raw_no_verb_text.splitlines()
    active_lines = active_text.splitlines()

    in_math_env: Optional[str] = None
    in_display_dollar = False
    display_dollar_line = 0
    in_inline_dollar = False
    inline_dollar_line = 0
    in_paren_math = False
    paren_math_line = 0
    in_bracket_math = False
    bracket_math_line = 0

    for line_no, (raw_line, active_line) in enumerate(zip(raw_lines, active_lines), start=1):
        # 1. Check unescaped % immediately after a digit (e.g. "95% confidence", "50%")
        #    outside pure comment lines.
        stripped = raw_line.lstrip()
        if stripped and not stripped.startswith("%"):
            pct_idx = _find_unescaped_percent(raw_line)
            if pct_idx != -1:
                if pct_idx > 0 and raw_line[pct_idx - 1].isdigit():
                    findings.append(
                        Finding(
                            code="MATH_DELIMITER_OR_COMMENT_PITFALL",
                            severity="error",
                            file=rel_path,
                            line=line_no,
                            message="Unescaped '%' immediately follows a digit and comments out the rest of the line.",
                            hint="Escape literal percent signs as '\\%'.",
                        )
                    )
                else:
                    # Also flag unescaped % that swallows a closing math delimiter on the same line.
                    comment_tail = raw_line[pct_idx + 1 :]
                    in_any_math = (
                        in_inline_dollar
                        or in_display_dollar
                        or in_paren_math
                        or in_bracket_math
                        or in_math_env is not None
                    )
                    if in_any_math and RE_CLOSING_DELIM.search(comment_tail):
                        findings.append(
                            Finding(
                                code="MATH_DELIMITER_OR_COMMENT_PITFALL",
                                severity="error",
                                file=rel_path,
                                line=line_no,
                                message="Unescaped '%' inside math mode swallows a closing math delimiter on the same line.",
                                hint="Escape literal percent signs as '\\%' or move comments after the math delimiter.",
                            )
                        )

        # 2. Track math environment transitions on comment-stripped line.
        if RE_MATH_ENV_BEGIN.search(active_line):
            m = RE_MATH_ENV_BEGIN.search(active_line)
            if m:
                in_math_env = m.group(1)
        if RE_MATH_ENV_END.search(active_line):
            in_math_env = None

        # 3. Scan math delimiters: $$, $, \(, \), \[, \]
        idx = 0
        length = len(active_line)
        while idx < length:
            ch = active_line[idx]
            if ch == "\\" and not _is_escaped(active_line, idx) and idx + 1 < length:
                nxt = active_line[idx + 1]
                if nxt == "(":
                    if in_paren_math:
                        findings.append(
                            Finding(
                                code="MATH_DELIMITER_OR_COMMENT_PITFALL",
                                severity="error",
                                file=rel_path,
                                line=line_no,
                                message="Nested '\\(' math delimiter encountered before closing '\\)'.",
                                hint="Close the previous '\\(' with '\\)' before opening a new one.",
                            )
                        )
                    else:
                        in_paren_math = True
                        paren_math_line = line_no
                    idx += 2
                    continue
                if nxt == ")":
                    if not in_paren_math:
                        findings.append(
                            Finding(
                                code="MATH_DELIMITER_OR_COMMENT_PITFALL",
                                severity="error",
                                file=rel_path,
                                line=line_no,
                                message="Unmatched '\\)' closing math delimiter.",
                                hint="Remove the stray '\\)' or add a matching '\\('.",
                            )
                        )
                    else:
                        in_paren_math = False
                    idx += 2
                    continue
                if nxt == "[":
                    if in_bracket_math:
                        findings.append(
                            Finding(
                                code="MATH_DELIMITER_OR_COMMENT_PITFALL",
                                severity="error",
                                file=rel_path,
                                line=line_no,
                                message="Nested '\\[' display math delimiter encountered before closing '\\]'.",
                                hint="Close the previous '\\[' with '\\]' before opening a new one.",
                            )
                        )
                    else:
                        in_bracket_math = True
                        bracket_math_line = line_no
                    idx += 2
                    continue
                if nxt == "]":
                    if not in_bracket_math:
                        findings.append(
                            Finding(
                                code="MATH_DELIMITER_OR_COMMENT_PITFALL",
                                severity="error",
                                file=rel_path,
                                line=line_no,
                                message="Unmatched '\\]' closing display math delimiter.",
                                hint="Remove the stray '\\]' or add a matching '\\['.",
                            )
                        )
                    else:
                        in_bracket_math = False
                    idx += 2
                    continue

            if ch == "$" and not _is_escaped(active_line, idx):
                if idx + 1 < length and active_line[idx + 1] == "$":
                    if in_display_dollar:
                        in_display_dollar = False
                    else:
                        in_display_dollar = True
                        display_dollar_line = line_no
                    idx += 2
                    continue
                if not in_display_dollar:
                    if in_inline_dollar:
                        in_inline_dollar = False
                    else:
                        in_inline_dollar = True
                        inline_dollar_line = line_no
                idx += 1
                continue

            idx += 1

    if in_inline_dollar:
        findings.append(
            Finding(
                code="MATH_DELIMITER_OR_COMMENT_PITFALL",
                severity="error",
                file=rel_path,
                line=inline_dollar_line,
                message="Unmatched '$' inline math delimiter (never closed before end of file).",
                hint="Pair every inline '$' or escape literal dollar signs as '\\$'.",
            )
        )
    if in_display_dollar:
        findings.append(
            Finding(
                code="MATH_DELIMITER_OR_COMMENT_PITFALL",
                severity="error",
                file=rel_path,
                line=display_dollar_line,
                message="Unmatched '$$' display math delimiter (never closed before end of file).",
                hint="Close every '$$' block or prefer \\[ ... \\].",
            )
        )
    if in_paren_math:
        findings.append(
            Finding(
                code="MATH_DELIMITER_OR_COMMENT_PITFALL",
                severity="error",
                file=rel_path,
                line=paren_math_line,
                message="Unmatched '\\(' inline math delimiter (missing '\\)').",
                hint="Close every '\\(' with a matching '\\)'.",
            )
        )
    if in_bracket_math:
        findings.append(
            Finding(
                code="MATH_DELIMITER_OR_COMMENT_PITFALL",
                severity="error",
                file=rel_path,
                line=bracket_math_line,
                message="Unmatched '\\[' display math delimiter (missing '\\]').",
                hint="Close every '\\[' with a matching '\\]'.",
            )
        )

    return findings


def _build_check_summaries(findings: Sequence[Finding]) -> Tuple[List[CheckSummary], int, str]:
    by_code: Dict[str, List[Finding]] = {code: [] for code in ALL_CHECK_CODES}
    for finding in findings:
        if finding.code in by_code:
            by_code[finding.code].append(finding)

    summaries: List[CheckSummary] = []
    score = 100
    any_error = False
    any_warning = False

    for code in ALL_CHECK_CODES:
        items = by_code[code]
        errors = sum(1 for item in items if item.severity == "error")
        warnings = sum(1 for item in items if item.severity == "warning")
        if errors > 0:
            any_error = True
            delta = -10
            status = "FAIL"
            summary = f"{errors} error(s)" + (f", {warnings} warning(s)" if warnings else "")
        elif warnings > 0:
            any_warning = True
            delta = -3
            status = "WARN"
            summary = f"{warnings} warning(s)"
        else:
            delta = 0
            status = "PASS"
            summary = "OK"
        score += delta
        summaries.append(
            CheckSummary(
                id=code,
                status=status,
                score_delta=delta,
                error_count=errors,
                warning_count=warnings,
                summary=summary,
            )
        )

    score = max(0, min(100, score))
    if any_error:
        verdict = "FAIL"
    elif any_warning:
        verdict = "WARN"
    else:
        verdict = "PASS"
    return summaries, score, verdict


def _analyze_sources(
    *,
    target: str,
    tex_files: Dict[str, str],
    bib_files: Dict[str, str],
    bbl_files: Dict[str, str],
    build_files: Dict[str, str],
    asset_sizes: Dict[str, int],
    max_file_bytes: int,
    max_bundle_bytes: int,
    strict_ascii: bool,
) -> PreflightReport:
    findings: List[Finding] = []
    active_by_tex: Dict[str, str] = {}
    raw_no_verb_by_tex: Dict[str, str] = {}

    for rel, content in sorted(tex_files.items()):
        active, raw_no_verb = _mask_verbatim_and_comments(content)
        active_by_tex[rel] = active
        raw_no_verb_by_tex[rel] = raw_no_verb

    # 1. MISSING_DOCUMENTCLASS
    main_tex_files: List[str] = []
    for rel, active in sorted(active_by_tex.items()):
        if RE_DOCUMENTCLASS.search(active):
            main_tex_files.append(rel)

    if not main_tex_files:
        anchor = next(iter(sorted(tex_files.keys())), target)
        findings.append(
            Finding(
                code="MISSING_DOCUMENTCLASS",
                severity="error",
                file=anchor,
                line=1,
                message="No active \\documentclass{...} declaration found in any .tex file.",
                hint="Include a valid \\documentclass{...} in your main submission .tex file.",
            )
        )

    # Track graphics paths, bib commands, labels, bibitems, refs, cites
    graphics_count = 0
    bib_commands: List[Tuple[str, int, str]] = []
    label_locs: Dict[str, List[Tuple[str, int]]] = {}
    bibitem_keys: Set[str] = set()
    bib_keys: Set[str] = set()
    ref_uses: List[Tuple[str, int, str]] = []
    cite_uses: List[Tuple[str, int, str]] = []
    uses_pdf_or_raster_by_tex: Dict[str, bool] = {}

    for rel, content in sorted(bib_files.items()):
        bib_keys.update(_extract_bib_keys(content))

    for rel, content in sorted(bbl_files.items()):
        active_bbl, _ = _mask_verbatim_and_comments(content)
        for m in RE_BIBITEM.finditer(active_bbl):
            bibitem_keys.add(m.group(1).strip())

    for rel, active in sorted(active_by_tex.items()):
        raw = tex_files[rel]
        raw_no_verb = raw_no_verb_by_tex[rel]
        uses_pdf_or_raster = False

        # 3. FORBIDDEN_SHELL_ESCAPE_PKG (packages & \write18 / --shell-escape)
        for m in RE_USEPACKAGE.finditer(active):
            opts = (m.group(1) or "").lower()
            pkg_list = [p.strip() for p in m.group(2).split(",") if p.strip()]
            line_no = _line_number_at(active, m.start())
            for pkg in pkg_list:
                if pkg.lower() in FORBIDDEN_PACKAGES:
                    findings.append(
                        Finding(
                            code="FORBIDDEN_SHELL_ESCAPE_PKG",
                            severity="error",
                            file=rel,
                            line=line_no,
                            message=f"Package '{pkg}' requires shell-escape or external conversion disallowed on arXiv.",
                            hint="Pre-render vector figures to PDF and avoid shell-escape packages.",
                        )
                    )
            if "shell-escape" in opts:
                findings.append(
                    Finding(
                        code="FORBIDDEN_SHELL_ESCAPE_PKG",
                        severity="error",
                        file=rel,
                        line=line_no,
                        message="Package options request shell-escape, which arXiv disables.",
                        hint="Remove shell-escape options before uploading.",
                    )
                )

        matched_shell_spans: List[Tuple[int, int]] = []
        for pat, desc in SHELL_ESCAPE_PATTERNS:
            for m in pat.finditer(active):
                span = (m.start(), m.end())
                if any(s <= span[0] and span[1] <= e for s, e in matched_shell_spans):
                    continue
                matched_shell_spans.append(span)
                line_no = _line_number_at(active, m.start())
                findings.append(
                    Finding(
                        code="FORBIDDEN_SHELL_ESCAPE_PKG",
                        severity="error",
                        file=rel,
                        line=line_no,
                        message=f"Forbidden shell-escape construct detected: {desc}.",
                        hint="arXiv compiles with shell-escape disabled; remove this directive.",
                    )
                )

        for m in RE_OPENOUT.finditer(active):
            target_path = next((g for g in m.groups() if g is not None), "")
            reason = _is_unsafe_openout_path(target_path)
            if reason is not None:
                line_no = _line_number_at(active, m.start())
                findings.append(
                    Finding(
                        code="FORBIDDEN_SHELL_ESCAPE_PKG",
                        severity="error",
                        file=rel,
                        line=line_no,
                        message=f"Unsafe \\openout target '{target_path}': {reason}.",
                        hint="Remove unsafe \\openout writes or restrict output to relative paths inside the submission directory.",
                    )
                )

        # 4. UNSAFE_INCLUDEGRAPHICS_PATH (plus local-path / PII / SSRF URL leaks)
        covered_url_spans: List[Tuple[int, int]] = []
        for m in RE_INCLUDEGRAPHICS.finditer(active):
            covered_url_spans.append((m.start(), m.end()))
            graphics_count += 1
            gfx_path = m.group(1).strip()
            if RE_PDF_RASTER_EXT.search(gfx_path):
                uses_pdf_or_raster = True
            m_ssrf = RE_SSRF_OR_FILE_URL.search(gfx_path)
            if m_ssrf is not None:
                reason = _classify_ssrf_or_file_url(m_ssrf.group(0))
            else:
                reason = _is_unsafe_graphics_path(gfx_path)
            if reason is not None:
                line_no = _line_number_at(active, m.start())
                findings.append(
                    Finding(
                        code="UNSAFE_INCLUDEGRAPHICS_PATH",
                        severity="error",
                        file=rel,
                        line=line_no,
                        message=f"Unsafe \\includegraphics path '{gfx_path}': {reason}.",
                        hint="Bundle figures inside the submission directory and reference them via relative POSIX paths.",
                    )
                )

        for cmd_label, cmd_pat in ((r"\url", RE_URL_CMD), (r"\href", RE_HREF_CMD)):
            for m in cmd_pat.finditer(active):
                covered_url_spans.append((m.start(), m.end()))
                url_val = m.group(1).strip()
                reason = _is_unsafe_url_or_local_path(url_val)
                if reason is not None:
                    line_no = _line_number_at(active, m.start())
                    findings.append(
                        Finding(
                            code="UNSAFE_INCLUDEGRAPHICS_PATH",
                            severity="error",
                            file=rel,
                            line=line_no,
                            message=f"Unsafe {cmd_label} target '{url_val}': {reason}.",
                            hint="Remove local filesystem paths, loopback URLs, and cloud metadata endpoints before uploading to arXiv.",
                        )
                    )

        for m in RE_SSRF_OR_FILE_URL.finditer(active):
            if any(s <= m.start() < e for s, e in covered_url_spans):
                continue
            url_val = m.group(0)
            reason = _classify_ssrf_or_file_url(url_val)
            if reason is not None:
                line_no = _line_number_at(active, m.start())
                findings.append(
                    Finding(
                        code="UNSAFE_INCLUDEGRAPHICS_PATH",
                        severity="error",
                        file=rel,
                        line=line_no,
                        message=f"Unsafe URL leak '{url_val}': {reason}.",
                        hint="Remove local file://, loopback, and cloud metadata URLs from submission sources.",
                    )
                )
        uses_pdf_or_raster_by_tex[rel] = uses_pdf_or_raster

        # Collect bibliography commands for check 5
        for m in RE_BIBLIOGRAPHY.finditer(active):
            line_no = _line_number_at(active, m.start())
            bib_commands.append((rel, line_no, m.group(1).strip()))
        for m in RE_ADDBIBRESOURCE.finditer(active):
            line_no = _line_number_at(active, m.start())
            bib_commands.append((rel, line_no, m.group(1).strip()))

        # Collect labels & bibitems for checks 6 & 7
        for m in RE_LABEL.finditer(active):
            key = m.group(1).strip()
            if key:
                line_no = _line_number_at(active, m.start())
                label_locs.setdefault(key, []).append((rel, line_no))
        for m in RE_BIBITEM.finditer(active):
            key = m.group(1).strip()
            if key:
                bibitem_keys.add(key)

        # Collect refs & cites for check 6
        for m in RE_REF.finditer(active):
            line_no = _line_number_at(active, m.start())
            for key in (k.strip() for k in m.group(1).split(",")):
                if key:
                    ref_uses.append((rel, line_no, key))
        for m in RE_CITE.finditer(active):
            line_no = _line_number_at(active, m.start())
            for key in (k.strip() for k in m.group(1).split(",")):
                if key and key != "*":
                    cite_uses.append((rel, line_no, key))

        # 8. RAW_NON_ASCII_LEAK (scan raw text including comments; emit U+XXXX codes only)
        reported_lines: Set[Tuple[int, str]] = set()
        for line_no, line in enumerate(raw.splitlines(), start=1):
            for ch in line:
                cp = ord(ch)
                if cp <= 0x7F:
                    continue
                classified = _classify_non_ascii(cp)
                if classified is None:
                    continue
                severity, category = classified
                if strict_ascii:
                    severity = "error"
                bucket = (line_no, category)
                if bucket in reported_lines:
                    continue
                reported_lines.add(bucket)
                findings.append(
                    Finding(
                        code="RAW_NON_ASCII_LEAK",
                        severity=severity,
                        file=rel,
                        line=line_no,
                        message=f"{category} detected at U+{cp:04X}.",
                        hint="Replace raw non-ASCII characters with ASCII or LaTeX macros for reliable pdflatex compilation.",
                    )
                )

        # 9. MATH_DELIMITER_OR_COMMENT_PITFALL
        findings.extend(_check_math_and_comments(rel, active, raw_no_verb))

    # Also scan build config files for shell-escape flags
    for rel, content in sorted(build_files.items()):
        for line_no, line in enumerate(content.splitlines(), start=1):
            stripped = line.lstrip()
            if stripped.startswith("#"):
                continue
            for pat, desc in SHELL_ESCAPE_PATTERNS:
                if pat.search(line):
                    findings.append(
                        Finding(
                            code="FORBIDDEN_SHELL_ESCAPE_PKG",
                            severity="error",
                            file=rel,
                            line=line_no,
                            message=f"Forbidden shell-escape flag in build config: {desc}.",
                            hint="Remove shell-escape flags; arXiv compiles without them.",
                        )
                    )

    # 2. MISSING_PDFOUTPUT
    any_pdf_trigger_global = any(uses_pdf_or_raster_by_tex.values())
    for rel in main_tex_files:
        active = active_by_tex[rel]
        uses_hyperref = False
        uses_pdftex_opt = False
        for m in RE_USEPACKAGE.finditer(active):
            opts = (m.group(1) or "").lower()
            pkgs = [p.strip().lower() for p in m.group(2).split(",")]
            if "hyperref" in pkgs:
                uses_hyperref = True
            if "pdftex" in opts:
                uses_pdftex_opt = True
        doc_match = RE_DOCUMENTCLASS.search(active)
        if doc_match and "pdftex" in (doc_match.group(0).lower()):
            uses_pdftex_opt = True
        mentions_pdflatex = bool(re.search(r"(?i)\bpdflatex\b", active))

        needs_pdfoutput = (
            uses_hyperref or uses_pdftex_opt or mentions_pdflatex or any_pdf_trigger_global
        )
        if needs_pdfoutput:
            first_five = "\n".join(active.splitlines()[:5])
            if not RE_PDFOUTPUT.search(first_five):
                if RE_PDFOUTPUT.search(active):
                    findings.append(
                        Finding(
                            code="MISSING_PDFOUTPUT",
                            severity="warning",
                            file=rel,
                            line=1,
                            message="\\pdfoutput=1 is present, but appears after line 5.",
                            hint="Move \\pdfoutput=1 into the first 5 lines of the main .tex file for arXiv AutoTeX.",
                        )
                    )
                else:
                    findings.append(
                        Finding(
                            code="MISSING_PDFOUTPUT",
                            severity="error",
                            file=rel,
                            line=1,
                            message="PDF/hyperref workflow detected without \\pdfoutput=1 in the first 5 lines.",
                            hint="Add '\\pdfoutput=1' at the top of your main .tex file.",
                        )
                    )

    # 5. MISSING_BBL_FILE
    bbl_stems = {Path(p).stem for p in bbl_files.keys()}
    main_stems = {Path(p).stem for p in main_tex_files}
    if bib_commands:
        if not bbl_files:
            first_file, first_line, bib_arg = bib_commands[0]
            expected = f"{Path(main_tex_files[0]).stem}.bbl" if main_tex_files else "main.bbl"
            findings.append(
                Finding(
                    code="MISSING_BBL_FILE",
                    severity="error",
                    file=first_file,
                    line=first_line,
                    message=f"Bibliography command referencing '{bib_arg}' found, but no .bbl file is present in the bundle.",
                    hint=f"Run bibtex/biber locally and include '{expected}' in the arXiv submission archive.",
                )
            )
        elif main_stems and not (main_stems & bbl_stems):
            first_file, first_line, bib_arg = bib_commands[0]
            expected = f"{Path(main_tex_files[0]).stem}.bbl"
            findings.append(
                Finding(
                    code="MISSING_BBL_FILE",
                    severity="error",
                    file=first_file,
                    line=first_line,
                    message=f"Bibliography command referencing '{bib_arg}' has no matching '{expected}' (found: {', '.join(sorted(bbl_files.keys()))}).",
                    hint=f"Rename or regenerate the .bbl file to match '{expected}'.",
                )
            )

    # 6. BROKEN_REF_OR_CITE
    known_labels = set(label_locs.keys())
    known_cites = bibitem_keys | bib_keys
    for rel, line_no, key in ref_uses:
        if key not in known_labels:
            findings.append(
                Finding(
                    code="BROKEN_REF_OR_CITE",
                    severity="error",
                    file=rel,
                    line=line_no,
                    message=f"Cross-reference targets undefined label '{key}'.",
                    hint=f"Add \\label{{{key}}} or fix the typo in the reference key.",
                )
            )
    for rel, line_no, key in cite_uses:
        if key not in known_cites:
            findings.append(
                Finding(
                    code="BROKEN_REF_OR_CITE",
                    severity="error",
                    file=rel,
                    line=line_no,
                    message=f"Citation key '{key}' not found in any .bbl \\bibitem or .bib entry.",
                    hint=f"Add '{key}' to your .bib file and regenerate the .bbl file.",
                )
            )

    # 7. DUPLICATE_LABEL
    for key, locs in sorted(label_locs.items()):
        if len(locs) > 1:
            loc_str = ", ".join(f"{f}:{ln}" for f, ln in locs)
            dup_file, dup_line = locs[1]
            findings.append(
                Finding(
                    code="DUPLICATE_LABEL",
                    severity="error",
                    file=dup_file,
                    line=dup_line,
                    message=f"Duplicate \\label{{{key}}} defined {len(locs)} times ({loc_str}).",
                    hint="Ensure every \\label key is unique across all included .tex files.",
                )
            )

    # 10. OVERSIZED_ASSET_BUNDLE
    total_bytes = sum(asset_sizes.values())
    for rel, size in sorted(asset_sizes.items()):
        if size > max_file_bytes:
            size_mb = size / (1024 * 1024)
            limit_mb = max_file_bytes / (1024 * 1024)
            findings.append(
                Finding(
                    code="OVERSIZED_ASSET_BUNDLE",
                    severity="error",
                    file=rel,
                    line=1,
                    message=f"Asset size {size_mb:.2f} MiB exceeds single-file limit of {limit_mb:.2f} MiB.",
                    hint="Downsample raster images or simplify embedded vector plots before submission.",
                )
            )
    if total_bytes > max_bundle_bytes:
        total_mb = total_bytes / (1024 * 1024)
        limit_mb = max_bundle_bytes / (1024 * 1024)
        findings.append(
            Finding(
                code="OVERSIZED_ASSET_BUNDLE",
                severity="error",
                file=target,
                line=1,
                message=f"Total bundle size {total_mb:.2f} MiB exceeds bundle limit of {limit_mb:.2f} MiB.",
                hint="Remove unused files/build artifacts and compress large figures.",
            )
        )

    findings.sort(key=lambda f: (f.code, f.file, f.line, f.message))
    checks, score, verdict = _build_check_summaries(findings)

    return PreflightReport(
        tool="arxiv-latex-preflight",
        version="1.0.0",
        target=target,
        verdict=verdict,
        score=score,
        passed=(verdict != "FAIL"),
        checks=checks,
        findings=findings,
        stats={
            "tex_files": len(tex_files),
            "main_tex_files": main_tex_files,
            "bib_files": len(bib_files),
            "bbl_files": len(bbl_files),
            "asset_files": len(asset_sizes),
            "bundle_bytes": total_bytes,
            "bundle_mb": round(total_bytes / (1024 * 1024), 4),
            "labels": len(known_labels),
            "refs": len(ref_uses),
            "cites": len(cite_uses),
            "graphics": graphics_count,
            "max_file_mb": round(max_file_bytes / (1024 * 1024), 4),
            "max_bundle_mb": round(max_bundle_bytes / (1024 * 1024), 4),
        },
    )


def check_latex_text(
    text: str,
    *,
    filename: str = "main.tex",
    bib_files: Optional[Dict[str, str]] = None,
    bbl_files: Optional[Dict[str, str]] = None,
    build_files: Optional[Dict[str, str]] = None,
    asset_sizes: Optional[Dict[str, int]] = None,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    max_bundle_bytes: int = DEFAULT_MAX_BUNDLE_BYTES,
    strict_ascii: bool = False,
) -> PreflightReport:
    """Run all 10 preflight checks against an in-memory LaTeX string."""
    sizes = dict(asset_sizes) if asset_sizes is not None else {filename: len(text.encode("utf-8"))}
    return _analyze_sources(
        target=filename,
        tex_files={filename: text},
        bib_files=bib_files or {},
        bbl_files=bbl_files or {},
        build_files=build_files or {},
        asset_sizes=sizes,
        max_file_bytes=max_file_bytes,
        max_bundle_bytes=max_bundle_bytes,
        strict_ascii=strict_ascii,
    )


def _read_text_safe(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def check_bundle(
    path: str | os.PathLike[str],
    *,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    max_bundle_bytes: int = DEFAULT_MAX_BUNDLE_BYTES,
    strict_ascii: bool = False,
) -> PreflightReport:
    """Run all 10 preflight checks against a LaTeX submission directory or single file."""
    target_path = Path(path)
    if not target_path.exists():
        raise FileNotFoundError(f"Path not found: {target_path}")

    tex_files: Dict[str, str] = {}
    bib_files: Dict[str, str] = {}
    bbl_files: Dict[str, str] = {}
    build_files: Dict[str, str] = {}
    asset_sizes: Dict[str, int] = {}

    if target_path.is_file():
        rel = target_path.name
        size = target_path.stat().st_size
        asset_sizes[rel] = size
        suffix = target_path.suffix.lower()
        if suffix == ".tex":
            tex_files[rel] = _read_text_safe(target_path)
        elif suffix == ".bib":
            bib_files[rel] = _read_text_safe(target_path)
        elif suffix == ".bbl":
            bbl_files[rel] = _read_text_safe(target_path)
        elif target_path.name.lower() in BUILD_CONFIG_NAMES:
            build_files[rel] = _read_text_safe(target_path)
        else:
            tex_files[rel] = _read_text_safe(target_path)
        target_label = str(target_path)
    else:
        target_label = str(target_path)
        for root, dirs, files in os.walk(target_path):
            dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
            for fname in sorted(files):
                fpath = Path(root) / fname
                rel = fpath.relative_to(target_path).as_posix()
                try:
                    size = fpath.stat().st_size
                except OSError:
                    continue
                asset_sizes[rel] = size
                suffix = fpath.suffix.lower()
                if suffix == ".tex":
                    tex_files[rel] = _read_text_safe(fpath)
                elif suffix == ".bib":
                    bib_files[rel] = _read_text_safe(fpath)
                elif suffix == ".bbl":
                    bbl_files[rel] = _read_text_safe(fpath)
                elif fname.lower() in BUILD_CONFIG_NAMES:
                    build_files[rel] = _read_text_safe(fpath)

    return _analyze_sources(
        target=target_label,
        tex_files=tex_files,
        bib_files=bib_files,
        bbl_files=bbl_files,
        build_files=build_files,
        asset_sizes=asset_sizes,
        max_file_bytes=max_file_bytes,
        max_bundle_bytes=max_bundle_bytes,
        strict_ascii=strict_ascii,
    )
