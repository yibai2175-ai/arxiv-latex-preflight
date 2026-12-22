"""Non-mutating unified-diff preview for safe arXiv LaTeX repairs (stdlib only)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import difflib
import os
from pathlib import Path
import re
from typing import Dict, List, Optional, Tuple

from .checks import (
    BUILD_CONFIG_NAMES,
    DEFAULT_MAX_BUNDLE_BYTES,
    DEFAULT_MAX_FILE_BYTES,
    IGNORED_DIRS,
    RE_DOCUMENTCLASS,
    RE_INCLUDEGRAPHICS,
    RE_PDFOUTPUT,
    RE_USEPACKAGE,
    RE_VERB_INLINE,
    RE_VERBATIM_BEGIN,
    _find_unescaped_percent,
    _is_escaped,
    _mask_verbatim_and_comments,
    _read_text_safe,
    _analyze_sources,
)

# Numeric ranges for invisible/formatting code points safe to strip or normalize.
_STRIP_CODEPOINTS: Tuple[Tuple[int, int], ...] = (
    (0x200B, 0x200F),  # Zero-width / directional marks
    (0x202A, 0x202E),  # Bidi control characters
    (0x2060, 0x206F),  # Invisible formatting characters
    (0xFEFF, 0xFEFF),  # Byte order mark (BOM)
)
_NBSP = 0x00A0

_RE_STANDALONE_PDFOUTPUT = re.compile(r"^\s*\\pdfoutput\s*=\s*1\s*(?:%.*)?$")
_RE_PDF_RASTER_EXT = re.compile(r"\.(?:pdf|png|jpe?g)$", re.IGNORECASE)


@dataclass
class FixPreviewResult:
    """Result of computing non-mutating safe repair previews."""

    target: str
    files_scanned: int
    files_changed: int
    changes_by_rule: Dict[str, int] = field(default_factory=dict)
    changed_files: List[str] = field(default_factory=list)
    diff: str = ""
    skipped_rules: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)


def _should_strip_invisible(codepoint: int) -> bool:
    for start, end in _STRIP_CODEPOINTS:
        if start <= codepoint <= end:
            return True
    return False


def _replace_outside_verb_and_comment(
    line: str,
    fixer,
) -> Tuple[str, int]:
    """Apply `fixer(segment) -> (new_segment, count)` outside inline \\verb|...| and comments."""
    # Split line into alternating (non-verb, verb) spans so \verb|...| is never mutated.
    parts: List[Tuple[bool, str]] = []
    last = 0
    for match in RE_VERB_INLINE.finditer(line):
        if match.start() > last:
            parts.append((False, line[last : match.start()]))
        parts.append((True, match.group(0)))
        last = match.end()
    if last < len(line):
        parts.append((False, line[last:]))

    total = 0
    comment_started = False
    out: List[str] = []
    for is_verb, seg in parts:
        if is_verb or comment_started:
            out.append(seg)
            continue
        new_seg, delta, hit_comment = fixer(seg)
        out.append(new_seg)
        total += delta
        if hit_comment:
            comment_started = True
    return "".join(out), total


def _escape_digit_percents_in_segment(seg: str) -> Tuple[str, int, bool]:
    """Escape unescaped '%' immediately following a digit; stop at real comment '%'."""
    chars: List[str] = []
    count = 0
    i = 0
    n = len(seg)
    hit_comment = False
    while i < n:
        ch = seg[i]
        if ch == "%" and not _is_escaped(seg, i):
            if i > 0 and seg[i - 1].isdigit():
                chars.append(r"\%")
                count += 1
                i += 1
                continue
            # Genuine comment begins here; preserve the remainder untouched.
            chars.append(seg[i:])
            hit_comment = True
            break
        chars.append(ch)
        i += 1
    return "".join(chars), count, hit_comment


def _fix_graphics_slashes_in_segment(seg: str) -> Tuple[str, int, bool]:
    """Replace Windows backslash separators with '/' inside \\includegraphics{...}."""
    pct = _find_unescaped_percent(seg)
    code = seg if pct == -1 else seg[:pct]
    tail = "" if pct == -1 else seg[pct:]
    count = 0

    def _sub(match: re.Match[str]) -> str:
        nonlocal count
        raw_path = match.group(1)
        # Skip absolute Windows drive paths (e.g. C:\...) since they require manual bundling.
        if re.match(r"^\s*[A-Za-z]:[\\/]", raw_path):
            return match.group(0)
        if "\\" not in raw_path:
            return match.group(0)
        fixed_path = raw_path.replace("\\", "/")
        count += 1
        full = match.group(0)
        start = match.start(1) - match.start(0)
        end = match.end(1) - match.start(0)
        return full[:start] + fixed_path + full[end:]

    new_code = RE_INCLUDEGRAPHICS.sub(_sub, code)
    return new_code + tail, count, (pct != -1)


def _needs_pdfoutput_for_active(active: str, any_pdf_trigger_global: bool) -> bool:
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
    if doc_match and "pdftex" in doc_match.group(0).lower():
        uses_pdftex_opt = True
    mentions_pdflatex = bool(re.search(r"(?i)\bpdflatex\b", active))
    return uses_hyperref or uses_pdftex_opt or mentions_pdflatex or any_pdf_trigger_global


def _has_pdf_or_raster_graphics(active: str) -> bool:
    for m in RE_INCLUDEGRAPHICS.finditer(active):
        if _RE_PDF_RASTER_EXT.search(m.group(1).strip()):
            return True
    return False


def _apply_safe_fixes_to_content(
    text: str,
    *,
    is_main_tex: bool,
    needs_pdfoutput: bool,
) -> Tuple[str, Dict[str, int]]:
    """Return (repaired_text, changes_by_rule) without touching disk."""
    had_trailing_nl = text.endswith("\n")
    lines = text.splitlines()
    changes: Dict[str, int] = {}

    def _bump(rule: str, amount: int) -> None:
        if amount > 0:
            changes[rule] = changes.get(rule, 0) + amount

    # Track verbatim/comment environments so listing blocks remain untouched.
    fixed_lines: List[str] = []
    in_env: Optional[str] = None
    in_env_flags: List[bool] = []

    for line in lines:
        if in_env is not None:
            in_env_flags.append(True)
            end_pat = re.compile(rf"\\end\s*\{{{re.escape(in_env)}\}}")
            if end_pat.search(line):
                in_env = None
            fixed_lines.append(line)
            continue

        verb_masked = RE_VERB_INLINE.sub(lambda m: " " * len(m.group(0)), line)
        pct = _find_unescaped_percent(verb_masked)
        code_part = verb_masked if pct == -1 else verb_masked[:pct]
        m_begin = RE_VERBATIM_BEGIN.search(code_part)
        if m_begin:
            in_env_flags.append(True)
            env_name = m_begin.group(1)
            end_pat = re.compile(rf"\\end\s*\{{{re.escape(env_name)}\}}")
            if not end_pat.search(code_part, m_begin.end()):
                in_env = env_name
            fixed_lines.append(line)
            continue

        in_env_flags.append(False)

        # 1. RAW_NON_ASCII_LEAK: normalize NBSP -> '~' and strip invisible/bidi/BOM chars.
        new_chars: List[str] = []
        invisible_count = 0
        for ch in line:
            cp = ord(ch)
            if cp == _NBSP:
                new_chars.append("~")
                invisible_count += 1
            elif _should_strip_invisible(cp):
                invisible_count += 1
            else:
                new_chars.append(ch)
        current = "".join(new_chars)
        _bump("RAW_NON_ASCII_LEAK", invisible_count)

        # 2. MATH_DELIMITER_OR_COMMENT_PITFALL: escape unescaped '%' after a digit.
        stripped = current.lstrip()
        if stripped and not stripped.startswith("%"):
            current, pct_count = _replace_outside_verb_and_comment(
                current, _escape_digit_percents_in_segment
            )
            _bump("MATH_DELIMITER_OR_COMMENT_PITFALL", pct_count)

            # 3. UNSAFE_INCLUDEGRAPHICS_PATH: normalize relative '\' separators to '/'.
            current, slash_count = _replace_outside_verb_and_comment(
                current, _fix_graphics_slashes_in_segment
            )
            _bump("UNSAFE_INCLUDEGRAPHICS_PATH", slash_count)

        fixed_lines.append(current)

    # 4. MISSING_PDFOUTPUT: insert or move \pdfoutput=1 into line 1 on main .tex files.
    if is_main_tex and needs_pdfoutput:
        active_after, _ = _mask_verbatim_and_comments("\n".join(fixed_lines))
        active_lines = active_after.splitlines()
        first_five = "\n".join(active_lines[:5])
        if not RE_PDFOUTPUT.search(first_five):
            moved = False
            for idx in range(5, len(fixed_lines)):
                if idx < len(in_env_flags) and in_env_flags[idx]:
                    continue
                if _RE_STANDALONE_PDFOUTPUT.match(fixed_lines[idx]):
                    pdf_line = fixed_lines.pop(idx)
                    fixed_lines.insert(0, pdf_line.lstrip())
                    _bump("MISSING_PDFOUTPUT", 1)
                    moved = True
                    break
            if not moved:
                fixed_lines.insert(0, r"\pdfoutput=1")
                _bump("MISSING_PDFOUTPUT", 1)

    repaired = "\n".join(fixed_lines)
    if had_trailing_nl:
        repaired += "\n"
    elif repaired and text == "":
        repaired = ""
    return repaired, changes


def preview_safe_fixes_text(
    text: str,
    *,
    filename: str = "main.tex",
) -> FixPreviewResult:
    """Compute a non-mutating unified diff of safe repairs for an in-memory .tex string."""
    active, _ = _mask_verbatim_and_comments(text)
    is_main = bool(RE_DOCUMENTCLASS.search(active))
    needs_pdf = is_main and _needs_pdfoutput_for_active(
        active, _has_pdf_or_raster_graphics(active)
    )
    repaired, changes = _apply_safe_fixes_to_content(
        text,
        is_main_tex=is_main,
        needs_pdfoutput=needs_pdf,
    )

    diff = ""
    changed_files: List[str] = []
    if repaired != text:
        changed_files.append(filename)
        diff = "\n".join(
            difflib.unified_diff(
                text.splitlines(),
                repaired.splitlines(),
                fromfile=f"a/{filename}",
                tofile=f"b/{filename}",
                lineterm="",
            )
        )

    return FixPreviewResult(
        target=filename,
        files_scanned=1,
        files_changed=len(changed_files),
        changes_by_rule=changes,
        changed_files=changed_files,
        diff=diff,
        skipped_rules=[],
    )


def preview_safe_fixes(
    path: str | os.PathLike[str],
    *,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    max_bundle_bytes: int = DEFAULT_MAX_BUNDLE_BYTES,
    strict_ascii: bool = False,
) -> FixPreviewResult:
    """Compute a non-mutating unified diff of safe arXiv repairs for a bundle or .tex file."""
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
        asset_sizes[rel] = target_path.stat().st_size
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
                    asset_sizes[rel] = fpath.stat().st_size
                except OSError:
                    continue
                suffix = fpath.suffix.lower()
                if suffix == ".tex":
                    tex_files[rel] = _read_text_safe(fpath)
                elif suffix == ".bib":
                    bib_files[rel] = _read_text_safe(fpath)
                elif suffix == ".bbl":
                    bbl_files[rel] = _read_text_safe(fpath)
                elif fname.lower() in BUILD_CONFIG_NAMES:
                    build_files[rel] = _read_text_safe(fpath)

    active_by_tex: Dict[str, str] = {}
    for rel, content in sorted(tex_files.items()):
        active, _ = _mask_verbatim_and_comments(content)
        active_by_tex[rel] = active

    any_pdf_trigger_global = any(
        _has_pdf_or_raster_graphics(active) for active in active_by_tex.values()
    )

    total_changes: Dict[str, int] = {}
    repaired_tex_files: Dict[str, str] = {}
    changed_files: List[str] = []
    diff_chunks: List[str] = []

    for rel, orig in sorted(tex_files.items()):
        active = active_by_tex[rel]
        is_main = bool(RE_DOCUMENTCLASS.search(active))
        needs_pdf = is_main and _needs_pdfoutput_for_active(
            active, any_pdf_trigger_global
        )
        repaired, changes = _apply_safe_fixes_to_content(
            orig,
            is_main_tex=is_main,
            needs_pdfoutput=needs_pdf,
        )
        repaired_tex_files[rel] = repaired
        for rule, cnt in changes.items():
            total_changes[rule] = total_changes.get(rule, 0) + cnt
        if repaired != orig:
            changed_files.append(rel)
            chunk = "\n".join(
                difflib.unified_diff(
                    orig.splitlines(),
                    repaired.splitlines(),
                    fromfile=f"a/{rel}",
                    tofile=f"b/{rel}",
                    lineterm="",
                )
            )
            diff_chunks.append(chunk)

    # Run the analyzer in-memory against repaired sources to report exact remaining rules.
    post_report = _analyze_sources(
        target=target_label,
        tex_files=repaired_tex_files,
        bib_files=bib_files,
        bbl_files=bbl_files,
        build_files=build_files,
        asset_sizes=asset_sizes,
        max_file_bytes=max_file_bytes,
        max_bundle_bytes=max_bundle_bytes,
        strict_ascii=strict_ascii,
    )
    skipped_rules = sorted(
        {c.id for c in post_report.checks if c.status in {"FAIL", "WARN"}}
    )

    return FixPreviewResult(
        target=target_label,
        files_scanned=len(tex_files),
        files_changed=len(changed_files),
        changes_by_rule=dict(sorted(total_changes.items())),
        changed_files=changed_files,
        diff="\n".join(diff_chunks),
        skipped_rules=skipped_rules,
    )
