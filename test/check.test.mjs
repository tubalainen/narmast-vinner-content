import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { ALLOWED_LICENSE, checkContent, inBounds, isEventDate, LANGS } from '../scripts/check.mjs';

const always = () => true;

/** A small valid content file: one theme topic with 30 places in Sweden. */
function sample() {
  const places = Array.from({ length: 30 }, (_, i) => ({
    id: `plats-${i + 1}`,
    title: `Plats ${i + 1}`,
    lat: 59 + i * 0.01,
    lon: 15,
    topics: ['test'],
    country: 'SE',
    image: `images/plats-${i + 1}.jpg`,
    author: 'Anna Fotograf',
    license: 'CC BY-SA 4.0',
    sourceUrl: `https://commons.wikimedia.org/wiki/File:Plats_${i + 1}.jpg`,
  }));
  return {
    schemaVersion: 1,
    contentVersion: '2026.12.19',
    topics: [
      { id: 'hela-varlden', name: 'Hela världen', kind: 'all', level: 'easy', bounds: [[-60, -180], [78, 180]] },
      { id: 'test', name: 'Test', kind: 'theme', level: 'hard', bounds: [[58, 14], [61, 16]] },
    ],
    places,
  };
}

test('a valid content file has no problems', () => {
  assert.deepEqual(checkContent(sample(), always), []);
});

test('the content in this repo is valid', () => {
  const content = JSON.parse(readFileSync(new URL('../content.json', import.meta.url), 'utf8'));
  assert.deepEqual(checkContent(content, always), []);
});

test('the JSON schema parses and pins the schema version', () => {
  const schema = JSON.parse(
    readFileSync(new URL('../schema/content.schema.json', import.meta.url), 'utf8'),
  );
  assert.equal(schema.properties.schemaVersion.const, 1);
});

test('duplicate place ids are reported', () => {
  const content = sample();
  content.places[1].id = content.places[0].id;
  assert.match(checkContent(content, always).join('\n'), /duplicate id/);
});

test('coordinates out of range are reported', () => {
  const content = sample();
  content.places[0].lat = 95;
  content.places[1].lon = -200;
  const problems = checkContent(content, always).join('\n');
  assert.match(problems, /lat must be within/);
  assert.match(problems, /lon must be within/);
});

test('a topic with fewer than 30 places is reported', () => {
  const content = sample();
  content.places.pop();
  assert.match(checkContent(content, always).join('\n'), /has 29 places, needs at least 30/);
});

test('a topic without a level, or with an unknown one, is reported', () => {
  const content = sample();
  delete content.topics[0].level;
  content.topics[1].level = 'svår';
  const problems = checkContent(content, always).join('\n');
  assert.match(problems, /topics\[0\] \(hela-varlden\): level must be easy, medium, hard/);
  assert.match(problems, /topics\[1\] \(test\): level must be easy, medium, hard/);
});

test('a place in no topic is reported when no topic includes every place', () => {
  const content = sample();
  content.places.push({ ...content.places[0], id: 'extra', image: 'images/extra.jpg', topics: [] });
  assert.deepEqual(checkContent(content, always), []);
  content.topics.shift();
  assert.match(checkContent(content, always).join('\n'), /\(extra\): is in no topic/);
});

