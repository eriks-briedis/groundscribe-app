/**
 * Rules about where things may live, checked by reading the source.
 *
 * A behavioural test can show one module is well behaved; only a scan can show
 * that no module anywhere has started doing something it should not.
 */
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative, resolve, sep } from 'node:path';

import { describe, expect, it } from 'vitest';

const ROOT = process.cwd();
const SRC = resolve(ROOT, 'src');
const FAVICON = resolve(ROOT, 'public', 'favicon.svg');

function files(directory: string, pattern: RegExp): string[] {
  return readdirSync(directory).flatMap((entry) => {
    const path = join(directory, entry);
    if (statSync(path).isDirectory()) return files(path, pattern);
    return pattern.test(entry) ? [path] : [];
  });
}

function name(path: string): string {
  return relative(SRC, path).split(sep).join('/');
}

/** Comments may mention anything; the rules are about what the code does. */
function withoutComments(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:])\/\/.*$/gm, '$1');
}

const isTest = (path: string) => /\.test\.tsx?$/.test(path) || name(path).startsWith('test/');

describe('the frontend source', () => {
  it('reaches the network only from src/api', () => {
    const reaching = files(SRC, /\.tsx?$/)
      .filter((path) => !isTest(path))
      .filter((path) => /\bfetch\s*\(|\bEventSource\b|XMLHttpRequest|sendBeacon/.test(withoutComments(readFileSync(path, 'utf-8'))))
      .map(name)
      .filter((path) => !path.startsWith('api/'));

    expect(reaching).toEqual([]);
  });

  it('declares colours only in the token file', () => {
    const literal = /#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b|\brgba?\(|\bhsla?\(/;
    const allowed = [
      resolve(SRC, 'styles', 'tokens.css'),
      resolve(SRC, 'architecture.test.ts'),
      // It checks the brand colours by their values.
      resolve(SRC, 'styles', 'tokens.test.ts'),
      // The browser draws a favicon outside the page, where no stylesheet and so no token reaches.
      // The next test holds its literals to the token values instead.
      FAVICON,
    ];
    const offenders = [...files(SRC, /\.(?:tsx?|css|svg)$/), ...files(resolve(ROOT, 'public'), /\.svg$/), resolve(ROOT, 'index.html')]
      .filter((path) => !allowed.includes(path))
      .filter((path) => literal.test(withoutComments(readFileSync(path, 'utf-8'))))
      .map(name);

    expect(offenders).toEqual([]);
  });

  it('has a favicon that is the logo mark in the logo colours', () => {
    const page = readFileSync(resolve(ROOT, 'index.html'), 'utf-8');
    expect(page).toContain('<link rel="icon" type="image/svg+xml" href="/favicon.svg" />');

    const favicon = readFileSync(FAVICON, 'utf-8');
    const logo = readFileSync(resolve(SRC, 'ui', 'Icon.tsx'), 'utf-8');
    const shapes = [...favicon.matchAll(/ (?:d|rx|cx|cy|r)="[^"]+"/g)].map(([shape]) => shape);
    expect(shapes.length).toBeGreaterThan(4);
    for (const shape of shapes) expect(logo).toContain(shape);

    const tokens = readFileSync(resolve(SRC, 'styles', 'tokens.css'), 'utf-8');
    const logoColours = new Set([...tokens.matchAll(/--(?:primary|on-primary):\s*(#[0-9a-f]{6});/g)].map(([, colour]) => colour));
    const used = favicon.match(/#[0-9a-f]{6}\b/g) ?? [];
    expect(used.length).toBeGreaterThan(0);
    for (const colour of used) expect(logoColours).toContain(colour);
  });

  it('loads no font or stylesheet from another host', () => {
    const remote = /https?:\/\/[^\s'"`)]*(?:fonts\.|googleapis|gstatic|cdn)/i;
    const offenders = [...files(SRC, /\.(?:tsx?|css)$/), resolve(process.cwd(), 'index.html')]
      .filter((path) => name(path) !== 'architecture.test.ts')
      .filter((path) => remote.test(readFileSync(path, 'utf-8')))
      .map(name);

    expect(offenders).toEqual([]);
  });

  it('defines every dark token in both dark blocks, with the same value', () => {
    const tokens = readFileSync(join(SRC, 'styles', 'tokens.css'), 'utf-8');
    const declarations = (block: string) =>
      [...block.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map(([, key, value]) => `${key}: ${value}`).sort();
    const media = /@media \(prefers-color-scheme: dark\) \{\s*:root:not\(\[data-theme='light'\]\) \{([\s\S]*?)\}\s*\}/.exec(tokens);
    const explicit = /:root\[data-theme='dark'\] \{([\s\S]*?)\}/.exec(tokens);

    expect(media?.[1]).toBeDefined();
    expect(declarations(media?.[1] ?? '')).toEqual(declarations(explicit?.[1] ?? ''));
    expect(declarations(explicit?.[1] ?? '').length).toBeGreaterThan(20);
  });
});
