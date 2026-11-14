#!/usr/bin/env python3
"""Make the category listing pages agree with reviews.json.  No network. Idempotent.

What it does, in order:
  1. Gives a category to reviews whose "categories" list is empty in
     reviews.json (ASSIGN below, each with the evidence for the choice).
  2. Re-paginates the two master lists, 12 cards per page, keeping the cards
     in the order they are in: the main feed (index.html, page-N.html) and
     the Other list of games/films/giveaways (category/other*.html). A new
     review is published by adding its card by hand at the top of one of
     these two; this step then pushes the rest down. Cards of newly
     categorised reviews get their category line, in the markup other cards use.
  3. Rebuilds the card list of every category series
     (category/<slug>.html, category/<slug>-page-N.html) from reviews.json:
       - order = master list order (newest first), 12 cards per page;
       - a card already on the series is kept byte for byte; a missing card is
         copied from its master list (main-feed links re-based to ../);
       - games/films/giveaways ("Other" posts, same rule as
         rebuild_listings.py) stay hidden from book genres, unless that
         would leave the category empty (Religion, Tech) — then all its
         posts are shown, copied from category/other*.html;
       - pagination links are written relative to the page's own folder
         (fixes hrefs like category/fantasy-page-2.html inside /category/);
       - the "N posts" header is the number of cards really shown;
       - a page number that is no longer needed becomes a redirect stub, and
         a stub that is needed again becomes a real page.
  4. Rewrites the "Top Genres" sidebar counts on every listing page from the
     same numbers.
  5. Adds <meta name="robots" content="noindex,follow"> to live category
     pages whose series shows at most one card.

Only these spans change; everything else in each file is copied through
unchanged. (rebuild_listings.py in the repo root was the one-off migration
that created category/other*; it must not be run again.)

Usage: python3 tools/rebuild_categories.py
"""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from bglib import ROOT, SITE, cat_slug, dump_json, esc, is_stub, load_json, read_text, rel, write_if_changed

PER_PAGE = 12

# ---- 1. categories for the 18 uncategorised reviews --------------------------
# Only where the review itself or the site's own data settles it. Anything
# less certain goes to the existing "Uncategorized" category (a real page) so
# the review is at least listed somewhere, and is reported for the owner.
ASSIGN = {
    # Savannah Kade: all six of her other reviews are Romance & Chick Lit.
    "rebel-by-kade": ["Romance & Chick Lit"],
    "steal-my-heart-by-kade": ["Romance & Chick Lit"],
    "that-night-in-nashville-by-kade": ["Romance & Chick Lit"],   # series "Ticket to True Love"
    # The review calls it "classic SciFi".
    "solaris-by-lem": ["Science Fiction"],
    # Time-travelling people, alien races, "parallels to Doctor Who".
    "pilot-x-by-merritt": ["Science Fiction"],
    # Comics: "Written by ... Art by ..." (Marvel / Dynamite).
    "thor-goddess-of-thunder-vol-1": ["Graphic Novels"],
    "jennifer-blood-vol-1-by-ennis-and-batista": ["Graphic Novels"],
    # Thomas Nelson; the review is about following Jesus.
    "everybody-always-by-goff": ["Christian Living"],
    # The reviews name the genre: "pulp military thriller", "a good thriller",
    # "a great suspense writer", "a tale of intrigue and suspense".
    "dead-six-by-correia-kupari": ["Thriller & Suspense"],
    "strangers-at-the-feast-by-jennifer-vanderbes": ["Thriller & Suspense"],
    "the-death-instinct": ["Thriller & Suspense"],
    "never-let-you-go": ["Thriller & Suspense"],
    # Not settled by the page or the data: left for the owner to pick.
    "dogfight-a-love-story-by-matt-burgess": ["Uncategorized"],
    "left-neglected": ["Uncategorized"],
    "one-bloody-thing": ["Uncategorized"],
    "it-can-t-happen-here-by-lewis": ["Uncategorized"],
    "the-hunted-by-scudiere": ["Uncategorized"],
    "the-surface-by-scudiere": ["Uncategorized"],
}

