/**
 * The colours must be readable in both themes, and the themes must be declared in step.
 *
 * Contrast is computed from the values in tokens.css (WCAG 2.2, 1.4.3 and 1.4.11), so a changed
 * token that breaks a pairing fails here and not in somebody's eyes.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import { describe, expect, it } from 'vitest';

const CSS = readFileSync(resolve(process.cwd(), 'src', 'styles', 'tokens.css'), 'utf-8');

type Palette = Record<string, string>;

/** The text between `opening` and the first `closing` after it. */
function between(opening: string, closing: string): string {
  const start = CSS.indexOf(opening);
  if (start < 0) throw new Error(`Nothing in tokens.css starts with ${opening}`);
  return CSS.slice(start + opening.length, CSS.indexOf(closing, start));
}

const declarations = (text: string): Palette => Object.fromEntries([...text.matchAll(/--([\w-]+):\s*([^;]+);/g)].map(([, name, value]) => [name, (value ?? '').trim()]));

const LIGHT_RULE = between(':root {', '\n}\n');
const DARK_QUERY_RULE = between("@media (prefers-color-scheme: dark) {\n  :root:not([data-theme='light']) {", '\n  }\n');
const DARK_CHOICE_RULE = between(":root[data-theme='dark'] {", '\n}\n');

const LIGHT = declarations(LIGHT_RULE);
const DARK_BY_QUERY = declarations(DARK_QUERY_RULE);
const DARK_BY_CHOICE = declarations(DARK_CHOICE_RULE);
const DARK: Palette = { ...LIGHT, ...DARK_BY_CHOICE };

function luminance(hex: string): number {
  const [red, green, blue] = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16) / 255).map((channel) => (channel <= 0.03928 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4));
  return 0.2126 * (red ?? 0) + 0.7152 * (green ?? 0) + 0.0722 * (blue ?? 0);
}

function contrast(foreground: string, background: string): number {
  const [lighter, darker] = [luminance(foreground), luminance(background)].sort((a, b) => b - a);
  return ((lighter ?? 0) + 0.05) / ((darker ?? 0) + 0.05);
}

const SURFACES = ['bg', 'surface', 'surface-subtle', 'surface-sunken'];
const STATES = ['evidence', 'recheck', 'unsupported', 'contradicted', 'unchecked'];

/** Pairs of tokens that are read as text, each needing 4.5 to 1: the strictest, for text of any size. */
const TEXT: [string, string][] = [
  ...['text', 'text-muted', 'text-faint', 'primary', 'primary-hover', 'danger'].flatMap((text): [string, string][] => SURFACES.map((surface): [string, string] => [text, surface])),
  ['on-primary', 'primary'],
  ['on-primary', 'primary-hover'],
  ['on-secondary', 'secondary'],
  ['text', 'secondary-tint'],
  ['text-muted', 'secondary-tint'],
  ['text', 'primary-tint'],
  ['text', 'insert-bg'],
  ['text', 'delete-bg'],
  ['delete-text', 'delete-bg'],
  ['danger', 'danger-tint'],
  ['primary', 'primary-tint'],
  ...STATES.flatMap((state): [string, string][] => [
    [`claim-${state}`, 'surface'],
    [`claim-${state}`, `claim-${state}-tint`],
    ['text', `claim-${state}-tint`],
  ]),
];

/** What is seen as a shape, not read: control borders, the focus ring, the line under inserted text. Each needs 3. */
const SHAPES: [string, string][] = [
  ...['border-strong', 'focus-ring', 'insert-line'].flatMap((shape): [string, string][] => SURFACES.map((surface): [string, string] => [shape, surface])),
  ['focus-ring', 'primary-tint'],
];

describe.each([
  ['light', LIGHT],
  ['dark', DARK],
] as const)('the %s theme', (_, palette) => {
  it.each(TEXT)('reads %s on %s at 4.5 to 1 or better', (foreground, background) => {
    expect(contrast(palette[foreground] ?? '', palette[background] ?? '')).toBeGreaterThanOrEqual(4.5);
  });

  it.each(SHAPES)('shows %s against %s at 3 to 1 or better', (shape, background) => {
    expect(contrast(palette[shape] ?? '', palette[background] ?? '')).toBeGreaterThanOrEqual(3);
  });

  it('keeps the brand colours', () => {
    expect(palette.primary).toBe(palette === LIGHT ? '#0e5e57' : '#3db0a3');
    expect(palette.secondary).toBe('#f2c230');
  });
});

describe('the dark theme', () => {
  it('is declared the same way for a system that asks for dark and for a person who chose it', () => {
    expect(DARK_BY_QUERY).toEqual(DARK_BY_CHOICE);
  });

  it('turns the browser\'s own controls dark, and the light theme turns them light', () => {
    expect(LIGHT_RULE).toContain('color-scheme: light;');
    expect(DARK_CHOICE_RULE).toContain('color-scheme: dark;');
    expect(DARK_QUERY_RULE).toContain('color-scheme: dark;');
  });

  it('has a shadow that shows on a dark page, since the light one does not', () => {
    expect(DARK_BY_CHOICE['shadow-dialog']).not.toBe(LIGHT['shadow-dialog']);
  });

  it('tells a state from the page by more than its colour: each claim state has a colour of its own', () => {
    const colours = STATES.map((state) => DARK[`claim-${state}`]);
    expect(new Set(colours).size).toBe(STATES.length);
  });
});
