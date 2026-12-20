"""Bulk import of places from Wikidata and Wikimedia Commons into content.json.

Maintainer tool, not run by CI. Needs Python 3.11+ and Pillow (`pip install Pillow`).

    python scripts/bulk/bulk.py fetch     # Wikidata + Commons metadata -> .cache/candidates.json
    python scripts/bulk/bulk.py images    # download and shrink the photos (resumable)
    python scripts/bulk/bulk.py merge     # add the places to content.json
    python scripts/bulk/bulk.py sheet <topic>   # contact sheet for a visual check

Each theme in themes.json is a list of Wikidata classes (P31) or a ready SPARQL pattern. For
every class the best-known items (most Wikipedia sitelinks) with a Swedish label, coordinates
and a photo are taken. Photos must be JPEG with an allowed licence and a named author; they
are stored at most 1024x768, so the repository stays small. Places already in content.json
(or within 300 m of one) are skipped, so re-running only adds new places.
"""

from __future__ import annotations

import io
import json
import math
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / ".cache"
THEMES = Path(__file__).with_name("themes.json")
CONTENT = ROOT / "content.json"
IMAGES = ROOT / "images"

USER_AGENT = "NarmastVinnerContentBuilder/1.0 (https://github.com/tubalainen/narmast-vinner-content)"
MAX_W, MAX_H, QUALITY = 1024, 768, 70
WORLD = [[-60, -180], [78, 180]]
REGION_ORDER = ["europa", "afrika", "asien", "amerika", "oceanien"]
NORDIC = {"SE", "NO", "DK", "FI", "IS"}
ALLOWED_LICENSE = re.compile(
    r"^(cc0( 1\.0)?|public domain|pd([- ].*)?|cc by(-sa)? \d\.\d( [a-z-]+)?)$", re.I
)
BAD_FILE = re.compile(
    r"(map|karte|karta|kart|logo|flag|flagga|coat.of.arms|wappen|vapen|sign|skylt|plan|"
    r"diagram|locator|location|lageplan|stamp|frimärke|banknote|svg|seal|emblem|poster)",
    re.I,
)


# ---------------------------------------------------------------- HTTP


def get(url: str, attempts: int = 8) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == attempts - 1:
                raise
            if error.code == 500 and attempt >= 1:  # a query timeout: retrying will not help
                raise
            wait = int(error.headers.get("Retry-After") or 0) or 5 * 2**attempt
            print(f"  {error.code}, waiting {min(wait, 180)} s", flush=True)
            time.sleep(min(wait, 180))
        except (urllib.error.URLError, TimeoutError):
            if attempt == attempts - 1:
                raise
            time.sleep(5 * 2**attempt)
    raise RuntimeError("unreachable")


def sparql(query: str) -> list[dict]:
    url = "https://query.wikidata.org/sparql?" + urllib.parse.urlencode(
        {"format": "json", "query": query}
    )
    time.sleep(2)
    return json.loads(get(url))["results"]["bindings"]


# ---------------------------------------------------------------- helpers


def strip_html(html: str) -> str:
    text = re.sub(r"<[^>]*>", " ", html)
    for a, b in (("&amp;", "&"), ("&quot;", '"'), ("&#039;", "'"), ("&#39;", "'"),
                 ("&nbsp;", " "), ("&#160;", " ")):
        text = text.replace(a, b)
    text = re.sub(r"\(\s*talk\s*\)", "", text, flags=re.I)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([,.;:)])", r"\1", text)
    return text.replace("( ", "(").strip()


def clean_author(artist: str, credit: str) -> str | None:
    for raw in (artist, credit):
        text = strip_html(raw or "")
        text = re.split(r"\s*(?:;|\s/\s|\n)\s*", text)[0].strip(" .,-")
        if not text or re.fullmatch(r"(unknown|anonymous|okänd|own work|.*\bown work\b.*)", text, re.I):
            continue
        if len(text) > 80:
            continue
        return text
    return None


def slug(text: str) -> str:
    text = text.lower().replace("å", "a").replace("ä", "a").replace("ö", "o")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:60].strip("-") or "plats"


def in_bounds(bounds, lat, lon) -> bool:
    (s, w), (n, e) = bounds
    if lat < s or lat > n:
        return False
    return w <= lon <= e or w <= lon + 360 <= e


