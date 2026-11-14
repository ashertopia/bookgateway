#!/usr/bin/env python3
"""Offline site checker. Exits 1 when anything is wrong.  No network. Read-only.

Checks
  links       every relative or root-absolute href/src on every page points at
              a file in the repo
  pagination  each listing series is page 1..N with no gaps, says "Page n of
              N" correctly and its Prev/Next links go to the neighbours
  categories  every review in reviews.json has a post page and is listed on
              at least one category page; "N posts" headers match the cards
  sitemap     every URL has a file; no redirect stub, noindex page or
              non-canonical page is listed; no indexable page is missing
  head        every post has a canonical, a meta description and og:title
  json-ld     every application/ld+json block parses
  covers      local cover files exist; the covers.json version stamp in the
              pages matches the file (run tools/stamp_version.py if not)

Usage: python3 tools/check_site.py [-v]     (-v lists every problem, not just the first 15 per check)
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import defaultdict
from html.parser import HTMLParser
from urllib.parse import unquote

from bglib import (CANONICAL_RE, DESCRIPTION_RE, NOINDEX_RE, ROOT, SITE, all_pages, first_group, is_stub,
                   load_json, read_text, rel)

CARD_RE = re.compile(r'<div class="review-card[^"]*"><h2><a href="(?:\.\./)?posts/([^"]+)\.html"')
PAG_RE = re.compile(r'<div class="pagination">(.*?)</div>', re.S)
JSONLD_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
EXTERNAL_RE = re.compile(r"^(?:[a-z][a-z0-9+.-]*:|//|#)", re.I)


class Links(HTMLParser):
    """Collects href/src values (script and style contents are skipped by the parser)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.urls = []

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in ("href", "src") and value:
                self.urls.append(value.strip())

    handle_startendtag = handle_starttag


def resolve(page, url):
    """Path in the repo that a site-internal URL points at, or None for external URLs."""
    if not url or EXTERNAL_RE.match(url):
        return None
    path = unquote(url.split("#", 1)[0].split("?", 1)[0])
    if not path:
        return None
    target = ROOT / path.lstrip("/") if path.startswith("/") else page.parent / path
    if path.endswith("/"):
        target = target / "index.html"
    return target


