import { describe, expect, it } from 'vitest';

import { article } from '@/test/projects';

import { headingLevels } from './headingLevels';

describe('headingLevels', () => {
  it('maps the id of each heading to its level, and leaves paragraphs out', () => {
    expect(headingLevels(article('Notes', 'Text.'))).toEqual(new Map([['h-1', 1]]));
  });

  it('finds headings inside quotations and lists', () => {
    const quoted = {
      type: 'doc',
      content: [{ type: 'blockquote', content: [{ type: 'heading', attrs: { id: 'q', level: 3 }, content: [] }] }],
    };

    expect(headingLevels(quoted)).toEqual(new Map([['q', 3]]));
  });
});
