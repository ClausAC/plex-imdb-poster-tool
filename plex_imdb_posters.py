"""Local personal Plex poster overlays. No TMDb account or API key required."""
from __future__ import annotations

import csv
import getpass
import gzip
import hashlib
import html
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageChops, ImageStat, ImageOps

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE = DATA / "title.ratings.tsv.gz"
IMDB_URL = "https://datasets.imdbws.com/title.ratings.tsv.gz"
ATTRIBUTION = "Information courtesy of IMDb (https://www.imdb.com). Used with permission."
BASE = "http://127.0.0.1:32400"
VERSION = "1.1-community"
DESIGN = "badge-v1"
MAX_IMAGE = 40 * 1024 * 1024
MAX_XML = 64 * 1024 * 1024

class ToolError(Exception):
    pass

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def sha(data):
    return hashlib.sha256(data).hexdigest()

def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)

def write_json(path, obj):
    atomic(path, json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8"))

def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))

def token_from_registry():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Plex, Inc.\Plex Media Server") as key:
            token, _ = winreg.QueryValueEx(key, "PlexOnlineToken")
            if isinstance(token, str) and token.strip():
                return token.strip()
    except (ImportError, OSError):
        pass
    return getpass.getpass("Plex token not found in Registry. Paste it here (hidden): ").strip()

class Plex:
    def __init__(self, token):
        if not token:
            raise ToolError("No Plex token was found.")
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        self.headers = {
            "X-Plex-Token": token,
            "X-Plex-Client-Identifier": "local-imdb-poster-tool-v1",
            "X-Plex-Product": "Local IMDb Poster Tool",
            "X-Plex-Version": VERSION,
            "Accept": "application/xml",
        }
        ident = self.xml("/identity")
        machine_id = ident.get("machineIdentifier")
        if not machine_id:
            raise ToolError("Plex returned no server identifier.")
        self.store = DATA / "servers" / sha(machine_id.encode())[:24]
        self.store.mkdir(parents=True, exist_ok=True)
        self.sections = {}
        for d in self.xml("/library/sections").findall("Directory"):
            name, key = d.get("title"), d.get("key")
            if d.get("type") != "movie" or not name or not (key or "").isdigit():
                continue
            label = name if name not in self.sections else f"{name} (ID {key})"
            self.sections[label] = key

    def request(self, path, params=None, data=None, maxsize=MAX_XML):
        # Only authenticated requests to the local server. No token in URLs or logs.
        if not path.startswith("/") or path.startswith("//") or urllib.parse.urlsplit(path).netloc:
            raise ToolError("Unsafe Plex resource path.")
        url = BASE + path
        if params:
            url += ("&" if "?" in path else "?") + urllib.parse.urlencode(params)
        headers = dict(self.headers)
        if data is not None:
            headers["Content-Type"] = "application/octet-stream"
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            with self.opener.open(req, timeout=90) as response:
                raw = response.read(maxsize + 1)
                if len(raw) > maxsize:
                    raise ToolError("Plex response exceeds the safety size limit.")
                return raw
        except urllib.error.HTTPError as e:
            raise ToolError(f"Plex returned HTTP {e.code}.") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise ToolError(f"Plex connection failed ({type(e).__name__}).") from None

    def xml(self, path, params=None):
        try:
            return ET.fromstring(self.request(path, params))
        except ET.ParseError:
            raise ToolError("Plex returned an invalid XML response.") from None

    def movies(self, section, limit=None):
        offset, seen = 0, set()
        while True:
            xml = self.xml(f"/library/sections/{section}/all", {
                "type": 1, "includeGuids": 1, "X-Plex-Container-Start": offset,
                "X-Plex-Container-Size": 200,
            })
            batch = xml.findall("Video")
            if not batch:
                break
            new = 0
            for item in batch:
                key = item.get("ratingKey", "")
                if key.isdigit() and key not in seen:
                    seen.add(key)
                    new += 1
                    yield item
                    if limit and len(seen) >= limit:
                        return
            if not new:
                raise ToolError("Plex repeated a page; scan stopped rather than risk missing titles.")
            offset += len(batch)
            total = xml.get("totalSize")
            if total and total.isdigit() and offset >= int(total):
                break
            if not total and len(batch) < 200:
                break

    def detail(self, key):
        if not str(key).isdigit():
            raise ToolError("Invalid movie key.")
        d = self.xml(f"/library/metadata/{key}", {"includeGuids": 1}).find("Video")
        if d is None or d.get("type") != "movie" or d.get("ratingKey") != str(key):
            raise ToolError("Movie no longer exists or is not a movie.")
        return d

    def poster(self, item):
        path = item.get("thumb", "")
        if not path.startswith("/library/metadata/") or "//" in path or ".." in path:
            raise ToolError("Movie has no usable local poster.")
        raw = self.request(path, {"_": time.time_ns()}, maxsize=MAX_IMAGE)
        image_from(raw)  # Verify actual image; don't back up an error page.
        return raw

    def upload(self, key, data):
        if not str(key).isdigit():
            raise ToolError("Invalid movie key.")
        self.request(f"/library/metadata/{key}/posters", data=data)

