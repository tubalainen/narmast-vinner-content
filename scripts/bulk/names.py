"""Fill the `names` of places and topics in content.json from Wikidata labels.

Maintainer tool, not run by CI. Needs Python 3.11+ and nothing else.

    python scripts/bulk/names.py match    # find each place's Wikidata item -> .cache/names-qids.json
    python scripts/bulk/names.py labels   # fetch the labels -> .cache/names-labels.json
    python scripts/bulk/names.py merge    # write `names` into content.json

A place is matched by its photo first (the item whose image, P18, is the place's Commons
file; when several share it, the one whose Swedish label is the title, then the nearest),
then by its Swedish title (the nearest item with that label within 50 km, or, for things
without a location such as a dish, the item with the most Wikipedia articles).
Places whose title is a description rather than a name ("Kanelbulle (Stockholm)", "Titanics
förlisning") are translated by hand in `names-manual.json` next to this script; those win.

Norwegian comes from Bokmål (nb), then Nynorsk (nn), then plain no. A language with no
label is left out: the game shows English then, and the Swedish title when English is
missing too. Topic names are in `topic-names.json` next to this script (hand-translated).
"""

from __future__ import annotations

import http.client
import json
import math
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / ".cache"
CONTENT = ROOT / "content.json"
TOPIC_NAMES = Path(__file__).with_name("topic-names.json")
QIDS = CACHE / "names-qids.json"
LABELS = CACHE / "names-labels.json"
MANUAL = Path(__file__).with_name("names-manual.json")

USER_AGENT = "NarmastVinnerContentBuilder/1.0 (https://github.com/tubalainen/narmast-vinner-content)"
LANGS = ["en", "sv", "no", "fi", "de", "da", "is"]
WIKIDATA_LANGS = {"no": ["nb", "nn", "no"]}
FILEPATH = "http://commons.wikimedia.org/wiki/Special:FilePath/"
MAX_LABEL_KM = 50
MAX_PHOTO_KM = 5


def sparql(query: str, attempts: int = 6) -> list[dict]:
    body = urllib.parse.urlencode({"query": query}).encode()
    request = urllib.request.Request(
        "https://query.wikidata.org/sparql",
        data=body,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/sparql-results+json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
    )
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                data = json.loads(response.read())
            time.sleep(1)
            return data["results"]["bindings"]
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == attempts - 1:
                raise
            wait = int(error.headers.get("Retry-After") or 0) or 5 * 2**attempt
            print(f"  {error.code}, waiting {min(wait, 120)} s", flush=True)
            time.sleep(min(wait, 120))
        except (urllib.error.URLError, TimeoutError, http.client.HTTPException):
            if attempt == attempts - 1:
                raise
            time.sleep(5 * 2**attempt)
    raise RuntimeError("unreachable")


def qid_of(uri: str) -> str:
    return uri.rsplit("/", 1)[1]


def commons_file(source_url: str) -> str:
    name = urllib.parse.unquote(source_url.split("/wiki/File:", 1)[1])
    return name.replace("_", " ")


def file_iri(name: str) -> str:
    return FILEPATH + urllib.parse.quote(name, safe="")


def distance_km(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(min(1.0, h)))


def point(wkt: str | None):
    m = re.match(r"Point\(([-\d.eE]+) ([-\d.eE]+)\)", wkt or "")
    return (float(m.group(2)), float(m.group(1))) if m else None


