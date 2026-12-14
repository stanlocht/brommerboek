#!/usr/bin/env python3
"""Snapshot the live Brommerboek into static files for GitHub Pages.

Reads only the public JSON API (no login, no box access) and writes:

  archive/data/*.json         the API responses the static frontend reads
                              (committed — small, diffable, hand-editable)
  archive/media/...           every /media/* file the data references
                              (NOT committed — ~400 MB; ship it as the
                              `archive-media` release asset, see
                              docs/STATIC.md)

Usage:
  python3 scripts/export_static.py [--api https://brommerboek.nl] [--no-media]

Stdlib only. Idempotent: media files that already exist with the right size
are not downloaded again.
"""

from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import json
import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "archive"
DATA = OUT / "data"
MEDIA = OUT / "media"
UA = {"User-Agent": "brommerboek-static-export"}


def get(base: str, path: str):
    req = urllib.request.Request(f"{base}/api/v1/{path}", headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def write(name: str, obj) -> None:
    p = DATA / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n")


def media_paths(obj, found: set[str]) -> None:
    if isinstance(obj, str):
        if obj.startswith("/media/"):
            found.add(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            media_paths(v, found)
    elif isinstance(obj, list):
        for v in obj:
            media_paths(v, found)


def download(base: str, path: str) -> tuple[str, int]:
    dest = OUT / path.lstrip("/")
    req = urllib.request.Request(f"{base}{path}", headers=UA)
    with urllib.request.urlopen(req, timeout=300) as r:
        size = int(r.headers.get("Content-Length") or -1)
        if dest.exists() and dest.stat().st_size == size:
            return path, 0
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        with open(tmp, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        tmp.replace(dest)
    return path, dest.stat().st_size


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="https://brommerboek.nl")
    ap.add_argument("--no-media", action="store_true")
    ap.add_argument(
        "--media-only",
        action="store_true",
        help="download the media archive/data/*.json references; touch no JSON",
    )
    a = ap.parse_args()
    base = a.api.rstrip("/")
    if a.media_only:
        found: set[str] = set()
        for f in DATA.rglob("*.json"):
            media_paths(json.loads(f.read_text()), found)
        return fetch_media(base, found)

    stops = get(base, "stops/")
    stats = get(base, "stops/stats")
    trip = get(base, "trip/")
    flags = get(base, "map-flags/")
    tracks = get(base, "location/tracks")
    try:
        ridden = get(base, "location/ridden")
    except Exception:  # tracker off → no live part, like the app itself
        ridden = None

    # "Days on the road" is computed against *today* server-side; a frozen
    # archive must stop counting. End the trip at the last thing we know of
    # it: the tracker's last fix after the final stop, else the final stop.
    dates = [s["date"] for s in stops["data"] if s.get("type") != "preparation"]
    if dates:
        end = max(dates)
        if ridden and ridden.get("fix_time"):
            end = max(end, ridden["fix_time"][:10])
        dep = dt.date.fromisoformat(min(dates))
        stats["days"] = (dt.date.fromisoformat(end) - dep).days + 1
        stats["end_date"] = end

    write("stops.json", stops)
    write("stats.json", stats)
    write("trip.json", trip)
    write("map-flags.json", flags)
    write("tracks.json", tracks)
    write("ridden.json", ridden)

    found: set[str] = set()
    media_paths(stops, found)
    for s in stops["data"]:
        sid = s["id"]
        comments = get(base, f"stops/{sid}/comments")
        honks = get(base, f"stops/{sid}/honks")
        write(f"comments/{sid}.json", comments)
        write(f"honks/{sid}.json", honks)
        media_paths(comments, found)

    meta = {
        "exported_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "source": base,
        "stops": len(stops["data"]),
        "media_files": len(found),
    }
    write("meta.json", meta)
    print(json.dumps(meta), file=sys.stderr)

    if a.no_media:
        return 0
    return fetch_media(base, found)


def fetch_media(base: str, found: set[str]) -> int:
    total = 0
    with cf.ThreadPoolExecutor(8) as pool:
        for path, n in pool.map(lambda p: download(base, p), sorted(found)):
            total += n
            if n:
                print(f"  {n / 1e6:7.1f} MB  {path}", file=sys.stderr)
    print(f"downloaded {total / 1e6:.1f} MB new media", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
