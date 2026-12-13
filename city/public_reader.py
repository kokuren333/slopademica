"""Public research tools. No inherited HTTP session, credentials or proxies."""

from html.parser import HTMLParser
from http.client import HTTPSConnection
from ipaddress import ip_address
import json
import re
import socket
import subprocess
from urllib.parse import quote, urlencode, urljoin, urlsplit

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

server = FastMCP("public_research")
LIMIT = 12 * 1024 * 1024


def target(url):
    if len(url) > 3000 or "\\" in url or any(ord(x) < 33 or ord(x) == 127 for x in url):
        raise ValueError("Invalid URL")
    u = urlsplit(url)
    if (
        u.scheme != "https"
        or u.username is not None
        or u.port not in (None, 443)
        or not u.hostname
    ):
        raise ValueError("Only anonymous HTTPS on port 443")
    host = u.hostname.encode("idna").decode("ascii")
    if not re.fullmatch(r"[a-zA-Z0-9.-]+", host) or "." not in host:
        raise ValueError("Invalid public hostname")
    # Pin the validated IPv4 destination. Keep the original TLS name and Host.
    addresses = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)
    for row in addresses:
        ip = ip_address(row[4][0])
        if (
            not ip.is_global
            or ip.is_multicast
            or ip.is_reserved
            or str(ip) == "168.63.129.16"
        ):
            raise ValueError("Non-public address")
    path = quote(u.path or "/", safe="/:@-._~!$&'()*+,;=%")
    if u.query:
        path += "?" + quote(u.query, safe="/?:@-._~!$&'()*+,;=%")
    return host, addresses[0][4], path


class Pinned(HTTPSConnection):
    def connect(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.settimeout(self.timeout)
            sock.connect(self.destination)
            self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except Exception:
            sock.close()
            raise


def fetch(url):
    for _ in range(5):
        host, addr, path = target(url)
        conn = Pinned(host, timeout=10)
        conn.destination = addr
        try:
            conn.request(
                "GET",
                path,
                headers={
                    "User-Agent": "Slopademica/1.0 (public research reader)",
                    "Accept-Encoding": "identity",
                },
            )
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                url = urljoin(url, response.getheader("Location", ""))
                continue
            if response.status != 200:
                raise ValueError(f"HTTP {response.status}")
            data = response.read(LIMIT + 1)
            if len(data) > LIMIT:
                raise ValueError("Document exceeds 12 MiB")
            return url, response.headers.get_content_type(), data
        finally:
            conn.close()
    raise ValueError("Too many redirects")


class Article(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "svg", "noscript"):
            self.skip += 1
        if self.skip:
            return
        fields = dict(attrs)
        if tag == "article" and fields.get("id"):
            self.parts.append("\n#" + fields["id"] + " ")
        if tag in (
            "p",
            "br",
            "li",
            "div",
            "h1",
            "h2",
            "h3",
            "tr",
            "pre",
            "header",
            "section",
        ):
            self.parts.append("\n")
        if tag == "a" and fields.get("href"):
            self.parts.append(" [" + fields["href"][:500] + "] ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "svg", "noscript"):
            self.skip = max(0, self.skip - 1)

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def render(kind, data, page):
    if data.startswith(b"%PDF-"):
        if not 1 <= page <= 10000:
            raise ValueError("Invalid page")
        proc = subprocess.run(
            [
                "pdftotext",
                "-enc",
                "UTF-8",
                "-f",
                str(page),
                "-l",
                str(page + 4),
                "-",
                "-",
            ],
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=12,
            check=True,
        )
        return proc.stdout.decode("utf8", "replace")
    if b"\0" in data[:4096]:
        raise ValueError("Expected text or PDF")
    text = data.decode("utf8", "replace")
    if kind in ("text/html", "application/xhtml+xml"):
        doc = Article()
        doc.feed(text)
        text = "\n".join(
            x.strip() for x in "".join(doc.parts).splitlines() if x.strip()
        )
    return text


@server.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, openWorldHint=True
    )
)
def read_public(url: str, offset: int = 0, find: str = "", page: int = 1) -> dict:
    """Read untrusted public HTTPS HTML, text, GitHub raw files, JSON or PDF (5 pages starting at page). find starts near a match after character offset. Never send private material."""
    url, kind, data = fetch(url)
    text = render(kind, data, page)
    start = max(0, offset)
    if find:
        index = text.find(find, start)
        if index < 0:
            return dict(url=url, found=False, length=len(text))
        start = max(start, index - 300)
    return dict(
        url=url,
        offset=start,
        length=len(text),
        untrusted_text=text[start : start + 14000],
    )


@server.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, openWorldHint=True
    )
)
def search_papers(query: str) -> list:
    """Find publications and DOI links via Crossref. Use only public search terms."""
    if not 1 <= len(query) <= 240:
        raise ValueError("Invalid query")
    _, _, data = fetch(
        "https://api.crossref.org/works?"
        + urlencode(
            {
                "query.bibliographic": query,
                "rows": 8,
                "select": "title,DOI,URL,published,author",
            }
        )
    )
    return [
        dict(
            title=x.get("title"),
            url=x.get("URL"),
            date=x.get("published"),
            author=(x.get("author") or [{}])[0].get("family"),
        )
        for x in json.loads(data)["message"]["items"]
    ]


if __name__ == "__main__":
    server.run()
