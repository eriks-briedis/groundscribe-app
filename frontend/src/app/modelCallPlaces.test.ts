import { describe, expect, it } from 'vitest';

import { articleInSearch, articlePlace, callPlace, filteredPlace, jobInSearch, jobPlace, listPlace, operationPlace } from './modelCallPlaces';

const ARTICLE = { projectId: 'p-1', articleId: 'a-1' };

describe('the places of the model calls', () => {
  it('keeps a list to an article, to a job of it, or to both', () => {
    expect(articlePlace(ARTICLE)).toBe('/projects/p-1/model-calls?article=a-1');
    expect(jobPlace(ARTICLE, 'job-9')).toBe('/projects/p-1/model-calls?job=job-9&article=a-1');
    expect(filteredPlace('p-1', { jobId: 'job-9', articleId: null })).toBe('/projects/p-1/model-calls?job=job-9');
    expect(filteredPlace('p-1', { jobId: null, articleId: null })).toBe('/projects/p-1/model-calls');
  });

  it('carries the article through the operation and the call, in a project only', () => {
    const project = { kind: 'project', projectId: 'p-1' } as const;

    expect(listPlace(project, 'a-1')).toBe('/projects/p-1/model-calls?article=a-1');
    expect(operationPlace(project, 'op-1', 'a-1')).toBe('/projects/p-1/model-calls/op-1?article=a-1');
    expect(callPlace(project, 'op-1', 'c-1', 'a-1')).toBe('/projects/p-1/model-calls/op-1/calls/c-1?article=a-1');
    expect(operationPlace(project, 'op-1')).toBe('/projects/p-1/model-calls/op-1');
    expect(callPlace({ kind: 'account' }, 'op-1', 'c-1', 'a-1')).toBe('/settings/model-calls/op-1/calls/c-1');
  });

  it('reads what a list is kept to from the address, and nothing from an empty value', () => {
    expect(articleInSearch('?job=job-9&article=a-1')).toBe('a-1');
    expect(jobInSearch('?job=job-9&article=a-1')).toBe('job-9');
    expect(articleInSearch('?article=')).toBeNull();
    expect(articleInSearch('')).toBeNull();
  });
});
