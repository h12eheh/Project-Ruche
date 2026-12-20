"""Web search and page fetching for the Researcher.

Search needs ONE free key in your environment: TAVILY_API_KEY or BRAVE_API_KEY.
Pages are fetched read-only, and private/local addresses are blocked so a
poisoned web page cannot point the agent at your own machine.
"""
import ipaddress
import json
import os
import socket
import urllib.parse
import urllib.request
from html.parser import HTMLParser

UA = "Mozilla/5.0 (compatible; Ruche/0.1)"


def _check_url(url):
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("only http(s) URLs are allowed")
    for info in socket.getaddrinfo(u.hostname, u.port or 443):
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError("private or local addresses are blocked")


class _NoPrivateRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "head"}

    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag in ("p", "div", "br", "li", "h1", "h2", "h3", "tr", "pre"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def _fetch_json(req):
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def register(api):
    def web_search(query, n=5):
        n = max(1, min(int(n), 8))
        tav, brave = os.environ.get("TAVILY_API_KEY"), os.environ.get("BRAVE_API_KEY")
        if tav:
            req = urllib.request.Request(
                "https://api.tavily.com/search",
                data=json.dumps({"query": query, "max_results": n}).encode(),
                headers={"Authorization": f"Bearer {tav}", "Content-Type": "application/json"})
            rows = [(r["title"], r["url"], r.get("content", "")) for r in _fetch_json(req).get("results", [])]
        elif brave:
            q = urllib.parse.urlencode({"q": query, "count": n})
            req = urllib.request.Request(
                f"https://api.search.brave.com/res/v1/web/search?{q}",
                headers={"X-Subscription-Token": brave, "Accept": "application/json"})
            rows = [(r["title"], r["url"], r.get("description", ""))
                    for r in _fetch_json(req).get("web", {}).get("results", [])]
        else:
            return "No search key set. Put TAVILY_API_KEY or BRAVE_API_KEY in the environment."
        return "\n\n".join(f"{t}\n{u}\n{s}" for t, u, s in rows) or "No results."

    def fetch_page(url):
        _check_url(url)
        opener = urllib.request.build_opener(_NoPrivateRedirect)
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with opener.open(req, timeout=30) as r:
            raw = r.read(400_000)
            charset = r.headers.get_content_charset() or "utf-8"
        html = raw.decode(charset, "replace")
        p = _Text()
        p.feed(html)
        text = "".join(p.parts)
        return "\n".join(line.strip() for line in text.splitlines() if line.strip())[:8000]

    api.tool("web_search", web_search, "read", "Search the web; returns titles, URLs and snippets.", "query, n=5")
    api.tool("fetch_page", fetch_page, "read", "Download a web page as plain text.", "url")