def main() -> int:
    verbose = "-v" in sys.argv
    problems = defaultdict(list)
    counts = {}
    pages = all_pages()
    texts = {p: read_text(p) for p in pages}
    live = {p: t for p, t in texts.items() if not is_stub(t)}
    reviews = load_json("reviews.json")
    covers = load_json("covers.json")

    # ---- links -----------------------------------------------------------------
    n_links = 0
    for page, text in texts.items():
        parser = Links()
        parser.feed(text)
        for url in parser.urls:
            target = resolve(page, url)
            if target is None:
                continue
            n_links += 1
            if not target.exists():
                problems["links"].append(f"{rel(page)}: {url}")
        m = re.search(r'http-equiv="refresh" content="0; url=([^"]+)"', text[:600])
        if m:
            target = resolve(page, m.group(1))
            if target is not None and not target.exists():
                problems["links"].append(f"{rel(page)}: refresh to {m.group(1)}")
    counts["internal links checked"] = n_links

    # ---- pagination --------------------------------------------------------------
    series = defaultdict(dict)
    for page in pages:
        if page.parent.name == "posts":
            continue
        m = re.match(r"^(?:(.+)-)?page-(\d+)$", page.stem)
        if m:
            base, num = (m.group(1) or "index"), int(m.group(2))
        else:
            base, num = page.stem, 1
        if page.parent == ROOT and base != "index":
            continue  # privacy.html, genres.html, 404.html ...
        series[(page.parent.name, base)][num] = page
    n_series = 0
    cards_in = {}
    for (folder, base), nums in sorted(series.items()):
        n_series += 1
        key = f"{folder}/{base}" if folder == "category" else base
        ordered = sorted(nums)
        if ordered != list(range(1, len(ordered) + 1)):
            problems["pagination"].append(f"{key}: page numbers {ordered} have a gap")
            continue
        live_nums = [n for n in ordered if nums[n] in live]
        if live_nums != list(range(1, len(live_nums) + 1)):
            problems["pagination"].append(f"{key}: a redirect stub sits between live pages")
            continue
        total = len(live_nums)
        slugs = []

        def name(n):
            if n == 1:
                return f"{base}.html"
            return f"page-{n}.html" if base == "index" else f"{base}-page-{n}.html"
        for n in live_nums:
            text = live[nums[n]]
            slugs += CARD_RE.findall(text)
            m = PAG_RE.search(text)
            if not m:
                problems["pagination"].append(f"{rel(nums[n])}: no pagination block")
                continue
            block = m.group(1)
            if f"Page {n} of {total}<" not in block:
                problems["pagination"].append(f"{rel(nums[n])}: does not say 'Page {n} of {total}'")
            want = ([name(n - 1)] if n > 1 else []) + ([name(n + 1)] if n < total else [])
            got = re.findall(r'href="([^"]*)"', block)
            if got != want:
                problems["pagination"].append(f"{rel(nums[n])}: links {got}, expected {want}")
        cards_in[key] = slugs
        if folder == "category":
            m = re.search(r'<div class="cat-header"><h1>.*?</h1><p>(\d+) posts?</p>', live[nums[1]])
            if not m or int(m.group(1)) != len(slugs):
                problems["categories"].append(
                    f"{key}: header says {m.group(1) if m else '?'} posts, pages hold {len(slugs)} cards")
            if len(slugs) != len(set(slugs)):
                problems["categories"].append(f"{key}: a review is listed twice")
    counts["listing series checked"] = n_series

    # ---- categories -----------------------------------------------------------------
    on_category = set()
    for key, slugs in cards_in.items():
        if key.startswith("category/"):
            on_category.update(slugs)
    post_files = {p.stem for p in pages if p.parent.name == "posts"}
    for row in reviews:
        slug = row["slug"]
        if slug not in post_files:
            problems["categories"].append(f"{slug}: in reviews.json but posts/{slug}.html is missing")
        elif slug not in on_category:
            problems["categories"].append(f"{slug}: not listed on any category page")
    for slug in sorted(post_files - {r["slug"] for r in reviews}):
        problems["categories"].append(f"posts/{slug}.html has no row in reviews.json")
    for slug in sorted(on_category - post_files):
        problems["categories"].append(f"a category card points at missing post {slug}")
    counts["reviews in reviews.json"] = len(reviews)
    counts["reviews listed on a category page"] = len(on_category & post_files)

    # ---- sitemap ------------------------------------------------------------------------
    sitemap = read_text(ROOT / "sitemap.xml")
    locs = re.findall(r"<loc>([^<]+)</loc>", sitemap)
    listed = set()
    for loc in locs:
        if not loc.startswith(SITE + "/"):
            problems["sitemap"].append(f"{loc}: not on {SITE}")
            continue
        path = ROOT / (loc[len(SITE) + 1:] or "index.html")
        listed.add(path)
        if path not in texts:
            problems["sitemap"].append(f"{loc}: no such file")
        elif path not in live:
            problems["sitemap"].append(f"{loc}: is a redirect stub")
        elif NOINDEX_RE.search(texts[path]):
            problems["sitemap"].append(f"{loc}: page is noindex")
    for page, text in live.items():
        url = SITE + "/" if rel(page) == "index.html" else f"{SITE}/{rel(page)}"
        indexable = not NOINDEX_RE.search(text) and first_group(CANONICAL_RE.search(text)) == url
        if indexable and page not in listed:
            problems["sitemap"].append(f"{rel(page)}: indexable but not in sitemap.xml")
    counts["sitemap URLs"] = len(locs)

    # ---- head tags on posts ----------------------------------------------------------------
    n_posts = 0
    for page, text in live.items():
        if page.parent.name != "posts":
            continue
        n_posts += 1
        head = text[:text.find("</head>")]
        if not first_group(CANONICAL_RE.search(head)):
            problems["head"].append(f"{rel(page)}: no canonical")
        if not first_group(DESCRIPTION_RE.search(head)):
            problems["head"].append(f"{rel(page)}: no meta description")
        if 'property="og:title"' not in head:
            problems["head"].append(f"{rel(page)}: no og:title")
    counts["posts checked for canonical/description/og:title"] = n_posts

    # ---- JSON-LD ----------------------------------------------------------------------------
    n_ld = 0
    for page, text in texts.items():
        for block in JSONLD_RE.findall(text):
            n_ld += 1
            try:
                data = json.loads(block)
                if "@type" not in data:
                    problems["json-ld"].append(f"{rel(page)}: block has no @type")
            except ValueError as exc:
                problems["json-ld"].append(f"{rel(page)}: {exc}")
    counts["JSON-LD blocks parsed"] = n_ld

    # ---- covers ---------------------------------------------------------------------------------
    for slug, entry in covers.items():
        cover = (entry or {}).get("cover") or ""
        if cover.startswith("/") and not (ROOT / cover.lstrip("/")).exists():
            problems["covers"].append(f"{slug}: {cover} does not exist")
    version = hashlib.sha1((ROOT / "covers.json").read_bytes()).hexdigest()[:10]
    stale = [rel(p) for p, t in live.items() if "/covers.json?v=" in t and f"/covers.json?v={version}'" not in t]
    if stale:
        problems["covers"].append(
            f"{len(stale)} pages carry an old covers.json version stamp (run tools/stamp_version.py), e.g. {stale[0]}")
    counts["covers.json entries"] = len(covers)

    # ---- report ---------------------------------------------------------------------------------
    print(f"pages: {len(pages)} ({len(live)} live, {len(pages) - len(live)} redirect stubs)")
    for key, value in counts.items():
        print(f"{key}: {value}")
    total = 0
    for check in ("links", "pagination", "categories", "sitemap", "head", "json-ld", "covers"):
        found = problems.get(check, [])
        total += len(found)
        print(f"[{'FAIL' if found else ' ok '}] {check}: {len(found)} problem(s)")
        for line in found if verbose else found[:15]:
            print(f"       {line}")
        if len(found) > 15 and not verbose:
            print(f"       ... {len(found) - 15} more (use -v)")
    print("RESULT: " + ("PASS" if not total else f"FAIL ({total} problems)"))
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
