"""Pure-Python stdlib arXiv LaTeX submission preflight validator."""

from .checks import (
    ALL_CHECK_CODES,
    DEFAULT_MAX_BUNDLE_BYTES,
    DEFAULT_MAX_FILE_BYTES,
    CheckSummary,
    Finding,
    PreflightReport,
    check_bundle,
    check_latex_text,
)

from .fix_preview import (
    FixPreviewResult,
    preview_safe_fixes,
    preview_safe_fixes_text,
)

__version__ = "1.0.0"

__all__ = [
    "ALL_CHECK_CODES",
    "DEFAULT_MAX_BUNDLE_BYTES",
    "DEFAULT_MAX_FILE_BYTES",
    "CheckSummary",
    "Finding",
    "FixPreviewResult",
    "PreflightReport",
    "__version__",
    "check_bundle",
    "check_latex_text",
    "preview_safe_fixes",
    "preview_safe_fixes_text",
]
