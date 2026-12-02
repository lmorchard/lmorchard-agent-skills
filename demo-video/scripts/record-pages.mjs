// Scripted scroll videos of web pages, from a capture spec (pages.json).
//
//   node record-pages.mjs [--project DIR] [--spec pages.json] [--theme light|dark] [--only NAME]
//
// Each shot opens one page, enlarges it with CSS zoom, then runs its steps: hold, or
// scroll (eased) to a selector and hold. The video lands at captures/<out>, with
// {theme} in the name replaced by "" (light) or "-dark" (dark).
//
// pages.json:
//   {
//     "viewport": [1920, 1080], "zoom": 1.5,
//     "shots": [
//       { "name": "round3", "out": "screen-04a-round3{theme}.mp4",
//         "url": "round3-report/report.html",              // relative = a file in the project
//         "steps": [
//           { "hold": 2500 },
//           { "to": "h2:text(\"Primary tests\")", "ms": 1800, "hold": 3000 },
//           { "to": "text=take_snapshot is only", "ms": 1500, "hold": 6000, "offset": 0.35 }
//         ] }
//     ]
//   }
//
// "to" is a Playwright selector. "offset" is where the target sits in the frame
// (0 = top edge, 0.35 = about a third of the way down; default 0.08).
// Playwright records the viewport at CSS size, so the viewport is the full video
// frame and zoom keeps the text readable (a smaller viewport leaves a grey border).
import { chromium } from 'playwright';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readdirSync, readFileSync, rmSync, mkdirSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve, isAbsolute } from 'node:path';
import { parseArgs } from 'node:util';

const { values: opt } = parseArgs({
  options: {
    project: { type: 'string', default: '.' },
    spec: { type: 'string', default: 'pages.json' },
    theme: { type: 'string', default: 'light' },
    only: { type: 'string' },
  },
});
const project = resolve(opt.project);
const spec = JSON.parse(readFileSync(join(project, opt.spec), 'utf8'));
const scheme = opt.theme === 'dark' ? 'dark' : 'light';
const [width, height] = spec.viewport || [1920, 1080];
const VIEW = { width, height };
const zoom = spec.zoom ?? 1.5;
const captures = join(project, 'captures');
mkdirSync(captures, { recursive: true });

const pageUrl = (u) => (/^[a-z]+:/.test(u) ? u : 'file://' + (isAbsolute(u) ? u : join(project, u)));

async function scrollTo(page, selector, ms, offset = 0.08) {
  const el = page.locator(selector).first();
  const top = await el.evaluate((n) => n.getBoundingClientRect().top + window.scrollY);
  await page.evaluate(
    ({ target, ms }) =>
      new Promise((done) => {
        const start = window.scrollY;
        const t0 = performance.now();
        const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
        const tick = (now) => {
          const t = Math.min(1, (now - t0) / ms);
          window.scrollTo(0, start + (target - start) * ease(t));
          t < 1 ? requestAnimationFrame(tick) : done();
        };
        requestAnimationFrame(tick);
      }),
    { target: Math.max(0, top - VIEW.height * offset), ms },
  );
}

const browser = await chromium.launch();
for (const shot of spec.shots.filter((s) => !opt.only || s.name === opt.only)) {
  const dir = mkdtempSync(join(tmpdir(), 'rec-'));
  const context = await browser.newContext({ viewport: VIEW, colorScheme: scheme, recordVideo: { dir, size: VIEW } });
  const page = await context.newPage();
  const t0 = Date.now(); // the video starts with the page: a white blank, then loading
  await page.goto(pageUrl(shot.url));
  await page.waitForLoadState('networkidle');
  await page.evaluate((z) => { document.documentElement.style.zoom = String(z); }, shot.zoom ?? zoom);
  await page.waitForTimeout(100); // let the zoomed page paint
  const lead = (Date.now() - t0) / 1000; // cut this off: the clip starts on the loaded page
  for (const step of shot.steps) {
    if (step.to) await scrollTo(page, step.to, step.ms ?? 1500, step.offset);
    await page.waitForTimeout(step.hold ?? 0);
  }
  await context.close(); // finishes the video file
  const webm = join(dir, readdirSync(dir).find((f) => f.endsWith('.webm')));
  const out = join(captures, shot.out.replace('{theme}', scheme === 'dark' ? '-dark' : ''));
  execFileSync('ffmpeg', ['-v', 'error', '-y', '-i', webm, '-ss', lead.toFixed(2), '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-r', '30', '-crf', '18', out]);
  rmSync(dir, { recursive: true });
  console.log(out);
}
await browser.close();
