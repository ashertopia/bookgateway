#!/usr/bin/env python3
"""Head/SEO patcher for every page.  No network. Idempotent.

One pass over all pages. Each change is either an exact in-place edit of one
tag or a generated region between <!-- bg:NAME:start --> / <!-- bg:NAME:end -->
markers, so a second run rewrites nothing.

All pages
  bg:consent  Google Consent Mode v2 default, placed before any Google tag
              loads. Ad and analytics storage are denied by default ONLY in
              the EEA, UK and Switzerland; everywhere else behaviour is
              unchanged. Google's consent message (AdSense > Privacy &
              messaging, switched on by the site owner) updates the state.
  bg:seo      Open Graph + Twitter card tags; on book reviews also a JSON-LD
              Review block; robots noindex,follow where it applies.
Listings (index, page-N, category pages)
  - index title; page-N and category page-N titles get "Page N";
  - per-category meta descriptions;
  - <h1>: the hero brand on index, bg:h1 "Latest reviews, page N" on page-N;
  - noindex,follow on page-2+ of the main feed (category pages stay indexable);
  - nav "All Genres" and sidebar "View all genres" point to genres.html;
  - the stray </div> after the index hero is removed.
Posts
  - nav gets an "All Genres" link to genres.html;
  - thin posts (under 60 words of body text): noindex,follow and the AdSense
    loader + AdSense unit are removed (the house ad stays);
  - duplicate posts get a canonical to the original (DUPLICATES);
  - fixed meta descriptions for pages whose description was template text.
Stubs (meta-refresh redirects): relative canonicals made absolute.
privacy.html: canonical, Google Analytics paragraph (bg:analytics), date.

Usage: python3 tools/patch_head.py
"""
from __future__ import annotations

import html as htmlmod
import json
import re
import sys
from collections import Counter
from pathlib import Path

from bglib import (CANONICAL_RE, DESCRIPTION_RE, ROOT, SITE, THIN_WORDS, TITLE_RE, all_pages,
                   body_word_count, cat_slug, esc, first_group, is_stub, load_json, read_text, region,
                   region_re, rel, write_if_changed)

sys.path.insert(0, str(ROOT))
from generate_covers import author_matches  # noqa: E402  (pure function, no network)
from patch_layout import kind_of  # noqa: E402

DEFAULT_IMAGE = f"{SITE}/icon-512.png"
PRIVACY_DATE = "November 14, 2026"

# EEA (EU 27 + Iceland, Liechtenstein, Norway) + United Kingdom + Switzerland.
CONSENT_REGIONS = ["AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE",
                   "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE",
                   "IS", "LI", "NO", "GB", "CH"]
CONSENT = region("consent", (
    "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}"
    "gtag('consent','default',{'ad_storage':'denied','ad_user_data':'denied',"
    "'ad_personalization':'denied','analytics_storage':'denied','wait_for_update':500,"
    "'region':[" + ",".join(f"'{c}'" for c in CONSENT_REGIONS) + "]});</script>"))

# Near-identical copies of another post: canonical points at the original.
DUPLICATES = {
    "the-secret-of-indigo-moon-by-g-p-taylor-2": "the-secret-of-indigo-moon-by-g-p-taylor",
    "the-dressmaker2": "dressmaker",
}
# Posts whose meta description was page-template text.
DESCRIPTIONS = {
    "the-last-christian-by-david-gregory": "The Last Christian by David Gregory, reviewed by Lori Stilger on BookGateway.",
}

REVIEWER_CATS = {"Matthew Scott", "Becky Freyenhagen", "Myra Ovalle", "Brittney Dodson", "Nicole L. Wright",
                 "Patrick Tierney", "Michael Krauszer", "Arieltopia", "Sunshine"}
