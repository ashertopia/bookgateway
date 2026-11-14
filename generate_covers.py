#!/usr/bin/env python3
"""
BookGateway cover generator v4.  NEEDS NETWORK (Google Books, Open Library).
- Separate passes: covers first, then ISBNs for already-covered books
- Exponential backoff on rate limits
- Saves every 10 books
- No heredoc issues — called directly from workflow

Safety rules (v4) — this script only ever FILLS GAPS:
- Curated entries are never touched: anything with `asin`, `cover_source`,
  a direct `/dp/` Amazon link, or a manual flag (`cover_locked`, `manual`,
  `non_book`, `youtube_id`, `media_kind`).  See is_protected().
- Other entries are merged key by key: only keys that are missing/empty are
  filled, extra keys are kept, and an existing `/dp/` link is never replaced
  by a search link.  See merge_entry().
- A Google Books / Open Library hit is only accepted when its author list
  contains the last name of the author in the review title.
- `cover_locked: true` means "do not auto-fill this entry" (a human rejected
  the automatic match).  It does NOT mean the post is not a book; `non_book`
  is reserved for posts that really are not books.

Usage: python3 generate_covers.py [--dry-run]
  --dry-run  do all lookups but do not write covers.json; prints what would change.
"""
import json, time, re, sys
from urllib.request import urlopen, Request
from urllib.parse import urlencode, quote
from urllib.error import URLError, HTTPError

REVIEWS_FILE  = "reviews.json"
COVERS_FILE   = "covers.json"
AFFILIATE_TAG = "bookgateway02-20"
DELAY         = 0.5   # seconds between requests

NON_BOOK_SLUGS = re.compile(
    r"asher-dad|football-gm|retro-bowl|amazon-luna|cbs-franchise|hey-mr-president|"
    r"solitaire-grand|booky-award|showcase|2011-booky|2012-booky|2013-book|2014-book|"
    r"2016-booky|4159|4570|4764|6606|6612|6617", re.I
)
NON_BOOK_CATS = re.compile(
    r"video.games|board.games|tech|movies|interviews|giveaway|"
    r"asher.boys|arieltopia|matthew.scott|reviewers", re.I
)

def is_non_book(slug, cats):
    if NON_BOOK_SLUGS.search(slug): return True
    return any(NON_BOOK_CATS.search(c) for c in cats)

def isbn13_to_isbn10(isbn13):
    if not isbn13 or len(isbn13) != 13 or not isbn13.startswith("978"):
        return None
    core = isbn13[3:12]
    total = sum((10 - i) * int(d) for i, d in enumerate(core))
    check = (11 - (total % 11)) % 11
    return core + ("X" if check == 10 else str(check))

def amazon_url(isbn10=None, isbn13=None, title=""):
    if isbn10:
        return f"https://www.amazon.com/dp/{isbn10}/?tag={AFFILIATE_TAG}"
    if isbn13:
        return f"https://www.amazon.com/s?k={quote(isbn13)}&tag={AFFILIATE_TAG}"
    q = re.sub(r'\s+by\s+.*', '', title, flags=re.I).strip()
    return f"https://www.amazon.com/s?k={quote(q)}&tag={AFFILIATE_TAG}"

def fetch_json(url, retries=3):
    for attempt in range(retries):
        try:
            req = Request(url, headers={"User-Agent": "BookGateway/3.0"})
            with urlopen(req, timeout=12) as r:
                return json.loads(r.read().decode("utf-8"))
        except HTTPError as e:
            if e.code == 429:
                wait = 30 * (2 ** attempt)
                print(f"  Rate limited, waiting {wait}s...")
                time.sleep(wait)
            else:
                return None
        except Exception:
            time.sleep(2)
    return None

MANUAL_FLAGS = ("cover_locked", "manual", "non_book", "youtube_id", "media_kind")

def is_protected(entry):
    """True for curated entries that the generator must leave exactly as they are."""
    if not entry:
        return False
    if entry.get("asin") or entry.get("cover_source"):
        return True
    if "/dp/" in (entry.get("amazon") or ""):
        return True
    return any(entry.get(flag) for flag in MANUAL_FLAGS)

