#!/usr/bin/env python3
"""Build genres.html (index of all categories) and 404.html.  No network. Idempotent.

Both pages reuse the header, nav and footer of index.html exactly as they
are, so they follow the site's look. The <head> is finished by
tools/patch_head.py's patch_page() (consent default, Open Graph tags), which
makes the output the same no matter which of the two tools ran last.

genres.html  every category that shows at least one review, with the count
             its own page shows, grouped as Genres / More / Reviewers.
404.html     served by Vercel for unknown URLs at any depth, so every link
             and the stylesheet are root-absolute. noindex.

Run after tools/rebuild_categories.py (it sets the counts this page reads).

Usage: python3 tools/build_pages.py
"""
from __future__ import annotations

import re
from collections import Counter

from bglib import ROOT, SITE, cat_slug, esc, is_stub, load_json, read_text, region_re, write_if_changed
from patch_head import ADSENSE_LOADER_RE, REVIEWER_CATS, make_context, patch_page

MORE = {"Asher Boys", "Video Games", "Board Games", "Movie", "Movies & Entertainment", "Tech", "Family Fun",
        "Giveaway", "Interviews", "Featured", "Preview", "Uncategorized", "Reviewers",
        "Fantasy, Fiction, Scott Asher"}
COUNT_RE = re.compile(r'<div class="cat-header"><h1>(.*?)</h1><p>(\d+) posts?</p>')
NAV_GENRES = ["Romance & Chick Lit", "Thriller & Suspense", "Fantasy", "LitRPG", "Historical Fiction",
              "Science Fiction", "Christian Living"]


def chrome():
    """(head lines, header+nav, footer) taken from index.html."""
    text = read_text(ROOT / "index.html")
    for name in ("consent", "seo"):
        text = region_re(name).sub("", text).replace("\n\n", "\n")
    head = text[:text.index("</head>")]
    # Navigation-only pages carry no ad units, so they do not load AdSense at all.
    head = ADSENSE_LOADER_RE.sub("", head, count=1)
    top = text[text.index("<body>"):text.index("</nav>") + len("</nav>")].replace(' aria-current="page"', "")
    footer = re.search(r"<footer>.*?</footer>", text, re.S).group(0)
    return head, top, footer


def with_head(head: str, title: str, description: str, canonical: str | None) -> str:
    head = re.sub(r"<title>.*?</title>", f"<title>{title}</title>", head, count=1)
    head = re.sub(r'(<meta name="description" content=")[^"]*', lambda m: m.group(1) + description, head, count=1)
    if canonical:
        return re.sub(r'(<link rel="canonical" href=")[^"]*', lambda m: m.group(1) + canonical, head, count=1)
    return re.sub(r'<link rel="canonical"[^>]*>\n', "", head, count=1)


def category_counts() -> list[tuple[str, str, int]]:
    """(name, slug, cards shown) for every live category page, read from the page itself."""
    names = {cat_slug(c): c for r in load_json("reviews.json") for c in r["categories"]}
    out = []
    for path in sorted((ROOT / "category").glob("*.html")):
        if "-page-" in path.stem:
            continue
        text = read_text(path)
        m = None if is_stub(text) else COUNT_RE.search(text)
        if m and int(m.group(2)) > 0:
            out.append((names.get(path.stem, "Other: Games, Movies & Giveaways"), path.stem, int(m.group(2))))
    return out


def genres_page(head: str, top: str, footer: str) -> str:
    cats = category_counts()
    groups = {"Genres": [], "More": [], "Reviewers": []}
    for name, slug, count in cats:
        key = "Reviewers" if name in REVIEWER_CATS else "More" if (name in MORE or slug == "other") else "Genres"
        groups[key].append((name, slug, count))
    groups["Genres"].sort(key=lambda t: (-t[2], t[0]))
    boxes = ""
    for title, items in groups.items():
        rows = "".join(f'<li><a href="category/{slug}.html">{esc(name)}<span class="cat-count">{count}</span></a></li>'
                       for name, slug, count in items)
        boxes += f'<div class="sidebar-box"><h2>{title}</h2><ul>{rows}</ul></div>\n'
    total = len(load_json("reviews.json"))
    body = (f'<div class="page-full">\n<div class="cat-header"><h1>All genres</h1>'
            f'<p>{total} reviews and posts in {len(cats)} categories</p></div>\n'
            f'<div class="genre-index">\n{boxes}</div>\n</div>')
    head = with_head(head, "All Genres - BookGateway",
                     "Every genre and category of book review on BookGateway, with the number of reviews in each.",
                     f"{SITE}/genres.html")
    return f"{head}</head>\n{top}\n{body}\n{footer}\n</body>\n</html>\n"


def notfound_page(head: str, top: str, footer: str) -> str:
    pills = "".join(f'<a href="/category/{cat_slug(g)}.html">{esc(g)}</a>' for g in NAV_GENRES)
    pills += '<a href="/genres.html">All genres</a>'
    body = ('<div class="page-full notfound">\n<div class="cat-header"><h1>Page not found</h1>'
            "<p>That page isn't here. It may have moved when the site was rebuilt.</p></div>\n"
            '<p><a href="/index.html">Go to the latest reviews</a>, or pick a genre:</p>\n'
            f'<div class="genre-pills">{pills}</div>\n</div>')
    head = with_head(head, "Page not found - BookGateway", "This page could not be found on BookGateway.", None)
    page = f"{head}</head>\n{top}\n{body}\n{footer}\n</body>\n</html>\n"
    # 404.html is served at any URL depth: make every site link root-absolute.
    return re.sub(r'(href|src)="(?!/|https?:|#|mailto:)', r'\1="/', page)


def main() -> None:
    head, top, footer = chrome()
    ctx = make_context()
    for name, build in (("genres.html", genres_page), ("404.html", notfound_page)):
        path = ROOT / name
        text = patch_page(path, build(head, top, footer), ctx, Counter())
        print(f"{name}: {'written' if write_if_changed(path, text) else 'unchanged'}")


if __name__ == "__main__":
    main()
