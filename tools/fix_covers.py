#!/usr/bin/env python3
"""Local cover housekeeping.  No network. Needs Pillow (pip install pillow). Idempotent.

  1. Stops hotlinking covers listed in LOCALISE: covers.json and every page
     that shows the hotlinked URL are pointed at the copy in assets/covers/.
  2. Resizes local covers wider than 600px down to 600px (JPEG quality 82,
     PNG kept as PNG). Covers are shown at 180px or less, so 600px is plenty.
  3. Deletes the files in ORPHANS, but only after a search of every HTML,
     JSON, JS, CSS, Python and text file in the repo finds no reference.
  4. Prints where the covers come from (for the owner's cover-image decision).

Usage: python3 tools/fix_covers.py
"""
from __future__ import annotations

import re
from collections import Counter

from PIL import Image

from bglib import ROOT, all_pages, dump_json, load_json, read_text, rel, write_if_changed

MAX_WIDTH = 600
JPEG_QUALITY = 82

# slug -> (hotlinked URL, local file, cover_source value to record)
LOCALISE = {
    "brad-the-impaler-by-sating": (
        "https://aethonbooks.com/wp-content/uploads/sites/7/2025/10/81z6S6-RvL.jpg",
        "/assets/covers/brad-the-impaler-by-sating.jpg",
        "publisher_site_local"),
}
ORPHANS = [
    "assets/covers/8-bit-bastards-level-2-by-mason.jpg",
    "assets/covers/apocalypse-z-beginning-end-loureiro.jpg",
    "assets/games/amazon-luna.png",
    "assets/games/football-gm.png",
    "assets/games/retro-bowl.png",
]
TEXT_SUFFIXES = {".html", ".json", ".js", ".css", ".py", ".txt", ".xml", ".webmanifest", ".md", ".yml", ".svg"}


def repo_text_files():
    for path in ROOT.rglob("*"):
        if path.is_file() and path.suffix in TEXT_SUFFIXES and ".git" not in path.parts \
                and path.name != "fix_covers.py" and "__pycache__" not in path.parts:
            yield path


def main() -> None:
    covers = load_json("covers.json")

    # 1. hotlinks -> local copies
    pages = 0
    for slug, (remote, local, source) in LOCALISE.items():
        if not (ROOT / local.lstrip("/")).exists():
            print(f"SKIP {slug}: {local} does not exist")
            continue
        entry = covers.get(slug) or {}
        if entry.get("cover") == remote:
            entry["cover"] = local
            entry["cover_source"] = source
        for path in all_pages():
            text = read_text(path)
            if remote in text:
                pages += write_if_changed(path, text.replace(remote, local), text)
    changed = dump_json("covers.json", covers)
    print(f"hotlinked covers pointed at local files: covers.json {'written' if changed else 'unchanged'}, "
          f"pages rewritten: {pages}")

    # 2. resize oversized local covers
    resized = []
    for path in sorted((ROOT / "assets" / "covers").iterdir()):
        if path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
            continue
        with Image.open(path) as im:
            w, h = im.size
            if w <= MAX_WIDTH:
                continue
            out = im.resize((MAX_WIDTH, round(h * MAX_WIDTH / w)), Image.LANCZOS)
            before = path.stat().st_size
            if path.suffix.lower() in (".jpg", ".jpeg"):
                out.convert("RGB").save(path, "JPEG", quality=JPEG_QUALITY, optimize=True, progressive=True)
            else:
                out.save(path, optimize=True)
        resized.append(f"{rel(path)} {w}x{h} -> {out.size[0]}x{out.size[1]}, "
                       f"{before // 1024} KB -> {path.stat().st_size // 1024} KB")
    print(f"local covers resized to {MAX_WIDTH}px wide: {len(resized)}")
    for line in resized:
        print(f"  {line}")

    # 3. orphans
    corpus = None
    deleted = []
    for name in ORPHANS:
        path = ROOT / name
        if not path.exists():
            continue
        if corpus is None:
            corpus = [(p, read_text(p)) for p in repo_text_files()]
        base = path.name
        users = [rel(p) for p, text in corpus if base in text]
        if users:
            print(f"KEPT {name}: referenced by {users[:5]}")
        else:
            path.unlink()
            deleted.append(name)
    print(f"orphan assets deleted: {len(deleted)} {deleted}")

    # 4. where covers come from
    kinds = Counter()
    for entry in covers.values():
        url = (entry or {}).get("cover") or ""
        if not url:
            kinds["no cover"] += 1
        elif url.startswith("/"):
            kinds["local file"] += 1
        elif "/images/P/" in url:
            kinds["Amazon image CDN (/images/P/)"] += 1
        else:
            kinds[re.sub(r"^https?://([^/]+)/.*", r"\1", url)] += 1
    print("cover sources: " + ", ".join(f"{k} {v}" for k, v in kinds.most_common()))


if __name__ == "__main__":
    main()