def imdb_id(item):
    ids = set()
    for raw in [item.get("guid", "")] + [g.get("id", "") for g in item.findall("Guid")]:
        m = re.fullmatch(r"(?:imdb|com\.plexapp\.agents\.imdb)://(tt\d+)(?:\?.*)?", raw)
        if m:
            ids.add(m.group(1))
    return next(iter(ids)) if len(ids) == 1 else None

def resolution(item):
    levels = {"sd": 1, "480": 1, "576": 1, "720": 2, "1080": 3, "1440": 4, "4k": 5, "2160": 5, "8k": 6, "4320": 6}
    found = [levels.get(m.get("videoResolution", "").lower().rstrip("pi"), 0) for m in item.findall("Media")]
    return {1:"SD", 2:"720p", 3:"1080p", 4:"1440p", 5:"4K", 6:"8K"}.get(max(found, default=0), "")

def load_ratings(path, wanted):
    matches = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f, delimiter="\t")
        if reader.fieldnames != ["tconst", "averageRating", "numVotes"]:
            raise ToolError("IMDb ratings file has an unexpected schema.")
        for row in reader:
            ident = row.get("tconst")
            if ident not in wanted:
                continue
            try:
                value = float(row["averageRating"])
                votes = int(row["numVotes"])
                if 1 <= value <= 10 and votes > 0:
                    matches[ident] = f"{value:.1f}"
            except (ValueError, TypeError):
                continue
    return matches

def ratings_for(wanted):
    DATA.mkdir(exist_ok=True)
    fresh = CACHE.exists() and time.time() - CACHE.stat().st_mtime < 24 * 3600
    if fresh:
        print("Reading the locally cached IMDb ratings...")
        try:
            return load_ratings(CACHE, wanted)
        except (OSError, EOFError, ValueError, ToolError):
            print("Cache unreadable. Downloading a fresh copy.")
    tmp = CACHE.with_suffix(".download")
    print("Downloading the free IMDb ratings dataset (first run or cache older than a day)...")
    try:
        req = urllib.request.Request(IMDB_URL, headers={"User-Agent": "LocalIMDbPosterTool/1.0"})
        with urllib.request.urlopen(req, timeout=90) as source, tmp.open("wb") as dest:
            size = 0
            while chunk := source.read(1024 * 1024):
                size += len(chunk)
                if size > 250 * 1024 * 1024:
                    raise ToolError("IMDb download exceeds the expected size limit.")
                dest.write(chunk)
        matches = load_ratings(tmp, wanted)  # validate compressed file before replacing cache
        os.replace(tmp, CACHE)
        print(f"IMDb ratings downloaded ({size / (1024*1024):.1f} MB).")
        return matches
    except (OSError, EOFError, ValueError, ToolError) as e:
        print(f"IMDb download/validation failed ({type(e).__name__}).")
        if CACHE.exists():
            print("No Plex changes made. Older cache kept; rerun when internet is available.")
        raise ToolError("Unable to read a fresh ratings dataset.") from None
    finally:
        tmp.unlink(missing_ok=True)

