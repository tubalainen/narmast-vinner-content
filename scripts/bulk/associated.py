"""Bulk import of things that are not places themselves (dishes, pastries, animals) at the
place most strongly associated with them, e.g. "Sachertårta (Wien)".

Maintainer tool, not run by CI. Needs Python 3.11+ and Pillow, like bulk.py.

    python scripts/bulk/associated.py fetch [spec ...]  # Wikidata + Commons -> .cache/associated.json
    python scripts/bulk/associated.py images   # download and shrink the photos (resumable)
    python scripts/bulk/associated.py merge    # add the places to content.json and names-manual.json

Each spec in associated.json lists Wikidata classes: items that are an instance (P31) or a
direct subclass (P279) of one of them, with a Swedish label and a photo, best known first (most
Wikipedia sitelinks). The answer is the item's own place when Wikidata has one (`via`, e.g.
P183 endemic to, P2341 indigenous to, P1071 location of creation, P131, P276), otherwise its
single country of origin (P495). The title is "<item> (<place>)" and its names in the
game's languages are built the same way from Wikidata labels, so they go to names-manual.json.
Photos follow the same rules as bulk.py (JPEG, allowed licence, named author, no maps or
signs by file name); look through `bulk.py sheet <topic>` afterwards.
"""

from __future__ import annotations

import json
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import bulk  # noqa: E402

SPECS = Path(__file__).with_name("associated.json")
MANUAL = Path(__file__).with_name("names-manual.json")
OUT = bulk.CACHE / "associated.json"
LANGS = ["en", "sv", "no", "fi", "de", "da", "is"]
WD_LANGS = ["en", "sv", "nb", "nn", "no", "fi", "de", "da", "is"]


def values(qids) -> str:
    return " ".join(f"wd:{q}" for q in qids)


def qid(uri: str) -> str:
    return uri.rsplit("/", 1)[1]


def chunks(items: list, size: int):
    for i in range(0, len(items), size):
        yield items[i : i + size]


def labels_of(qids: list[str]) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for part in chunks(sorted(set(qids)), 200):
        rows = bulk.sparql(f"""
SELECT ?x ?l WHERE {{ VALUES ?x {{ {values(part)} }} ?x rdfs:label ?l.
  FILTER(LANG(?l) IN ({", ".join(f'"{l}"' for l in WD_LANGS)})) }}""")
        for r in rows:
            out.setdefault(qid(r["x"]["value"]), {})[r["l"]["xml:lang"]] = r["l"]["value"]
    return out


def localized(labels: dict[str, str]) -> dict[str, str]:
    out = {}
    for lang in LANGS:
        for code in (["nb", "nn", "no"] if lang == "no" else [lang]):
            if labels.get(code):
                out[lang] = labels[code]
                break
    return out


def upper_first(text: str) -> str:
    return text[:1].upper() + text[1:]


def place_paths(spec: dict) -> dict[str, str]:
    """Where to look for the item's place: key -> SPARQL property path. A key is a property
    (P183) or a name from the spec's `paths`: a property path, or a pattern that binds ?place."""
    keys = list(spec.get("via", [])) + list(spec.get("countryProps", ["P495"]))
    return {k: spec.get("paths", {}).get(k, f"wdt:{k}") for k in keys}


