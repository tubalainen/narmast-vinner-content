# Närmast Vinner – frågor och ämnen

Content for **Närmast Vinner**, a party game: the TV shows a photo of a place, and the
players race to drop a pin on a map on their phones. Closest wins.

This repository holds the game's topics (ämnen) and questions (places with a photo), so they
can be updated and extended without a new release of the game.

- `content.json`: 32 topics and 3 421 places ([format](schema/content.schema.json))
- `images/`: the photos, from [Wikimedia Commons](https://commons.wikimedia.org/)

## Using the content

Read `content.json` from the `main` branch or from a release:

```
https://raw.githubusercontent.com/tubalainen/narmast-vinner-content/main/content.json
https://raw.githubusercontent.com/tubalainen/narmast-vinner-content/main/images/<file>
```

- `schemaVersion` is the format. Apps accept only the versions they know. It changes only
  for breaking changes.
- `contentVersion` is the date of the latest content change, e.g. `2026.12.19`.
- A topic of kind `all` contains every place; any other topic contains the places that list
  its id in `topics`. `bounds` is the map's start view for the topic: `[[south, west], [north, east]]`.

## Adding topics and questions

See [CONTRIBUTING.md](CONTRIBUTING.md). Every change is checked by CI: unique ids, valid
coordinates, a level, at least 30 places per topic inside the topic's map view, an allowed licence
and an existing image with attribution.

## Licence

- **Photos** (`images/`): each photo keeps its own licence, CC0, public domain, CC BY or
  CC BY-SA. The author, licence and source page of every photo are listed with the place in
  `content.json`. Credit them when you show the photo, as the game does.
- **The dataset** (`content.json`, the topic list, titles and coordinates) is licensed under
  [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
- **Scripts and tests** (`scripts/`, `test/`, `schema/`): CC BY-SA 4.0 as well.

See [LICENSE](LICENSE).
