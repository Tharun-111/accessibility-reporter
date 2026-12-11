import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from accessreport.core import MAX_BYTES, InputLimit, audit

ROOT = Path(__file__).resolve().parents[1]


def run_cli(*args, **kwargs):
    return subprocess.run([sys.executable, "-m", "accessreport", *map(str, args)],
                          cwd=ROOT, capture_output=True, text=True, timeout=10, **kwargs)


def check(markup):
    return [f.rule for f in audit(markup, fragment=True)]


class AuditTests(unittest.TestCase):
    def test_document_basics_and_multiple_main(self):
        self.assertEqual({"page-language", "page-title", "main-landmark"},
                         {f.rule for f in audit("<h1>A page</h1>")})
        self.assertIn("multiple-main", [f.rule for f in audit(
            "<html lang='en'><title>Test</title><main></main><div role='main'></div></html>")])

    def test_inert_content_does_not_satisfy_checks(self):
        self.assertEqual(["main-landmark", "page-language", "page-title", "image-alt"],
                         [f.rule for f in audit(
                             "<script>let fake = '<title>T</title>';</script>"
                             "<template><html lang='en'><main><title>T</title></main></template><img>")])

    def test_alt_decorative_and_icon_names(self):
        self.assertEqual(["image-alt", "action-name"], check(
            "<img><img alt=''><a href='#details'><img alt='Details'></a>"
            "<button><span aria-hidden='true'>Icon</span></button>"))

    def test_native_and_aria_control_names(self):
        self.assertEqual(["control-name"], check(
            "<label for='a'>Email</label><input id='a' type='email'>"
            "<label>City <input></label><input placeholder='Street'>"
            "<span hidden id='b'>Neighborhood</span><select aria-labelledby='b'></select>"
            "<input type='submit'><input type='image' alt='Send'><input type='hidden'>"
            "<button aria-label='Dismiss'>×</button>"))

    def test_duplicate_and_missing_references(self):
        self.assertCountEqual(["duplicate-id", "broken-name-reference", "action-name"],
                              check("<span id='a'>A</span><span id='a'>B</span>"
                                    "<a href='#' aria-labelledby='a none'></a>"))

    def test_heading_location_positive_tabindex_and_viewport(self):
        findings = audit("<h1>One</h1>\n  <h3>Three</h3>\n"
                         "<button tabindex='003'>Go</button>"
                         "<meta name='VIEWPORT' content='width=device-width; maximum-scale = 1.5'>"
                         "<meta name='viewport' content='maximum-scale=2'>",
                         fragment=True)
        self.assertEqual(["heading-level", "positive-tabindex", "restricted-zoom"],
                         [f.rule for f in findings])
        self.assertEqual((2, 3), (findings[0].line, findings[0].column))

    def test_hidden_subtree_and_iframe(self):
        self.assertEqual(["frame-title"], check(
            "<main hidden><img><button></button></main>"
            "<iframe title='Interactive map'></iframe><iframe></iframe>"))

    def test_size_and_depth_are_bounded(self):
        with self.assertRaises(InputLimit):
            audit("x" * (MAX_BYTES + 1))
        with self.assertRaises(InputLimit):
            audit("<div>" * 300)
        with self.assertRaises(InputLimit):
            audit("<img>" * 20_100)
        with self.assertRaises(ValueError):
            audit("  \n")


class CLITests(unittest.TestCase):
    def test_real_cli_before_and_after(self):
        before = run_cli("examples/before.html", "--format", "json")
        self.assertEqual(1, before.returncode, before.stderr)
        parsed = json.loads(before.stdout)
        self.assertEqual(1, parsed["schema_version"])
        self.assertEqual({"issues": 5, "reviews": 6}, parsed["summary"])
        self.assertEqual("before.html", parsed["source"])
        after = run_cli("examples/after.html", "--format", "json", "--fail-on", "review")
        self.assertEqual(0, after.returncode, after.stderr)
        self.assertEqual([], json.loads(after.stdout)["findings"])

    def test_heuristics_threshold_and_stdin(self):
        self.assertEqual(0, run_cli("-", "--fragment", input="<h1>A</h1><h3>C</h3>").returncode)
        self.assertEqual(1, run_cli("-", "--fragment", "--fail-on", "review",
                                   input="<h1>A</h1><h3>C</h3>").returncode)
        self.assertEqual(2, run_cli("-", input=" \n").returncode)

    def test_local_only_and_bad_encoding(self):
        bad = run_cli("https://example.com")
        self.assertEqual(2, bad.returncode)
        self.assertIn("URLs are not supported", bad.stderr)
        with TemporaryDirectory() as tmp:
            file = Path(tmp, "example.html")
            file.write_bytes(b"\xff")
            result = run_cli(file)
            self.assertEqual(2, result.returncode)
            self.assertIn("UTF-8", result.stderr)

    def test_html_export_escapes_filename_and_never_includes_source(self):
        with TemporaryDirectory() as tmp:
            input_file = Path(tmp, "<markup&test>.html")
            output = Path(tmp, "report.html")
            input_file.write_text("<script>SHOULD_NOT_APPEAR</script><img src='https://example.invalid/pixel'>")
            result = run_cli(input_file, "--format", "html", "--output", output, "--fail-on", "none")
            self.assertEqual(0, result.returncode, result.stderr)
            html = output.read_text(encoding="utf-8")
            self.assertIn("&lt;markup&amp;test&gt;.html", html)
            self.assertIn("Content-Security-Policy", html)
            self.assertNotIn("SHOULD_NOT_APPEAR", html)
            self.assertNotIn("example.invalid", html)
            already_exists = run_cli(input_file, "--format", "html", "--output", output)
            self.assertEqual(2, already_exists.returncode)
            self.assertEqual(html, output.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
