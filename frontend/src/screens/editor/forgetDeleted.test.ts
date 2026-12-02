import { beforeEach, describe, expect, it } from 'vitest';

import { article } from '@/test/projects';

import { forgetDeletedArticle, forgetDeletedProject } from './forgetDeleted';
import { lastArticle, rememberArticle } from './lastArticle';
import { listBackups, writeBackup } from './localBackup';

const FIRST = { projectId: 'p-1', articleId: 'a-1' };
const SECOND = { projectId: 'p-1', articleId: 'a-2' };
const SNAPSHOT = { baseEtag: 'etag-0', document: article('Title', 'Unsaved.') };

/** What this browser keeps for `articleId`: a safety copy, the draft it handled and the brief that was typed. */
function keepFor(articleId: string) {
  writeBackup('writer', articleId, SNAPSHOT);
  localStorage.setItem(`groundscribe:draft-handled:${articleId}`, 'job-1');
  sessionStorage.setItem(`groundscribe:brief:${articleId}`, '{}');
}

const keptFor = (articleId: string) =>
  listBackups('writer', articleId).length + (localStorage.getItem(`groundscribe:draft-handled:${articleId}`) === null ? 0 : 1) + (sessionStorage.getItem(`groundscribe:brief:${articleId}`) === null ? 0 : 1);

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  sessionStorage.setItem('groundscribe:tab', 'tab-a');
});

describe('forgetting what a deleted article left in the browser', () => {
  it('removes where it was last open, its safety copies, its handled draft and its brief, and nothing of another article', () => {
    rememberArticle(FIRST);
    keepFor('a-1');
    keepFor('a-2');

    forgetDeletedArticle('writer', FIRST);

    expect(lastArticle()).toBeNull();
    expect(keptFor('a-1')).toBe(0);
    expect(keptFor('a-2')).toBe(3);
  });

  it('keeps where another article was last open', () => {
    rememberArticle(SECOND);

    forgetDeletedArticle('writer', FIRST);

    expect(lastArticle()).toEqual(SECOND);
  });

  it('does the same for every article of a deleted project, whichever of them was last open', () => {
    rememberArticle(SECOND);
    keepFor('a-1');
    keepFor('a-2');
    keepFor('a-3');

    forgetDeletedProject('writer', 'p-1', ['a-1', 'a-2']);

    expect(lastArticle()).toBeNull();
    expect(keptFor('a-1') + keptFor('a-2')).toBe(0);
    expect(keptFor('a-3')).toBe(3);
  });

  it('leaves the memory of another project alone', () => {
    rememberArticle({ projectId: 'p-9', articleId: 'a-9' });

    forgetDeletedProject('writer', 'p-1', []);

    expect(lastArticle()).toEqual({ projectId: 'p-9', articleId: 'a-9' });
  });
});