CATEGORY_DESCRIPTIONS = {  # categories that are not book genres
    "Asher Boys": "Asher Boys videos and reviews on BookGateway, newest first.",
    "Video Games": "Video game reviews and videos on BookGateway, newest first.",
    "Board Games": "Board and card game reviews on BookGateway, newest first.",
    "Movie": "Movie reviews on BookGateway, newest first.",
    "Movies & Entertainment": "Movie and entertainment reviews on BookGateway, newest first.",
    "Interviews": "Author interviews on BookGateway, newest first.",
    "Giveaway": "Giveaway posts on BookGateway, newest first.",
    "Featured": "Featured reviews on BookGateway, newest first.",
    "Uncategorized": "Reviews not yet filed under a genre on BookGateway, newest first.",
    "Preview": "Previews on BookGateway.",
    "Reviewers": "Posts filed under Reviewers on BookGateway.",
    "Tech": "Tech reviews on BookGateway, newest first.",
    "Family Fun": "Family fun posts on BookGateway.",
    "Fantasy, Fiction, Scott Asher": "Posts filed under Fantasy, Fiction, Scott Asher on BookGateway.",
    "Bibles": "Bible reviews on BookGateway, newest first.",
    "Graphic Novels": "Graphic novel reviews on BookGateway: honest reviews, newest first.",
    "Gift Books": "Gift book reviews on BookGateway, newest first.",
    "Devotionals": "Devotional book reviews on BookGateway, newest first.",
    "Memoirs": "Memoir reviews on BookGateway, newest first.",
    "Classic": "Reviews of classic books on BookGateway, newest first.",
}
OTHER_DESCRIPTION = "Games, movies and giveaways on BookGateway, newest first."

ADSENSE_LOADER_RE = re.compile(
    r'<script async(?:="")?(?: crossorigin="anonymous")? src="https://pagead2\.googlesyndication\.com/pagead/js/'
    r'adsbygoogle\.js\?client=ca-pub-\d+"(?: crossorigin="anonymous")?></script>\n')
ADSENSE_UNIT_RE = re.compile(
    r'[ \t]*<div class="ad-unit">\s*<div class="ad-unit-label">Advertisement</div>\s*'
    r'<ins class="adsbygoogle"[^>]*></ins>\s*<script>\(adsbygoogle[^<]*</script>\s*</div>\n?')
NAME_RE = re.compile(r"^[A-Z][A-Za-z.'’\-]*(?: (?:[A-Z][A-Za-z.'’\-]*|and|&|de|van|von|la|le))*$")


def category_description(name: str, page: int) -> str:
    if name in CATEGORY_DESCRIPTIONS:
        text = CATEGORY_DESCRIPTIONS[name]
    elif name in REVIEWER_CATS:
        text = f"Book reviews by {name} on BookGateway, newest first."
    else:
        text = f"{name} book reviews on BookGateway: honest reviews, newest first."
    return text + (f" Page {page}." if page > 1 else "")


DEGREES_RE = re.compile(r",?\s+(?:Ph\.?D\.?|Psy\.?D\.?|M\.?D\.?|D\.?Min\.?|Jr\.?|Sr\.?)$")
NOT_A_PERSON_RE = re.compile(
    r"\b(Films?|Entertainment|Pictures|Studios?|Comics|Press|Records|Publishing|Publishers?|Books|"
    r"Ministries|Himself|Herself|Various|Staff|Editors?)\b", re.I)


def split_authors(text: str) -> list[str] | None:
    """'Kim Askew and Amy Helmes' -> two names. None unless every part is a full personal name."""
    text = DEGREES_RE.sub("", re.sub(r"\s*\([^)]*\)", "", text).strip())
    names = [DEGREES_RE.sub("", p.strip()) for p in re.split(r"\s*(?:,|&|\band\b)\s*", text) if p.strip()]
    ok = names and all(NAME_RE.match(x) and len(x.split()) >= 2 and not NOT_A_PERSON_RE.search(x) for x in names)
    return names if ok else None