def merge_entry(entry, cover, isbn13, isbn10, title):
    """Fill only the missing keys of `entry` in place. Returns True if anything changed.

    Existing values and unknown extra keys are kept. The Amazon link is set when
    missing, upgraded from a search link to /dp/ when an ISBN-10 is now known, and
    never downgraded from /dp/ to a search link.
    """
    before = dict(entry)
    for key, value in (("cover", cover), ("isbn13", isbn13), ("isbn10", isbn10)):
        if not entry.get(key):
            entry[key] = value if value else entry.get(key)
    current = entry.get("amazon") or ""
    candidate = amazon_url(entry.get("isbn10"), entry.get("isbn13"), title)
    if not current:
        entry["amazon"] = candidate
    elif "/dp/" not in current and "/dp/" in candidate:
        entry["amazon"] = candidate
    return entry != before

def norm_name(s):
    """Lower-case, strip accents/punctuation: 'Stanisław Lem' -> 'stanislaw lem'."""
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower().replace("ł", "l")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()

NAME_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "phd", "md", "dr"}

def author_matches(expected, candidates):
    """True when the last name of any expected author appears in the candidate authors.

    `expected` is the author text from the review title (may be 'A and B' or
    'A, B'); `candidates` is the list of author names the API returned.
    No expected author or no candidate authors -> no match (we cannot verify).
    """
    have = " " + norm_name(" ".join(candidates or [])) + " "
    if not have.strip():
        return False
    for person in re.split(r"\s*(?:,|&|\band\b|\bwith\b)\s*", expected or ""):
        words = [w for w in norm_name(person).split() if w not in NAME_SUFFIXES]
        if words and len(words[-1]) > 1 and f" {words[-1]} " in have:
            return True
    return False

def google_books(query, author=""):
    """Return (cover, isbn13, isbn10). With `author`, only hits by that author count."""
    params = urlencode({"q": query, "maxResults": "3",
                        "fields": "items(volumeInfo(authors,imageLinks,industryIdentifiers))"})
    data = fetch_json(f"https://www.googleapis.com/books/v1/volumes?{params}")
    if not data or "items" not in data:
        return None, None, None
    for item in data["items"]:
        vi = item.get("volumeInfo", {})
        if author and not author_matches(author, vi.get("authors")):
            continue
        il = vi.get("imageLinks", {})
        src = il.get("thumbnail") or il.get("smallThumbnail")
        isbn13 = isbn10 = None
        for ident in vi.get("industryIdentifiers", []):
            if ident["type"] == "ISBN_13": isbn13 = ident["identifier"]
            if ident["type"] == "ISBN_10": isbn10 = ident["identifier"]
        if src:
            src = src.replace("http://", "https://").replace("zoom=1", "zoom=2")
            if isbn13 and not isbn10:
                isbn10 = isbn13_to_isbn10(isbn13)
            return src, isbn13, isbn10
    return None, None, None

def open_library(title, author=""):
    """Return (cover, isbn13, isbn10)."""
    params = {"title": title, "limit": "3", "fields": "cover_i,isbn,author_name"}
    if author: params["author"] = author
    data = fetch_json("https://openlibrary.org/search.json?" + urlencode(params))
    if not data: return None, None, None
    for doc in data.get("docs", []):
        if author and not author_matches(author, doc.get("author_name")):
            continue
        cover = f"https://covers.openlibrary.org/b/id/{doc['cover_i']}-M.jpg" if doc.get("cover_i") else None
        isbn13 = isbn10 = None
        for isbn in doc.get("isbn", []):
            if len(isbn) == 13 and not isbn13: isbn13 = isbn
            if len(isbn) == 10 and not isbn10: isbn10 = isbn
        if not isbn10 and isbn13: isbn10 = isbn13_to_isbn10(isbn13)
        if cover:
            return cover, isbn13, isbn10
    return None, None, None

def save(covers):
    with open(COVERS_FILE, "w", encoding="utf-8") as f:
        json.dump(covers, f, indent=2, ensure_ascii=False)

