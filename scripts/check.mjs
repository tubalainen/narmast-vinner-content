// Content rules for content.json. Pure functions, no disk access: validate.mjs reads the
// files, and the tests call these directly.

export const SCHEMA_VERSION = 1;
/** Enough places that a game (first to 5 round wins, up to 6 players) rarely repeats a photo. */
export const MIN_PLACES_PER_TOPIC = 100;
/**
 * Topics allowed fewer places, because good photos are rare (the owner calls 100 a guideline
 * for new topics). Wrecks: most Commons photos of wrecks are taken under water. The others
 * shrank when photos that do not show a recognisable place were removed (issue #17).
 */
export const SMALL_TOPICS = {
  vrak: 40,
  oceanien: 50,
  stader: 95,
  berg: 15,
  huvudstader: 50,
  narke: 65,
  stockholm: 65,
  norge: 30,
  'topp-100': 85,
};
/** Topics about events: every place needs an `event`, shown with the answer (issue #21). */
export const EVENT_TOPICS = ['historia'];
/** The TV shows the event in a narrow panel next to the map. */
export const MAX_EVENT_TEXT = 90;
/** The game's languages: optional `names` on topics and places hold a name per language. */
export const LANGS = ['en', 'sv', 'no', 'fi', 'de', 'da', 'is'];

/** Licences we may show on a TV with attribution: CC0, public domain, CC BY and CC BY-SA. */
export const ALLOWED_LICENSE = /^(cc0( 1\.0)?|public domain|pd([- ].*)?|cc by(-sa)? \d\.\d( [a-z-]+)?)$/i;

const IMAGE = /^images\/[a-z0-9-]+\.(jpg|jpeg|png)$/;
const ID = /^[a-z0-9]+(-[a-z0-9]+)*$/;
const VERSION = /^\d{4}\.\d{2}\.\d{2}(\.\d+)?$/;
const KINDS = new Set(['all', 'region', 'country', 'theme']);
const PLACE_KEYS = new Set([
  'id', 'title', 'names', 'event', 'lat', 'lon', 'topics', 'country', 'image', 'author', 'license', 'licenseUrl',
  'sourceUrl',
]);

const isNumber = (v) => typeof v === 'number' && Number.isFinite(v);
const isText = (v) => typeof v === 'string' && v.trim().length > 0;

/**
 * Problems with an optional `names` object: known languages, non-empty text, and the Swedish
 * name (when given) the same as `swedish`, the title or name the game shows today.
 */
function namesProblems(names, swedish) {
  if (names === undefined) return [];
  if (!names || typeof names !== 'object' || Array.isArray(names)) {
    return ['names must be an object: language code to name'];
  }
  const problems = [];
  for (const [lang, name] of Object.entries(names)) {
    if (!LANGS.includes(lang)) problems.push(`names: unknown language ${lang} (${LANGS.join(', ')})`);
    else if (!isText(name) || name !== name.trim()) problems.push(`names.${lang} must be a trimmed name`);
  }
  if (names.sv !== undefined && names.sv !== swedish) problems.push('names.sv must equal the Swedish name');
  return problems;
}

const EVENT_DATE = /^(-?[1-9]\d{0,3})(?:-(\d{2})(?:-(\d{2}))?)?$/;

/** True for "1989-11-09", "1974-03", "79" and "-2560" (BC), when the day exists. */
export function isEventDate(value) {
  const match = typeof value === 'string' && EVENT_DATE.exec(value);
  if (!match) return false;
  const [, year, month, day] = match;
  if (month === undefined) return true;
  if (month < 1 || month > 12) return false;
  // setUTCFullYear, because Date.UTC reads the years 0-99 as 1900-1999.
  const lastDay = new Date(0);
  lastDay.setUTCFullYear(Number(year), Number(month), 0);
  return day === undefined || (day >= 1 && day <= lastDay.getUTCDate());
}

/** Problems with a place's `event`: what happened there and when. */
function eventProblems(event) {
  if (!event || typeof event !== 'object' || Array.isArray(event)) {
    return ['event must be an object with date and text'];
  }
  const problems = [];
  for (const key of Object.keys(event)) {
    if (!['date', 'circa', 'text'].includes(key)) problems.push(`event: unknown field ${key}`);
  }
  if (!isEventDate(event.date)) {
    problems.push('event.date must look like 1989-11-09, 1974-03, 79 or -2560 (BC)');
  }
  if (event.circa !== undefined && event.circa !== true) problems.push('event.circa must be true or left out');
  const text = event.text && typeof event.text === 'object' ? event.text : {};
  for (const lang of LANGS) {
    const value = text[lang];
    if (!isText(value) || value !== value.trim() || value.length > MAX_EVENT_TEXT) {
      problems.push(`event.text.${lang} must be a trimmed text of 1–${MAX_EVENT_TEXT} characters`);
    }
  }
  for (const lang of Object.keys(text)) {
    if (!LANGS.includes(lang)) problems.push(`event.text: unknown language ${lang}`);
  }
  return problems;
}

function boundsProblem(bounds) {
  if (!Array.isArray(bounds) || bounds.length !== 2) return 'must be [[south, west], [north, east]]';
  const [sw, ne] = bounds;
  if (![sw, ne].every((p) => Array.isArray(p) && p.length === 2 && p.every(isNumber))) {
    return 'must be [[south, west], [north, east]]';
  }
  if (sw[0] < -90 || ne[0] > 90 || sw[0] >= ne[0]) return 'south must be below north, within ±90';
  if (sw[1] < -180 || ne[1] > 360 || sw[1] >= ne[1]) return 'west must be left of east';
  return null;
}