def fetch(only: list[str] | None = None) -> None:
    """Fetch the specs named in `only` (all when empty) and merge them into the cache."""
    specs = [s for s in json.loads(SPECS.read_text(encoding="utf-8"))["specs"]
             if not only or s["id"] in only]
    bulk.CACHE.mkdir(exist_ok=True)
    cached = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    items: dict[str, dict] = {}
    for spec in specs:
        print(f"Wikidata: {spec['id']}", flush=True)
        rows = bulk.sparql(f"""
SELECT DISTINCT ?item ?sl ?image WHERE {{
  VALUES ?class {{ {values(spec["classes"])} }}
  ?item {spec.get("path", "wdt:P31|wdt:P279")} ?class.
  ?item wikibase:sitelinks ?sl. FILTER(?sl >= {spec.get("minSitelinks", 5)})
  ?item wdt:P18 ?image.
}}""")
        for r in rows:
            q = qid(r["item"]["value"])
            item = items.setdefault(q, {
                "qid": q, "sitelinks": int(r["sl"]["value"]), "specs": [],
                "image": urllib.parse.unquote(r["image"]["value"].rsplit("/", 1)[1]).replace(" ", "_"),
            })
            if spec["id"] not in item["specs"]:
                item["specs"].append(spec["id"])
    print(f"{len(items)} items", flush=True)

    # Taxa must be animals, not plants or fungi: they have an id in an animal-only database
    # (Animal Diversity Web, Mammal Species of the World, BirdLife, FishBase, AmphibiaWeb,
    # Reptile Database). Walking the whole taxon tree (P171+) times out.
    for spec in specs:
        if not spec.get("animalsOnly"):
            continue
        mine = [q for q, i in items.items() if spec["id"] in i["specs"]]
        animals = set()
        for part in chunks(mine, 150):
            rows = bulk.sparql(f"SELECT DISTINCT ?item WHERE {{ VALUES ?item {{ {values(part)} }} "
                               "?item wdt:P4024|wdt:P959|wdt:P5257|wdt:P938|wdt:P5036|wdt:P5473 []. }")
            animals |= {qid(r["item"]["value"]) for r in rows}
        for q in mine:
            if q not in animals:
                items[q]["specs"].remove(spec["id"])
        print(f"  {spec['id']}: {len(animals)} of {len(mine)} are animals", flush=True)

    # Where each item belongs: its own place (via) and its country (countryProps).
    paths = {}
    for spec in specs:
        paths.update(place_paths(spec))
    for key, path in paths.items():
        for part in chunks(sorted(items), 150):
            rows = bulk.sparql(f"""
SELECT ?item ?place WHERE {{
  VALUES ?item {{ {values(part)} }}
  {path if "?place" in path else f"?item {path} ?place."} ?place wdt:P625 [].
}}""")
            for r in rows:
                item = items[qid(r["item"]["value"])]
                item.setdefault("places", {}).setdefault(key, [])
                if qid(r["place"]["value"]) not in item["places"][key]:
                    item["places"][key].append(qid(r["place"]["value"]))

    places = sorted({q for i in items.values() for qs in i.get("places", {}).values() for q in qs})
    info: dict[str, dict] = {}
    for part in chunks(places, 150):
        rows = bulk.sparql(f"""
SELECT ?x ?coord ?iso ?country ?kind WHERE {{
  VALUES ?x {{ {values(part)} }}
  ?x wdt:P625 ?coord.
  OPTIONAL {{ ?x wdt:P297 ?iso. }}
  OPTIONAL {{ ?x wdt:P17/wdt:P297 ?country. }}
  OPTIONAL {{ ?x wdt:P31 ?kind. }}
}}""")
        for r in rows:
            x = qid(r["x"]["value"])
            m = re.fullmatch(r"Point\((-?[\d.e-]+) (-?[\d.e-]+)\)", r["coord"]["value"])
            if not m:
                continue
            entry = info.setdefault(x, {"lat": float(m[2]), "lon": float(m[1]), "iso": None, "kinds": []})
            entry["iso"] = entry["iso"] or (r.get("iso") or r.get("country") or {}).get("value")
            if r.get("kind") and qid(r["kind"]["value"]) not in entry["kinds"]:
                entry["kinds"].append(qid(r["kind"]["value"]))
    labels = labels_of(list(items) + list(info))

    # Commons metadata, filtered like bulk.py, only for items that can become a place: Commons
    # rate-limits, so asking about thousands of photos that are never used is slow.
    known = cached.get("commons", {})
    files = sorted({i["image"] for i in items.values()
                    if i.get("places") and (labels.get(i["qid"], {}).get("sv") or labels.get(i["qid"], {}).get("en"))
                    and not bulk.BAD_FILE.search(i["image"]) and i["image"] not in known})
    print(f"Commons: {len(files)} photos", flush=True)
    meta = dict(known)
    for part in chunks(files, 400):
        meta.update(bulk.commons_info(part))
    old_items = {q: i for q, i in cached.get("items", {}).items()
                 if not set(i["specs"]) & {s["id"] for s in specs}}
    for q, i in items.items():
        if q in old_items:
            i["specs"] = sorted(set(i["specs"]) | set(old_items[q]["specs"]))
            i["places"] = {**old_items[q].get("places", {}), **i.get("places", {})}
    OUT.write_text(json.dumps({
        "items": {**old_items, **items},
        "places": {**cached.get("places", {}), **info},
        "labels": {**cached.get("labels", {}), **labels},
        "commons": meta,
    }, ensure_ascii=False), encoding="utf-8")
    print(f"saved {OUT}", flush=True)


