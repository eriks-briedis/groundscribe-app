import { describe, expect, it } from 'vitest';

import { isAllowedHref } from './link';

describe('isAllowedHref', () => {
  it.each([
    ['http', 'http://example.com/a?b=c#d'],
    ['https', 'https://example.com'],
    ['mailto', 'mailto:writer@example.com'],
    ['an upper-case scheme', 'HTTPS://EXAMPLE.COM'],
    ['a mixed-case mailto', 'MailTo:writer@example.com'],
    ['a character just above the C1 controls', 'https://example.com/¡'],
  ])('accepts %s', (_name, href) => {
    expect(isAllowedHref(href)).toBe(true);
  });

  it.each([
    ['a space', 'https://example.com/a b'],
    ['a tab', 'https://example.com/a\tb'],
    ['a line feed', 'https://example.com/a\nb'],
    ['a no-break space', 'https://example.com/a b'],
    ['an em space', 'https://example.com/a b'],
    ['a line separator', 'https://example.com/a b'],
    ['a byte order mark', 'https://example.com/a﻿b'],
    ['a null', 'https://example.com/a\u0000b'],
    ['the last C0 control', 'https://example.com/a\u001fb'],
    ['a delete', 'https://example.com/a\u007fb'],
    ['the first C1 control', 'https://example.com/a\u0080b'],
    ['a next-line control', 'https://example.com/a\u0085b'],
    ['the last C1 control', 'https://example.com/a\u009fb'],
    ['a leading space', ' https://example.com'],
    ['a control in a mailto address', 'mailto:writer@example.com\u0085'],
  ])('refuses %s', (_name, href) => {
    expect(isAllowedHref(href)).toBe(false);
  });

  it.each([
    ['a script address', 'javascript:alert(1)'],
    ['a data address', 'data:text/html,hello'],
    ['ftp', 'ftp://example.com'],
    ['a scheme-relative address', '//example.com'],
    ['no scheme', 'example.com'],
    ['a scheme in the middle', 'x-https://example.com'],
    ['an empty address', ''],
  ])('refuses %s', (_name, href) => {
    expect(isAllowedHref(href)).toBe(false);
  });

  it.each([[null], [undefined], [42]])('refuses %s, which is not text', (href) => {
    expect(isAllowedHref(href)).toBe(false);
  });
});
