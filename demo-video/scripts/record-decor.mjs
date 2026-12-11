#!/usr/bin/env node
// Renders assets/decor.html to transparent PNGs in assets/decor/ (free, local).
//   node record-decor.mjs [project dir]      (default: the current folder)
// One PNG per section: ring.png, frame.png, tag.png. See templates/decor.html.
import { chromium } from 'playwright';
import { mkdirSync } from 'node:fs';
import { join, resolve } from 'node:path';

const root = resolve(process.argv[2] || '.');
const out = join(root, 'assets/decor');
mkdirSync(out, { recursive: true });
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
for (const name of ['ring', 'frame', 'frame-overlay', 'tag']) {
  await page.goto(`file://${join(root, 'assets/decor.html')}#${name}`);
  await page.reload(); // :target applies on load
  await page.waitForTimeout(200);
  const el = page.locator(`#${name}`);
  if (!(await el.count())) continue;
  await el.screenshot({ path: join(out, `${name}.png`), omitBackground: true });
  console.log(join(out, `${name}.png`));
}
await browser.close();
