// Checks content.json and the images. Run: node scripts/validate.mjs
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { checkContent } from './check.mjs';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
let content;
try {
  content = JSON.parse(readFileSync(join(root, 'content.json'), 'utf8'));
} catch (error) {
  console.error(`content.json is not valid JSON: ${error.message}`);
  process.exit(1);
}
const problems = checkContent(content, (path) => existsSync(join(root, path)));
if (problems.length > 0) {
  console.error(`${problems.length} problem(s) in content.json:`);
  for (const problem of problems) console.error(`- ${problem}`);
  process.exit(1);
}
console.log(
  `content.json OK: ${content.topics.length} topics, ${content.places.length} places, ` +
    `version ${content.contentVersion}`,
);
