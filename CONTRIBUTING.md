# Adding topics and questions

Every change is a pull request to `main`. CI checks it, and it is squash-merged. Bump
`contentVersion` in `content.json` to today's date in every PR that changes content
(`2026.12.24`, or `2026.12.24.2` for a second change that day).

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
     themes. Do not list `hela-varlden`; it contains every place.
   - `author`, `license`, `licenseUrl` and `sourceUrl` come from the photo's Commons page.
4. **Check it**: `npm run validate` and `npm test`.

## Add a topic

1. Add it to `topics` in `content.json`:

   ```json
   { "id": "slott", "name": "Slott och borgar", "kind": "theme", "bounds": [[34, -25], [72, 45]] }
   ```

   - `name` is Swedish, shown in the game.
   - `kind`: `region`, `country` or `theme` (`all` is only for Hela världen).
   - `bounds` is the map view players start with: `[[south, west], [north, east]]`. It must
     contain every place in the topic. East may exceed 180 for a view across the date line.
2. Add the topic's id to at least **12** places.
3. Run `npm run validate` and `npm test`.

## Changing the format

A change that older games cannot read (a renamed or required new field) raises
`schemaVersion`, and the game has to learn the new version first. Open an issue before such
a change.