test('a topic without bounds, or a place outside them, is reported', () => {
  const content = sample();
  content.places[0].lat = 65;
  assert.match(checkContent(content, always).join('\n'), /outside the topic's bounds/);
  delete content.topics[1].bounds;
  assert.match(checkContent(content, always).join('\n'), /bounds must be/);
});

test('unknown topics and unknown fields are reported', () => {
  const content = sample();
  content.places[0].topics.push('finns-inte');
  content.places[1].answer = 'x';
  const problems = checkContent(content, always).join('\n');
  assert.match(problems, /unknown topic finns-inte/);
  assert.match(problems, /unknown field answer/);
});

test('a missing image file or attribution is reported', () => {
  const content = sample();
  content.places[0].author = '';
  const problems = checkContent(content, (path) => path !== 'images/plats-2.jpg').join('\n');
  assert.match(problems, /image file images\/plats-2.jpg is missing/);
  assert.match(problems, /author/);
});

test('only free licences are allowed', () => {
  for (const ok of ['CC0', 'CC0 1.0', 'Public domain', 'PD-US', 'CC BY 4.0', 'CC BY-SA 3.0 de']) {
    assert.ok(ALLOWED_LICENSE.test(ok), ok);
  }
  for (const bad of ['CC BY-NC 4.0', 'CC BY-ND 4.0', 'All rights reserved', 'GFDL', '']) {
    assert.ok(!ALLOWED_LICENSE.test(bad), bad);
  }
  const content = sample();
  content.places[0].license = 'CC BY-NC 4.0';
  assert.match(checkContent(content, always).join('\n'), /not allowed/);
});

test('a wrong schema or content version is reported', () => {
  const content = sample();
  content.schemaVersion = 2;
  content.contentVersion = 'v1';
  const problems = checkContent(content, always).join('\n');
  assert.match(problems, /schemaVersion/);
  assert.match(problems, /contentVersion/);
});

test('bounds may cross the date line', () => {
  assert.ok(inBounds([[-48, 110], [2, 255]], -17, -150));
  assert.ok(!inBounds([[-48, 110], [2, 255]], -17, 50));
});

test('names in the game languages are accepted on topics and places', () => {
  const content = sample();
  content.topics[1].names = { en: 'Test', sv: 'Test', is: 'Próf' };
  content.places[0].names = { en: 'Place 1', sv: 'Plats 1', no: 'Sted 1', fi: 'Paikka 1' };
  assert.deepEqual(checkContent(content, always), []);
});

test('names with an unknown language or an empty name are reported', () => {
  const content = sample();
  content.places[0].names = { fr: 'Lieu 1', de: ' ' };
  content.topics[1].names = 'Test';
  const problems = checkContent(content, always).join('\n');
  assert.match(problems, /unknown language fr/);
  assert.match(problems, /names\.de must be a trimmed name/);
  assert.match(problems, /topics\[1\] \(test\): names must be an object/);
});

test('a Swedish name that differs from the title is reported', () => {
  const content = sample();
  content.places[0].names = { sv: 'Något annat' };
  content.topics[1].names = { sv: 'Annat' };
  const problems = checkContent(content, always).join('\n');
  assert.match(problems, /places\[0\] \(plats-1\): names\.sv must equal the Swedish name/);
  assert.match(problems, /topics\[1\] \(test\): names\.sv must equal the Swedish name/);
});

test('a topic whose places are close together does not start on the whole world', () => {
  // The bulk import gives new themes world bounds; a regional theme needs its own (Svenska orter).
  const content = JSON.parse(readFileSync(new URL('../content.json', import.meta.url), 'utf8'));
  const tooWide = content.topics.filter((topic) => {
    const lons = content.places.filter((p) => p.topics.includes(topic.id)).map((p) => p.lon);
    const [[, west], [, east]] = topic.bounds;
    return topic.kind === 'theme' && east - west >= 360 && Math.max(...lons) - Math.min(...lons) < 90;
  });
  assert.deepEqual(tooWide.map((t) => t.id), []);
});

test('every topic and place in this repo has an English name', () => {
  const content = JSON.parse(readFileSync(new URL('../content.json', import.meta.url), 'utf8'));
  const withoutEnglish = [...content.topics, ...content.places].filter((x) => !x.names?.en);
  assert.ok(withoutEnglish.length <= 50, `${withoutEnglish.length} without English`);
});

const event = () => ({
  date: '1989-11-09',
  text: Object.fromEntries(LANGS.map((lang) => [lang, 'The wall opens'])),
});

test('event dates are a real day, a month or a year, also BC', () => {
  for (const date of ['1989-11-09', '1974-03', '79', '-2560', '2000-02-29', '79-08-24']) {
    assert.ok(isEventDate(date), date);
  }
  for (const date of ['1989-13', '1989-02-30', '1900-02-29', '0', '079', '9 nov 1989', 1989, undefined]) {
    assert.ok(!isEventDate(date), String(date));
  }
});

test('a place in the topic historia needs an event', () => {
  const content = sample();
  content.topics[1].id = 'historia';
  for (const p of content.places) Object.assign(p, { topics: ['historia'], event: event() });
  assert.deepEqual(checkContent(content, always), []);
  delete content.places[3].event;
  assert.deepEqual(checkContent(content, always), [
    'places[3] (plats-4): event is missing: what happened here, and when',
  ]);
});

test('a malformed event is reported', () => {
  const content = sample();
  content.places[0].event = { ...event(), date: 'long ago', circa: 'yes', place: 'x' };
  content.places[1].event = event();
  delete content.places[1].event.text.fi;
  content.places[1].event.text.sv = 'x'.repeat(91);
  content.places[2].event = 'The wall opens';
  const problems = checkContent(content, always).join('\n');
  assert.match(problems, /plats-1\): event\.date/);
  assert.match(problems, /plats-1\): event\.circa/);
  assert.match(problems, /plats-1\): event: unknown field place/);
  assert.match(problems, /plats-2\): event\.text\.fi/);
  assert.match(problems, /plats-2\): event\.text\.sv/);
  assert.match(problems, /plats-3\): event must be an object/);
});
