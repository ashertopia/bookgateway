#!/usr/bin/env python3
"""Regenerate sitemap.xml from the files on disk.  No network. Idempotent.

Included: every page whose canonical URL is itself and that is indexable —
the home page, posts, category pages (all page numbers), genres.html,
privacy.html.
Left out: meta-refresh stubs, pages with a robots noindex tag (thin posts,
page-2+ of the main feed, one-card categories, 404.html) and duplicates whose
canonical points at another page.

<lastmod>: a post's date in reviews.json; for a listing, the newest date of
the posts it lists; for privacy.html its "Effective" date.

Usage: python3 tools/build_sitemap.py
"""
from __future__ import annotations

import re
from datetime import datetime

from bglib import (CANONICAL_RE, NOINDEX_RE, ROOT, SITE, all_pages, first_group, is_stub, load_json, read_text,
                   rel, write_if_changed)

POST_LINK_RE = re.compile(r'href="(?:\.\./)?posts/([^"]+)\.html"')


def main() -> None:
    dates = {r["slug"]: r["date"] for r in load_json("reviews.json")}
    newest = max(dates.values())
    entries, skipped = [], {"stub": 0, "noindex": 0, "canonical elsewhere": 0, "no canonical": 0}
    for path in all_pages():
        text = read_text(path)
        name = rel(path)
        if is_stub(text):
            skipped["stub"] += 1
            continue
        if NOINDEX_RE.search(text[:text.find("</head>")]):
            skipped["noindex"] += 1
            continue
        url = SITE + "/" if name == "index.html" else f"{SITE}/{name}"
        canonical = first_group(CANONICAL_RE.search(text))
        if not canonical:
            skipped["no canonical"] += 1
            continue
        if canonical != url:
            skipped["canonical elsewhere"] += 1
            continue
        if path.parent.name == "posts":
            lastmod = dates.get(path.stem)
        elif name == "privacy.html":
            m = re.search(r"Effective ([A-Z][a-z]+ \d{1,2}, \d{4})", text)
            lastmod = datetime.strptime(m.group(1), "%B %d, %Y").strftime("%Y-%m-%d") if m else None
        elif name == "genres.html":
            lastmod = newest
        else:
            listed = [dates[s] for s in POST_LINK_RE.findall(text) if s in dates]
            lastmod = max(listed) if listed else None
        entries.append((url, lastmod))
    # home page first, then by URL: stable and easy to read in a diff
    entries.sort(key=lambda e: (e[0] != SITE + "/", e[0]))
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for url, lastmod in entries:
        mod = f"<lastmod>{lastmod}</lastmod>" if lastmod else ""
        lines.append(f"  <url><loc>{url}</loc>{mod}</url>")
    lines.append("</urlset>")
    changed = write_if_changed(ROOT / "sitemap.xml", "\n".join(lines) + "\n")
    print(f"sitemap.xml: {len(entries)} URLs, {'written' if changed else 'unchanged'}")
    print("left out: " + ", ".join(f"{k} {v}" for k, v in skipped.items()))


if __name__ == "__main__":
    main()