def region_of(lat: float, lon: float) -> str:
    if (lat < -10 and lon > 112) or (lat < 0 and lon < -100):
        return "oceanien"
    if lon < -25:
        return "amerika"
    if lat >= 36 and -25 < lon < 40:
        return "europa"
    if lat < 36 and -20 < lon < 52 and not (lon > 34 and lat > 13):
        return "afrika"
    return "asien"


def distance_km(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


# ---------------------------------------------------------------- fetch


def theme_query(spec: dict, limit: int) -> str:
    pattern = spec.get("pattern") or "VALUES ?class { %s } ?item wdt:P31 ?class." % " ".join(
        f"wd:{q}" for q in spec["classes"]
    )
    # labelFallback: languages to take the name from when there is no Swedish label (a ship's
    # or a water tower's own name is the same in every language).
    langs = ["sv"] + spec.get("labelFallback", [])
    if len(langs) == 1:
        label = '?item rdfs:label ?label. FILTER(LANG(?label) = "sv")'
    else:
        label = " ".join(f'OPTIONAL {{ ?item rdfs:label ?l_{l}. FILTER(LANG(?l_{l}) = "{l}") }}' for l in langs)
        label += f' BIND(COALESCE({", ".join(f"?l_{l}" for l in langs)}) AS ?label) FILTER(BOUND(?label))'
    return f"""
SELECT ?item ?label ?coord ?image ?sl ?iso ?whs WHERE {{
  {pattern}
  ?item wikibase:sitelinks ?sl. FILTER(?sl >= {spec.get("minSitelinks", 3)})
  ?item wdt:P625 ?coord; wdt:P18 ?image.
  {label}
  OPTIONAL {{ ?item wdt:P17/wdt:P297 ?iso. }}
  OPTIONAL {{ ?item wdt:P1435 ?whs. FILTER(?whs = wd:Q9259) }}
}} ORDER BY DESC(?sl) LIMIT {limit}"""


def commons_info(files: list[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for i in range(0, len(files), 40):
        batch = files[i : i + 40]
        params = {
            "action": "query", "format": "json", "formatversion": "2", "prop": "imageinfo",
            "titles": "|".join(f"File:{f}" for f in batch),
            "iiprop": "url|mime|size|extmetadata", "iiurlwidth": "1280",
            "iiextmetadatafilter": "LicenseShortName|LicenseUrl|Artist|Credit",
        }
        data = json.loads(get("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)))
        normalized = {n["to"]: n["from"] for n in data["query"].get("normalized", [])}
        for page in data["query"]["pages"]:
            info = (page.get("imageinfo") or [None])[0]
            if not info:
                continue
            name = normalized.get(page["title"], page["title"]).removeprefix("File:")
            out[name.replace(" ", "_")] = {"title": page["title"], **info}
        time.sleep(0.5)
    return out


def fetch() -> None:
    themes = json.loads(THEMES.read_text(encoding="utf-8"))
    CACHE.mkdir(exist_ok=True)
    raw_path = CACHE / "wikidata.json"
    raw = json.loads(raw_path.read_text(encoding="utf-8")) if raw_path.exists() else {}
    for spec in themes["themes"]:
        if spec["id"] in raw:
            continue
        print(f"Wikidata: {spec['id']}", flush=True)
        try:
            raw[spec["id"]] = sparql(theme_query(spec, spec.get("limit", 320)))
        except Exception as error:  # noqa: BLE001 - a timed-out theme is reported, not fatal
            print(f"  failed: {error}; raise minSitelinks and run again", flush=True)
            continue
        raw_path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")

    # One row per item: first label, coordinate and image, every theme it came from.
    items: dict[str, dict] = {}
    for theme_id, rows in raw.items():
        for row in rows:
            # Only Earth coordinates ("Point(lon lat)"); other globes carry a prefix.
            if not re.fullmatch(r"Point\(-?[\d.]+(e-?\d+)? -?[\d.]+(e-?\d+)?\)", row["coord"]["value"]):
                continue
            qid = row["item"]["value"].rsplit("/", 1)[1]
            item = items.setdefault(qid, {
                "qid": qid, "label": row["label"]["value"],
                "lat": float(row["coord"]["value"].split("(")[1].split()[1].rstrip(")")),
                "lon": float(row["coord"]["value"].split("(")[1].split()[0]),
                "image": urllib.parse.unquote(row["image"]["value"].rsplit("/", 1)[1]).replace(" ", "_"),
                "sitelinks": int(row["sl"]["value"]), "iso": None, "whs": False, "themes": [],
            })
            if theme_id not in item["themes"]:
                item["themes"].append(theme_id)
            if row.get("iso") and not item["iso"]:
                item["iso"] = row["iso"]["value"]
            item["whs"] = item["whs"] or "whs" in row
    print(f"{len(items)} items from Wikidata", flush=True)

    meta_path = CACHE / "commons.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    todo = sorted({i["image"] for i in items.values() if not BAD_FILE.search(i["image"])} - meta.keys())
    for start in range(0, len(todo), 400):
        print(f"Commons: {start}/{len(todo)}", flush=True)
        found = commons_info(todo[start : start + 400])
        for name in todo[start : start + 400]:
            meta[name] = found.get(name)
        meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")

    candidates, reasons = [], {}
    for item in items.values():
        info = meta.get(item["image"])
        reason = None
        if BAD_FILE.search(item["image"]):
            reason = "file name looks like a map, sign or logo"
        elif not info:
            reason = "no Commons info"
        elif info["mime"] != "image/jpeg":
            reason = "not a JPEG"
        elif info["width"] < 1000 or info["height"] < 600:
            reason = "too small"
        else:
            ext = info.get("extmetadata", {})
            license_ = strip_html((ext.get("LicenseShortName") or {}).get("value", ""))
            author = clean_author((ext.get("Artist") or {}).get("value", ""), (ext.get("Credit") or {}).get("value", ""))
            if not ALLOWED_LICENSE.match(license_):
                reason = f"licence {license_!r}"
            elif not author:
                reason = "no usable author"
            else:
                item.update(
                    license=license_, author=author,
                    licenseUrl=(ext.get("LicenseUrl") or {}).get("value") or None,
                    sourceUrl=info["descriptionurl"], downloadUrl=info.get("thumburl") or info["url"],
                )
                candidates.append(item)
        if reason:
            reasons[reason] = reasons.get(reason, 0) + 1
    print(f"{len(candidates)} candidates; skipped: {reasons}", flush=True)
    (CACHE / "candidates.json").write_text(json.dumps(candidates, ensure_ascii=False, indent=1), encoding="utf-8")


# ---------------------------------------------------------------- select + images


def swedish_title(label: str, specs: list[dict]) -> str | None:
    """The place's Swedish title: a theme's `rename` (label -> title, or "" to leave it out),
    then its `titleRules` ([pattern, replacement], e.g. "Water tower in X" -> "Vattentorn i X")
    for themes whose labels may be in another language. None leaves the place out."""
    for spec in specs:
        if label in spec.get("rename", {}):
            return spec["rename"][label] or None
    title = label
    for spec in specs:
        rule = next((r for r in spec.get("titleRules", []) if re.fullmatch(r[0], label, re.I)), None)
        if rule:
            title = re.sub(rule[0], rule[1], label, flags=re.I)
            break
    # excludeTitle: what is still left in another language ("... Street", "... Station").
    if not title or any(re.search(s.get("excludeTitle", "(?!)"), title, re.I) for s in specs):
        return None
    return title


def select() -> list[dict]:
    """Candidates that fit the content rules, with id, topics and image path, best first."""
    themes = json.loads(THEMES.read_text(encoding="utf-8"))
    content = json.loads(CONTENT.read_text(encoding="utf-8"))
    topics = {t["id"]: t for t in content["topics"]}
    for spec in themes["themes"]:
        for topic_id in spec["topics"]:
            if topic_id not in topics:
                topics[topic_id] = {"id": topic_id, "name": themes["names"][topic_id], "kind": "theme", "bounds": WORLD}
    existing = content["places"]
    taken_ids = {p["id"] for p in existing}
    taken_files = {p["sourceUrl"].split("File:", 1)[1] for p in existing}
    points = [(p["lat"], p["lon"]) for p in existing]
    titled = [(p["title"].lower(), p["lat"], p["lon"]) for p in existing]
    candidates = json.loads((CACHE / "candidates.json").read_text(encoding="utf-8"))
    candidates.sort(key=lambda c: -c["sitelinks"])
    theme_topics = {s["id"]: s["topics"] for s in themes["themes"]}
    specs = {s["id"]: s for s in themes["themes"]}
    caps = {s["id"]: s.get("take", 200) for s in themes["themes"]}
    taken_per_theme: dict[str, int] = {}
    # perCountry: at most this many places per country for a theme, so one country with
    # thousands of items (water towers in the Netherlands) does not fill the whole topic.
    per_country: dict[tuple[str, str], int] = {}

    chosen = []
    for c in candidates:
        c["themes"] = [t for t in c["themes"] if t in caps]  # themes removed since the fetch
        if not c["themes"]:
            continue
        # Per theme: a label pattern to leave out (e.g. metro stations, whose photos show the
        # station's name) and labels removed by hand after a look at the contact sheet.
        if any(re.search(specs[t].get("excludeLabel", "(?!)"), c["label"], re.I)
               or c["label"] in specs[t].get("exclude", []) for t in c["themes"]):
            continue
        lat, lon = round(c["lat"], 6), round(c["lon"], 6)
        if any(specs[t].get("requireCountry") for t in c["themes"]) and not c["iso"]:
            continue  # e.g. a wreck far out at sea, with no country
        if not in_bounds(WORLD, lat, lon):
            continue
        file = urllib.parse.unquote(c["sourceUrl"].split("File:", 1)[1])
        # allowNear: a well-known place next to an existing one (a palace in an old town).
        near_ok = any(c["label"] in specs[t].get("allowNear", []) for t in c["themes"])
        if file in taken_files or (not near_ok and any(distance_km((lat, lon), p) < 0.3 for p in points)):
            continue
        # The same name within 50 km is the same place (a lake, falls or park is wide).
        if any(t == c["label"].lower() and distance_km((lat, lon), (a, b)) < 50 for t, a, b in titled):
            continue
        themes_left = [t for t in c["themes"] if taken_per_theme.get(t, 0) < caps[t]
                       and per_country.get((t, c["iso"]), 0) < specs[t].get("perCountry", 10**6)]
        if not themes_left:
            continue
        region = region_of(lat, lon)
        if not in_bounds(topics[region]["bounds"], lat, lon):
            region = next((r for r in REGION_ORDER if in_bounds(topics[r]["bounds"], lat, lon)), None)
        if not region:
            continue
        wanted = [region]
        if c["iso"] == "SE":
            wanted.append("sverige")
        if c["iso"] in NORDIC:
            wanted.append("norden")
        for t in c["themes"]:
            wanted += theme_topics[t]
        if c["whs"]:
            wanted.append("unesco")
        place_topics = []
        for t in wanted:
            if t not in place_topics and in_bounds(topics[t]["bounds"], lat, lon):
                place_topics.append(t)
        if not any(t in place_topics for x in c["themes"] for t in theme_topics[x]):
            continue  # outside every theme topic's bounds (e.g. Svalbard for a mainland topic)
        title = swedish_title(c["label"], [specs[t] for t in c["themes"]])
        if not title:
            continue
        base = slug(title)
        pid = base
        if pid in taken_ids:
            pid = f"{base}-{c['iso'].lower()}" if c["iso"] else base
        if pid in taken_ids:
            pid = f"{base}-{c['qid'].lower()}"
        taken_ids.add(pid)
        taken_files.add(file)
        points.append((lat, lon))
        titled.append((c["label"].lower(), lat, lon))
        for t in c["themes"]:
            taken_per_theme[t] = taken_per_theme.get(t, 0) + 1
            per_country[(t, c["iso"])] = per_country.get((t, c["iso"]), 0) + 1
        place = {
            "id": pid, "title": title, "lat": lat, "lon": lon, "topics": place_topics,
            **({"country": c["iso"]} if c["iso"] and re.fullmatch(r"[A-Z]{2}", c["iso"]) else {}),
            "image": f"images/{pid}.jpg", "author": c["author"], "license": c["license"],
            **({"licenseUrl": c["licenseUrl"]} if c["licenseUrl"] and c["licenseUrl"].startswith("http") else {}),
            "sourceUrl": c["sourceUrl"],
        }
        chosen.append({"place": place, "downloadUrl": c["downloadUrl"]})
    print(f"{len(chosen)} places selected; per theme: {taken_per_theme}", flush=True)
    return chosen


def shrink(data: bytes) -> bytes:
    from PIL import Image, ImageOps

    image = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    image.thumbnail((MAX_W, MAX_H), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=QUALITY, optimize=True, progressive=True)
    return out.getvalue()


def download_url(url: str) -> str:
    """Commons now hands out thumbnails on thumb.wikimedia.org; upload.wikimedia.org serves
    the same path, so one host is enough for the downloads."""
    url = url.split("?", 1)[0]
    return url.replace("://thumb.wikimedia.org/", "://upload.wikimedia.org/", 1)


def download_all(entries: list[dict], gap: float = 8.0, passes: int = 4) -> list[str]:
    """Download and shrink the photos one at a time. Wikimedia's robot policy rate-limits
    bulk thumbnail downloads (HTTP 429), so wait `gap` seconds between requests, skip a
    refused photo and try it again in a later pass."""
    todo = [e for e in entries if not (ROOT / e["place"]["image"]).exists()]
    errors: dict[str, str] = {}
    for n in range(passes):
        if not todo:
            break
        print(f"pass {n + 1}: {len(todo)} photos", flush=True)
        left = []
        for i, entry in enumerate(todo, 1):
            request = urllib.request.Request(download_url(entry["downloadUrl"]), headers={"User-Agent": USER_AGENT})
            try:
                with urllib.request.urlopen(request, timeout=120) as response:
                    (ROOT / entry["place"]["image"]).write_bytes(shrink(response.read()))
            except Exception as error:  # noqa: BLE001 - a refused photo is tried again later
                errors[entry["place"]["id"]] = str(error)[:80]
                left.append(entry)
                if "429" in str(error):
                    time.sleep(gap * 3)
            if i % 50 == 0:
                print(f"  {i}/{len(todo)}", flush=True)
            time.sleep(gap)
        todo = left
    return [f"{e['place']['id']}: {errors[e['place']['id']]}" for e in todo]


def images() -> None:
    failed = download_all(select())
    print(f"done, {len(failed)} failed", flush=True)
    for line in failed:
        print("  " + line)


def merge() -> None:
    themes = json.loads(THEMES.read_text(encoding="utf-8"))
    content = json.loads(CONTENT.read_text(encoding="utf-8"))
    known = {t["id"] for t in content["topics"]}
    for topic_id, name in themes["names"].items():
        if topic_id not in known:
            content["topics"].append({"id": topic_id, "name": name, "kind": "theme", "bounds": WORLD})
    for topic in content["topics"]:
        if topic["id"] in themes.get("worldBounds", []):
            topic["bounds"] = WORLD
    added = 0
    for entry in select():
        if (ROOT / entry["place"]["image"]).exists():
            content["places"].append(entry["place"])
            added += 1
    content["contentVersion"] = themes["contentVersion"]
    CONTENT.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"added {added} places; now {len(content['places'])} places, {len(content['topics'])} topics")


def sheet(topic: str) -> None:
    from PIL import Image

    content = json.loads(CONTENT.read_text(encoding="utf-8"))
    places = [p for p in content["places"] if topic in p["topics"]]
    cols, w, h = 12, 160, 110
    for page in range(0, len(places), 120):
        part = places[page : page + 120]
        canvas = Image.new("RGB", (cols * w, math.ceil(len(part) / cols) * h), "white")
        for i, p in enumerate(part):
            im = Image.open(ROOT / p["image"])
            im.thumbnail((w - 4, h - 4))
            canvas.paste(im, ((i % cols) * w + 2, (i // cols) * h + 2))
        out = CACHE / f"sheet-{topic}-{page // 120}.jpg"
        canvas.save(out, quality=80)
        print(out)


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "fetch":
        fetch()
    elif command == "images":
        images()
    elif command == "merge":
        merge()
    elif command == "sheet":
        sheet(sys.argv[2])
    else:
        print(__doc__)
        sys.exit(2)