# Places too vague to be an answer: continents, world regions, historical countries.
VAGUE = {"Q5107", "Q82794", "Q1620908", "Q3624078", "Q3024240", "Q28171280", "Q1250464",
         "Q15642541", "Q417175", "Q839954", "Q2221906", "Q19953632"}
COUNTRYLIKE = {"Q6256", "Q3624078", "Q7275", "Q3336843", "Q1763527"}


def answer_place(item: dict, spec: dict, info: dict) -> str | None:
    places = item.get("places", {})
    for prop in spec.get("via", []):
        good = [p for p in places.get(prop, []) if p in info and not VAGUE & set(info[p]["kinds"])]
        if len(good) == 1:
            return good[0]
    origin = list(dict.fromkeys(p for k in spec.get("countryProps", ["P495"]) for p in places.get(k, []) if p in info))
    countries = [p for p in origin if COUNTRYLIKE & set(info[p]["kinds"]) or info[p]["iso"]]
    # countryFallback: true, false, or the ISO codes of countries small enough to be an answer.
    allowed = spec.get("countryFallback", True)
    if len(countries) == 1 and (allowed is True or (isinstance(allowed, list) and info[countries[0]]["iso"] in allowed)):
        return countries[0]
    return None


def select() -> list[dict]:
    specs = {s["id"]: s for s in json.loads(SPECS.read_text(encoding="utf-8"))["specs"]}
    data = json.loads(OUT.read_text(encoding="utf-8"))
    content = json.loads(bulk.CONTENT.read_text(encoding="utf-8"))
    topics = {t["id"]: t for t in content["topics"]}
    taken_ids = {p["id"] for p in content["places"]}
    taken_files = {urllib.parse.unquote(p["sourceUrl"].split("File:", 1)[1]).replace(" ", "_") for p in content["places"]}
    # An item already in the game under its Swedish name ("Kanelbulle (Stockholm)").
    taken_names = {p["title"].split(" (")[0].lower() for p in content["places"]}
    # Hand-picked exclusions (Wikidata QIDs or Swedish labels): wrong or vague places, brand
    # bottles with a logo, things that are not a dish.
    excluded = {x.lower() if not re.fullmatch(r"Q\d+", x) else x
                for x in json.loads(SPECS.read_text(encoding="utf-8")).get("exclude", [])}
    # Desserts that are not baked (ice cream, puddings, sweets) go to Mat & dryck only.
    not_baked = {x.lower() for x in json.loads(SPECS.read_text(encoding="utf-8")).get("notBaked", [])}
    per_spec: dict[str, int] = {}
    chosen, reasons = [], {}

    def skip(reason):
        reasons[reason] = reasons.get(reason, 0) + 1

    for item in sorted(data["items"].values(), key=lambda i: -i["sitelinks"]):
        spec_ids = [s for s in item["specs"] if s in specs]
        if not spec_ids or item["qid"] in excluded:
            continue
        name_sv = data["labels"].get(item["qid"], {}).get("sv") or data["labels"].get(item["qid"], {}).get("en", "")
        if name_sv.lower() in excluded:
            skip("excluded by hand")
            continue
        spec = specs[spec_ids[0]]
        if per_spec.get(spec["id"], 0) >= spec.get("take", 100):
            continue
        item_labels = data["labels"].get(item["qid"], {})
        # A dish's own name is often the same in Swedish (Pandoro, Linzertorte): a spec may
        # fall back to the English label when Wikidata has no Swedish one.
        name = item_labels.get("sv") or (item_labels.get("en") if spec.get("englishFallback") else None)
        if not name:
            skip("no Swedish label")
            continue
        name = upper_first(name)
        if name.lower() in taken_names:
            skip("already in the game")
            continue
        place = answer_place(item, spec, data["places"])
        if not place or "sv" not in data["labels"].get(place, {}):
            skip("no single place")
            continue
        info = data["commons"].get(item["image"])
        if bulk.BAD_FILE.search(item["image"]) or not info:
            skip("photo name or no Commons info")
            continue
        if item["image"] in taken_files:
            skip("photo already used")
            continue
        if info["mime"] != "image/jpeg" or info["width"] < 800 or info["height"] < 500:
            skip("photo not a large JPEG")
            continue
        ext = info.get("extmetadata", {})
        license_ = bulk.strip_html((ext.get("LicenseShortName") or {}).get("value", ""))
        author = bulk.clean_author((ext.get("Artist") or {}).get("value", ""), (ext.get("Credit") or {}).get("value", ""))
        if not bulk.ALLOWED_LICENSE.match(license_) or not author:
            skip("licence or author")
            continue
        where = data["places"][place]
        lat, lon = round(where["lat"], 6), round(where["lon"], 6)
        region = bulk.region_of(lat, lon)
        if not bulk.in_bounds(topics[region]["bounds"], lat, lon):
            region = next((r for r in bulk.REGION_ORDER if bulk.in_bounds(topics[r]["bounds"], lat, lon)), None)
        if not region:
            skip("outside every region")
            continue
        iso = where["iso"] if where["iso"] and re.fullmatch(r"[A-Z]{2}", where["iso"]) else None
        wanted = [region] + (["sverige"] if iso == "SE" else []) + (["norden"] if iso in bulk.NORDIC else [])
        wanted += [t for t in spec["topics"] if not (t == "bakverk" and name.lower() in not_baked)]
        place_topics = []
        for t in wanted:
            if t not in place_topics and (t not in topics or bulk.in_bounds(topics[t]["bounds"], lat, lon) or t in spec["topics"]):
                place_topics.append(t)
        place_labels = localized(data["labels"][place])
        title = f"{name} ({place_labels['sv']})"
        names = {lang: f"{upper_first(n)} ({place_labels.get(lang) or place_labels.get('en') or place_labels['sv']})"
                 for lang, n in localized(item_labels).items() if lang != "sv"}
        base = bulk.slug(name)
        pid = base if base not in taken_ids else f"{base}-{bulk.slug(place_labels['sv'])}"
        if pid in taken_ids:
            pid = f"{base}-{item['qid'].lower()}"
        taken_ids.add(pid)
        taken_files.add(item["image"])
        taken_names.add(name.lower())
        per_spec[spec["id"]] = per_spec.get(spec["id"], 0) + 1
        license_url = (ext.get("LicenseUrl") or {}).get("value")
        chosen.append({
            "place": {
                "id": pid, "title": title, "lat": lat, "lon": lon, "topics": place_topics,
                **({"country": iso} if iso else {}),
                "image": f"images/{pid}.jpg", "author": author, "license": license_,
                **({"licenseUrl": license_url} if license_url and license_url.startswith("http") else {}),
                "sourceUrl": info["descriptionurl"],
            },
            "names": names,
            "downloadUrl": info.get("thumburl") or info["url"],
            "qid": item["qid"],
        })
    print(f"{len(chosen)} selected; per spec: {per_spec}; skipped: {reasons}", flush=True)
    return chosen


def images() -> None:
    failed = bulk.download_all(select())
    print(f"done, {len(failed)} failed", flush=True)
    for line in failed:
        print("  " + line)


def merge() -> None:
    content = json.loads(bulk.CONTENT.read_text(encoding="utf-8"))
    manual = json.loads(MANUAL.read_text(encoding="utf-8"))
    added = 0
    for entry in select():
        if (bulk.ROOT / entry["place"]["image"]).exists():
            content["places"].append(entry["place"])
            manual[entry["place"]["id"]] = entry["names"]
            added += 1
    bulk.CONTENT.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    MANUAL.write_text(json.dumps(manual, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"added {added} places; now {len(content['places'])}")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "fetch":
        fetch(sys.argv[2:])
    else:
        {"images": images, "merge": merge}.get(command, lambda: (print(__doc__), sys.exit(2)))()
