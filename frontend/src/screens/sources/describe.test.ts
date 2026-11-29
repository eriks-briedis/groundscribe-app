import { describe, expect, it } from 'vitest';

import { linePassage } from '@/test/sources';

import { formatSize, isFixedWidth, locatorLabel, passageCount, readyText } from './describe';

describe('sizes', () => {
  it.each([
    [0, '0 B'],
    [900, '900 B'],
    [1536, '1.5 KB'],
    [2048, '2 KB'],
    [3.2 * 1024 * 1024, '3.2 MB'],
  ])('writes %d bytes as %s', (bytes, text) => {
    expect(formatSize(bytes)).toBe(text);
  });
});

describe('what ready means', () => {
  it.each([
    ['line', 'Ready, addressable by line'],
    ['page', 'Ready, addressable by page'],
    ['paragraph', 'Ready, addressable by paragraph'],
    ['row', 'Ready, addressable by row'],
    ['none', 'Ready'],
  ] as const)('says %s files are %s', (kind, text) => {
    expect(readyText(kind)).toBe(text);
  });

  it('counts passages', () => {
    expect(passageCount(1)).toBe('1 passage');
    expect(passageCount(12)).toBe('12 passages');
  });
});

describe('the location of a passage', () => {
  it('writes one line as its number and several as a range', () => {
    expect(locatorLabel({ line_start: 12, line_end: 12 })).toBe('12');
    expect(locatorLabel({ line_start: 12, line_end: 14 })).toBe('12–14');
  });

  it('writes a page, a paragraph and a row', () => {
    expect(locatorLabel({ page: 3, paragraph: 2 })).toBe('p. 3');
    expect(locatorLabel({ paragraph: 7 })).toBe('¶ 7');
    expect(locatorLabel({ row: 5, columns: ['suite', 'passed'] })).toBe('row 5');
  });

  it('calls the first row of a table the header', () => {
    expect(locatorLabel({ row: 0, columns: ['suite', 'passed'] })).toBe('header');
  });
});

describe('the type a passage is set in', () => {
  const prose = { ...linePassage(0, 'x', 1), locator: { paragraph: 1 } };

  it('keeps lines, rows and code fixed-width', () => {
    expect(isFixedWidth(linePassage(0, 'x', 1))).toBe(true);
    expect(isFixedWidth({ ...prose, kind: 'row', locator: { row: 1, columns: [] } })).toBe(true);
    expect(isFixedWidth({ ...prose, kind: 'code' })).toBe(true);
  });

  it('sets pages and paragraphs as prose', () => {
    expect(isFixedWidth(prose)).toBe(false);
    expect(isFixedWidth({ ...prose, locator: { page: 1 } })).toBe(false);
  });
});