# Same definition as rebuild_listings.py.
OTHER_CATEGORIES = {"Video Games", "Movie", "Movies & Entertainment", "Asher Boys",
                    "Board Games", "Giveaway", "Family Fun"}
OTHER_SERIES = {"video-games", "movie", "movies-entertainment", "asher-boys",
                "board-games", "giveaway", "family-fun", "other"}
# The seven genres the sidebar has always listed.
TOP_GENRES = ["Romance & Chick Lit", "Historical Fiction", "Thriller & Suspense", "Fantasy",
              "Science Fiction", "Christian Living", "Graphic Novels"]

GRID = '<div class="cards-grid">'
PAG_OPEN = '</div><div class="pagination">'
CARD_RE = re.compile(r'<div class="review-card[^"]*">.*?(?=<div class="review-card|$)', re.S)
SLUG_RE = re.compile(r'href="(?:\.\./)?posts/([^"]+)\.html"')
HEADER_RE = re.compile(r'(<div class="cat-header"><h1>.*?</h1><p>)[^<]*(</p>)', re.S)
SIDEBAR_RE = re.compile(
    r'(  <div class="sidebar-box">\n    <h3>Top Genres</h3>\n    <ul>\n)'
    r'((?:      <li><a href="[^"]*category/[^"]*">.*?<span class="cat-count">\d+</span></a></li>\n)+)')
ROBOTS = '<meta name="robots" content="noindex,follow">'
ROBOTS_RE = re.compile(r'<meta name="robots"[^>]*>\n?')


def is_other(row: dict) -> bool:
    hit = set(row["categories"]) & OTHER_CATEGORIES or "giveaway" in row["title"].lower()
    return bool(hit) and "booky" not in (row["slug"] + row["title"]).lower()


def split_page(text: str):
    """head (through the grid opening tag), cards, tail (after the pagination div)."""
    i = text.index(GRID) + len(GRID)
    j = text.index(PAG_OPEN, i)
    k = text.index("</div>", j + len(PAG_OPEN)) + len("</div>")
    return text[:i], CARD_RE.findall(text[i:j]), text[k:]


def slug_of(card: str) -> str:
    return SLUG_RE.search(card).group(1)


def series_files(base: str, folder: Path) -> list[Path]:
    """index -> index.html, page-2.html ...; fantasy -> fantasy.html, fantasy-page-2.html ..."""
    prefix = "page-" if base == "index" else base + "-page-"
    files, n = [folder / f"{base}.html"], 2
    while (folder / f"{prefix}{n}.html").exists():
        files.append(folder / f"{prefix}{n}.html")
        n += 1
    return files


def page_name(base: str, n: int) -> str:
    if n == 1:
        return f"{base}.html"
    return f"page-{n}.html" if base == "index" else f"{base}-page-{n}.html"


def pagination(base: str, n: int, total: int) -> str:
    out = '<div class="pagination">'
    if n > 1:
        out += f'<a href="{page_name(base, n - 1)}">&laquo; Prev</a>'
    out += f'<span class="current">Page {n} of {total}</span>'
    if n < total:
        out += f'<a href="{page_name(base, n + 1)}">Next &raquo;</a>'
    return out + "</div>"


def stub(base: str, last: int, folder: Path) -> str:
    """Redirect page for a page number that no longer exists (URL stays alive)."""
    target = page_name(base, last)
    where = "" if folder == ROOT else folder.name + "/"
    return ('<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="robots" content="noindex">'
            f'<meta http-equiv="refresh" content="0; url={target}">'
            f'<link rel="canonical" href="{SITE}/{where}{target}"><title>BookGateway</title></head>'
            f'<body><a href="{target}">Continue</a></body></html>')


