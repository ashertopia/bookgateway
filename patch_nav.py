#!/usr/bin/env python3
"""One menu for the whole site, plus the All Genres page. Safe to re-run.

  1. Gives every page that has a menu the same one: the links in MENU, then
     the search box. Searches from any page open the homepage results.
  2. Points the "View all genres" sidebar link at genres.html.
  3. Rebuilds genres.html, counting the reviews listed on each genre's pages.

To change the menu, edit MENU below and run: python3 patch_nav.py
"""
import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent

MENU = [  # label, address from the site root
    ("Home", "index.html"),
    ("Romance", "category/romance-chick-lit.html"),
    ("LitRPG", "category/litrpg.html"),
    ("Christian", "category/christian-living.html"),
    ("All Genres", "genres.html"),
]

# Reviewer names and housekeeping labels (Featured, Uncategorized and so on)
# are left off on purpose. A genre with no reviews listed is skipped.
GENRES = [
    ("Fiction", [
        "action-adventure", "children-teens", "classic", "fantasy", "fiction", "general-fiction",
        "graphic-novels", "historical-fiction", "horror", "litrpg", "new-adult",
        "romance-chick-lit", "science-fiction", "thriller-suspense", "young-adult"]),
    ("Christian", ["bibles", "christian-living", "devotionals", "religion", "theology"]),
    ("Non-Fiction", [
        "business", "current-events", "educational", "general-non-fiction", "gift-books", "humor",
        "memoirs", "non-fiction", "relationships", "sports", "tech"]),
    ("More", ["interviews", "other"]),
]

NAV_RE = re.compile(r"<nav>.*?</nav>", re.S)
VIEW_ALL_RE = re.compile(r'<a href="[^"]*"( style="[^"]*">View all genres )')
CARD_RE = re.compile(r'<div class="review-card[^"]*"><h2><a href="\.\./posts/([^"]+)\.html"')


def read(path):
    return path.read_bytes().decode("utf-8")


def write(path, text):
    path.write_bytes(text.encode("utf-8"))


def base_of(rel):
    """page-7.html -> index.html, category/litrpg-page-2.html -> category/litrpg.html"""
    if re.fullmatch(r"page-\d+\.html", rel):
        return "index.html"
    return re.sub(r"-page-\d+\.html$", ".html", rel)


def nav_html(rel):
    up = "../" * rel.count("/")
    here = base_of(rel)
    links = "".join(
        f'<a{" aria-current=" + chr(34) + "page" + chr(34) if target == here else ""} '
        f'href="{up}{target}" class="nav-link">{label}</a>'
        for label, target in MENU)
    return (
        '<nav><div class="nav-inner">'
        '<input type="checkbox" id="nav-toggle" class="nav-toggle">'
        '<label for="nav-toggle" class="nav-toggle-label">&#9776;</label>'
        f'<div class="nav-menu">{links}</div>'
        f'<form id="site-search" class="site-search" role="search" action="{up}index.html" method="get">'
        '<input type="search" name="q" placeholder="Title, author or genre" '
        'aria-label="Search reviews by title, author or genre" autocomplete="off" enterkeyhint="search">'
        '<button type="submit" aria-label="Search"><svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">'
        '<circle cx="8.5" cy="8.5" r="5.5" fill="none" stroke="currentColor" stroke-width="2"/>'
        '<path d="M13 13l5 5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>'
        '</form></div></nav>')


def genre(slug):
    """(name, number of reviews) for one genre, read from its listing pages."""
    first = ROOT / "category" / f"{slug}.html"
    text = read(first)
    name = html.unescape(re.search(r'<div class="cat-header"><h1>(.*?)</h1>', text).group(1))
    found = set()
    for path in [first, *(ROOT / "category").glob(f"{slug}-page-*.html")]:
        found.update(CARD_RE.findall(read(path)))
    return name.removeprefix("Other: "), len(found)


def genres_page():
    """privacy.html supplies the <head>, header and footer, so they stay in step."""
    shell = read(ROOT / "privacy.html")
    head, rest = shell.split('<main class="page-full"', 1)
    foot = rest.split("</main>", 1)[1]
    head = re.sub(r"<title>.*?</title>", "<title>All Genres - BookGateway</title>", head)
    head = re.sub(r'<meta name="description" content="[^"]*">',
                  '<meta name="description" content="Browse every BookGateway review by genre.">', head)
    head = re.sub(r'<link rel="canonical" href="[^"]*"',
                  '<link rel="canonical" href="https://bookgateway.com/genres.html"', head)
    body = '<main class="page-full"><div class="cat-header"><h1>All Genres</h1><p>Pick a genre to see its reviews.</p></div>'
    for group, slugs in GENRES:
        rows = sorted((genre(s) + (s,) for s in slugs), key=lambda g: g[0].lower())
        body += f'<h2 class="genre-group">{group}</h2><ul class="genre-list">'
        body += "".join(
            f'<li><a href="category/{s}.html">{html.escape(name)}<span class="cat-count">{n}</span></a></li>'
            for name, n, s in rows if n)
        body += "</ul>"
    return head + nav_html("genres.html") + "\n" + body + "</main>" + foot


def main():
    changed = 0
    for path in sorted([*ROOT.glob("*.html"), *ROOT.glob("category/*.html"), *ROOT.glob("posts/*.html")]):
        rel = path.relative_to(ROOT).as_posix()
        if rel == "genres.html":
            continue
        old = read(path)
        up = "../" * rel.count("/")
        new = NAV_RE.sub(lambda _: nav_html(rel), old, count=1)
        new = VIEW_ALL_RE.sub(lambda m: f'<a href="{up}genres.html"{m.group(1)}', new)
        if new != old:
            write(path, new)
            changed += 1
    page = genres_page()
    target = ROOT / "genres.html"
    if not target.exists() or read(target) != page:
        write(target, page)
        changed += 1
    print(f"{changed} pages changed")


if __name__ == "__main__":
    main()
