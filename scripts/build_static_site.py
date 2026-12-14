#!/usr/bin/env python3
"""Turn a `VITE_STATIC=1 vite build` into a complete GitHub Pages site.

  python3 scripts/build_static_site.py frontend/dist \
      [--site-url https://brommerboek.nl] [--cname brommerboek.nl]

Adds, next to the Vite output:
  data/            archive/data/*.json (what the static api.ts reads)
  media/           archive/media/** (photos/videos/thumbnails, when present)
  404.html         copy of index.html: Pages serves it for any unknown path,
                   so the SPA can route /logboek, /stempels, ?stop=… itself
  logboek/, stempels/  index.html copies so those deep links answer 200
  s/<id>/index.html    per-stop share pages with Open Graph tags (replaces
                   the backend's /s/<id> route — crawlers don't run JS)
  CNAME            custom domain for GitHub Pages
  .nojekyll        serve files/folders as-is

Stdlib only; mirrors backend/app/api/routes/share.py.
"""

from __future__ import annotations

import argparse
import html
import json
import pathlib
import shutil
import sys
import textwrap

ROOT = pathlib.Path(__file__).resolve().parent.parent
ARCHIVE = ROOT / "archive"
SPA_ROUTES = ["logboek", "stempels"]


def pick_cover(media: list[dict]) -> dict | None:
    items = [m for m in media or [] if isinstance(m, dict)]
    for item in items:
        if item.get("cover"):
            return item
    for item in items:
        if item.get("url"):
            return item
    return items[0] if items else None


def share_page(stop: dict, origin: str, base: str) -> str:
    story = " ".join((stop.get("story") or "").split())
    desc = (
        textwrap.shorten(story, width=160, placeholder="…")
        if story
        else f"{stop['place']}, {stop['country']}"
    )
    title = html.escape(stop.get("title") or stop["place"])
    item = pick_cover(stop.get("media") or [])
    img = (item.get("thumb") or item.get("url")) if item else None
    if img and not img.startswith(("http://", "https://")):
        img = origin + base.rstrip("/") + img
    image_tag = (
        f'<meta property="og:image" content="{html.escape(img)}">' if img else ""
    )
    url = html.escape(f"{origin}{base}s/{stop['id']}")
    target = html.escape(f"{base}?stop={stop['id']}")
    return f"""<!doctype html>
<html lang="nl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} — Brommerboek</title>
<meta property="og:title" content="{title}">
<meta property="og:description" content="{html.escape(desc)}">
<meta property="og:type" content="article">
<meta property="og:url" content="{url}">
{image_tag}
<meta name="twitter:card" content="summary_large_image">
</head>
<body>
<script>location.replace("{target}")</script>
<noscript><a href="{target}">bekijk deze stop in het brommerboek</a></noscript>
</body>
</html>
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dist", type=pathlib.Path)
    ap.add_argument("--site-url", default="https://brommerboek.nl")
    ap.add_argument("--base", default="/", help="same as VITE_BASE")
    ap.add_argument("--cname", default="brommerboek.nl", help="'' for none")
    a = ap.parse_args()
    dist: pathlib.Path = a.dist
    origin = a.site_url.rstrip("/")
    base = a.base if a.base.endswith("/") else a.base + "/"

    index = dist / "index.html"
    if not index.exists():
        print(f"{index} missing — run the Vite build first", file=sys.stderr)
        return 1

    shutil.copytree(ARCHIVE / "data", dist / "data", dirs_exist_ok=True)
    media = ARCHIVE / "media"
    if media.is_dir() and any(media.iterdir()):
        shutil.copytree(media, dist / "media", dirs_exist_ok=True)
    else:
        print("warning: archive/media is empty — photos will 404", file=sys.stderr)

    shutil.copyfile(index, dist / "404.html")
    for route in SPA_ROUTES:
        (dist / route).mkdir(exist_ok=True)
        shutil.copyfile(index, dist / route / "index.html")

    stops = json.loads((ARCHIVE / "data" / "stops.json").read_text())["data"]
    for stop in stops:
        d = dist / "s" / stop["id"]
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(share_page(stop, origin, base))

    if a.cname:
        (dist / "CNAME").write_text(a.cname + "\n")
    (dist / ".nojekyll").write_text("")
    print(f"static site ready in {dist} ({len(stops)} share pages)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