/** True when the point is inside the bounds (east may run past 180 across the date line). */
export function inBounds(bounds, lat, lon) {
  const [[s, w], [n, e]] = bounds;
  if (lat < s || lat > n) return false;
  return (lon >= w && lon <= e) || (lon + 360 >= w && lon + 360 <= e);
}

/**
 * All problems in the content, as readable lines. `imageExists(path)` says whether an image
 * file is in the repo. An empty list means the content is valid.
 */
export function checkContent(content, imageExists) {
  const problems = [];
  const add = (where, text) => problems.push(`${where}: ${text}`);
  if (!content || typeof content !== 'object') return ['content.json: not a JSON object'];

  if (content.schemaVersion !== SCHEMA_VERSION) {
    add('schemaVersion', `must be ${SCHEMA_VERSION}`);
  }
  if (typeof content.contentVersion !== 'string' || !VERSION.test(content.contentVersion)) {
    add('contentVersion', 'must look like 2026.12.19 (or 2026.12.19.2)');
  }
  const topics = Array.isArray(content.topics) ? content.topics : [];
  const places = Array.isArray(content.places) ? content.places : [];
  if (topics.length === 0) add('topics', 'must be a non-empty list');
  if (places.length === 0) add('places', 'must be a non-empty list');

  const topicIds = new Set();
  const topicNames = new Set();
  for (const [i, t] of topics.entries()) {
    const where = `topics[${i}]${t?.id ? ` (${t.id})` : ''}`;
    if (!ID.test(String(t?.id))) add(where, 'id must be lowercase-with-dashes');
    else if (topicIds.has(t.id)) add(where, 'duplicate id');
    topicIds.add(t?.id);
    if (!isText(t?.name)) add(where, 'name is missing');
    else if (topicNames.has(t.name)) add(where, 'duplicate name');
    topicNames.add(t?.name);
    for (const problem of namesProblems(t?.names, t?.name)) add(where, problem);
    if (!KINDS.has(t?.kind)) add(where, 'kind must be all, region, country or theme');
    const bad = boundsProblem(t?.bounds);
    if (bad) add(where, `bounds ${bad}`);
  }

  const placeIds = new Set();
  const images = new Set();
  for (const [i, p] of places.entries()) {
    const where = `places[${i}]${p?.id ? ` (${p.id})` : ''}`;
    for (const key of Object.keys(p ?? {})) if (!PLACE_KEYS.has(key)) add(where, `unknown field ${key}`);
    if (!ID.test(String(p?.id))) add(where, 'id must be lowercase-with-dashes');
    else if (placeIds.has(p.id)) add(where, 'duplicate id');
    placeIds.add(p?.id);
    if (!isText(p?.title)) add(where, 'title is missing');
    for (const problem of namesProblems(p?.names, p?.title)) add(where, problem);
    if (p?.event !== undefined) for (const problem of eventProblems(p.event)) add(where, problem);
    else if (Array.isArray(p?.topics) && p.topics.some((id) => EVENT_TOPICS.includes(id))) {
      add(where, 'event is missing: what happened here, and when');
    }
    if (!isNumber(p?.lat) || p.lat < -90 || p.lat > 90) add(where, 'lat must be within ±90');
    if (!isNumber(p?.lon) || p.lon < -180 || p.lon > 180) add(where, 'lon must be within ±180');
    if (!Array.isArray(p?.topics)) add(where, 'topics must be a list');
    else {
      for (const id of p.topics) {
        const topic = topics.find((t) => t.id === id);
        if (!topic) add(where, `unknown topic ${id}`);
        else if (topic.kind === 'all') add(where, `topic ${id} includes every place; do not list it`);
      }
      if (new Set(p.topics).size !== p.topics.length) add(where, 'a topic is listed twice');
    }
    if (p?.country !== undefined && !/^[A-Z]{2}$/.test(String(p.country))) {
      add(where, 'country must be an ISO code like SE');
    }
    if (!IMAGE.test(String(p?.image))) add(where, 'image must be images/<name>.jpg (or .jpeg, .png)');
    else if (!imageExists(p.image)) add(where, `image file ${p.image} is missing`);
    else if (images.has(p.image)) add(where, `image ${p.image} is used twice`);
    images.add(p?.image);
    if (!isText(p?.author) || p.author.length > 80) add(where, 'author (photographer) must be 1–80 characters');
    else if (/^unknown$/i.test(p.author.trim())) add(where, 'author must be a name, not Unknown');
    if (!isText(p?.license) || !ALLOWED_LICENSE.test(p.license)) {
      add(where, `licence "${p?.license}" is not allowed (CC0, public domain, CC BY, CC BY-SA)`);
    }
    if (!/^https:\/\/commons\.wikimedia\.org\/wiki\/File:/.test(String(p?.sourceUrl))) {
      add(where, 'sourceUrl must be the photo page on Wikimedia Commons');
    }
  }

  // Every topic needs enough places for a game, and its map view must show them all.
  for (const t of topics) {
    if (!t?.id || boundsProblem(t.bounds)) continue;
    const inTopic = t.kind === 'all' ? places : places.filter((p) => p?.topics?.includes(t.id));
    const min = SMALL_TOPICS[t.id] ?? MIN_PLACES_PER_TOPIC;
    if (inTopic.length < min) {
      add(`topic ${t.id}`, `has ${inTopic.length} places, needs at least ${min}`);
    }
    for (const p of inTopic) {
      if (isNumber(p?.lat) && isNumber(p?.lon) && !inBounds(t.bounds, p.lat, p.lon)) {
        add(`topic ${t.id}`, `place ${p.id} is outside the topic's bounds`);
      }
    }
  }
  return problems;
}
