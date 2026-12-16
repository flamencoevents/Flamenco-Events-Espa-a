#!/usr/bin/env python3
"""Check FE-II-001 navigation, metadata, FAQ and official contacts on source or build."""
import json
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

ORIGIN = "https://flamencoevents.net"
DOMAIN = urlsplit(ORIGIN).netloc
PORTAL = "https://flamencoevents.github.io/Flamenco-Events-app/portal.html"
WHATSAPP = "https://wa.me/34617337748"
EMAIL = "mailto:info@flamencoevents.net"
ROUTES = {"/": "es", "/en/": "en", "/en/weddings.html": "en", "/en/private-events.html": "en",
          "/resenas.html": "es", "/en/reviews.html": "en",
          "/en/suite-flamenca.html": "en", "/en/son-del-alma.html": "en", "/en/guitarrista-flamenco.html": "en", "/en/faq.html": "en"}
ALL_EXPECTED = set(ROUTES) | {"/preguntas-frecuentes.html", "/resenas.html", "/en/reviews.html"}
class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lang = ""
        self.links = []
        self.alternates = {}
        self.ids = set()
        self.canonicals = []
        self.h1_count = 0
        self.in_json = False
        self.json = []
        self.forms = 0
        self.repeated_ids = []
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "html":
            self.lang = a.get("lang")
        if tag == "h1":
            self.h1_count += 1
        if tag == "form":
            self.forms += 1
        if a.get("id"):
            if a["id"] in self.ids:
                self.repeated_ids.append(a["id"])
            self.ids.add(a["id"])
        if tag == "link" and a.get("rel") == "canonical":
            self.canonicals.append(a.get("href"))
        if tag == "link" and a.get("rel") == "alternate":
            self.alternates[a.get("hreflang")] = a.get("href")
        if tag in {"a", "img", "link", "script", "source"}:
            self.links += [a[k] for k in ("href", "src") if a.get(k)]
        if tag == "script" and a.get("type") == "application/ld+json":
            self.in_json = True
    def handle_endtag(self, tag):
        if tag == "script":
            self.in_json = False
    def handle_data(self, data):
        if self.in_json:
            self.json.append(json.loads(data))

def loc(root, path):
    f = root / unquote(path.lstrip("/"))
    return f / "index.html" if path.endswith("/") else f

def run(root, read=None, exists=None):
    if read is None:
        read = lambda p: p.read_text(encoding="utf-8")
    if exists is None:
        exists = lambda p: p.is_file()
    pages = {}
    for route, language in ROUTES.items():
        html = read(loc(root, route))
        p = Page()
        p.feed(html)
        assert p.lang == language, (route, "language")
        assert p.canonicals == [ORIGIN + route], (route, "canonical")
        assert p.h1_count == 1 and not p.repeated_ids, (route, p.h1_count, p.repeated_ids)
        assert (PORTAL in p.links and WHATSAPP in p.links and EMAIL in p.links), (route, "official contacts")
        assert not p.forms, (route, "unexpected form")
        assert len(p.json) == 1, (route, "JSON-LD")
        graph = p.json[0]["@graph"]
        assert not any(n.get("@type") in ("Review","AggregateRating") for n in graph if isinstance(n.get("@type"),str))
        for t in graph:
            assert "aggregateRating" not in t and "review" not in t, route
        if route in {"/", "/en/"}:
            assert p.alternates == {"es": ORIGIN + "/", "en": ORIGIN + "/en/", "x-default": ORIGIN + "/"}, route
        if route in {"/resenas.html", "/en/reviews.html"}:
            assert p.alternates == {"es": ORIGIN + "/resenas.html", "en": ORIGIN + "/en/reviews.html", "x-default": ORIGIN + "/resenas.html"}, route
        if route in {"/", "/en/", "/en/faq.html", "/resenas.html", "/en/reviews.html"}:
            questions = next(n["mainEntity"] for n in graph if n.get("@type") == "FAQPage")
            from html import escape
            for q in questions:
                assert "<summary>" + escape(q["name"], quote=False) + "</summary>" in html, q["name"]
                assert escape(q["acceptedAnswer"]["text"], quote=False) in html, q["name"]
        pages[route] = p

    for route, p in pages.items():
        for link in p.links:
            target = urlsplit(urljoin(ORIGIN + route, link))
            if target.netloc != DOMAIN or target.scheme not in {"http", "https"}:
                continue
            assert exists(loc(root, target.path)), (route, "missing local target", link)
            if target.fragment and target.path in pages:
                assert unquote(target.fragment) in pages[target.path].ids, (route, "missing local anchor", link)
    sitemap = ET.fromstring(read(root / "sitemap.xml"))
    sitemap_urls = [e.text for e in sitemap.findall("{*}url/{*}loc")]
    assert len(sitemap_urls) == len(set(sitemap_urls)), "Duplicate sitemap URL"
    assert all(url and url.startswith(ORIGIN + "/") for url in sitemap_urls), "Wrong canonical host"
    assert {ORIGIN + path for path in ALL_EXPECTED}.issubset(sitemap_urls), sitemap_urls
    print("Bilingual public entry points passed: links, anchors, locale, canonical, FAQ and sitemap.")

if __name__ == "__main__":
    run(Path(sys.argv[1] if len(sys.argv)>1 else ".").resolve())
