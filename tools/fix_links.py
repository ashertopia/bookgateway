#!/usr/bin/env python3
"""Repair links left over from the WordPress migration.  No network. Idempotent.

Per page, only the matched tags change:

  1. Category pagination: inside <div class="pagination"> on category/*.html,
     hrefs that start with "category/" lose that prefix (they resolved to
     /category/category/...).
  2. Dead links to the old site, <a href="http://bookgateway.com/...">:
       - /wp-content/... (old uploads, gone): the <a> wrapper is removed and
         whatever was inside it is kept (most are empty);
       - old permalinks (/2011/04/eternity-falls/, /stay-on-the-wing-by-x/):
         href rewritten to /posts/<slug>.html when exactly one post matches
         (same slug, or slug followed by "-by-..."); otherwise the wrapper is
         removed and the link text kept.
  3. In-body Amazon links (amazon.com/gp/product/..., /dp/...) with no rel
     attribute get rel="sponsored nofollow noopener". If such a link has no
     tag= parameter the site tag is added; a different tag is left alone and
     reported.
  4. <img src="http://..."> (blocked as mixed content on an https page):
     upgraded to https for hosts known to serve https; others are listed.
  5. One-off broken hrefs listed in EXACT (a link typed without its scheme).

Usage: python3 tools/fix_links.py
"""
from __future__ import annotations

import re
from collections import Counter

from bglib import ROOT, TAG, all_pages, read_text, rel, write_if_changed

OLD_SITE_A = re.compile(
    r'<a\b[^>]*\bhref="(https?://(?:www\.)?bookgateway\.com(/[^"]*)?)"[^>]*>(.*?)</a>', re.S | re.I)
AMAZON_A = re.compile(r'<a\b[^>]*\bhref="(https?://(?:www\.)?amazon\.com/[^"]*)"[^>]*>', re.I)
HTTP_IMG = re.compile(r'(<img\b[^>]*\bsrc=")http://([^/"]+)', re.I)
PAGINATION = re.compile(r'<div class="pagination">.*?</div>', re.S)
HTTPS_OK = re.compile(
    r'(^|\.)(bp\.blogspot\.com|blogspot\.com|ytimg\.com|wp\.com|googleusercontent\.com|'
    r'images-amazon\.com|images\.amazon\.com|media-amazon\.com|s3\.amazonaws\.com)$', re.I)
# (file, wrong href, right href)
EXACT = [
    # typed as a bare host, so it resolved to /posts/BookGateway.com/About; the About page now lives in privacy.html
    ("posts/support-a-child.html", 'href="BookGateway.com/About"', 'href="/privacy.html"'),
]
LIVE_PATH = re.compile(r"^/(?:$|index\.html$|posts/|category/|page-\d+\.html$|privacy\.html$|genres\.html$)")


def main() -> None:
    slugs = sorted(p.stem for p in (ROOT / "posts").glob("*.html"))
    slug_set = set(slugs)

    def match_post(path: str) -> str | None:
        """Old permalink path -> the one post slug it can only mean, else None."""
        old = path.strip("/").split("/")[-1].lower()
        if not old:
            return None
        if old in slug_set:
            return old
        hits = [s for s in slugs if s.startswith(old + "-by-")]
        return hits[0] if len(hits) == 1 else None

    n = Counter()
    left_imgs = Counter()
    other_tag = []
    files = 0
    for path in all_pages():
        text = read_text(path)
        new = text

        if path.parent.name == "category":
            def fix_pag(m):
                fixed = m.group(0).replace('href="category/', 'href="')
                n["pagination hrefs fixed"] += m.group(0).count('href="category/')
                return fixed
            new = PAGINATION.sub(fix_pag, new)

        def fix_old(m):
            whole, url_path, inner = m.group(0), m.group(2) or "/", m.group(3)
            if LIVE_PATH.match(url_path):
                return whole  # a real page of the current site
            if url_path.startswith("/wp-content/"):
                n["wp-content wrappers removed (empty)" if not inner.strip()
                  else "wp-content wrappers removed (content kept)"] += 1
                return inner
            slug = match_post(url_path)
            kind = "old permalinks" if re.match(r"^/\d{4}/\d{2}/", url_path) else "other old paths"
            if slug:
                n[f"{kind} rewritten to /posts/"] += 1
                return whole.replace(m.group(1), f"/posts/{slug}.html", 1)
            n[f"{kind} unwrapped (no single matching post)"] += 1
            return inner
        new = OLD_SITE_A.sub(fix_old, new)

        def fix_amazon(m):
            tag, href = m.group(0), m.group(1)
            if re.search(r"\brel=", tag):
                return tag
            n["amazon links given rel"] += 1
            if "tag=" not in href:
                sep = "&amp;" if "?" in href else "?"
                tag = tag.replace(href, f"{href}{sep}tag={TAG}", 1)
                n["amazon links given the site tag"] += 1
            elif f"tag={TAG}" not in href:
                other_tag.append((rel(path), href))
            return tag[:-1] + ' rel="sponsored nofollow noopener">'
        new = AMAZON_A.sub(fix_amazon, new)

        def fix_img(m):
            if HTTPS_OK.search(m.group(2)):
                n["http images upgraded to https"] += 1
                return f"{m.group(1)}https://{m.group(2)}"
            left_imgs[m.group(2)] += 1
            return m.group(0)
        new = HTTP_IMG.sub(fix_img, new)

        for name, wrong, right in EXACT:
            if rel(path) == name and wrong in new:
                n["one-off broken hrefs fixed"] += new.count(wrong)
                new = new.replace(wrong, right)

        files += write_if_changed(path, new, text)

    for key in sorted(n):
        print(f"{key}: {n[key]}")
    print(f"http images left alone (host not known to serve https): {sum(left_imgs.values())} "
          f"{dict(left_imgs.most_common())}")
    print(f"amazon links with a different tag (left alone): {other_tag}")
    print(f"files written: {files}")


if __name__ == "__main__":
    main()
