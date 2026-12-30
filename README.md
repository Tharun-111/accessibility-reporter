# AccessReport

**[View the live example report](https://tharun-accessreport.onrender.com/)**. It is a generated static demonstration; use the local CLI for your own HTML. This is not accessibility certification.

Catch common accessibility problems in HTML before shipping. AccessReport turns one local file into a line-numbered checklist, a JSON result for CI, or a shareable offline HTML report. No installation, browser engine, uploads, or network access is required.

## Try it

You need Python 3.10 or newer. From the repository root:

~~~sh
python -m accessreport examples/before.html --fail-on none
python -m accessreport examples/before.html --format html --output report.html --fail-on none
python -m accessreport examples/after.html --format json --fail-on review
~~~

Open the generated report in your browser. On the fictional Canal Market page, the first run flags five likely issues and six items for review. The corrected fixture has no findings from these checks. Neither fixture is a complete, assessed website.

The [generated sample report](demo/index.html) is also included. You can serve the demo directory on a static host without a backend; it displays the sample and does not accept input. Use the CLI for your own pages.

For your own source, pass a local UTF-8 HTML file or use standard input:

~~~sh
python -m accessreport path/to/index.html --format json
printf '<button></button>' | python -m accessreport - --fragment
~~~

Without an output filename the report goes to stdout. The output option creates a new file and won't overwrite an existing one. Locations use one-based lines and columns; document checks point to the root or line 1 when there isn't one. JSON includes a schema version, counts, source basename, and stable rule IDs.

### CI exit status

| Status | Meaning |
| --- | --- |
| 0 | The chosen failure threshold was not reached |
| 1 | A finding reached the threshold. The report is still written |
| 2 | Invalid arguments, unreadable or invalid input, or output write failure |

Use --fail-on issue (the default) for likely missing essentials, --fail-on review for any finding, or --fail-on none to report without gating. Use --fragment for components where no document title, language, or main landmark is expected.

## What it checks

| Likely issues | Review suggestions |
| --- | --- |
| Missing document title or language | Missing or repeated main landmark |
| Missing image alt attribute | Duplicate IDs or broken accessible-name references |
| Native inputs and common actions with no detectable name | Iframe naming, skipped headings, positive tabindex, and viewport zoom restrictions |

An empty alt attribute may be correct for decoration. Passing the image check doesn't verify that alternative text conveys the right meaning. See the [W3C WCAG 2.2 Understanding documents](https://www.w3.org/WAI/WCAG22/Understanding/).

## Privacy, limits, and manual review

HTML is parsed as data using Python's standard library. Scripts, styles, and template contents are never rendered or executed. URLs aren't accepted as inputs. The HTML export contains fixed recommendations and an escaped filename, not imported markup. It doesn't load remote resources by itself. W3C guidance links open only when followed. Files are limited to 2 MiB and 20,000 analyzed elements; excessive nesting is refused.

This is a source reviewer, **not WCAG certification**. It doesn't interpret computed CSS, run client scripts, or build a browser accessibility tree. It only approximates accessible names, landmark roles, heading hierarchy, and malformed markup recovery. CSS-hidden content, custom components, and script-provided labels can cause false results. A clean report doesn't prove a page is accessible. Test keyboard navigation and focus, zoom and contrast, interactive states, and screen-reader labels in the live page.

## Verify

~~~sh
python -m unittest discover -s tests -v
~~~

The test suite covers rule behavior and exceptions, input limits, report formats, CLI exit codes, and inert HTML exports. The entry point is in accessreport; examples contains fixtures, and tests contains test cases.
