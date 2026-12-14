// Backup PDFs of the deck, for when the web deck cannot be used (no internet, a browser problem).
//   node tools/qa/pdf.mjs                 dark theme (default)
//   node tools/qa/pdf.mjs --theme light   the light version
// Writes pdf/FishPin-Pitch-<Theme>.pdf (the 17 pitch slides, nothing else: the 17-slide cap) and
// pdf/FishPin-QA-Backup-<Theme>.pdf (the Q&A backup slides), served on the live site too.
// Each page is a still screenshot of the slide (every click step shown, videos on their poster frame),
// saved as a high-quality JPEG so the files stay small enough to email or upload. As in qa.mjs, the PDF is
// built from images because reveal.css's print styles wreck the navy slides.
import { chromium } from 'playwright-core';
import { mkdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const ROOT = resolve(import.meta.dirname, '..', '..');
const theme = process.argv.includes('--theme') ? process.argv[process.argv.indexOf('--theme') + 1] : 'dark';
if (!['dark', 'light'].includes(theme)) throw new Error(`--theme must be dark or light, not ${theme}`);
const Theme = theme[0].toUpperCase() + theme.slice(1);
const OUT = join(ROOT, 'pdf');
const TMP = join(ROOT, 'tools', 'qa', 'out', `pdf-${theme}`);
const pad = n => String(n).padStart(2, '0');

const browser = await chromium.launch({ channel: 'chrome' });
const ctx = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
const page = await ctx.newPage();
const errors = [];
page.on('pageerror', e => errors.push(e.message));
page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
await page.goto(pathToFileURL(join(ROOT, 'FishPin-Pitch.html')).href + `?static=1&theme=${theme}`);
await page.waitForFunction(() => window.__deckReady === true, null, { timeout: 15000 });
const slides = await page.evaluate(() => [...document.querySelectorAll('.reveal .slides > section')]
  .map((s, i) => ({ i, id: s.id, appendix: s.hasAttribute('data-appendix') })));

rmSync(TMP, { recursive: true, force: true });
mkdirSync(TMP, { recursive: true });
mkdirSync(OUT, { recursive: true });
for (const s of slides) {
  await page.evaluate(i => Reveal.slide(i), s.i);
  await page.waitForTimeout(400);
  s.file = join(TMP, `${pad(s.i + 1)}-${s.id}.jpg`);
  await page.screenshot({ path: s.file, type: 'jpeg', quality: 92 });
}

async function pdf(list, name) {
  const imgs = list.map((s, k) => `<img src="${pathToFileURL(s.file).href}"${k === list.length - 1 ? ' class="last"' : ''}>`).join('');
  const html = join(TMP, `${name}.html`);
  writeFileSync(html, `<!doctype html><html><head><meta charset="utf-8"><title>${name}</title><style>
@page { size: 1920px 1080px; margin: 0 }
html, body { margin: 0 }
img { display: block; width: 1920px; height: 1080px; break-after: page }
img.last { break-after: auto }
</style></head><body>${imgs}</body></html>`);
  const p = await ctx.newPage();
  await p.goto(pathToFileURL(html).href);
  await p.waitForFunction(() => [...document.images].every(i => i.complete && i.naturalWidth > 0), null, { timeout: 30000 });
  const file = join(OUT, `${name}.pdf`);
  await p.pdf({ path: file, width: '1920px', height: '1080px', printBackground: true, preferCSSPageSize: true });
  await p.close();
  const pages = (readFileSync(file, 'latin1').match(/\/Type\s*\/Page[^s]/g) || []).length;
  if (pages !== list.length) errors.push(`${name}.pdf has ${pages} pages, expected ${list.length}`);
  console.log(`pdf/${name}.pdf: ${pages} pages, ${(statSync(file).size / 1048576).toFixed(1)} MB`);
}

await pdf(slides.filter(s => !s.appendix), `FishPin-Pitch-${Theme}`);
await pdf(slides.filter(s => s.appendix), `FishPin-QA-Backup-${Theme}`);
await browser.close();
if (errors.length) { console.error('problems:\n  ' + errors.join('\n  ')); process.exit(1); }