def cats_line(cats: list[str], prefix: str) -> str:
    links = " &bull; ".join(f'<a href="{prefix}category/{cat_slug(c)}.html">{esc(c)}</a>' for c in cats)
    return f'<div class="card-cats">{links}</div>'


def set_robots(text: str, noindex: bool) -> str:
    """Add or remove the noindex line right after the viewport meta (category pages only)."""
    has = ROBOTS in text
    if noindex and not has:
        text = ROBOTS_RE.sub("", text, count=1) if '<meta name="robots"' in text else text
        return re.sub(r'(<meta name="viewport"[^>]*>\n)', lambda m: m.group(1) + ROBOTS + "\n", text, count=1)
    if not noindex and has:
        return text.replace(ROBOTS + "\n", "", 1)
    return text


def write_series(folder: Path, base: str, cards: list[str], count_header: bool, stats: dict) -> None:
    """Lay `cards` out 12 per page over the series' files.

    Existing live pages keep their own head and tail byte for byte; a page number
    that does not exist yet (or is a redirect stub) is cloned from the last live
    page; page numbers past the end become redirect stubs.
    """
    files = series_files(base, folder)
    texts = {p: read_text(p) for p in files}
    live = [p for p in files if not is_stub(texts[p])]
    template = live[-1]
    chunks = [cards[i:i + PER_PAGE] for i in range(0, len(cards), PER_PAGE)] or [[]]
    total = len(chunks)
    for n, chunk in enumerate(chunks, 1):
        path = folder / page_name(base, n)
        old = texts.get(path)
        if old is not None and not is_stub(old):
            head, _, tail = split_page(old)
            old_pag = old[old.index(PAG_OPEN) + len("</div>"):].split("</div>", 1)[0]
            stats["bad_pagination"] += 'href="category/' in old_pag
        else:  # new page number: clone the last live page of the series
            head, _, tail = split_page(texts[template])
            head = head.replace(template.name, path.name)
        if count_header:
            head = HEADER_RE.sub(
                lambda m: f"{m.group(1)}{len(cards)} post{'' if len(cards) == 1 else 's'}{m.group(2)}", head, count=1)
        new = head + "".join(chunk) + "</div>" + pagination(base, n, total) + tail
        if count_header:
            new = set_robots(new, noindex=len(cards) <= 1)
        stats["pages_written"] += write_if_changed(path, new, old)
    for path in files[total:]:  # page numbers past the end become redirects
        stats["pages_written"] += write_if_changed(path, stub(base, total, folder), texts[path])


