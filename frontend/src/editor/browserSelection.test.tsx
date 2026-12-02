import type { Editor as TiptapEditor } from '@tiptap/core';
import { act, render, screen } from '@testing-library/react';
import { createRef } from 'react';
import { beforeAll, describe, expect, it } from 'vitest';

import { Editor, type EditorHandle, type EditorProps } from './Editor';
import { claim, comment, doc, paragraph, placeCaret, rangeOf, select, stubLayout, table, text, type } from './testing';

beforeAll(stubLayout);

const article = () =>
  doc(
    paragraph('intro', text('We moved the suite last week. '), text('6 of 10 tests passed', claim('c1')), text('. I read that as a decent first result.')),
    paragraph('next', text('The old index', comment('m1')), text(' passed 8 of 10', claim('c2')), text('.')),
    table('t', ['Suite', 'Passed'], [['v2', '6 of 10']], { origin: { sourceId: 's1', sourceRevision: 1, table: 0, columns: ['Suite', 'Passed'], rows: [2] } }),
  );

/** What the page learns about the article while the writer works, and draws in it. */
const ARRIVALS: readonly (readonly [string, Partial<EditorProps>])[] = [
  ['a claim changes its state', { claimStates: { c1: 'recheck' } }],
  ['the comments are read', { comments: [{ id: 'm1', number: 1, status: 'pending' }] }],
  [
    'an edit is offered',
    { proposals: [{ id: 'x-1', number: 1, target: { kind: 'range', anchor: { blockId: 'next', start: 0, end: 13, quote: 'The old index' }, code: false }, replacement: 'The new index', commentIds: [] }] },
  ],
  ['the link of a table to its source is known', { tables: { sources: {}, links: { t: { state: 'source_removed', rows: [2], columns: ['Suite', 'Passed'], changedByHand: [], gone: false } } } }],
];

function renderEditor(props: Partial<EditorProps> = {}) {
  const ref = createRef<EditorHandle>();
  const view = render(<Editor ref={ref} ariaLabel="Article" initialDocument={article()} claimStates={{ c1: 'evidence' }} {...props} />);
  const content = screen.getByRole('textbox', { name: 'Article' });
  const live = (content as HTMLElement & { editor: TiptapEditor }).editor;
  const again = (next: Partial<EditorProps>) =>
    view.rerender(<Editor ref={ref} ariaLabel="Article" initialDocument={article()} claimStates={{ c1: 'evidence' }} {...props} {...next} />);
  return { content, live, handle: () => ref.current as EditorHandle, again };
}

/** What the browser does on a double-click: it selects the word at once, and tells the page in a later task. */
function browserSelects(content: HTMLElement, needle: string): void {
  const walker = document.createTreeWalker(content, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const at = node.textContent?.indexOf(needle) ?? -1;
    if (at < 0) continue;
    document.getSelection()?.setBaseAndExtent(node, at, node, at + needle.length);
    return;
  }
  throw new Error(`"${needle}" is not on the page`);
}

const selected = () => document.getSelection()?.toString();
const held = (live: TiptapEditor) => live.state.doc.textBetween(live.state.selection.from, live.state.selection.to);

/** The editor has the focus with the caret before the 6, as after the first click of a double-click, and the browser then selects the 6. */
function selectedByBrowser() {
  const rendered = renderEditor();
  act(() => {
    (rendered.live.view.dom as HTMLElement).focus();
    placeCaret(rendered.live, rangeOf(rendered.live, '6 of 10').from);
  });
  browserSelects(rendered.content, '6');
  expect(selected()).toBe('6');
  return rendered;
}

describe('a selection the browser has made and the editor has not heard of yet', () => {
  it.each(ARRIVALS)('is kept when %s', (_arrival, props) => {
    const { live, again } = selectedByBrowser();

    act(() => again(props));

    expect(selected()).toBe('6');
    expect(held(live)).toBe('6');
    act(() => type(live, '9'));
    expect(live.state.doc.child(0).textContent).toBe('We moved the suite last week. 9 of 10 tests passed. I read that as a decent first result.');
  });

  it('is kept when the article is changed by a command from the page', () => {
    const { live, handle } = selectedByBrowser();

    act(() => {
      handle().removeAnnotation('claim', 'c2');
      handle().applyClaims([]);
    });

    expect(selected()).toBe('6');
    expect(held(live)).toBe('6');
  });

  it('is kept when the editor gets the focus back', async () => {
    const { content, live } = renderEditor();
    const dom = live.view.dom as HTMLElement;
    act(() => {
      dom.focus();
      placeCaret(live, rangeOf(live, '6 of 10').from);
      dom.blur();
    });
    browserSelects(content, '6');

    act(() => dom.focus());
    // The editor looks at the selection again a moment after it gets the focus.
    await new Promise((resolve) => setTimeout(resolve, 60));

    expect(selected()).toBe('6');
    expect(held(live)).toBe('6');
  });

  it('is not the caret the browser puts at the start of the text when the focus comes from elsewhere', async () => {
    const { content, live } = renderEditor();
    const dom = live.view.dom as HTMLElement;
    act(() => {
      dom.focus();
      select(live, 'last week');
      dom.blur();
    });
    const first = document.createTreeWalker(content, NodeFilter.SHOW_TEXT).nextNode() as Text;
    document.getSelection()?.collapse(first, 0);

    act(() => dom.focus());
    await new Promise((resolve) => setTimeout(resolve, 60));

    expect(held(live)).toBe('last week');
    expect(selected()).toBe('last week');
  });

  it('is not taken over a selection the page set while the editor was out of focus', async () => {
    const { content, live } = renderEditor();
    const dom = live.view.dom as HTMLElement;
    act(() => {
      dom.focus();
      select(live, 'last week');
      dom.blur();
    });
    // The page moves the writer to a claim; the editor does not write to the page while it has no focus, so the page
    // still holds the selection from before.
    act(() => select(live, 'old index'));
    browserSelects(content, 'last week');

    act(() => dom.focus());
    await new Promise((resolve) => setTimeout(resolve, 60));

    expect(held(live)).toBe('old index');
    expect(selected()).toBe('old index');
  });

  it('is left alone when it is not in the editor', () => {
    const { live, again } = renderEditor();
    act(() => {
      (live.view.dom as HTMLElement).focus();
      placeCaret(live, rangeOf(live, '6 of 10').from);
    });
    const before = live.state.selection;
    const outside = document.body.appendChild(document.createElement('p'));
    outside.textContent = 'Outside';
    document.getSelection()?.selectAllChildren(outside);

    act(() => again({ claimStates: { c1: 'recheck' } }));

    expect(live.state.selection.eq(before)).toBe(true);
    outside.remove();
  });
});
