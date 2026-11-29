// Opens a page in headless Chromium, optionally runs steps, and saves a screenshot.
//
//   node shot.mjs <url> <out.png> [--w 1440] [--h 900] [--mobile] [--dark] [--full]
//                 [--wait <ms>] [--steps <file.mjs>] [--storage <state.json>]
//
// --mobile makes the page a phone's: touch input, mobile viewport handling
// and twice the pixel density. Pair it with --w 390 --h 844.
//
// A steps file default-exports `async (page) => { ... }` and runs before the
// screenshot. Console errors and failed requests are printed, so a blank page
// explains itself.
import { chromium } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const [url, out, ...rest] = process.argv.slice(2);
if (!url || !out) {
  console.error('usage: node shot.mjs <url> <out.png> [options]');
  process.exit(2);
}

const flag = (name) => rest.includes(`--${name}`);
const value = (name, fallback) => {
  const at = rest.indexOf(`--${name}`);
  return at >= 0 ? rest[at + 1] : fallback;
};

const browser = await chromium.launch();
const storage = value('storage');
const context = await browser.newContext({
  viewport: { width: Number(value('w', 1440)), height: Number(value('h', 900)) },
  colorScheme: flag('dark') ? 'dark' : 'light',
  storageState: storage,
  ...(flag('mobile') ? { isMobile: true, hasTouch: true, deviceScaleFactor: 2 } : {}),
});
const page = await context.newPage();
page.on('console', (message) => {
  if (message.type() === 'error') console.log(`[console] ${message.text()}`);
});
page.on('pageerror', (error) => console.log(`[pageerror] ${error.message}`));
page.on('requestfailed', (request) =>
  console.log(`[failed] ${request.method()} ${request.url()} ${request.failure()?.errorText}`),
);
page.on('response', (response) => {
  if (response.status() >= 400) console.log(`[${response.status()}] ${response.url()}`);
});

let failed = false;
try {
  await page.goto(url, { waitUntil: 'networkidle' });
  const steps = value('steps');
  if (steps) {
    const module = await import(pathToFileURL(resolve(steps)).href);
    await module.default(page);
  }
  const wait = Number(value('wait', 0));
  if (wait) await page.waitForTimeout(wait);
} catch (error) {
  failed = true;
  console.log(`[error] ${error.message}`);
}

const target = resolve(out);
await mkdir(dirname(target), { recursive: true });
await page.screenshot({ path: target, fullPage: flag('full') });
console.log(`${failed ? 'FAILED, state saved to' : 'saved'} ${target} (${page.url()})`);
if (storage && !failed) await context.storageState({ path: storage });
await browser.close();
process.exit(failed ? 1 : 0);
