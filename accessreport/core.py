"""Source-only HTML accessibility review (no browser or network)."""
from dataclasses import dataclass, field
from html.parser import HTMLParser
import re

MAX_BYTES = 2 * 1024 * 1024
MAX_ELEMENTS = 20_000
MAX_DEPTH = 256
VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
INERT = frozenset({"script", "style", "template", "noscript"})
UNLABELLED = frozenset({"hidden", "button", "submit", "reset", "image"})
HEADING = re.compile(r"h([1-6])")
# Close common optional-ending elements without attempting a full HTML5 tree.
AUTOCLOSE = {"li": {"li"}, "option": {"option"}, "p": {"p"}, "dt": {"dt", "dd"}, "dd": {"dt", "dd"}}


class InputLimit(ValueError):
    """Source exceeded the supported size or structure."""


@dataclass
class Element:
    tag: str
    attr: dict[str, str]
    line: int
    column: int
    parent: int = -1
    hidden: bool = False
    own_hidden: bool = False
    direct: bool = False
    all_text: bool = False
    visible_text: bool = False


class Source(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.elements: list[Element] = []
        self.stack: list[int] = []
        self.inert: list[str] = []

    def handle_starttag(self, tag, attrs):
        self._start(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self._start(tag, attrs, True)

    def _start(self, tag, attrs, closed):
        if tag in INERT or self.inert:
            if tag in INERT and not closed:
                if len(self.inert) >= MAX_DEPTH:
                    raise InputLimit("HTML nesting exceeds 256 levels.")
                self.inert.append(tag)
            return
        if len(self.elements) >= MAX_ELEMENTS:
            raise InputLimit("HTML exceeds 20,000 elements.")
        if self.stack and self.elements[self.stack[-1]].tag in AUTOCLOSE.get(tag, set()):
            self.stack.pop()
        if len(self.stack) >= MAX_DEPTH:
            raise InputLimit("HTML nesting exceeds 256 levels.")
        attributes = {}
        for name, value in attrs:
            attributes.setdefault(name, value or "")
        parent = self.stack[-1] if self.stack else -1
        hidden = (
            "hidden" in attributes or "inert" in attributes
            or attributes.get("aria-hidden", "").strip().lower() == "true"
            or (tag == "input" and attributes.get("type", "").strip().lower() == "hidden")
        )
        line, column = self.getpos()
        self.elements.append(Element(tag, attributes, line, column + 1, parent,
                                     hidden or (parent >= 0 and self.elements[parent].hidden), hidden))
        if tag not in VOID and not closed:
            self.stack.append(len(self.elements) - 1)

    def handle_endtag(self, tag):
        if self.inert:
            if self.inert[-1] == tag:
                self.inert.pop()
            return
        for i in range(len(self.stack) - 1, -1, -1):
            if self.elements[self.stack[i]].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if self.stack and not self.inert and data.strip():
            self.elements[self.stack[-1]].direct = True

    def finish(self):
        for node in reversed(self.elements):
            alt = node.tag == "img" and bool(node.attr.get("alt", "").strip())
            node.all_text |= node.direct or alt
            node.visible_text |= node.direct or alt
            if node.parent >= 0:
                parent = self.elements[node.parent]
                parent.all_text |= node.all_text
                parent.visible_text |= node.visible_text and not node.own_hidden


WCAG = "https://www.w3.org/WAI/WCAG22/Understanding/"
@dataclass(frozen=True)
class Rule:
    severity: str
    title: str
    fix: str
    guidance: str | None = None


RULES = {
    "page-language": Rule("issue", "Page language is missing", "Set a document language such as lang=\"en\" on the html element.", "language-of-page"),
    "page-title": Rule("issue", "Document title is missing or empty", "Add a descriptive title element to the head.", "page-titled"),
    "image-alt": Rule("issue", "Image has no alt attribute", "Provide equivalent text for informative images or alt=\"\" for purely decorative ones.", "non-text-content"),
    "frame-title": Rule("review", "Frame has no detectable name", "Add a short descriptive iframe title so users can identify the embedded content.", "name-role-value"),
    "control-name": Rule("issue", "Form control has no detectable name", "Associate a visible label using for and id or nesting. Verify the name with a screen reader.", "labels-or-instructions"),
    "action-name": Rule("issue", "Link or button has no detectable name", "Add descriptive visible text or give the icon-only action an accessible name.", "name-role-value"),
    "broken-name-reference": Rule("review", "aria-labelledby references a missing or duplicate ID", "Point each reference to exactly one element and verify the resulting accessible name.", "name-role-value"),
    "duplicate-id": Rule("review", "ID is reused in the document", "Give each element a unique ID; update labels, anchors and ARIA references as needed."),
    "heading-level": Rule("review", "Heading hierarchy skips a level", "Review the outline. Use heading levels to reflect nesting, not font size.", "info-and-relationships"),
    "main-landmark": Rule("review", "No visible main landmark", "Consider wrapping the page's primary content in main or using role=\"main\".", "bypass-blocks"),
    "multiple-main": Rule("review", "More than one visible main landmark", "Keep one active main landmark or verify that distinct regions are intentional and named.", "bypass-blocks"),
    "positive-tabindex": Rule("review", "Positive tabindex changes keyboard order", "Prefer normal document order and verify Tab and Shift+Tab navigation.", "focus-order"),
    "restricted-zoom": Rule("review", "Viewport markup may restrict zoom", "Remove user-scalable=no and avoid a maximum-scale below 2; test at 200% zoom.", "resize-text"),
}


@dataclass(frozen=True)
class Finding:
    rule: str
    severity: str
    title: str
    fix: str
    line: int
    column: int
    guidance: str | None


def audit(markup: str, *, fragment: bool = False) -> list[Finding]:
    if len(markup) > MAX_BYTES or len(markup.encode("utf-8")) > MAX_BYTES:
        raise InputLimit("Input exceeds 2 MiB.")
    if not markup.strip():
        raise ValueError("Input is empty.")
    parser = Source()
    parser.feed(markup)
    parser.close()
    parser.finish()
    nodes = parser.elements
    ids: dict[str, list[Element]] = {}
    labels: set[str] = set()
    wrapped: list[bool] = []
    root = next((node for node in nodes if node.tag == "html"), None)
    titles = [node for node in nodes if node.tag == "title" and (node.parent < 0 or nodes[node.parent].tag in {"html", "head"})]
    findings: list[Finding] = []

    def add(code, node=None):
        rule = RULES[code]
        findings.append(Finding(code, rule.severity, rule.title, rule.fix,
                                node.line if node else 1, node.column if node else 1,
                                WCAG + rule.guidance + ".html" if rule.guidance else None))

    for node in nodes:
        attrs = node.attr
        if attrs.get("id"):
            bucket = ids.setdefault(attrs["id"], [])
            if bucket:
                add("duplicate-id", node)
            bucket.append(node)
        if node.tag == "label" and node.visible_text and not node.hidden and attrs.get("for"):
            labels.add(attrs["for"])
        parent = nodes[node.parent] if node.parent >= 0 else None
        wrapped.append(bool(parent and (
            (parent.tag == "label" and "for" not in parent.attr and parent.visible_text and not parent.hidden)
            or wrapped[node.parent]
        )))

    if not fragment:
        if not root or not root.attr.get("lang", "").strip():
            add("page-language", root)
        if not any(node.visible_text for node in titles):
            add("page-title", titles[0] if titles else root)
        mains = [node for node in nodes if not node.hidden and
                 (node.tag == "main" or node.attr.get("role", "").strip().lower() == "main")]
        if not mains:
            add("main-landmark", root)
        for main in mains[1:]:
            add("multiple-main", main)

    previous_level = 0
    for i, node in enumerate(nodes):
        if node.hidden:
            continue
        tag = node.tag
        attr = node.attr
        role = attr.get("role", "").strip().lower()
        references = attr.get("aria-labelledby", "").split()
        ref_nodes = [ids[key][0] for key in references if len(ids.get(key, ())) == 1]
        if references and len(ref_nodes) != len(references):
            add("broken-name-reference", node)
        name = (bool(attr.get("aria-label", "").strip())
                or any(ref.all_text or ref.attr.get("aria-label", "").strip() for ref in ref_nodes)
                or bool(attr.get("title", "").strip()))
        kind = attr.get("type", "text").strip().lower()
        if tag == "img" and "alt" not in attr:
            add("image-alt", node)
        if tag == "iframe" and not name:
            add("frame-title", node)
        if tag in {"select", "textarea"} or tag == "input" and kind not in UNLABELLED:
            explicit = attr.get("id") in labels and len(ids.get(attr.get("id", ""), ())) == 1
            if not (name or explicit or wrapped[i]):
                add("control-name", node)
        if tag == "button" or tag == "a" and "href" in attr or role in {"button", "link"}:
            if not (name or node.visible_text):
                add("action-name", node)
        if tag == "input" and kind in {"button", "submit", "reset", "image"}:
            implicit = (kind == "image" and bool(attr.get("alt", "").strip())
                        or kind in {"submit", "reset"} and "value" not in attr
                        or kind != "image" and bool(attr.get("value", "").strip()))
            explicit = attr.get("id") in labels and len(ids.get(attr.get("id", ""), ())) == 1
            if not (name or implicit or explicit or wrapped[i]):
                add("action-name", node)
        level = HEADING.fullmatch(tag)
        if level:
            num = int(level.group(1))
            if previous_level and num > previous_level + 1:
                add("heading-level", node)
            previous_level = num
        tabindex = attr.get("tabindex", "").strip()
        if re.fullmatch(r"\+?0*[1-9][0-9]*", tabindex):
            add("positive-tabindex", node)
        if tag == "meta" and attr.get("name", "").strip().lower() == "viewport":
            directives = dict(re.findall(r"([\w-]+)\s*=\s*([^,;\s]+)", attr.get("content", "").lower()))
            max_scale = directives.get("maximum-scale", "")
            if attr.get("content") and (directives.get("user-scalable") in {"no", "0"} or
                                         re.fullmatch(r"\d+(?:\.\d*)?|\.\d+", max_scale) and float(max_scale) < 2):
                add("restricted-zoom", node)
    return sorted(findings, key=lambda item: (item.line, item.column, item.rule))
