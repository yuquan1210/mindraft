"""Fetch and extract a bounded excerpt from an explicitly selected public page."""

import http.client
import ipaddress
import re
import socket
import ssl
from contextlib import closing
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit


MAX_RESPONSE_BYTES = 2_000_000
MAX_ARTICLE_CHARS = 14_000
MIN_ARTICLE_CHARS = 120
MAX_REDIRECTS = 4
REQUEST_TIMEOUT = 8


class ArticleFetchError(ValueError):
    pass


def parse_article_url(url):
    if not url or len(url) > 2048 or re.search(r'[\s\x00-\x1f\x7f<>"\\]', url):
        raise ArticleFetchError("网页链接格式无效")
    try:
        parsed = urlsplit(url)
        port = {"http": 80, "https": 443}.get(parsed.scheme)
        if (port is None or not parsed.hostname or parsed.username is not None
                or "%" in parsed.hostname or parsed.port not in (None, port)):
            raise ValueError
        host = parsed.hostname.encode("idna").decode("ascii")
    except ValueError as exc:
        raise ArticleFetchError("请指定使用默认端口且不含登录凭证的 HTTP 或 HTTPS 链接") from exc
    return parsed, host, port


def _public_addresses(host, port):
    addresses = list(dict.fromkeys(info[4][0] for info in socket.getaddrinfo(
        host, port, type=socket.SOCK_STREAM
    )))
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global or ip.is_multicast or ip.is_reserved or getattr(ip, "is_site_local", False):
            raise ArticleFetchError("只支持公开网页，链接解析到了非公开地址")
    return addresses


def _connect(host, port, secure):
    addresses = _public_addresses(host, port)
    context = ssl.create_default_context() if secure else None
    for address in addresses:
        try:
            # Connect to the validated address and use the original hostname for TLS.
            sock = socket.create_connection((address, port), timeout=REQUEST_TIMEOUT)
            if context is not None:
                try:
                    sock = context.wrap_socket(sock, server_hostname=host)
                except OSError:
                    sock.close()
                    raise
            return sock
        except OSError:
            continue
    raise ArticleFetchError("无法连接网页")


def _request_page(url):
    parsed, host, port = parse_article_url(url)
    target = quote(parsed.path or "/", safe="/%:@!$&'()*+,;=-._~")
    if parsed.query:
        target += "?" + quote(parsed.query, safe="/%?:@!$&'()*+,;=-._~")
    with closing(http.client.HTTPConnection(host, port, timeout=REQUEST_TIMEOUT)) as connection:
        connection.sock = _connect(host, port, parsed.scheme == "https")
        connection.request("GET", target, headers={"User-Agent": "Mindraft/1.0", "Accept": "text/html,text/plain"})
        with connection.getresponse() as response:
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location:
                    raise ArticleFetchError("网页重定向缺少目标")
                return urljoin(url, location), None, None
            if response.status != 200:
                raise ArticleFetchError(f"无法获取网页（HTTP {response.status}）")
            content_type = response.headers.get_content_type() if response.getheader("Content-Type") else None
            if content_type not in ("text/html", "application/xhtml+xml", "text/plain"):
                raise ArticleFetchError("目前只支持 HTML 或纯文本网页")
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise ArticleFetchError("网页超出抓取大小限制")
            try:
                page = raw.decode(response.headers.get_content_charset() or "utf-8", errors="replace")
            except LookupError:
                page = raw.decode("utf-8", errors="replace")
            return None, content_type, page


class _ArticleParser(HTMLParser):
    _ignored_tags = {"script", "style", "nav", "footer", "noscript", "template", "svg", "aside"}
    _block_tags = {"article", "main", "div", "p", "br", "li", "h1", "h2", "h3", "h4", "blockquote", "pre", "tr"}

    def __init__(self):
        super().__init__()
        self.title = []
        self.body = []
        self.main = []
        self.article = []
        self._ignored = []
        self._scope = {"head": 0, "title": 0, "main": 0, "article": 0}

    def handle_starttag(self, tag, attrs):
        if tag in self._ignored_tags:
            self._ignored.append(tag)
        elif not self._ignored:
            if tag in self._scope:
                self._scope[tag] += 1
            if tag in self._block_tags:
                self.handle_data("\n")

    def handle_endtag(self, tag):
        if self._ignored:
            if tag == self._ignored[-1]:
                self._ignored.pop()
        else:
            if tag in self._block_tags:
                self.handle_data("\n")
            if tag in self._scope and self._scope[tag]:
                self._scope[tag] -= 1

    def handle_data(self, data):
        if self._ignored:
            return
        if self._scope["title"]:
            self.title.append(data)
        elif not self._scope["head"]:
            self.body.append(data)
            if self._scope["main"]:
                self.main.append(data)
            if self._scope["article"]:
                self.article.append(data)


def _clean_text(text):
    return "\n".join(line for raw in text.splitlines() if (line := " ".join(raw.split())))


def fetch_article(url):
    for _ in range(MAX_REDIRECTS + 1):
        try:
            redirect, content_type, page = _request_page(url)
        except (OSError, http.client.HTTPException) as exc:
            raise ArticleFetchError("网页请求失败或超时") from exc
        if redirect is None:
            break
        url = redirect
    else:
        raise ArticleFetchError("网页重定向次数过多")

    title = urlsplit(url).hostname
    if content_type == "text/plain":
        candidates = [page]
    else:
        parser = _ArticleParser()
        parser.feed(page)
        parser.close()
        title = " ".join("".join(parser.title).split()) or title
        candidates = map("".join, (parser.article, parser.main, parser.body))
    for candidate in candidates:
        text = _clean_text(candidate)
        if len(text) >= MIN_ARTICLE_CHARS:
            return {"title": title[:150], "text": text[:MAX_ARTICLE_CHARS]}
    raise ArticleFetchError("网页中没有足够的可读正文")