def book_author(row: dict, meta: dict | None) -> list[str] | None:
    """Author name(s) for structured data, or None when the data does not agree.

    With "<Title> by <Author>" in the review title, book_meta.json must name the
    same author (last-name match); the fuller of the two spellings is used.
    Surname-only or company "authors" are never emitted.
    """
    meta_author = (meta or {}).get("author") or ""
    if not meta_author:
        return None
    m = re.match(r"^(.+?)\s+by\s+(.+)$", htmlmod.unescape(row["title"]), re.I)
    if m:
        if not author_matches(m.group(2), [meta_author]):
            return None
        candidates = sorted((m.group(2), meta_author), key=lambda s: -len(s.split()))
    elif (meta or {}).get("source") == "html_bib" and len(meta_author.split()) <= 8:
        candidates = [meta_author]
    else:
        return None
    for cand in candidates:
        names = split_authors(cand)
        if names:
            return names
    return None


def review_jsonld(row: dict, meta: dict | None, cov: dict, canonical: str) -> str | None:
    """JSON-LD Review for a real book review, else None. No rating is ever invented."""
    if kind_of(row, cov) != "book" or "giveaway" in (row["slug"] + row["title"]).lower():
        return None
    authors = book_author(row, meta)
    if not authors:
        return None
    title = htmlmod.unescape(row["title"])
    m = re.match(r"^(.+?)\s+by\s+(.+)$", title, re.I)
    # The book's name is the review title without " by <Author>"; book_meta.json only when there is no "by".
    name = re.sub(r"\s+edited$", "", m.group(1).strip()) if m else ((meta or {}).get("title") or title)
    book = {"@type": "Book", "name": name}
    people = [{"@type": "Person", "name": n} for n in authors]
    book["author"] = people[0] if len(people) == 1 else people
    isbn = cov.get("isbn13") or cov.get("isbn10")
    if isbn:
        book["isbn"] = isbn
    org = {"@type": "Organization", "name": "BookGateway", "url": SITE + "/"}
    reviewer = re.sub(r"\s*\([^)]*\)", "", re.sub(r"^Reviewed by\s*", "", row.get("reviewer") or "")).strip()
    data = {
        "@context": "https://schema.org",
        "@type": "Review",
        "name": title,
        "url": canonical,
        "datePublished": row["date"],
        "author": {"@type": "Person", "name": reviewer} if reviewer else org,
        "publisher": org,
        "itemReviewed": book,
    }
    return '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace("</", "<\\/") + "</script>"


def set_title(text: str, title: str) -> str:
    return TITLE_RE.sub(lambda m: f"<title>{title}</title>", text, count=1)


def set_description(text: str, desc: str) -> str:
    m = DESCRIPTION_RE.search(text)
    if not m or first_group(m) == desc:
        return text
    old = m.group(0)
    return text.replace(old, old.replace(f'content="{first_group(m)}"', f'content="{desc}"', 1), 1)


def set_canonical(text: str, url: str) -> str:
    m = CANONICAL_RE.search(text)
    if not m or first_group(m) == url:
        return text
    old = m.group(0)
    return text.replace(old, old.replace(f'href="{first_group(m)}"', f'href="{url}"', 1), 1)


def put_region(text: str, name: str, block: str, insert) -> str:
    """Replace region `name` if present, else insert it with insert(text, block)."""
    rx = region_re(name)
    if rx.search(text):
        return rx.sub(lambda m: block, text, count=1)
    return insert(text, block)


