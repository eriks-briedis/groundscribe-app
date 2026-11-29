import { describe, expect, it } from 'vitest';

import { titleFromFile } from './titleFromFile';

describe('the title of a project started from a file', () => {
  it.each([
    ['eval-run-notes.md', 'Eval run notes'],
    ['retrieval_results.csv', 'Retrieval results'],
    ['design-doc-v3.pdf', 'Design doc v3'],
    ['Old-Draft.docx', 'Old Draft'],
  ])('turns %s into %s', (name, title) => {
    expect(titleFromFile(name)).toBe(title);
  });

  it('drops only the last extension', () => {
    expect(titleFromFile('results.2026.csv')).toBe('Results.2026');
  });

  it('keeps a name that has no extension', () => {
    expect(titleFromFile('notes')).toBe('Notes');
  });

  it('keeps the whole name of a file that only looks like an extension', () => {
    expect(titleFromFile('.gitignore')).toBe('.gitignore');
  });

  it('runs several dashes and spaces together into one space', () => {
    expect(titleFromFile('eval--run __ notes.md')).toBe('Eval run notes');
  });

  it('gives nothing when no name is left', () => {
    expect(titleFromFile('---.md')).toBe('');
  });
});
