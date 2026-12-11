"""Run with python -m accessreport."""
import argparse
from dataclasses import asdict
from html import escape
import json
from pathlib import Path
import sys

from .core import MAX_BYTES, audit

LIMITATION = "Source checks only. No findings does not prove accessibility or WCAG conformance."


def render(findings, source, format_):
    issues = sum(f.severity == "issue" for f in findings)
    reviews = len(findings) - issues
    if format_ == "json":
        return json.dumps({"schema_version": 1, "source": source,
                           "summary": {"issues": issues, "reviews": reviews},
                           "findings": [asdict(f) for f in findings],
                           "limitation": LIMITATION}, ensure_ascii=True, indent=2) + "\n"
    if format_ == "html":
        rows = []
        for f in findings:
            reference = (f'<a href="{escape(f.guidance, quote=True)}">W3C guidance</a>'
                         if f.guidance else "")
            rows.append(f'<li><span class="badge {f.severity}">{f.severity.title()}</span>'
                        f'<h3>{escape(f.title)}</h3><p class="location">Line {f.line}, column {f.column} · '
                        f'<code>{escape(f.rule)}</code></p><p>{escape(f.fix)}</p>{reference}</li>')
        records = f'<ol>{"".join(rows)}</ol>' if rows else "<p>No findings from the selected source checks.</p>"
        return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>HTML Accessibility Report</title>
<style>
:root{{font:100%/1.6 system-ui;color:#172438;background:#f1f6fc}}
body{{max-width:60rem;margin:auto;padding:clamp(1rem,6vw,4rem);overflow-wrap:anywhere}}
header{{border-bottom:2px solid #b7cbe6;padding-bottom:1.3rem}}h1{{font-size:clamp(2rem,5vw,3.2rem);line-height:1.12;margin:.35rem 0}}h2{{margin-top:2rem}}
.eyebrow,.location{{color:#3c5474;font-weight:650}}ol{{list-style:none;padding:0}}
li{{background:white;border:1px solid #c2d2e7;border-radius:1rem;padding:1rem 1.25rem;margin:1rem 0}}
li h3{{margin:.45rem 0 0}}li p{{margin:.45rem 0}}.badge{{display:inline-block;border-radius:.6rem;padding:.12rem .55rem;font-weight:700}}
.issue{{background:#ffe3dc;color:#77201c}}.review{{background:#e0eeff;color:#134578}}
a{{color:#124b97}}a:focus-visible{{outline:3px solid #124b97;outline-offset:3px}}
</style></head><body>
<header><p class="eyebrow">LOCAL HTML REVIEW</p><h1>Accessibility report</h1>
<p>Source: <code>{escape(source)}</code></p><p><strong>{issues} issues · {reviews} reviews</strong></p><p>{LIMITATION}</p></header>
<main><h2>Findings</h2>{records}<h2>Manual checks</h2><p>Review keyboard navigation, focus visibility, zoom and contrast, dynamic states, and names in a screen reader.</p></main>
</body></html>
"""
    lines = [f"{source}: {issues} issues, {reviews} reviews", LIMITATION]
    for f in findings:
        lines.append(f"{f.line}:{f.column} {f.severity.upper()} [{f.rule}] {f.title}. {f.fix}")
    return "\n".join(lines) + "\n"


def read_local(value):
    if value == "-":
        data = sys.stdin.buffer.read(MAX_BYTES + 1)
        name = "standard input"
    else:
        if "://" in value:
            raise ValueError("URLs are not supported. Choose a local HTML file or standard input.")
        path = Path(value)
        if not path.is_file():
            raise ValueError("Input must be a readable regular file or standard input.")
        with path.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
        # Do not include a private path or terminal control characters in reports.
        name = "".join(char for char in path.name if char.isprintable()) or "local file"
    if len(data) > MAX_BYTES:
        raise ValueError("Input exceeds 2 MiB.")
    try:
        return data.decode("utf-8-sig"), name
    except UnicodeDecodeError as error:
        raise ValueError("Input must be UTF-8 HTML.") from error


def main(argv=None):
    parser = argparse.ArgumentParser(description="Review a local HTML source without executing it.")
    parser.add_argument("input", help="UTF-8 HTML file, or - for standard input")
    parser.add_argument("--fragment", action="store_true", help="skip page title, language and main landmark checks")
    parser.add_argument("--format", choices=("text", "json", "html"), default="text")
    parser.add_argument("--output", type=Path, help="write a new UTF-8 report file instead of stdout")
    parser.add_argument("--fail-on", choices=("issue", "review", "none"), default="issue",
                        help="for CI: issue fails on issues only; review fails on any finding (default: issue)")
    args = parser.parse_args(argv)
    try:
        markup, source = read_local(args.input)
        findings = audit(markup, fragment=args.fragment)
        report = render(findings, source, args.format)
        if args.output:
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(report)
        else:
            sys.stdout.write(report)
    except (OSError, ValueError) as error:
        print(f"accessreport: {error}", file=sys.stderr)
        return 2
    return int(args.fail_on == "review" and bool(findings) or
               args.fail_on == "issue" and any(item.severity == "issue" for item in findings))


if __name__ == "__main__":
    raise SystemExit(main())
