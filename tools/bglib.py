"""Shared helpers for the BookGateway tools.  No network, standard library only.

Conventions every tool in this folder follows:
- Files are read and written byte-exactly outside the targeted spans:
  read_text()/write_text() use newline='' so line endings are never
  translated, and nothing is ever re-serialised through an HTML parser.
- Generated regions are wrapped in <!-- bg:NAME:start --> / <!-- bg:NAME:end -->
  markers (same convention as patch_layout.py), so a second run regenerates
  the same bytes and reports 0 changes.
- JSON data files are written with indent=2, ensure_ascii=False and a
  trailing newline, which is how they are stored in the repo.
"""
from __future__ import annotations

import html as htmlmod
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://bookgateway.com"
TAG = "bookgateway02-20"


def read_text(path: Path) -> str:
    with open(path, encoding="utf-8", newline="") as f:
        return f.read()


def write_text(path: Path, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def write_if_changed(path: Path, new: str, old: str | None = None) -> bool:
    if old is None:
        old = read_text(path) if path.exists() else None
    if new == old:
        return False
    write_text(path, new)
    return True


def load_json(name: str):
    return json.loads(read_text(ROOT / name))


def dump_json(name: str, data) -> bool:
    """Write a data file in the repo's format. Returns True if the file changed."""
    return write_if_changed(ROOT / name, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def region(name: str, body: str) -> str:
    return f"<!-- bg:{name}:start -->{body}<!-- bg:{name}:end -->"


def region_re(name: str) -> re.Pattern:
    return re.compile(rf"<!-- bg:{re.escape(name)}:start -->.*?<!-- bg:{re.escape(name)}:end -->", re.S)


def esc(s: str) -> str:
    return htmlmod.escape(s, quote=True)


def cat_slug(name: str) -> str:
    """'Romance & Chick Lit' -> 'romance-chick-lit' (same rule as patch_layout.py)."""
    s = name.lower().replace("&", " ")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def all_pages() -> list[Path]:
    """Every HTML page of the site, in a stable order."""
    return (sorted(ROOT.glob("*.html")) + sorted((ROOT / "category").glob("*.html"))
            + sorted((ROOT / "posts").glob("*.html")))


def is_stub(text: str) -> bool:
    """Meta-refresh redirect stubs left behind by rebuild_listings.py."""
    return 'http-equiv="refresh"' in text[:600]


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def body_word_count(text: str) -> int | None:
    """Words of review text in a post page (cover aside, scripts and embeds excluded)."""
    start = text.find('<div class="post-content">')
    end = text.find("<!-- bg:buyline:start -->", start)
    if start < 0 or end < 0:
        return None
    body = region_re("bookaside").sub("", text[start:end])
    body = re.sub(r"<(script|style|iframe)\b.*?</\1>", "", body, flags=re.S | re.I)
    plain = htmlmod.unescape(re.sub(r"<[^>]+>", " ", body))
    return len(re.findall(r"[A-Za-z0-9’']+", plain))


THIN_WORDS = 60  # posts with fewer body words are "thin": noindex, no AdSense

CANONICAL_RE = re.compile(r'<link (?:rel="canonical" href="([^"]*)"|href="([^"]*)" rel="canonical")\s*/?>')
DESCRIPTION_RE = re.compile(r'<meta (?:name="description" content="([^"]*)"|content="([^"]*)" name="description")\s*/?>')
TITLE_RE = re.compile(r"<title>(.*?)</title>", re.S)
NOINDEX_RE = re.compile(r'<meta (?:name="robots" content="noindex[^"]*"|content="noindex[^"]*" name="robots")\s*/?>')


def first_group(m):
    return next((g for g in m.groups() if g is not None), "") if m else None