def main():
    dry_run = "--dry-run" in sys.argv
    reviews = json.load(open(REVIEWS_FILE, encoding="utf-8"))
    try:
        covers = json.load(open(COVERS_FILE, encoding="utf-8"))
    except Exception:
        covers = {}

    import copy
    original = copy.deepcopy(covers)

    # Migrate old entries: add isbn10/isbn13 keys if missing
    for slug, v in covers.items():
        if v and not is_protected(v):
            if "isbn10" not in v: v["isbn10"] = None
            if "isbn13" not in v: v["isbn13"] = v.pop("isbn", None)

    total = len(reviews)
    covers_added = isbn_added = skipped = 0

    for i, review in enumerate(reviews):
        slug  = review["slug"]
        title = review.get("title", "")
        cats  = review.get("categories", [])
        entry = covers.get(slug, {}) or {}

        # Curated or manually flagged entry: never touch it.
        if is_protected(entry):
            skipped += 1
            continue

        # Mark non-books — only when there is no entry yet. An existing entry
        # (e.g. one with "non_book": false set on purpose) is left alone.
        if is_non_book(slug, cats):
            if not entry:
                covers[slug] = {"cover": None, "isbn13": None, "isbn10": None,
                                "amazon": None, "non_book": True}
            continue

        has_cover = bool(entry.get("cover"))
        has_isbn  = bool(entry.get("isbn10"))

        # Fully resolved — skip
        if has_cover and has_isbn:
            skipped += 1
            continue

        m = re.match(r'^(.+?)\s+by\s+(.+)$', title, re.I)
        book_title = m.group(1).strip() if m else title
        author     = m.group(2).strip() if m else ""

        cover  = entry.get("cover")
        isbn13 = entry.get("isbn13")
        isbn10 = entry.get("isbn10")

        # ── PASS 1: find cover if missing ────────────────────────────────────
        if not has_cover:
            # Title+author only — never accept title-only matches (wrong covers)
            c, i13, i10 = google_books(f"{book_title} {author}".strip(), author) if author else (None, None, None)
            time.sleep(DELAY)
            if not c and author:
                c, i13, i10 = open_library(book_title, author)
                time.sleep(DELAY)
            # Title-only fallback REMOVED (caused mismatches e.g. Enhancer/Ask Me To Stay)
            if c:
                cover, isbn13, isbn10 = c, i13, i10
                covers_added += 1
                tag = f" [isbn10={isbn10}]" if isbn10 else ""
                print(f"[{i+1}/{total}] ✓ cover{tag} {title[:55]}")
            else:
                print(f"[{i+1}/{total}] ✗ no cover  {title[:55]}")

        # ── PASS 2: find ISBN for already-covered books ───────────────────────
        # A hit is only accepted when its author matches the review title's
        # author; with no author in the title we cannot verify, so we skip.
        elif not has_isbn and not author:
            print(f"[{i+1}/{total}] - no author in title, isbn lookup skipped  {title[:40]}")
        elif not has_isbn:
            _, i13, i10 = google_books(f"{book_title} {author}".strip(), author)
            time.sleep(DELAY)
            if not i10:
                _, i13, i10 = open_library(book_title, author)
                time.sleep(DELAY)
            if i10:
                isbn13, isbn10 = i13, i10
                isbn_added += 1
                print(f"[{i+1}/{total}] + isbn10={isbn10}  {title[:50]}")
            else:
                print(f"[{i+1}/{total}] - no isbn  {title[:55]}")

        # Merge: fill missing keys only, keep everything else (see merge_entry).
        merged = dict(entry)
        merge_entry(merged, cover, isbn13, isbn10, title)
        covers[slug] = merged

        # Save every 10
        if (i + 1) % 10 == 0 and not dry_run:
            save(covers)
            c_total  = sum(1 for v in covers.values() if v and v.get("cover"))
            i_total  = sum(1 for v in covers.values() if v and v.get("isbn10"))
            print(f"  → checkpoint: {c_total} covers, {i_total} isbn10s")

    changed = sorted(s for s in covers if covers[s] != original.get(s))
    print(f"\nEntries changed: {len(changed)}")
    for s in changed[:50]:
        print(f"  {s}: {original.get(s)} -> {covers[s]}")
    if dry_run:
        print("Dry run: covers.json not written.")
    elif changed:
        save(covers)
    c_total = sum(1 for v in covers.values() if v and v.get("cover"))
    i_total = sum(1 for v in covers.values() if v and v.get("isbn10"))
    dp_total = sum(1 for v in covers.values()
                   if v and (v.get("amazon") or "").startswith("https://www.amazon.com/dp/"))
    print(f"\nFinished.")
    print(f"  Covers: {c_total}  |  ISBN-10s: {i_total}  |  Direct /dp/ links: {dp_total}")
    print(f"  New covers: {covers_added}  |  New ISBNs: {isbn_added}  |  Skipped: {skipped}")

if __name__ == "__main__":
    main()