def main() -> None:
    reviews = load_json("reviews.json")
    by_slug = {r["slug"]: r for r in reviews}
    cat_dir = ROOT / "category"
    stats = {"pages_written": 0, "bad_pagination": 0}

    # ---- 1. assign categories ------------------------------------------------
    assigned = []
    for slug, cats in ASSIGN.items():
        row = by_slug.get(slug)
        if row is not None and not row["categories"]:
            row["categories"] = list(cats)
            assigned.append(slug)
    dump_json("reviews.json", reviews)
    print(f"reviews given a category: {len(assigned)}")
    still_empty = [r["slug"] for r in reviews if not r["categories"]]
    print(f"reviews with no category left: {len(still_empty)} {still_empty}")
    print("reviews parked in Uncategorized for the owner to classify: "
          f"{sorted(s for s, c in ASSIGN.items() if c == ['Uncategorized'])}")

    # ---- 2. main feed and Other: read cards in order, re-paginate ----------------
    def read_series(folder: Path, base: str) -> list[str]:
        cards = []
        for path in series_files(base, folder):
            text = read_text(path)
            if not is_stub(text):
                cards += split_page(text)[1]
        return cards

    chips = 0
    feed = []
    for card in read_series(ROOT, "index"):
        slug = slug_of(card)
        cats = by_slug[slug]["categories"] if slug in by_slug else []
        if cats and 'class="card-cats"' not in card:
            card = card.replace("</h2>", "</h2>" + cats_line(cats, ""), 1)
            chips += 1
        feed.append(card)
    write_series(ROOT, "index", feed, False, stats)
    feed_cards = {slug_of(c): c for c in feed}
    feed_order = list(feed_cards)
    print(f"main feed: {len(feed)} cards; cards given a category line: {chips}")

    # games/films/giveaways live in category/other*.html, in that page order
    other = read_series(cat_dir, "other")
    write_series(cat_dir, "other", other, True, stats)
    other_cards = {slug_of(c): c for c in other}

    listed = set(feed_cards) | set(other_cards)
    unlisted = sorted(s for s in by_slug if s not in listed)
    if unlisted:
        print(f"WARNING: {len(unlisted)} reviews have no card in index.html/page-N or category/other*: {unlisted[:10]}")
        print("         add the card by hand at the top of index.html (books) or category/other.html (the rest)")

    def rebased(card: str) -> str:
        return card.replace('href="posts/', 'href="../posts/').replace('href="category/', 'href="../category/')

    # ---- 3. category series --------------------------------------------------
    names = {cat_slug(c): c for r in reviews for c in r["categories"]}
    shown: dict[str, int] = {"other": len(other)}
    cards_added = cards_removed = 0
    bases = sorted(p.stem for p in cat_dir.glob("*.html") if "-page-" not in p.stem)
    for base in bases:
        if base == "other":
            continue
        current = {slug_of(c): c for c in read_series(cat_dir, base)}
        if base not in names:
            shown[base] = len(current)   # a page with no category behind it: left alone
            continue
        cat = names[base]
        if base in OTHER_SERIES:
            wanted = [s for s in other_cards if s in by_slug and cat in by_slug[s]["categories"]]
            source = other_cards
        else:
            wanted = [s for s in feed_order if s in by_slug and cat in by_slug[s]["categories"]
                      and not is_other(by_slug[s])]
            source = feed_cards
            if not wanted:  # only "Other" posts carry this category: show them rather than an empty page
                wanted = [s for s in other_cards if s in by_slug and cat in by_slug[s]["categories"]]
                source = other_cards
        shown[base] = len(wanted)
        cards_added += len(set(wanted) - set(current))
        cards_removed += len(set(current) - set(wanted))
        cards = [current.get(s) or (rebased(source[s]) if source is feed_cards else source[s]) for s in wanted]
        write_series(cat_dir, base, cards, True, stats)
    print(f"category cards added: {cards_added}, removed: {cards_removed}")
    print(f"pagination blocks with a wrong category/ prefix fixed: {stats['bad_pagination']}")
    print(f"listing pages written: {stats['pages_written']}")
    print(f"category series with <= 1 card (noindex,follow): {sorted(b for b, n in shown.items() if n <= 1)}")

    # ---- 4. sidebar counts on every listing page ------------------------------
    top = sorted(TOP_GENRES, key=lambda c: (-shown[cat_slug(c)], TOP_GENRES.index(c)))
    sidebars = 0
    for path in sorted(ROOT.glob("*.html")) + sorted(cat_dir.glob("*.html")):
        text = read_text(path)
        m = SIDEBAR_RE.search(text)
        if not m:
            continue
        prefix = "../" if path.parent == cat_dir else ""
        items = "".join(
            f'      <li><a href="{prefix}category/{cat_slug(c)}.html">{esc(c)}'
            f'<span class="cat-count">{shown[cat_slug(c)]}</span></a></li>\n' for c in top)
        new = text[:m.start(2)] + items + text[m.end(2):]
        sidebars += write_if_changed(path, new, text)
    print(f"sidebars updated: {sidebars}")
    print("top genres: " + ", ".join(f"{c} {shown[cat_slug(c)]}" for c in top))


if __name__ == "__main__":
    main()
