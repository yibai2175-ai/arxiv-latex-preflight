"""Comprehensive unittest suite for arxiv-latex-preflight (all 10 checks + CLI)."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from arxiv_preflight import (
    ALL_CHECK_CODES,
    __version__,
    check_bundle,
    check_latex_text,
    preview_safe_fixes_text,
)
from arxiv_preflight.cli import main as cli_main

REPO_ROOT = Path(__file__).resolve().parent.parent
CLEAN_EXAMPLE = REPO_ROOT / "examples" / "clean_paper"
REJECTED_EXAMPLE = REPO_ROOT / "examples" / "rejected_paper"

MINIMAL_CLEAN_TEX = "\n".join(
    [
        r"\pdfoutput=1",
        r"\documentclass{article}",
        r"\usepackage{hyperref}",
        r"\begin{document}",
        r"\section{Intro}\label{sec:intro}",
        r"See Sec.~\ref{sec:intro} with 100\% precision and $x = 1$.",
        r"\end{document}",
    ]
)


def _codes(report) -> set[str]:
    return {f.code for f in report.findings}


class TestCleanAndRejectedFixtures(unittest.TestCase):
    def test_all_ten_checks_registered(self) -> None:
        self.assertEqual(len(ALL_CHECK_CODES), 10)
        expected = {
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
        }
        self.assertEqual(set(ALL_CHECK_CODES), expected)

    def test_clean_paper_fixture_scores_100_pass(self) -> None:
        report = check_bundle(CLEAN_EXAMPLE)
        self.assertEqual(report.verdict, "PASS", msg=str(report.findings))
        self.assertEqual(report.score, 100)
        self.assertTrue(report.passed)
        self.assertEqual(report.findings, [])
        self.assertEqual(len(report.checks), 10)
        self.assertTrue(all(c.status == "PASS" for c in report.checks))

    def test_rejected_paper_fixture_fails_expected_checks(self) -> None:
        report = check_bundle(REJECTED_EXAMPLE)
        self.assertEqual(report.verdict, "FAIL")
        self.assertFalse(report.passed)
        self.assertLess(report.score, 30)
        found = _codes(report)
        for code in (
            "MISSING_PDFOUTPUT",
            "FORBIDDEN_SHELL_ESCAPE_PKG",
            "UNSAFE_INCLUDEGRAPHICS_PATH",
            "MISSING_BBL_FILE",
            "BROKEN_REF_OR_CITE",
            "DUPLICATE_LABEL",
            "RAW_NON_ASCII_LEAK",
            "MATH_DELIMITER_OR_COMMENT_PITFALL",
        ):
            self.assertIn(code, found, f"Expected {code} in rejected_paper findings")


class TestAllTenChecksNegative(unittest.TestCase):
    def test_01_missing_documentclass(self) -> None:
        tex = r"\begin{document}No class here.\end{document}"
        report = check_latex_text(tex)
        self.assertIn("MISSING_DOCUMENTCLASS", _codes(report))
        self.assertEqual(report.verdict, "FAIL")

    def test_01_commented_documentclass_still_missing(self) -> None:
        tex = "% \\documentclass{article}\n\\begin{document}Hello\\end{document}\n"
        report = check_latex_text(tex)
        self.assertIn("MISSING_DOCUMENTCLASS", _codes(report))

    def test_02_missing_pdfoutput_with_hyperref(self) -> None:
        tex = "\n".join(
            [
                r"\documentclass{article}",
                r"\usepackage{hyperref}",
                r"\begin{document}Hi\end{document}",
            ]
        )
        report = check_latex_text(tex)
        self.assertIn("MISSING_PDFOUTPUT", _codes(report))
        self.assertEqual(report.verdict, "FAIL")

    def test_02_pdfoutput_after_line_five_warns(self) -> None:
        tex = "\n".join(
            [
                "% line 1",
                "% line 2",
                "% line 3",
                "% line 4",
                "% line 5",
                r"\pdfoutput=1",
                r"\documentclass{article}",
                r"\usepackage{hyperref}",
                r"\begin{document}Hi\end{document}",
            ]
        )
        report = check_latex_text(tex)
        self.assertIn("MISSING_PDFOUTPUT", _codes(report))
        self.assertEqual(report.verdict, "WARN")
        self.assertTrue(report.passed)

    def test_03_forbidden_shell_escape_packages(self) -> None:
        for pkg in ("minted", "svg", "gnuplottex", "epstopdf"):
            with self.subTest(pkg=pkg):
                tex = MINIMAL_CLEAN_TEX.replace(
                    r"\usepackage{hyperref}",
                    rf"\usepackage{{amsmath,{pkg}}}" + "\n" + r"\usepackage{hyperref}",
                )
                report = check_latex_text(tex)
                self.assertIn("FORBIDDEN_SHELL_ESCAPE_PKG", _codes(report))

    def test_03_shell_escape_in_makefile_and_write18(self) -> None:
        tex = MINIMAL_CLEAN_TEX.replace(
            r"\end{document}",
            r"\immediate\write18{echo hi}" + "\n" + r"\end{document}",
        )
        report = check_latex_text(tex)
        self.assertIn("FORBIDDEN_SHELL_ESCAPE_PKG", _codes(report))

        report_make = check_latex_text(
            MINIMAL_CLEAN_TEX,
            build_files={"Makefile": "all:\n\tpdflatex --shell-escape main.tex\n"},
        )
        self.assertIn("FORBIDDEN_SHELL_ESCAPE_PKG", _codes(report_make))

    def test_04_unsafe_includegraphics_paths(self) -> None:
        bad_paths = [
            "/abs/path/fig.pdf",
            r"C:\Users\bob\fig.pdf",
            "../outside/fig.pdf",
            "~/figs/fig.pdf",
            r"figures\local.pdf",
        ]
        for bad in bad_paths:
            with self.subTest(path=bad):
                tex = MINIMAL_CLEAN_TEX.replace(
                    r"\end{document}",
                    rf"\includegraphics[width=0.5\linewidth]{{{bad}}}" + "\n" + r"\end{document}",
                )
                report = check_latex_text(tex)
                self.assertIn("UNSAFE_INCLUDEGRAPHICS_PATH", _codes(report))

    def test_05_missing_bbl_file(self) -> None:
        tex = MINIMAL_CLEAN_TEX.replace(
            r"\end{document}",
            r"\bibliography{refs}" + "\n" + r"\end{document}",
        )
        report = check_latex_text(tex)
        self.assertIn("MISSING_BBL_FILE", _codes(report))

    def test_05_mismatched_bbl_stem_fails(self) -> None:
        tex = MINIMAL_CLEAN_TEX.replace(
            r"\end{document}",
            r"\bibliography{refs}" + "\n" + r"\end{document}",
        )
        report = check_latex_text(
            tex,
            filename="paper.tex",
            bbl_files={"other.bbl": r"\begin{thebibliography}{1}\end{thebibliography}"},
        )
        self.assertIn("MISSING_BBL_FILE", _codes(report))

    def test_05_addbibresource_without_bbl_fails(self) -> None:
        tex = MINIMAL_CLEAN_TEX.replace(
            r"\usepackage{hyperref}",
            r"\usepackage{hyperref}" + "\n" + r"\addbibresource{refs.bib}",
        )
        report = check_latex_text(tex)
        self.assertIn("MISSING_BBL_FILE", _codes(report))

    def test_06_broken_ref_and_cite(self) -> None:
        tex = MINIMAL_CLEAN_TEX.replace(
            r"\end{document}",
            r"Broken \eqref{eq:nope}, \cref{sec:intro,eq:also_missing}, \cite{missing2026}, \citep[p.~2]{nope2}."
            + "\n"
            + r"\end{document}",
        )
        report = check_latex_text(
            tex,
            bib_files={"refs.bib": "@article{valid2025,\n  title={Ok},\n}\n"},
        )
        ref_cite_findings = [f for f in report.findings if f.code == "BROKEN_REF_OR_CITE"]
        self.assertEqual(len(ref_cite_findings), 4)

    def test_06_valid_bib_bibitem_and_nocite_star(self) -> None:
        tex = MINIMAL_CLEAN_TEX.replace(
            r"\end{document}",
            r"\nocite{*} \citet{einstein1905} \cite{dirac1928}" + "\n" + r"\end{document}",
        )
        report = check_latex_text(
            tex,
            bib_files={"refs.bib": "@article{einstein1905,\n  title={SR},\n}\n"},
            bbl_files={
                "main.bbl": r"\begin{thebibliography}{2}\bibitem{dirac1928} Dirac.\end{thebibliography}"
            },
        )
        self.assertNotIn("BROKEN_REF_OR_CITE", _codes(report))
        self.assertEqual(report.score, 100)

    def test_07_duplicate_label_across_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.tex").write_text(
                MINIMAL_CLEAN_TEX.replace(
                    r"\end{document}",
                    r"\input{sub}" + "\n" + r"\end{document}",
                ),
                encoding="utf-8",
            )
            (root / "sub.tex").write_text(
                r"\section{Sub}\label{sec:intro}" + "\n",
                encoding="utf-8",
            )
            report = check_bundle(root)
            self.assertIn("DUPLICATE_LABEL", _codes(report))

    def test_08_raw_non_ascii_leak_ranges(self) -> None:
        samples = [
            ("cjk", chr(0x4E2D) + chr(0x6587)),
            ("hiragana", chr(0x3042)),
            ("emoji", chr(0x1F680)),
            ("replacement", chr(0xFFFD)),
            ("zwsp", chr(0x200B)),
            ("bidi", chr(0x202E)),
            ("nbsp", chr(0x00A0)),
        ]
        for label, payload in samples:
            with self.subTest(kind=label):
                tex = MINIMAL_CLEAN_TEX.replace("Intro", f"Intro {payload}")
                report = check_latex_text(tex)
                non_ascii = [f for f in report.findings if f.code == "RAW_NON_ASCII_LEAK"]
                self.assertTrue(non_ascii, f"Expected RAW_NON_ASCII_LEAK for {label}")
                self.assertEqual(non_ascii[0].severity, "error")
                # Ensure diagnostic messages emit U+XXXX codes, never raw CJK/emoji.
                self.assertTrue(all(ord(ch) < 128 for ch in non_ascii[0].message))

    def test_08_strict_ascii_promotes_latin_warning_to_error(self) -> None:
        # U+00E9 (Latin small letter e with acute)
        tex = MINIMAL_CLEAN_TEX.replace("Intro", f"Caf{chr(0x00E9)}")
        warn_report = check_latex_text(tex, strict_ascii=False)
        self.assertEqual(warn_report.verdict, "WARN")
        strict_report = check_latex_text(tex, strict_ascii=True)
        self.assertEqual(strict_report.verdict, "FAIL")

    def test_09_math_delimiter_and_comment_pitfalls(self) -> None:
        cases = [
            ("unmatched_inline", r"Broken $E = mc^2."),
            ("unmatched_display", r"Broken $$x^2 + 1"),
            ("unmatched_paren", r"Broken \(a + b"),
            ("unmatched_bracket", r"Broken \[a + b"),
            ("stray_close_paren", r"Broken a + b\)"),
            ("unescaped_percent_digit", r"Accuracy is 98% on test."),
            ("percent_swallows_dollar", r"Value $x = a % b$ here."),
        ]
        for name, snippet in cases:
            with self.subTest(case=name):
                tex = MINIMAL_CLEAN_TEX.replace("See Sec.", snippet + " See Sec.")
                report = check_latex_text(tex)
                self.assertIn("MATH_DELIMITER_OR_COMMENT_PITFALL", _codes(report))

    def test_09_escaped_dollars_and_verbatim_no_false_positive(self) -> None:
        tex = "\n".join(
            [
                r"\pdfoutput=1",
                r"\documentclass{article}",
                r"\begin{document}",
                r"Cost is \$10 and margin is 25\%.",
                r"Line break then math \\$x = 1$ is valid.",
                r"Inline code \verb|50% $unclosed minted| is ignored.",
                r"\begin{verbatim}",
                r"\usepackage{minted}",
                r"99% unclosed $",
                r"\end{verbatim}",
                r"% \usepackage{svg}",
                r"% \label{sec:dup}",
                r"\label{sec:dup}",
                r"\end{document}",
            ]
        )
        report = check_latex_text(tex)
        self.assertEqual(report.verdict, "PASS", msg=str(report.findings))
        self.assertEqual(report.score, 100)

    def test_10_oversized_single_asset_and_bundle(self) -> None:
        # Test exact default thresholds (10 MiB file, 50 MiB bundle) via check_latex_text
        report_file = check_latex_text(
            MINIMAL_CLEAN_TEX,
            asset_sizes={"figures/huge.png": 11 * 1024 * 1024},
        )
        self.assertIn("OVERSIZED_ASSET_BUNDLE", _codes(report_file))

        report_bundle = check_latex_text(
            MINIMAL_CLEAN_TEX,
            asset_sizes={f"figures/f{i}.pdf": 9 * 1024 * 1024 for i in range(6)},
        )
        self.assertIn("OVERSIZED_ASSET_BUNDLE", _codes(report_bundle))
        self.assertTrue(
            any("bundle size" in f.message.lower() for f in report_bundle.findings)
        )

    def test_10_oversized_asset_on_disk_sparse_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.tex").write_text(MINIMAL_CLEAN_TEX, encoding="utf-8")
            big = root / "big.bin"
            with big.open("wb") as fh:
                fh.truncate(10 * 1024 * 1024 + 1024)
            report = check_bundle(root)
            self.assertIn("OVERSIZED_ASSET_BUNDLE", _codes(report))
            self.assertEqual(report.verdict, "FAIL")


class TestCLI(unittest.TestCase):
    def _run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli_main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_cli_version(self) -> None:
        code, out, _ = self._run_cli(["--version"])
        self.assertEqual(code, 0)
        self.assertIn(__version__, out)

    def test_cli_clean_json_output_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_file = Path(tmp) / "report.json"
            code, _, _ = self._run_cli(
                ["check", str(CLEAN_EXAMPLE), "--format", "json", "--output", str(out_file)]
            )
            self.assertEqual(code, 0)
            payload = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(payload["verdict"], "PASS")
            self.assertEqual(payload["score"], 100)
            self.assertEqual(payload["summary"]["passed_checks"], 10)

    def test_cli_rejected_markdown_exit_1(self) -> None:
        code, out, _ = self._run_cli([str(REJECTED_EXAMPLE), "--format", "markdown"])
        self.assertEqual(code, 1)
        self.assertIn("## arXiv LaTeX Preflight Report", out)
        self.assertIn("`FAIL`", out)

    def test_cli_fail_on_warn(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tex_path = Path(tmp) / "warn.tex"
            tex_path.write_text(
                MINIMAL_CLEAN_TEX.replace("Intro", f"Caf{chr(0x00E9)}"),
                encoding="utf-8",
            )
            code_default, _, _ = self._run_cli(["check", str(tex_path)])
            code_strict, _, _ = self._run_cli(["check", str(tex_path), "--fail-on-warn"])
            self.assertEqual(code_default, 0)
            self.assertEqual(code_strict, 1)

    def test_cli_missing_path_and_bad_limits_exit_2(self) -> None:
        code_missing, _, err_missing = self._run_cli(["check", "/nonexistent/path/arxiv"])
        self.assertEqual(code_missing, 2)
        self.assertIn("Error:", err_missing)

        code_bad, _, err_bad = self._run_cli(
            ["check", str(CLEAN_EXAMPLE), "--max-file-mb", "0"]
        )
        self.assertEqual(code_bad, 2)
        self.assertIn("positive", err_bad)

    def test_cli_ignores_git_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "main.tex").write_text(MINIMAL_CLEAN_TEX, encoding="utf-8")
            git_dir = root / ".git"
            git_dir.mkdir()
            with (git_dir / "pack.idx").open("wb") as fh:
                fh.truncate(12 * 1024 * 1024)
            code, out, _ = self._run_cli(["check", str(root), "--format", "text"])
            self.assertEqual(code, 0, msg=out)
            self.assertIn("PASS (100/100)", out)


class TestMarkdownAndFixPreview(unittest.TestCase):
    def _run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli_main(argv)
        return code, out.getvalue(), err.getvalue()

    def _sha256_tree(self, root: Path) -> dict[str, str]:
        digests: dict[str, str] = {}
        for fpath in sorted(root.rglob("*")):
            if fpath.is_file():
                rel = fpath.relative_to(root).as_posix()
                digests[rel] = hashlib.sha256(fpath.read_bytes()).hexdigest()
        return digests

    def test_markdown_flag_pass_warn_fail_badges_and_tables(self) -> None:
        code_pass, out_pass, _ = self._run_cli([str(CLEAN_EXAMPLE), "--markdown"])
        self.assertEqual(code_pass, 0)
        self.assertIn("img.shields.io/badge/arXiv%20Preflight-PASS%20100%2F100-brightgreen", out_pass)
        self.assertIn("| Rule | Status | Severity | Errors | Warnings | Details | Delta |", out_pass)
        self.assertIn("/tools/arxiv-preflight-checker/", out_pass)
        self.assertIn("/jp/tools/arxiv-preflight-checker/", out_pass)

        with tempfile.TemporaryDirectory() as tmp:
            warn_tex = Path(tmp) / "warn.tex"
            warn_tex.write_text(
                MINIMAL_CLEAN_TEX.replace("Intro", f"Caf{chr(0x00E9)}"),
                encoding="utf-8",
            )
            code_warn, out_warn, _ = self._run_cli(["check", str(warn_tex), "--markdown"])
            self.assertEqual(code_warn, 0)
            self.assertIn("img.shields.io/badge/arXiv%20Preflight-WARN%2097%2F100-yellow", out_warn)
            self.assertIn("| `RAW_NON_ASCII_LEAK` | **WARN** | `WARNING` |", out_warn)

        code_fail, out_fail, _ = self._run_cli(["check", str(REJECTED_EXAMPLE), "--markdown"])
        self.assertEqual(code_fail, 1)
        self.assertIn("img.shields.io/badge/arXiv%20Preflight-FAIL%20", out_fail)
        self.assertIn("-red)", out_fail)
        self.assertIn("| `MISSING_PDFOUTPUT` | **FAIL** | `ERROR` |", out_fail)
        self.assertIn("### Findings", out_fail)

    def test_fix_preview_rejected_paper_unified_diff_and_sha256_non_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "rejected_copy"
            shutil.copytree(REJECTED_EXAMPLE, bundle)
            before = self._sha256_tree(bundle)

            code, out, _ = self._run_cli(["check", str(bundle), "--fix-preview"])
            after = self._sha256_tree(bundle)

            self.assertEqual(code, 1)
            self.assertEqual(before, after, "Input files must never be mutated by --fix-preview")
            self.assertIn("--- a/main.tex", out)
            self.assertIn("+++ b/main.tex", out)
            self.assertIn("@@ ", out)
            self.assertIn("+\\pdfoutput=1", out)
            self.assertIn("-We observe 95% agreement with the synthetic baseline.", out)
            self.assertIn("+We observe 95\\% agreement with the synthetic baseline.", out)
            self.assertIn("MISSING_PDFOUTPUT=1", out)
            self.assertIn("MATH_DELIMITER_OR_COMMENT_PITFALL=1", out)
            self.assertIn("FORBIDDEN_SHELL_ESCAPE_PKG", out)

    def test_fix_preview_clean_paper_no_changes_and_sha256_unchanged(self) -> None:
        before = self._sha256_tree(CLEAN_EXAMPLE)
        code, out, _ = self._run_cli([str(CLEAN_EXAMPLE), "--fix-preview"])
        after = self._sha256_tree(CLEAN_EXAMPLE)

        self.assertEqual(code, 0)
        self.assertEqual(before, after)
        self.assertIn("Files with safe repairs: 0", out)
        self.assertNotIn("--- a/", out)

    def test_fix_preview_combined_with_markdown_and_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tex = Path(tmp) / "draft.tex"
            tex.write_text(
                "\n".join(
                    [
                        r"\documentclass{article}",
                        r"\usepackage{hyperref}",
                        r"\begin{document}",
                        r"Recall is 92% on holdout.",
                        r"\end{document}",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            before_sha = hashlib.sha256(tex.read_bytes()).hexdigest()

            code_md, out_md, _ = self._run_cli(
                ["check", str(tex), "--markdown", "--fix-preview"]
            )
            self.assertEqual(code_md, 1)
            self.assertIn("img.shields.io/badge/arXiv%20Preflight-FAIL%20", out_md)
            self.assertIn("### Safe Auto-Fix Preview (Non-Mutating)", out_md)
            self.assertIn("```diff", out_md)
            self.assertIn("+\\pdfoutput=1", out_md)
            self.assertIn("+Recall is 92\\% on holdout.", out_md)
            self.assertEqual(hashlib.sha256(tex.read_bytes()).hexdigest(), before_sha)

            code_json, out_json, _ = self._run_cli(
                ["check", str(tex), "--format", "json", "--fix-preview"]
            )
            self.assertEqual(code_json, 1)
            payload = json.loads(out_json)
            self.assertEqual(payload["fix_preview"]["files_changed"], 1)
            self.assertEqual(
                payload["fix_preview"]["skipped_rules"],
                [],
                "All findings in draft.tex are fixed in-memory by the preview",
            )
            self.assertEqual(hashlib.sha256(tex.read_bytes()).hexdigest(), before_sha)

    def test_preview_safe_fixes_text_rules_and_guards(self) -> None:
        tex = "\n".join(
            [
                "% c1",
                "% c2",
                "% c3",
                "% c4",
                "% c5",
                r"\pdfoutput=1",
                r"\documentclass{article}",
                r"\usepackage{hyperref}",
                r"\begin{document}",
                f"Metric 80% vs 90% % keep 50% comment{chr(0x200B)}{chr(0x00A0)}end",
                r"Ignore \verb|75% literal| and \begin{verbatim}",
                r"Keep 60% and figures\raw.pdf verbatim",
                r"\end{verbatim}",
                r"\includegraphics[width=0.5\linewidth]{figures\plot.pdf}",
                r"\includegraphics{C:\Users\bob\unsafe.pdf}",
                r"\includegraphics{/abs/unsafe.pdf}",
                f"CJK manual {chr(0x4E2D)} stays.",
                r"\end{document}",
            ]
        ) + "\n"
        res = preview_safe_fixes_text(tex, filename="paper.tex")
        self.assertEqual(res.files_changed, 1)
        self.assertEqual(res.changes_by_rule.get("MISSING_PDFOUTPUT"), 1)
        self.assertEqual(res.changes_by_rule.get("MATH_DELIMITER_OR_COMMENT_PITFALL"), 2)
        self.assertEqual(res.changes_by_rule.get("UNSAFE_INCLUDEGRAPHICS_PATH"), 1)
        self.assertEqual(res.changes_by_rule.get("RAW_NON_ASCII_LEAK"), 2)
        self.assertIn("+Metric 80\\% vs 90\\% % keep 50% comment~end", res.diff)
        self.assertIn(r"+\includegraphics[width=0.5\linewidth]{figures/plot.pdf}", res.diff)
        self.assertNotIn(r"\verb|75\%", res.diff)
        self.assertNotIn(r"Keep 60\%", res.diff)
        self.assertNotIn("C:/Users", res.diff)
        self.assertNotIn("CJK manual  stays", res.diff)


class TestSubmissionSafetyChecks(unittest.TestCase):
    def _run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli_main(argv)
        return code, out.getvalue(), err.getvalue()

    def _with_body(self, snippet: str) -> str:
        return MINIMAL_CLEAN_TEX.replace(r"\end{document}", snippet + "\n" + r"\end{document}")

    def test_write18_and_spaced_write18_fail(self) -> None:
        for snippet in (r"\write18{id}", r"\write 18{whoami}"):
            with self.subTest(snippet=snippet):
                report = check_latex_text(self._with_body(snippet))
                self.assertEqual(report.verdict, "FAIL")
                self.assertIn("FORBIDDEN_SHELL_ESCAPE_PKG", _codes(report))

    def test_immediate_write18_single_deduped_finding(self) -> None:
        report = check_latex_text(self._with_body(r"\immediate\write18{echo hi}"))
        matches = [f for f in report.findings if f.code == "FORBIDDEN_SHELL_ESCAPE_PKG"]
        self.assertEqual(len(matches), 1)
        self.assertIn(r"\immediate\write18", matches[0].message)

    def test_input_pipe_braced_quoted_and_unbraced_fail(self) -> None:
        cases = [
            r"\input{|cat /etc/passwd}",
            r"\input{ |ls }",
            r'\input "|whoami"',
            r"\input |id",
            r"\include{|uname}",
        ]
        for snippet in cases:
            with self.subTest(snippet=snippet):
                report = check_latex_text(self._with_body(snippet))
                self.assertEqual(report.verdict, "FAIL")
                self.assertIn("FORBIDDEN_SHELL_ESCAPE_PKG", _codes(report))

    def test_input_normal_relative_file_passes(self) -> None:
        report = check_latex_text(self._with_body(r"\input{sections/intro}"))
        self.assertEqual(report.verdict, "PASS", msg=str(report.findings))
        self.assertEqual(report.score, 100)

    def test_openout_absolute_posix_fails(self) -> None:
        cases = [
            r"\openout\tf=/etc/passwd",
            r"\immediate\openout1=/tmp/out.txt",
            r"\openout\out = /Users/alice/leak.tex",
        ]
        for snippet in cases:
            with self.subTest(snippet=snippet):
                report = check_latex_text(self._with_body(snippet))
                self.assertEqual(report.verdict, "FAIL")
                self.assertIn("FORBIDDEN_SHELL_ESCAPE_PKG", _codes(report))
                self.assertTrue(any(r"\openout" in f.message for f in report.findings))

    def test_openout_parent_traversal_fails(self) -> None:
        cases = [
            r"\openout\tf=../leak.txt",
            r'\openout12="sub/../../escape.txt"',
            r"\immediate\openout\fh={../escape.tex}",
        ]
        for snippet in cases:
            with self.subTest(snippet=snippet):
                report = check_latex_text(self._with_body(snippet))
                self.assertEqual(report.verdict, "FAIL")
                self.assertIn("FORBIDDEN_SHELL_ESCAPE_PKG", _codes(report))

    def test_openout_windows_home_and_pipe_fail(self) -> None:
        cases = [
            r"\openout\tf=C:\temp\out.txt",
            r"\openout\tf=~/out.txt",
            r"\openout\tf=|sh",
        ]
        for snippet in cases:
            with self.subTest(snippet=snippet):
                report = check_latex_text(self._with_body(snippet))
                self.assertEqual(report.verdict, "FAIL")
                self.assertIn("FORBIDDEN_SHELL_ESCAPE_PKG", _codes(report))

    def test_openout_safe_relative_and_jobname_pass(self) -> None:
        tex = self._with_body(
            "\n".join(
                [
                    r"\openout\tf=output.aux",
                    r"\openout1=\jobname.dat",
                    r"\openout\myout",
                    r"Safe prose after openout without target.",
                ]
            )
        )
        report = check_latex_text(tex)
        self.assertEqual(report.verdict, "PASS", msg=str(report.findings))
        self.assertEqual(report.score, 100)

    def test_commented_and_verbatim_dangerous_primitives_ignored(self) -> None:
        tex = self._with_body(
            "\n".join(
                [
                    r"% \write18{id}",
                    r"% \immediate\write18{whoami}",
                    r"Benign text % \input{|ls}",
                    r"% \openout\tf=/etc/passwd",
                    r"Inline \verb+\input{|id} \openout1=../x+ ignored.",
                    r"\begin{verbatim}",
                    r"\write18{id}",
                    r"\input{|cat /etc/shadow}",
                    r"\openout\tf=/tmp/escape",
                    r"\end{verbatim}",
                ]
            )
        )
        report = check_latex_text(tex)
        self.assertEqual(report.verdict, "PASS", msg=str(report.findings))
        self.assertEqual(report.score, 100)

    def test_file_scheme_url_leaks_in_url_href_includegraphics_and_bare(self) -> None:
        cases = [
            r"\url{file:///Users/alice/notes.pdf}",
            r"\href{file:///etc/passwd}{leak}",
            r"\includegraphics{file:///tmp/fig.pdf}",
            r"See file:///home/alice/secret.txt for details.",
        ]
        for snippet in cases:
            with self.subTest(snippet=snippet):
                report = check_latex_text(self._with_body(snippet))
                matches = [f for f in report.findings if f.code == "UNSAFE_INCLUDEGRAPHICS_PATH"]
                self.assertEqual(len(matches), 1, msg=str(matches))
                self.assertIn("file://", matches[0].message.lower())

    def test_cloud_metadata_ssrf_169_254_fails(self) -> None:
        cases = [
            r"\url{http://169.254.169.254/latest/meta-data/}",
            r"\href{http://169.254.169.254/latest/meta-data/iam/}{meta}",
            r"\includegraphics{http://169.254.169.254/plot.png}",
            r"Fetch http://169.254.169.254 for creds.",
        ]
        for snippet in cases:
            with self.subTest(snippet=snippet):
                report = check_latex_text(self._with_body(snippet))
                matches = [f for f in report.findings if f.code == "UNSAFE_INCLUDEGRAPHICS_PATH"]
                self.assertEqual(len(matches), 1, msg=str(matches))
                self.assertIn("ssrf", matches[0].message.lower())

    def test_cloud_metadata_ssrf_google_internal_fails(self) -> None:
        cases = [
            r"\url{http://metadata.google.internal/computeMetadata/v1/}",
            r"\href{https://metadata.google.internal/computeMetadata/v1/}{gcp}",
            r"Endpoint http://metadata.google.internal leaked.",
        ]
        for snippet in cases:
            with self.subTest(snippet=snippet):
                report = check_latex_text(self._with_body(snippet))
                matches = [f for f in report.findings if f.code == "UNSAFE_INCLUDEGRAPHICS_PATH"]
                self.assertEqual(len(matches), 1, msg=str(matches))
                self.assertIn("ssrf", matches[0].message.lower())

    def test_loopback_localhost_and_127_0_0_1_fail(self) -> None:
        cases = [
            r"\url{http://localhost:8080/api}",
            r"\href{http://localhost}{local}",
            r"\includegraphics{http://127.0.0.1:8000/fig.pdf}",
            r"\url{https://127.0.0.1:5000/admin}",
            r"Debug server at http://127.0.0.1:3000.",
        ]
        for snippet in cases:
            with self.subTest(snippet=snippet):
                report = check_latex_text(self._with_body(snippet))
                matches = [f for f in report.findings if f.code == "UNSAFE_INCLUDEGRAPHICS_PATH"]
                self.assertEqual(len(matches), 1, msg=str(matches))
                self.assertIn("loopback", matches[0].message.lower())

    def test_local_user_paths_in_url_and_href_fail(self) -> None:
        cases = [
            r"\url{/Users/alice/paper.pdf}",
            r"\href{/Users/alice/paper.pdf}{local}",
            r"\url{/home/bob/data.csv}",
            r"\href{/home/bob/data.csv}{data}",
            r"\url{C:\Users\carol\fig.pdf}",
            r"\href{C:\Users\carol\fig.pdf}{win}",
            r"\url{~/notes.pdf}",
        ]
        for snippet in cases:
            with self.subTest(snippet=snippet):
                report = check_latex_text(self._with_body(snippet))
                self.assertEqual(report.verdict, "FAIL")
                self.assertIn("UNSAFE_INCLUDEGRAPHICS_PATH", _codes(report))

    def test_safe_public_urls_and_similar_hostnames_pass(self) -> None:
        tex = self._with_body(
            "\n".join(
                [
                    r"\url{https://arxiv.org/abs/2501.00001}",
                    r"\href{https://github.com/yibai2175-ai/arxiv-latex-preflight}{repo}",
                    r"\url{https://example.com/home/docs}",
                    r"\url{http://localhosted.example.com/status}",
                    r"\url{http://127.0.0.1.example.com/ok}",
                    r"\href{mailto:author@example.edu}{email}",
                    r"\includegraphics{figures/plot.pdf}",
                ]
            )
        )
        report = check_latex_text(tex)
        self.assertEqual(report.verdict, "PASS", msg=str(report.findings))
        self.assertEqual(report.score, 100)

    def test_commented_and_verbatim_url_leaks_ignored(self) -> None:
        tex = self._with_body(
            "\n".join(
                [
                    r"% \url{file:///etc/passwd}",
                    r"Safe line % http://169.254.169.254/latest/meta-data/",
                    r"% \href{http://metadata.google.internal/computeMetadata/v1/}{x}",
                    r"Inline \verb|http://localhost:3000| ignored.",
                    r"\begin{verbatim}",
                    r"http://127.0.0.1:8000/internal",
                    r"\url{/home/alice/private.txt}",
                    r"\end{verbatim}",
                ]
            )
        )
        report = check_latex_text(tex)
        self.assertEqual(report.verdict, "PASS", msg=str(report.findings))
        self.assertEqual(report.score, 100)

    def test_escaped_percent_does_not_hide_dangerous_construct(self) -> None:
        tex = self._with_body(
            r"Metric 50\% \write18{id} and 10\% \url{http://169.254.169.254/}"
        )
        report = check_latex_text(tex)
        found = _codes(report)
        self.assertIn("FORBIDDEN_SHELL_ESCAPE_PKG", found)
        self.assertIn("UNSAFE_INCLUDEGRAPHICS_PATH", found)

    def test_cli_and_fix_preview_leave_safety_leaks_for_manual_review(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tex_path = Path(tmp) / "unsafe.tex"
            tex_path.write_text(
                self._with_body(
                    "\n".join(
                        [
                            r"\input{|uname}",
                            r"\openout\tf=../leak.txt",
                            r"\href{http://169.254.169.254/latest/meta-data/}{meta}",
                            r"\url{file:///Users/alice/secret.pdf}",
                        ]
                    )
                )
                + "\n",
                encoding="utf-8",
            )
            before = hashlib.sha256(tex_path.read_bytes()).hexdigest()
            code, out, _ = self._run_cli(
                ["check", str(tex_path), "--format", "json", "--fix-preview"]
            )
            after = hashlib.sha256(tex_path.read_bytes()).hexdigest()
            self.assertEqual(code, 1)
            self.assertEqual(before, after)
            payload = json.loads(out)
            self.assertEqual(payload["verdict"], "FAIL")
            self.assertEqual(payload["score"], 80)
            self.assertIn("FORBIDDEN_SHELL_ESCAPE_PKG", payload["fix_preview"]["skipped_rules"])
            self.assertIn("UNSAFE_INCLUDEGRAPHICS_PATH", payload["fix_preview"]["skipped_rules"])


if __name__ == "__main__":
    unittest.main()
