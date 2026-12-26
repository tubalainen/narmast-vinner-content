# Adding topics and questions

Every change is a pull request to `main`. CI checks it, and it is squash-merged. Bump
`contentVersion` in `content.json` to today's date in every PR that changes content
(`2026.12.24`, or `2026.12.24.2` for a second change that day).

## What belongs in the game

Every topic is a hand-picked list. The players should think "I know that one, but where is it?"

- **Best known first.** A place earns its spot because people have heard of it, not because it
  has a good photo. The most famous places of a topic must be in it.
- **Local topics** (Närke, Värmland, Stockholm, Svenska slott) may have places that are only
  known by people who know the area.
- **Show the thing itself**: the car and not the head office, the dish and not the restaurant.
- **No ordinary churches**, and no photos that could be from anywhere (a sunset, a lake).
- **Levels**: every topic has a `level`, `easy`, `medium` or `hard`, and the game groups the
  topics by it. Easy: most people know most of the places. Medium: known, but harder to place
  on the map. Hard: needs special knowledge or local knowledge.

## Add a question (a place)

1. **Find a photo** on [Wikimedia Commons](https://commons.wikimedia.org/).
   - Licence must be CC0, public domain, CC BY or CC BY-SA. No NC or ND.
   - The photo must not give the answer away: no signs with the name, no maps, no logos.
   - Prefer a landscape photo; a portrait one is fine, the TV shows the whole photo.
2. **Save the photo** as `images/<id>.jpg`, at most 1920×1080 (use the Commons thumbnail
   link `…?width=1920`). `<id>` is lowercase with dashes, e.g. `gota-kanal`.
3. **Add the place** to `places` in `content.json`:

   ```json
   {
     "id": "gota-kanal",
     "title": "Göta kanal (Berg)",
     "lat": 58.4867,
     "lon": 15.5281,
     "topics": ["europa", "sverige", "norden", "natur"],
     "country": "SE",
     "image": "images/gota-kanal.jpg",
     "author": "Name of the photographer",
     "license": "CC BY-SA 4.0",
     "licenseUrl": "https://creativecommons.org/licenses/by-sa/4.0",
     "sourceUrl": "https://commons.wikimedia.org/wiki/File:..."
   }
   ```

   - `title` is Swedish, shown with the answer.
   - `lat`/`lon` is the point that counts as the answer (from Wikipedia or Wikidata).
   - `topics` lists every topic the place belongs to: its region (`europa`, `asien`,
     `afrika`, `amerika`, `oceanien`), its country topics (`sverige`, `norden`) and any
     themes. A place in `kanda-platser`, `byggnader`, `stader` or `natur` also lists
     `hela-varlden`, which holds only the best-known places. A place must be in at least one topic.
   - `author`, `license`, `licenseUrl` and `sourceUrl` come from the photo's Commons page.
   - A place in the topic `historia` also needs an `event`: what happened there and when.
     The game shows it with the answer. `date` is `YYYY-MM-DD`, `YYYY-MM` or only the year,
     with a minus sign for BC (`"-2560"`); add `"circa": true` when it is approximate. `text`
     is one short sentence (at most 90 characters) in all seven languages:

     ```json
     "event": {
       "date": "1989-11-09",
       "text": { "en": "The Berlin Wall opens after 28 years", "sv": "Berlinmuren öppnas efter 28 år", "...": "..." }
     }
     ```
4. **Check it**: `npm run validate` and `npm test`.

## Add a topic

1. Add it to `topics` in `content.json`:

   ```json
   { "id": "slott", "name": "Slott och borgar", "kind": "theme", "level": "medium", "bounds": [[34, -25], [72, 45]] }
   ```

   - `name` is Swedish, shown in the game.
   - `kind`: `region`, `country` or `theme`. (`all` means every place in the file; no topic uses it now.)
   - `level`: `easy`, `medium` or `hard`, see above.
   - `bounds` is the map view players start with: `[[south, west], [north, east]]`. It must
     contain every place in the topic. East may exceed 180 for a view across the date line.
2. Add the topic's id to at least **30** places (a game can take 25 rounds). Well-known places matter
   more than many places: stop when the next one is not known.
3. Run `npm run validate` and `npm test`.

## Add many places at once (bulk import)

`scripts/bulk/bulk.py` imports places from Wikidata and Wikimedia Commons. It is a
maintainer tool: CI does not run it. It ranks by Wikipedia articles, which is not the same as
well known, so use it to find candidates and photos, then pick by hand. `themes.json` still
describes the topics from before the rework in issue #25. It needs Python 3.11+ and Pillow (`pip install Pillow`).

1. Edit `scripts/bulk/themes.json`: a theme is a list of Wikidata classes (`P31`) or a SPARQL
   pattern, the topics its places get, and how many to take (`take`, default 200).
   `names` holds the Swedish names of new topics; `contentVersion` is written to
   `content.json`.
2. `python scripts/bulk/bulk.py fetch`: the best-known items of each theme (most Wikipedia
   sitelinks) with a Swedish label, coordinates and a photo, and each photo's licence and
   author from Commons. Results are cached in `.cache/` (gitignored), so a re-run is quick.
3. `python scripts/bulk/bulk.py images`: downloads the photos at most 1024×768 (JPEG
   quality 70). Photos already in `images/` are skipped.
4. `python scripts/bulk/bulk.py merge`: adds the new places to `content.json`. Places
   already there, or within 300 m of one, are skipped. Region, `sverige`, `norden` and
   `unesco` are set from the coordinates, the country and Wikidata.
5. `python scripts/bulk/bulk.py sheet <topic>` makes contact sheets in `.cache/`. Look
   through them and remove photos that show the answer (a sign with the name).
6. `npm run validate` and `npm test`.

Only JPEG photos at least 1000×600 with an allowed licence and a named author are used;
file names that look like maps, logos, flags or signs are skipped.

### Dishes, pastries and animals

Things that are not places themselves go to the place most strongly associated with them,
e.g. "Sachertårta (Wien)". `scripts/bulk/associated.py fetch|images|merge` does this from
`scripts/bulk/associated.json`: each spec lists Wikidata classes, the properties that name the
item's own place (`via`, e.g. P183 endemic to, P1071 location of creation), and otherwise
takes its single country of origin (P495). Wrong or vague places, bottles with a brand label
and photos that give the answer away go in `exclude`; desserts that are not baked go in
`notBaked` (they stay in Mat & dryck only). Its titles and names are written to
`names-manual.json`.

### Downloading the photos

Wikimedia rate-limits bulk downloads (HTTP 429, "robot policy"), and cloud machines are
refused almost entirely. `bulk.py images` and `associated.py images` download one photo at
a time with a pause; from a home connection that works. A themes.json theme can leave
labels out with `excludeLabel` (a pattern, e.g. metro stations whose photos show the
station's name) and `exclude` (labels removed after a look at the contact sheet).

More theme options in themes.json:

- `allowNear`: labels added even within 300 m of a place already in the game (Stockholms
  slott next to Gamla stan).
- `perCountry`: at most this many places per country, so one country does not fill a topic.
- `labelFallback`: languages to take the name from when there is no Swedish label (ships,
  water towers). `rename` (label to Swedish title, or `""` to leave it out), `titleRules`
  (`[pattern, replacement]`, e.g. "Water tower in X" to "Vattentornet i X") and
  `excludeTitle` (a pattern for titles still in another language) make the title Swedish.
- `requireCountry`: leave out items with no country (wrecks far out at sea).

In associated.json, `countryFallback` may be a list of ISO codes: the item's country is
then an answer only for those (small) countries; elsewhere the item needs its own place.

## Names in other languages

The game is played in English, Swedish, Norwegian, Finnish, German, Danish and Icelandic
(the TV's language). `title` and a topic's `name` are Swedish; the optional `names` object
holds the name per language (`en`, `sv`, `no`, `fi`, `de`, `da`, `is`). The game falls back to
English, then to the Swedish title, so a missing language is fine. `names.sv`, when given,
must equal the title.

`scripts/bulk/names.py` fills `names` from Wikidata labels (Python 3.11+, nothing else):

1. `python scripts/bulk/names.py match`: finds each place's Wikidata item, by its photo
   (P18) first, then by its Swedish title near its coordinates.
2. `python scripts/bulk/names.py labels`: fetches the labels (Norwegian from Bokmål, then
   Nynorsk).
3. `python scripts/bulk/names.py merge`: writes `names` into `content.json`. Topic names come
   from `scripts/bulk/topic-names.json`, and places whose title is a description rather
   than a name ("Kanelbulle (Stockholm)") from `scripts/bulk/names-manual.json`, both
   translated by hand.

Run it after a bulk import, and add new hand-written topics to `topic-names.json`.

## Changing the format

A change that older games cannot read (a renamed or required new field) raises
`schemaVersion`, and the game has to learn the new version first. Open an issue before such
a change.