def sparql_string(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"@sv'


def load(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save(path: Path, data) -> None:
    CACHE.mkdir(exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def best(candidates: list[dict], place: dict) -> str | None:
    """The candidate item for a place: same Swedish label first, then the nearest, then the best known."""
    if not candidates:
        return None
    here = (place["lat"], place["lon"])
    title = place["title"].casefold()

    def key(c):
        km = distance_km(here, c["coord"]) if c["coord"] else 1e9
        return (c["label"].casefold() != title, km, -c["sitelinks"])

    return min(candidates, key=key)["qid"]


def match() -> None:
    content = load(CONTENT, None)
    qids: dict[str, str | None] = load(QIDS, {})
    todo = [p for p in content["places"] if p["id"] not in qids]
    by_file: dict[str, list[dict]] = {}
    for p in todo:
        by_file.setdefault(file_iri(commons_file(p["sourceUrl"])), []).append(p)

    files = list(by_file)
    for i in range(0, len(files), 100):
        batch = files[i : i + 100]
        print(f"photos {i + len(batch)}/{len(files)}", flush=True)
        rows = sparql(
            "SELECT ?file ?item ?label ?coord ?sl WHERE { VALUES ?file { %s } ?item wdt:P18 ?file. "
            "?item wikibase:sitelinks ?sl. "
            'OPTIONAL { ?item rdfs:label ?label. FILTER(LANG(?label) = "sv") } '
            "OPTIONAL { ?item wdt:P625 ?coord. } }" % " ".join(f"<{f}>" for f in batch)
        )
        found: dict[str, list[dict]] = {}
        for r in rows:
            found.setdefault(r["file"]["value"], []).append({
                "qid": qid_of(r["item"]["value"]),
                "label": r.get("label", {}).get("value", ""),
                "coord": point(r.get("coord", {}).get("value")),
                "sitelinks": int(r["sl"]["value"]),
            })
        for f in batch:
            for p in by_file[f]:
                # A photo can also illustrate a class ("tower") or an event: keep only the
                # item with the title as its Swedish label, or one at the place itself.
                cands = [c for c in found.get(f, []) if c["label"].casefold() == p["title"].casefold()
                         or (c["coord"] and distance_km((p["lat"], p["lon"]), c["coord"]) <= MAX_PHOTO_KM)]
                qid = best(cands, p)
                if qid:
                    qids[p["id"]] = qid
        save(QIDS, qids)

    rest = [p for p in content["places"] if p["id"] not in qids]
    print(f"{len(rest)} places left, matching by Swedish title", flush=True)
    for i in range(0, len(rest), 80):
        batch = rest[i : i + 80]
        titles = sorted({p["title"] for p in batch})
        rows = sparql(
            "SELECT ?item ?label ?coord ?sl WHERE { VALUES ?label { %s } ?item rdfs:label ?label. "
            "?item wikibase:sitelinks ?sl. OPTIONAL { ?item wdt:P625 ?coord. } }"
            % " ".join(sparql_string(t) for t in titles)
        )
        by_label: dict[str, list[dict]] = {}
        for r in rows:
            by_label.setdefault(r["label"]["value"], []).append({
                "qid": qid_of(r["item"]["value"]), "label": r["label"]["value"],
                "coord": point(r.get("coord", {}).get("value")), "sitelinks": int(r["sl"]["value"]),
            })
        for p in batch:
            here = (p["lat"], p["lon"])
            cands = by_label.get(p["title"], [])
            near = [c for c in cands if c["coord"] and distance_km(here, c["coord"]) <= MAX_LABEL_KM]
            loose = [c for c in cands if not c["coord"]]
            qids[p["id"]] = best(near, p) or (max(loose, key=lambda c: c["sitelinks"])["qid"] if loose else None)
        save(QIDS, qids)
    missing = [p["id"] for p in content["places"] if not qids.get(p["id"])]
    print(f"matched {len(content['places']) - len(missing)}, not matched {len(missing)}: {missing[:50]}")


def labels() -> None:
    qids = load(QIDS, {})
    wanted = sorted({q for q in qids.values() if q})
    out: dict[str, dict[str, str]] = load(LABELS, {})
    wanted = [q for q in wanted if q not in out]
    langs = sorted({w for l in LANGS for w in WIKIDATA_LANGS.get(l, [l])} | {"mul"})
    for i in range(0, len(wanted), 300):
        batch = wanted[i : i + 300]
        print(f"labels {i + len(batch)}/{len(wanted)}", flush=True)
        rows = sparql(
            "SELECT ?item ?label WHERE { VALUES ?item { %s } ?item rdfs:label ?label. "
            "FILTER(LANG(?label) IN (%s)) }"
            % (" ".join(f"wd:{q}" for q in batch), ", ".join(f'"{l}"' for l in langs))
        )
        for q in batch:
            out.setdefault(q, {})
        for r in rows:
            out[qid_of(r["item"]["value"])][r["label"]["xml:lang"]] = r["label"]["value"]
        save(LABELS, out)


def names_for(place: dict, item_labels: dict[str, str]) -> dict[str, str]:
    """The place's names per game language; Swedish is always its title."""
    names: dict[str, str] = {}
    for lang in LANGS:
        if lang == "sv":
            names[lang] = place["title"]
            continue
        for code in WIKIDATA_LANGS.get(lang, [lang]):
            label = (item_labels.get(code) or "").strip()
            if label and not re.fullmatch(r"Q\d+", label):
                names[lang] = label
                break
    if "en" not in names and item_labels.get("mul"):
        names["en"] = item_labels["mul"].strip()
    return names


def merge() -> None:
    content = load(CONTENT, None)
    qids = load(QIDS, {})
    all_labels = load(LABELS, {})
    manual = json.loads(MANUAL.read_text(encoding="utf-8"))
    topic_names = json.loads(TOPIC_NAMES.read_text(encoding="utf-8"))
    for topic in content["topics"]:
        names = {"sv": topic["name"], **topic_names.get(topic["id"], {})}
        topic["names"] = {l: names[l] for l in LANGS if names.get(l)}
    count = 0
    for place in content["places"]:
        qid = qids.get(place["id"])
        # A place that is neither matched nor hand-translated keeps the names it has.
        kept = place.pop("names", None)
        if place["id"] in manual:
            names = {"sv": place["title"], **manual[place["id"]]}
            place["names"] = {l: names[l] for l in LANGS if names.get(l)}
        elif qid and qid in all_labels:
            place["names"] = names_for(place, all_labels[qid])
        elif kept:
            place["names"] = kept
        else:
            continue
        count += 1
    ordered = []
    for place in content["places"]:
        names = place.pop("names", None)
        new = {}
        for k, v in place.items():
            new[k] = v
            if k == "title" and names:
                new["names"] = names
        ordered.append(new)
    content["places"] = ordered
    topics = []
    for topic in content["topics"]:
        names = topic.pop("names")
        new = {}
        for k, v in topic.items():
            new[k] = v
            if k == "name":
                new["names"] = names
        topics.append(new)
    content["topics"] = topics
    text = json.dumps(content, ensure_ascii=False, indent=2) + "\n"
    CONTENT.write_text(text, encoding="utf-8")
    print(f"names on {count} of {len(content['places'])} places and {len(topics)} topics")


if __name__ == "__main__":
    commands = {"match": match, "labels": labels, "merge": merge}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    commands[sys.argv[1]]()
