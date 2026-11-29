import { act, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { Editor } from './Editor';
import { comment, doc, paragraph, stubLayout, text } from './testing';
import type { CommentPositions } from './useCommentPositions';

afterEach(() => vi.restoreAllMocks());

const article = () => doc(paragraph('a', text('First.', comment('m1'))), paragraph('b', text('Second.')), paragraph('c', text('Third.', comment('m2'))));

/** The first marked text of each comment as the page lays it out: `tops` from the top of the document. */
function layOut(tops: Record<string, number>, page = 10) {
  stubLayout();
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
    const id = this.getAttribute('data-comment-id');
    return new DOMRect(0, id === null ? (this.classList.contains('editor__page') ? page : 0) : (tops[id] ?? 0), 0, 0);
  });
}

describe('where the comments start', () => {
  it('gives each comment the offset of its first line from the top of the page, not the badge after its text', () => {
    layOut({ m1: 50, m2: 400 });
    const seen: CommentPositions[] = [];
    render(
      <Editor
        ariaLabel="Article"
        initialDocument={article()}
        comments={[{ id: 'm1', number: 1, status: 'pending' }, { id: 'm2', number: 2, status: 'pending' }]}
        margin={(positions) => {
          seen.push(positions);
          return null;
        }}
      />,
    );

    expect([...(seen.at(-1) ?? new Map())]).toEqual([['m1', 40], ['m2', 390]]);
  });

  it('measures again when the text changes', () => {
    layOut({ m1: 50, m2: 400 });
    let latest: CommentPositions = new Map();
    render(<Editor ariaLabel="Article" initialDocument={article()} margin={(positions) => ((latest = positions), null)} />);
    expect(latest.get('m2')).toBe(390);

    layOut({ m1: 50, m2: 460 });
    const live = (screen.getByRole('textbox', { name: 'Article' }) as HTMLElement & { editor: { commands: { insertContentAt: (position: number, text: string) => void } } }).editor;
    act(() => live.commands.insertContentAt(1, 'More. '));

    expect(latest.get('m2')).toBe(450);
  });

  it('measures again when a font has arrived, which changes where the lines break', () => {
    layOut({ m1: 50, m2: 400 });
    const listeners: (() => void)[] = [];
    Object.defineProperty(document, 'fonts', { configurable: true, value: { addEventListener: (_: string, listener: () => void) => listeners.push(listener), removeEventListener: () => undefined } });
    let latest: CommentPositions = new Map();
    render(<Editor ariaLabel="Article" initialDocument={article()} margin={(positions) => ((latest = positions), null)} />);

    layOut({ m1: 50, m2: 520 });
    act(() => listeners.forEach((listener) => listener()));

    expect(latest.get('m2')).toBe(510);
    Reflect.deleteProperty(document, 'fonts');
  });

  it('measures nothing where there is no margin', () => {
    layOut({ m1: 50 });
    render(<Editor ariaLabel="Article" initialDocument={article()} />);

    expect(document.querySelector('.editor__margin')).toBeNull();
  });
});
