"""Role-aware extraction and manifest-constrained document loading."""
from dataclasses import dataclass, field
import ipaddress
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

from bs4 import BeautifulSoup
from markdown_it import MarkdownIt


SUFFIXES = {".html", ".htm", ".md", ".txt"}
IGNORED = (
    "script,style,nav,footer,aside,pre,code,blockquote,q,svg,template,label,input,"
    "select,option,button,[role=navigation],[role=button],[hidden],[aria-hidden=true]"
)
TAGS = {"cite": "ui", "p": "prose", "li": "prose", "dd": "prose", "figcaption": "caption", "caption": "caption",
        "h1": "heading", "h2": "heading", "h3": "heading", "table": "structured", "form": "structured"}
WORD = re.compile(r"[A-Za-z]")


@dataclass
class Block:
    line: int
    text: str
    role: str = "prose"
    dom: str = ""
    headings: tuple = ()
    links: tuple = ()
    tag: str = ""
    selector_hits: tuple = field(default_factory=tuple)

    @property
    def location(self):
        return {"line": self.line, "dom": self.dom,
                "heading": self.headings[-1].text if self.headings else None}


def dom_path(el):
    components = []
    while el and el.name != "[document]":
        if el.get("id"):
            components.append(f'{el.name}[id="{el["id"]}"]')
            break
        position = 1 + len(el.find_previous_siblings(el.name))
        components.append(f"{el.name}:nth-of-type({position})")
        el = el.parent
    return " > ".join(reversed(components))


def rendered_text(el):
    # Inline markup frequently bisects a sentence without adding whitespace.
    return " ".join(el.get_text().split())


def html_blocks(body, config):
    soup = BeautifulSoup(body, "html.parser")
    for el in soup.select(IGNORED):
        el.decompose()
    root = soup.find("main") or soup
    selectors = config.selectors if config else ()
    selected = {s: {id(el) for el in root.select(s)} for s in selectors}
    headings = []
    blocks = []
    for el in root.find_all(True):
        hits = tuple(s for s in selected if id(el) in selected[s])
        role = TAGS.get(el.name)
        if config:
            role = next((config.roles[s] for s in hits if s in config.roles), role)
        if not role or role == "ui":
            continue
        if role in {"prose", "caption", "key-fact"}:
            if el.name != "caption" and el.find_parent(["table", "form"]):
                # Site-configured prose inside a tool remains eligible.
                if role != "key-fact" and not any(s in config.roles for s in hits) and el.name != "figcaption":
                    continue
            if el.find(["p", "dd", "figcaption"]):
                continue
        value = rendered_text(el)
        if not value or (role not in {"structured", "heading"} and not WORD.search(value)):
            continue
        line = next((int(node["data-plainlint-line"]) for node in [el, *el.parents]
                     if node.get("data-plainlint-line")), el.sourceline or 0)
        if role == "heading":
            while headings and headings[-1].tag >= el.name:
                headings.pop()
        block = Block(line, value, role, dom_path(el), tuple(headings),
                      tuple((rendered_text(a), a["href"]) for a in el.find_all("a", href=True)),
                      el.name, hits)
        blocks.append(block)
        if role == "heading":
            headings.append(block)
    return blocks


def read_blocks(body, suffix, config=None):
    suffix = suffix.lower()
    if suffix in {".htm", ".html"}:
        return html_blocks(body, config)
    if suffix == ".md":
        parser = MarkdownIt("commonmark", {"html": False}).enable("table")
        tokens = parser.parse(body)
        for token in tokens:
            if token.map and token.nesting == 1:
                token.attrSet("data-plainlint-line", str(token.map[0] + 1))
        return html_blocks(parser.renderer.render(tokens, parser.options, {}), config)
    if suffix == ".txt":
        blocks = []
        for match in re.finditer(r"[^\n].*(?:\n[^\n].*)*", body):
            text = match.group().strip()
            if text:
                line = body.count("\n", 0, match.start()) + 1
                blocks.append(Block(line, text, dom=f"text[{line}]"))
        return blocks
    raise ValueError("expected rendered HTML, Markdown or text")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError(f"redirect refused for {req.full_url}")


def documents(args):
    if args.command == "audit":
        for raw in args.inputs:
            path = Path(raw)
            paths = sorted(p for p in path.rglob("*") if p.is_file() and p.suffix.lower() in SUFFIXES) if path.is_dir() else [path]
            if not paths:
                raise ValueError(f"{path}: no supported files")
            for file in paths:
                identifier = str(file)
                if path.is_dir():
                    relative = file.relative_to(path).as_posix()
                    identifier = "/" + relative.removesuffix("index.html") if file.name == "index.html" else "/" + relative
                yield identifier, file.read_text(encoding="utf-8"), file.suffix
        return

    origin = urlsplit(args.inputs[0])
    try:
        local = ipaddress.ip_address(origin.hostname).is_loopback
    except ValueError:
        local = origin.hostname == "localhost"
    if not (origin.scheme in {"http", "https"} and origin.netloc and local
            and origin.username is None and origin.path in {"", "/"} and not origin.query and not origin.fragment):
        raise ValueError("crawl requires a loopback HTTP(S) origin")
    routes = json.loads(args.manifest.read_text())
    if not isinstance(routes, list) or not routes or any(not isinstance(route, str) for route in routes):
        raise ValueError("manifest must be a nonempty JSON array of paths")
    if len(set(routes)) != len(routes):
        raise ValueError("manifest contains duplicate routes")
    opener = build_opener(ProxyHandler({}), NoRedirect())
    for route in routes:
        parsed = urlsplit(route)
        decoded = unquote(parsed.path)
        if (not route.startswith("/") or decoded.startswith("//") or parsed.netloc or parsed.scheme
                or parsed.fragment or "\\" in decoded or any(c.isspace() or ord(c) < 32 for c in route)
                or any(segment in {".", ".."} for segment in decoded.split("/"))):
            raise ValueError(f"invalid manifest route {route!r}")
        with opener.open(f"{origin.scheme}://{origin.netloc}{route}", timeout=15) as result:
            if result.status != 200 or result.headers.get_content_type() != "text/html":
                raise ValueError(f"{route}: expected HTTP 200 and text/html")
            content = result.read(8 * 1024 * 1024 + 1)
            if len(content) > 8 * 1024 * 1024:
                raise ValueError(f"{route}: rendered document exceeds 8 MiB")
            yield route, content.decode(result.headers.get_content_charset() or "utf-8"), ".html"
