import { describe, expect, it } from 'vitest';

import { exportFileName } from './exportFileName';

describe('exportFileName', () => {
  it('lower-cases the title and joins its words with hyphens', () => {
    expect(exportFileName('Notes on a failed retrieval eval')).toBe('notes-on-a-failed-retrieval-eval.md');
  });

  it('turns each run of other characters into one hyphen, and trims hyphens from both ends', () => {
    expect(exportFileName('  --Chunk overlap: a first look (draft 2)!?  ')).toBe('chunk-overlap-a-first-look-draft-2.md');
  });

  it('keeps digits', () => {
    expect(exportFileName('Top 10 failures of 2026')).toBe('top-10-failures-of-2026.md');
  });

  it('keeps letters of other scripts, with the accents and signs that belong to them', () => {
    expect(exportFileName('Café au lait')).toBe('café-au-lait.md');
    expect(exportFileName('Café au lait')).toBe('café-au-lait.md');
    expect(exportFileName('Über die Prüfung')).toBe('über-die-prüfung.md');
    expect(exportFileName('Заметки об оценке')).toBe('заметки-об-оценке.md');
    expect(exportFileName('检索评估的失败笔记')).toBe('检索评估的失败笔记.md');
    expect(exportFileName('हिन्दी नोट्स')).toBe('हिन्दी-नोट्स.md');
  });

  it('never lets a path or a dot through', () => {
    expect(exportFileName('../../etc/passwd')).toBe('etc-passwd.md');
    expect(exportFileName('notes.v2/final')).toBe('notes-v2-final.md');
  });

  it('is limited to 80 characters, without a hyphen left at the cut', () => {
    const name = exportFileName(`${'a'.repeat(79)} b`);

    expect(name).toBe(`${'a'.repeat(79)}.md`);
    expect(exportFileName('word '.repeat(40))).toHaveLength(79 + '.md'.length);
    expect(exportFileName('x'.repeat(200))).toBe(`${'x'.repeat(80)}.md`);
  });

  it('does not cut a character in two', () => {
    const name = exportFileName('𝒜'.repeat(100));

    expect(Array.from(name.replace(/\.md$/, ''))).toHaveLength(80);
    expect(name).not.toContain('�');
  });

  it.each(['', '   ', '!!!', '---'])('falls back to "article" when %j has nothing to keep', (title) => {
    expect(exportFileName(title)).toBe('article.md');
  });
});
