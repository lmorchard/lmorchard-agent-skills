// Records a local HTML page (a title card, a lead-out card) as a video.
//
//   node record-html.mjs <page.html> <out.mp4> [seconds] [--theme light|dark]
//
// The page is shown at 1920x1080 for <seconds> (default 6), so CSS animations play
// out on video. The first 0.3 s is dropped: the recording starts before the page paints.
import { chromium } from 'playwright';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { parseArgs } from 'node:util';

const { values: opt, positionals } = parseArgs({
  allowPositionals: true,
  options: { theme: { type: 'string', default: 'dark' } },
});
if (positionals.length < 2) {
  console.error('usage: node record-html.mjs <page.html> <out.mp4> [seconds] [--theme light|dark]');
  process.exit(2);
}
const [html, outArg, secArg] = positionals;
const seconds = Number(secArg || 6);
const VIEW = { width: 1920, height: 1080 };
const dir = mkdtempSync(join(tmpdir(), 'rec-'));
const browser = await chromium.launch();
const context = await browser.newContext({
  viewport: VIEW,
  colorScheme: opt.theme === 'light' ? 'light' : 'dark',
  recordVideo: { dir, size: VIEW },
});
const page = await context.newPage();
await page.goto('file://' + resolve(html));
await page.waitForTimeout(seconds * 1000);
await context.close();
await browser.close();
const webm = join(dir, readdirSync(dir).find((f) => f.endsWith('.webm')));
const out = resolve(outArg);
execFileSync('ffmpeg', ['-v', 'error', '-y', '-ss', '0.3', '-i', webm, '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-r', '30', '-crf', '18', out]);
rmSync(dir, { recursive: true });
console.log(out);