def patch_page(path: Path, text: str, ctx: dict, n: Counter) -> str:
    """Return the patched text of one page. `path` is where the page lives (it may not exist yet)."""
    folder = path.parent.name if path.parent != ROOT else ""
    name = path.stem
    head_end = text.find("</head>")

    # ---- stubs: absolute canonical only --------------------------------------
    if is_stub(text):
        m = CANONICAL_RE.search(text)
        if m and not first_group(m).startswith("http"):
            base = f"{SITE}/{folder}/" if folder else f"{SITE}/"
            text = set_canonical(text, base + first_group(m))
            n["stub canonicals made absolute"] += 1
        return text
    if head_end < 0:
        return text
    before = text

    # ---- consent default, before the first Google tag ------------------------
    def insert_consent(t, block):
        i = t.find("<script async")
        return t[:i] + block + "\n" + t[i:] if 0 <= i < t.find("</head>") else t
    text = put_region(text, "consent", CONSENT, insert_consent)

    robots = None
    extra = []           # extra lines for the seo region (JSON-LD)
    og_type = "website"
    image = DEFAULT_IMAGE

    if folder == "posts":
        og_type = "article"
        row = ctx["reviews"].get(name)
        cov = ctx["covers"].get(name) or {}
        cover = cov.get("cover")
        image = (SITE + cover if cover.startswith("/") else cover) if cover and "logo" not in cover else None
        if name in DUPLICATES:
            text = set_canonical(text, f"{SITE}/posts/{DUPLICATES[name]}.html")
        if name in DESCRIPTIONS:
            text = set_description(text, esc(DESCRIPTIONS[name]))
        # nav: link to the genre index (posts have their own 12-item nav)
        if "genres.html" not in text[:text.find("</nav>") + 1]:
            link = ('<a class="nav-link nav-all" href="../genres.html">All Genres ›</a>'
                    if '<a class="nav-link"' in text else
                    '<a href="../genres.html" class="nav-link nav-all">All Genres &rsaquo;</a>')
            text = text.replace("</div></nav>", link + "</div></nav>", 1)
        words = body_word_count(text)
        if words is not None and words < THIN_WORDS:
            robots = "noindex,follow"
            ctx["thin"].append(name)
            text, k = ADSENSE_LOADER_RE.subn("", text, count=1)
            n["thin posts: AdSense loader removed"] += k
            text, k = ADSENSE_UNIT_RE.subn("", text)
            n["thin posts: AdSense units removed"] += k
        canonical = first_group(CANONICAL_RE.search(text))
        if row and robots is None and name not in DUPLICATES:
            block = review_jsonld(row, ctx["meta"].get(name), cov, canonical)
            if block:
                extra.append(block)
                ctx["jsonld"] += 1
    elif name == "privacy":
        text = set_canonical(text, f"{SITE}/privacy.html")
        text = re.sub(r"Effective [A-Z][a-z]+ \d{1,2}, \d{4}\.", f"Effective {PRIVACY_DATE}.", text, count=1)
        analytics = region("analytics", (
            "<p><strong>Analytics.</strong> We use Google Analytics to see which pages get read. It sets cookies "
            "and sends Google your IP address, your device and browser details, and the pages you view. We don't "
            "use it to identify you. In the European Economic Area, the UK, and Switzerland, analytics and ad "
            "cookies stay off unless you agree in the consent message. Anywhere, you can opt out with "
            '<a href="https://tools.google.com/dlpage/gaoptout" rel="nofollow noopener">Google\'s opt-out add-on</a>. '
            'Google explains <a href="https://policies.google.com/technologies/partner-sites" rel="nofollow noopener">'
            "how it uses data from sites that use its services</a>.</p>"))
        anchor = "<p><strong>Children.</strong>"
        text = put_region(text, "analytics", analytics,
                          lambda t, b: t.replace(anchor, b + "\n" + anchor, 1))
    elif name == "404":
        robots = "noindex"
    elif folder in ("", "category") and '<div class="cards-grid">' in text:
        prefix = "../" if folder else ""
        m = re.match(r"^(?:(.+)-)?page-(\d+)$", name)
        page = int(m.group(2)) if m else 1
        if not folder:
            if name == "index":
                text = set_title(text, "BookGateway: Honest Book Reviews")
                text = text.replace(
                    '<div class="hero-brand"><span class="hero-book">Book</span><span class="hero-gateway">Gateway</span></div>',
                    '<h1 class="hero-brand"><span class="hero-book">Book</span><span class="hero-gateway">Gateway</span></h1>', 1)
                # a closing </div> with nothing open, right after the hero
                text = text.replace("</p></div></div>\n</div>\n<div class=\"container\">",
                                    "</p></div></div>\n<div class=\"container\">", 1)
            else:
                text = set_title(text, f"Latest Reviews - Page {page} - BookGateway")
                robots = "noindex,follow"
                h1 = region("h1", f'<h1 class="section-label">Latest reviews, page {page}</h1>')
                text = put_region(text, "h1", h1, lambda t, b: t.replace(
                    '<div class="main"><div class="cards-grid">', f'<div class="main">{b}<div class="cards-grid">', 1))
        else:
            base = m.group(1) if m else name
            cat = ctx["cat_names"].get(base)
            h1m = re.search(r'<div class="cat-header"><h1>(.*?)</h1>', text)
            label = h1m.group(1) if h1m else esc(cat or base)
            text = set_title(text, f"{label} - Page {page} - BookGateway" if page > 1 else f"{label} - BookGateway")
            desc = OTHER_DESCRIPTION + (f" Page {page}." if page > 1 else "") if base == "other" else \
                category_description(cat or htmlmod.unescape(label), page)
            text = set_description(text, esc(desc))
        # "All Genres" in the nav and "View all genres" in the sidebar -> genres.html
        text = re.sub(r'<a (?:aria-current="page" )?href="(?:\.\./)?category/graphic-novels\.html" class="nav-link nav-all">',
                      f'<a href="{prefix}genres.html" class="nav-link nav-all">', text, count=1)
        text = text.replace(f'<li><a href="{prefix}index.html" style="font-style:italic;color:#999;">View all genres',
                            f'<li><a href="{prefix}genres.html" style="font-style:italic;color:#6b6b6b;">View all genres', 1)

    # ---- seo region ------------------------------------------------------------
    title = re.sub(r" [-|] BookGateway$", "", first_group(TITLE_RE.search(text))).replace('"', "&quot;")
    desc = first_group(DESCRIPTION_RE.search(text)) or ""
    canonical = first_group(CANONICAL_RE.search(text))
    if name == "404":
        canonical = None
    lines = []
    if robots:
        lines.append(f'<meta name="robots" content="{robots}">')
    lines.append(f'<meta property="og:type" content="{og_type}">')
    lines.append(f'<meta property="og:site_name" content="BookGateway">')
    lines.append(f'<meta property="og:title" content="{title}">')
    if desc:
        lines.append(f'<meta property="og:description" content="{desc}">')
    if canonical:
        lines.append(f'<meta property="og:url" content="{canonical}">')
    if image:
        lines.append(f'<meta property="og:image" content="{esc(image)}">')
    lines.append('<meta name="twitter:card" content="summary">')
    lines += extra
    seo = "<!-- bg:seo:start -->\n" + "\n".join(lines) + "\n<!-- bg:seo:end -->"
    text = put_region(text, "seo", seo, lambda t, b: t.replace("</head>", b + "\n</head>", 1))

    if text != before:
        n["pages changed"] += 1
    return text


def make_context() -> dict:
    reviews = {r["slug"]: r for r in load_json("reviews.json")}
    return {
        "reviews": reviews,
        "covers": load_json("covers.json"),
        "meta": load_json("book_meta.json"),
        "cat_names": {cat_slug(c): c for r in reviews.values() for c in r["categories"]},
        "thin": [],
        "jsonld": 0,
    }


def main() -> None:
    ctx = make_context()
    n = Counter()
    written = 0
    for path in all_pages():
        text = read_text(path)
        written += write_if_changed(path, patch_page(path, text, ctx, n), text)
    for key in sorted(n):
        print(f"{key}: {n[key]}")
    print(f"posts with a JSON-LD Review block: {ctx['jsonld']}")
    print(f"thin posts (noindex,follow, no AdSense): {len(ctx['thin'])}")
    for slug in ctx["thin"]:
        print(f"  {slug}")
    print(f"files written: {written}")


if __name__ == "__main__":
    main()
