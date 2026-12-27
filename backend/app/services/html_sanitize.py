"""HTML sanitizer — stdlib HTMLParser allowlist (no new dependency).

App About/Terms/Privacy HTML khud serve karta hai, isliye save-time sanitize:
- <script>/<style>/<iframe>... = tag + uska CONTENT dono drop
- saare on* event attributes + bina allow ke attributes drop
- <a href> sirf http/https/mailto (javascript:/data: drop)
- allowlisted tags rebuild; text hamesha escaped (autoescape ke baat)
- unknown tags drop (children text rehte hain), stray endtags ignore
"""
from html import escape
from html.parser import HTMLParser

ALLOWED_TAGS = {
    "p", "br", "b", "strong", "i", "em", "u", "s", "strike",
    "ul", "ol", "li",
    "h1", "h2", "h3", "h4", "h5",
    "a", "span", "div", "blockquote", "hr", "sub", "sup", "small", "font",
}
# Inka tag+content dono jate hain (content bhi attacker ka script hai)
DROP_CONTENT_TAGS = {"script", "style", "noscript", "template", "iframe",
                     "object", "embed", "svg", "math", "form"}
VOID_TAGS = {"br", "hr"}
ALLOWED_ATTRS = {
    "a": {"href", "title"},
    "font": {"size"},
    "*": {"class"},           # sirf apni CSS classes — existing rules select hoti hain
}
SAFE_HREF_PREFIXES = ("http://", "https://", "mailto:")


class _Sanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._out: list[str] = []
        self._stack: list[str] = []          # kholi hui allowed tags
        self._drop_depth = 0                 # >0 = DROP_CONTENT ke andar hoon

    # ------------------------------------------------------------- helpers
    def _emit_attr(self, tag: str, attrs: list[tuple[str, str | None]]) -> str:
        allowed = ALLOWED_ATTRS.get(tag, set()) | ALLOWED_ATTRS["*"]
        parts: list[str] = []
        for name, value in attrs:
            name = name.lower()
            if name not in allowed:
                continue
            value = value or ""
            if name == "href":
                low = value.strip().lower()
                if not low.startswith(SAFE_HREF_PREFIXES):
                    continue
            if name == "size" and (
                tag != "font" or value not in {"1", "2", "3", "4", "5", "6", "7"}
            ):
                continue
            parts.append(f'{name}="{escape(value, quote=True)}"')
        return (" " + " ".join(parts)) if parts else ""

    def _open(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._drop_depth:
            if tag in DROP_CONTENT_TAGS:
                self._drop_depth += 1
            return
        if tag in DROP_CONTENT_TAGS:
            self._drop_depth = 1
            return
        if tag not in ALLOWED_TAGS:
            return                                # unknown tag: drop, children keep
        if tag in VOID_TAGS:
            self._out.append(f"<{tag}{self._emit_attr(tag, attrs)}>")
            return
        self._out.append(f"<{tag}{self._emit_attr(tag, attrs)}>")
        self._stack.append(tag)

    def _close(self, tag: str) -> None:
        if self._drop_depth:
            if tag in DROP_CONTENT_TAGS:
                self._drop_depth -= 1
            return
        if tag in VOID_TAGS or tag in DROP_CONTENT_TAGS:
            return
        if tag in self._stack:
            # misnesting theek karo: andar ke tags close karte jao
            while self._stack:
                open_tag = self._stack.pop()
                self._out.append(f"</{open_tag}>")
                if open_tag == tag:
                    break

    # ------------------------------------------------------------- parser
    def handle_starttag(self, tag: str, attrs) -> None:
        self._open(tag.lower(), attrs)

    def handle_startendtag(self, tag: str, attrs) -> None:
        tag = tag.lower()
        if self._drop_depth:
            return
        if tag in DROP_CONTENT_TAGS or tag not in ALLOWED_TAGS:
            return
        self._out.append(f"<{tag}{self._emit_attr(tag, attrs)}>")

    def handle_endtag(self, tag: str) -> None:
        self._close(tag.lower())

    def handle_data(self, data: str) -> None:
        if self._drop_depth:
            return
        self._out.append(escape(data))

    def result(self) -> str:
        while self._stack:
            self._out.append(f"</{self._stack.pop()}>")
        return "".join(self._out)


def sanitize_html(raw: str | None) -> str:
    """Untrusted HTML -> safe HTML string (empty input = empty output)."""
    if not raw:
        return ""
    parser = _Sanitizer()
    parser.feed(raw)
    parser.close()
    return parser.result().strip()
