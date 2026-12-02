import { describe, expect, it } from 'vitest';

import { articleSummary } from '@/test/projects';

import { editorLink } from './editorLink';

const FIRST = articleSummary({ id: 'a-1' });
const SECOND = articleSummary({ id: 'a-2' });
const EDITOR = (id: string) => ({ to: `/projects/p-1/articles/${id}/editor`, label: 'Open editor' });
const PROJECT = { to: '/projects/p-1', label: 'Open the project' };

describe('where the Sources page leads on to', () => {
  it('is the editor of the only article', () => {
    expect(editorLink('p-1', [FIRST], null)).toEqual(EDITOR('a-1'));
    expect(editorLink('p-1', [FIRST], 'a-9')).toEqual(EDITOR('a-1'));
  });

  it('is the editor of the article the writer came from, when there are several', () => {
    expect(editorLink('p-1', [FIRST, SECOND], 'a-2')).toEqual(EDITOR('a-2'));
  });

  it('is the project\'s page when there are several and none is known, or the one known is gone', () => {
    expect(editorLink('p-1', [FIRST, SECOND], null)).toEqual(PROJECT);
    expect(editorLink('p-1', [FIRST, SECOND], 'a-9')).toEqual(PROJECT);
  });

  it('is the project\'s page when there is no article, and until the articles are known', () => {
    expect(editorLink('p-1', [], 'a-1')).toEqual(PROJECT);
    expect(editorLink('p-1', null, 'a-1')).toEqual(PROJECT);
  });
});