def image_from(raw):
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.width * im.height > 50_000_000 or min(im.size) < 60:
                raise ToolError("Poster dimensions are outside the safe range.")
            return ImageOps.exif_transpose(im).convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ToolError("Poster is not a supported image.") from None

def font(size):
    candidates = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "arialbd.ttf", "DejaVuSans-Bold.ttf"]
    for name in candidates:
        try:
            return ImageFont.truetype(str(name), size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)

def render(raw, rating, res):
    im = image_from(raw)
    # Retain aspect ratio, cap very large source images; originals saved independently.
    im.thumbnail((1800, 2700), Image.Resampling.LANCZOS)
    w, h = im.size
    d = ImageDraw.Draw(im)
    size = max(10, round(w * .048))
    f = font(size)
    margin, pad = max(3, round(w * .026)), max(3, round(w * .021))
    y = margin
    def badge(txt, right, fill, color):
        box = d.textbbox((0, 0), txt, font=f)
        bw, bh = box[2] - box[0] + pad*2, box[3] - box[1] + pad*2
        x = w - margin - bw if right else margin
        d.rounded_rectangle((x, y+2, x+bw+2, y+bh+4), radius=max(3, pad//2), fill="#111111")
        d.rounded_rectangle((x, y, x+bw, y+bh), radius=max(3, pad//2), fill=fill)
        d.text((x+pad-box[0], y+pad-box[1]), txt, fill=color, font=f)
    badge("IMDb " + rating, True, "#F5C518", "#121212")
    if res:
        badge(res, False, "#171C25", "#FFFFFF")
    out = io.BytesIO()
    im.save(out, format="JPEG", quality=94, subsampling=0)
    return out.getvalue()

def distance(a, b):
    x = image_from(a).resize((96, 144), Image.Resampling.LANCZOS)
    y = image_from(b).resize((96, 144), Image.Resampling.LANCZOS)
    return sum(ImageStat.Stat(ImageChops.difference(x, y)).mean) / 3

def state_paths(plex, key):
    folder = plex.store / "originals" / str(key)
    return folder, folder / "state.json", folder / "original.image"

def existing(plex, item, current):
    folder, statefile, original = state_paths(plex, item.get("ratingKey"))
    if not statefile.exists():
        if original.exists():
            raise ToolError("Orphan backup found; skipping for safety.")
        return None, current
    state = read_json(statefile)
    if state.get("imdb") != imdb_id(item) or state.get("key") != item.get("ratingKey"):
        raise ToolError("Movie identity differs from the stored backup; skipping.")
    raw = original.read_bytes()
    if sha(raw) != state.get("original_sha"):
        raise ToolError("Original backup is damaged; skipping.")
    status = state.get("status")
    if status not in ("applied", "restored"):
        raise ToolError("Previous write did not finish; restore/review required.")
    if sha(current) != state.get("current_sha"):
        raise ToolError("Poster changed outside this tool; skipping to protect it.")
    return state, raw

def candidate(plex, item, rating, include_resolution=True):
    cur = plex.poster(item)
    state, original = existing(plex, item, cur)
    res = resolution(item) if include_resolution else ""
    sig = [DESIGN, rating, res]
    if state and state["status"] == "applied" and state.get("signature") == sig:
        return None
    return {"item": item, "current": cur, "original": original, "output": render(original, rating, res), "signature": sig}

def confirmed_image(plex, key, expected, previous):
    # Plex can re-encode uploaded images. Verify visually against the expected image.
    for attempt in range(4):
        if attempt:
            time.sleep(1.5)
        got = plex.poster(plex.detail(key))
        if sha(got) != sha(previous):
            expected_dist = distance(got, expected)
            previous_dist = distance(got, previous)
            if expected_dist < 9 and expected_dist <= previous_dist + .10:
                return got
    raise ToolError("Plex did not return a clearly verified updated poster. Backup retained; review/restore required.")

def apply_one(plex, plan):
    item = plan["item"]
    key = item.get("ratingKey")
    now = plex.detail(key)
    if imdb_id(now) != imdb_id(item) or now.get("librarySectionID", item.get("librarySectionID")) != item.get("librarySectionID"):
        raise ToolError("Movie identity changed during the preview.")
    current = plex.poster(now)
    if sha(current) != sha(plan["current"]):
        raise ToolError("Poster changed after preview; skipping.")
    state, original = existing(plex, now, current)
    if sha(original) != sha(plan["original"]):
        raise ToolError("Original changed after preview; skipping.")
    folder, statefile, original_path = state_paths(plex, key)
    if state is None:
        import shutil
        if shutil.disk_usage(plex.store).free < max(256 * 1024 * 1024, len(original) * 3):
            raise ToolError("Not enough free space to safely back up posters.")
        atomic(original_path, original)
        state = {"key": key, "imdb": imdb_id(now), "title": now.get("title", ""), "original_sha": sha(original)}
    # Save a durable journal BEFORE touching Plex. A failed write is not retried blindly.
    state.update(status="pending", current_sha=sha(current), signature=plan["signature"], pending_sha=sha(plan["output"]))
    write_json(statefile, state)
    plex.upload(key, plan["output"])
    got = confirmed_image(plex, key, plan["output"], current)
    state.update(status="applied", current_sha=sha(got))
    write_json(statefile, state)

def matching_movies(plex, section_ids, preview=False):
    items = []
    for section in section_ids:
        print(f"Scanning Plex library {section}...")
        for item in plex.movies(section, limit=80 if preview else None):
            if not imdb_id(item):
                try:
                    item = plex.detail(item.get("ratingKey", ""))
                except ToolError:
                    pass
            if imdb_id(item):
                items.append(item)
        print(f"  {len(items)} identifiable titles so far.")
    return items

def preview_page(plex, plans):
    folder = plex.store / "preview"
    folder.mkdir(parents=True, exist_ok=True)
    cards = []
    for p in plans:
        item = p["item"]
        key = item.get("ratingKey")
        # Display local images as JPEG for broad browser compatibility.
        orig = image_from(p["current"])
        b = io.BytesIO()
        orig.save(b, format="JPEG", quality=87)
        atomic(folder / f"{key}-before.jpg", b.getvalue())
        atomic(folder / f"{key}-after.jpg", p["output"])
        title = html.escape(f"{item.get('title','')} ({item.get('year','')})")
        cards.append(f'<section><h2>{title}</h2><div class="pair"><figure><img src="{key}-before.jpg"><figcaption>Current</figcaption></figure><figure><img src="{key}-after.jpg"><figcaption>Proposed · IMDb {p["signature"][1]}</figcaption></figure></div></section>')
    page = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Plex poster preview</title><style>
    *{box-sizing:border-box}body{font:16px Arial,sans-serif;color:#eee;background:#11161e;margin:0;padding:32px}main{max-width:1150px;margin:auto}h1{font-size:32px;margin-bottom:8px}p{color:#b8c0ce}section{background:#1b2330;border:1px solid #343e4e;padding:20px;border-radius:12px;margin:20px 0}h2{font-size:20px;margin:0 0 15px}.pair{display:grid;grid-template-columns:1fr 1fr;gap:20px;max-width:650px}figure{margin:0}img{display:block;width:100%;height:auto;border-radius:6px}figcaption{padding-top:8px;color:#cbd5e1}a{color:#f5c518}@media(max-width:600px){body{padding:12px}.pair{gap:10px}}
    </style><main><h1>IMDb poster preview</h1><p>Local preview only. Plex has not been changed. Compare your current and proposed posters before approving the test.</p>""" + "".join(cards) + f"<p>{html.escape(ATTRIBUTION)}</p></main></html>"
    path = folder / "index.html"
    atomic(path, page.encode("utf-8"))
    print(f"Preview saved to: {path}")
    if os.name == "nt":
        try:
            os.startfile(str(path))
        except OSError:
            print("Open the file above in your browser manually.")

def choose(plex):
    available = sorted(plex.sections.items(), key=lambda pair: pair[0].casefold())
    if not available:
        raise ToolError("No movie libraries found; no changes made.")
    print("\nChoose one or more movie libraries:")
    for i, (name, _) in enumerate(available, 1):
        print(f"  {i}. {name}")
    print("  A. All listed movie libraries")
    ans = input("Library number(s), separated by commas (Enter = first): ").strip().upper() or "1"
    if ans == "A":
        return [key for _, key in available]
    selections = [part.strip() for part in ans.split(",")]
    if all(part.isdigit() and 1 <= int(part) <= len(available) for part in selections):
        return list(dict.fromkeys(available[int(part)-1][1] for part in selections))
    raise ToolError("Invalid library choice.")

def interrupted(plex, key):
    _, statefile, _ = state_paths(plex, key)
    try:
        return statefile.exists() and read_json(statefile).get("status") in ("pending", "restore_pending")
    except (OSError, ValueError):
        return True

def apply_plans(plex, plans):
    counts = Counter()
    for plan in plans:
        title = plan["item"].get("title", "")
        try:
            apply_one(plex, plan)
            counts["applied"] += 1
            print(f"  Updated: {title}")
        except (ToolError, OSError, ValueError) as e:
            counts["skipped/error"] += 1
            print(f"  Skipped/error: {title} — {e if isinstance(e, ToolError) else type(e).__name__}")
            if interrupted(plex, plan["item"].get("ratingKey")):
                print("A poster upload could not be verified. Stopping to avoid further changes.")
                break
    print("Result:", dict(counts))
    return counts

def run_preview(plex):
    sections = choose(plex)
    use_res = input("Add resolution badges too? [Y/n]: ").strip().lower() != "n"
    items = matching_movies(plex, sections, preview=True)
    ratings = ratings_for({imdb_id(i) for i in items})
    plans = []
    for item in items:
        rating = ratings.get(imdb_id(item))
        if not rating:
            continue
        try:
            item = plex.detail(item.get("ratingKey"))
            if ratings.get(imdb_id(item)) != rating:
                continue
            plan = candidate(plex, item, rating, use_res)
            if plan:
                plans.append(plan)
                print(f"  Preview: {item.get('title')} — IMDb {rating}")
        except (ToolError, OSError, ValueError) as e:
            print(f"  Skipped: {item.get('title')} — {e if isinstance(e, ToolError) else type(e).__name__}")
        if len(plans) >= 5:
            break
    if not plans:
        print("No new eligible posters found in the first 80 movies per selected library. Nothing changed.")
        return
    preview_page(plex, plans)
    print(f"\nReview the {len(plans)} proposed poster(s) in the browser.")
    if input("Type APPLY TEST to upload just these posters, or press Enter to leave Plex untouched: ").strip() != "APPLY TEST":
        print("Preview only. No Plex changes made.")
        return
    counts = apply_plans(plex, plans)
    if counts["applied"] and not counts["skipped/error"]:
        write_json(plex.store / "test-complete.json", {"verified": counts["applied"]})

def run_all(plex):
    if not (plex.store / "test-complete.json").exists():
        print("Complete an approved, verified preview test before applying all posters.")
        return
    sections = choose(plex)
    print("This mode can update thousands of posters. Existing originals are kept locally.")
    print("Run and inspect the five-movie test first. Allow several GB of free disk space.")
    use_res = input("Add resolution badges too? [Y/n]: ").strip().lower() != "n"
    if input("Type APPLY ALL to continue, or press Enter to cancel: ").strip() != "APPLY ALL":
        print("Cancelled. No changes made.")
        return
    items = matching_movies(plex, sections)
    ratings = ratings_for({imdb_id(i) for i in items})
    counts = Counter()
    print(f"{len(items)} identified movies; {sum(imdb_id(i) in ratings for i in items)} have IMDb ratings.")
    for idx, item in enumerate(items, 1):
        rating = ratings.get(imdb_id(item))
        if rating is None:
            counts["no rating"] += 1
            continue
        try:
            item = plex.detail(item.get("ratingKey"))
            rating = ratings.get(imdb_id(item))
            if rating is None:
                counts["no rating"] += 1
                continue
            plan = candidate(plex, item, rating, use_res)
            if plan is None:
                counts["unchanged"] += 1
                continue
            apply_one(plex, plan)
            counts["applied"] += 1
            print(f"[{idx}/{len(items)}] Updated: {item.get('title')}")
        except (ToolError, OSError, ValueError) as e:
            counts["skipped/error"] += 1
            print(f"[{idx}/{len(items)}] Skipped/error: {item.get('title')} — {e if isinstance(e, ToolError) else type(e).__name__}")
            if interrupted(plex, item.get("ratingKey")):
                print("Unverified or interrupted poster write found. Stopping to protect remaining posters.")
                break
        if idx % 50 == 0:
            print("Progress:", idx, "/", len(items), dict(counts))
    print("Result:", dict(counts))

def restore(plex):
    files = sorted(plex.store.glob("originals/*/state.json"))
    records = []
    for file in files:
        try:
            state = read_json(file)
            if state.get("status") in ("applied", "pending", "restore_pending"):
                records.append((file, state))
        except (OSError, ValueError):
            print("Unreadable state file skipped:", file.parent.name)
    if not records:
        print("No tracked poster changes to restore.")
        return
    print(f"{len(records)} saved original(s) can be considered for restoration.")
    if input("Type RESTORE to restore tracked posters (externally changed posters are skipped): ").strip() != "RESTORE":
        print("Cancelled.")
        return
    pending_ok = False
    if any(s.get("status") != "applied" for _, s in records):
        pending_ok = input("Some writes were interrupted. Type RESTORE PENDING to also restore their backups, even if current art changed: ").strip() == "RESTORE PENDING"
    counts = Counter()
    for statefile, state in records:
        title = state.get("title", "")
        try:
            key = state["key"]
            if str(key) != statefile.parent.name or not str(key).isdigit():
                raise ToolError("Backup key does not match its folder.")
            item = plex.detail(key)
            if imdb_id(item) != state.get("imdb"):
                raise ToolError("Movie identity changed.")
            current = plex.poster(item)
            raw = (statefile.parent / "original.image").read_bytes()
            if sha(raw) != state.get("original_sha"):
                raise ToolError("Backup checksum failed.")
            if state["status"] == "applied" and sha(current) != state.get("current_sha"):
                raise ToolError("Current poster changed outside this tool.")
            if state["status"] != "applied" and not pending_ok:
                raise ToolError("Interrupted write not approved for restoration.")
            if distance(current, raw) < .03:
                got = current
            else:
                state.update(status="restore_pending")
                write_json(statefile, state)
                plex.upload(key, raw)
                got = confirmed_image(plex, key, raw, current)
            state.update(status="restored", current_sha=sha(got))
            write_json(statefile, state)
            counts["restored"] += 1
            print("Restored:", title)
        except (ToolError, OSError, ValueError, KeyError) as e:
            counts["skipped/error"] += 1
            print(f"Skipped/error: {title} — {e if isinstance(e, ToolError) else type(e).__name__}")
    print("Restore result:", dict(counts))

def main():
    print("=" * 60)
    print(f" PLEX IMDb POSTER TOOL  |  {VERSION}  |  Personal use only")
    print("=" * 60)
    print(ATTRIBUTION)
    print("Only local Plex posters are changed, never video files.")
    DATA.mkdir(exist_ok=True)
    with (DATA / "run.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            if not lock.read(1):
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise ToolError("Another tool instance is running.") from None
        else:
            import fcntl
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise ToolError("Another tool instance is running.") from None
        plex = Plex(token_from_registry())
        print("\nConnected to local Plex. Movie libraries:", ", ".join(plex.sections))
        while True:
            print("\n1. Preview / optional five-movie test (recommended first)")
            print("2. Apply or update all posters in selected library")
            print("3. Restore backed-up originals")
            print("4. Exit")
            answer = input("Choose [1-4]: ").strip() or "1"
            try:
                if answer == "1":
                    run_preview(plex)
                elif answer == "2":
                    run_all(plex)
                elif answer == "3":
                    restore(plex)
                elif answer == "4":
                    return
                else:
                    print("Choose 1, 2, 3 or 4.")
            except ToolError as e:
                print("Stopped:", e)
            except (OSError, ValueError) as e:
                print("Stopped:", type(e).__name__, "(no credential details printed).")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped. Saved backups and completed changes are preserved.")
    except ToolError as e:
        print("Stopped:", e)
        sys.exit(1)
    except Exception as e:
        print("Stopped:", type(e).__name__, "(no credential details printed).")
        sys.exit(1)
