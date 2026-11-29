import { describe, expect, it, vi } from 'vitest';

import { setDocument } from '../commands';
import { createTestEditor, doc, paragraph, text, comment } from '../testing';
import type { EditorProposal } from '../types';
import { currentProposals, presentProposals } from './proposalView';

const article = () =>
  doc(
    paragraph('intro', text('We moved the suite. '), text('6 of 10 tests passed', comment('m1')), text('. A decent first result.')),
    paragraph('next', text('The old index passed 8 of 10.')),
    paragraph('last', text('It was a long week.')),
  );

const rangeProposal = (overrides: Partial<EditorProposal> = {}): EditorProposal => ({
  id: 'x-1',
  number: 1,
  target: { kind: 'range', anchor: { blockId: 'intro', start: 20, end: 40, quote: '6 of 10 tests passed' }, code: false },
  replacement: 'only **6 of 10** tests passed',
  commentIds: [],
  ...overrides,
});

const blocksProposal = (overrides: Partial<EditorProposal> = {}): EditorProposal => ({
  id: 'x-2',
  number: 2,
  target: { kind: 'blocks', blockIds: ['next', 'last'], quote: 'The old index passed 8 of 10.\n\nIt was a long week.', inPlace: false },
  replacement: '## What changed\n\nThe old index passed 8 of 10.',
  commentIds: [],
  ...overrides,
});

function show(proposals: EditorProposal[], behaviour: Parameters<typeof createTestEditor>[1] = {}) {
  const editor = createTestEditor(article(), behaviour);
  editor.view.dispatch(presentProposals(editor.state.tr, proposals));
  return editor;
}

const drawn = (editor: ReturnType<typeof createTestEditor>) => editor.view.dom;

describe('drawing a proposal on a range', () => {
  it('strikes the text that would go and shows the new text after it as plain text', () => {
    const editor = show([rangeProposal()]);

    const removed = drawn(editor).querySelector('.proposal-removed');
    expect(removed).toHaveTextContent('6 of 10 tests passed');
    expect(removed).toHaveAttribute('data-proposal-id', 'x-1');
    expect(drawn(editor).querySelector('ins.proposal__added')).toHaveTextContent('only 6 of 10 tests passed');
  });

  it('marks the text that would go as deleted and the new text as inserted, for a screen reader that cannot see the strike-through', () => {
    const editor = show([rangeProposal()]);

    expect(drawn(editor).querySelector('del.proposal-removed')).toHaveTextContent('6 of 10 tests passed');
    expect(drawn(editor).querySelector('ins.proposal__added')).not.toBeNull();
    expect(drawn(editor).querySelector('.proposal .visually-hidden')).toHaveTextContent('Proposed replacement for comment 1:');
  });

  it('names a suggestion outside every comment as a suggestion', () => {
    const editor = show([rangeProposal({ number: null })]);

    expect(drawn(editor).querySelector('.proposal .visually-hidden')).toHaveTextContent('Suggested replacement:');
  });

  it('gives it Accept and Reject buttons that name the comment', () => {
    const editor = show([rangeProposal()]);

    expect(drawn(editor).querySelector('[aria-label="Accept edit 1"]')).toHaveTextContent('Accept');
    expect(drawn(editor).querySelector('[aria-label="Reject edit 1"]')).toHaveTextContent('Reject');
  });

  it('reports the choice made with a button', () => {
    const onProposalChoice = vi.fn();
    const editor = show([rangeProposal()], { onProposalChoice });

    drawn(editor).querySelector<HTMLButtonElement>('[aria-label="Accept edit 1"]')?.click();
    drawn(editor).querySelector<HTMLButtonElement>('[aria-label="Reject edit 1"]')?.click();

    expect(onProposalChoice.mock.calls).toEqual([
      ['x-1', 'accept'],
      ['x-1', 'reject'],
    ]);
  });

  it('says that the text is removed when the replacement is empty', () => {
    const editor = show([rangeProposal({ replacement: '' })]);

    expect(drawn(editor).querySelector('ins.proposal__added')).toHaveTextContent('Removed');
  });

  it('calls a proposal outside every comment a suggestion, which can be ignored', () => {
    const editor = show([rangeProposal({ number: null })]);

    expect(drawn(editor).querySelector('.proposal__tag')).toHaveTextContent('Suggestion');
    expect(drawn(editor).querySelector('[aria-label="Ignore suggestion"]')).not.toBeNull();
    expect(drawn(editor).querySelector('[aria-label="Accept suggestion"]')).not.toBeNull();
  });

  it('does not change the document, so there is nothing to save or undo', () => {
    const editor = createTestEditor(article());
    const before = JSON.stringify(editor.getJSON());

    editor.view.dispatch(presentProposals(editor.state.tr, [rangeProposal(), blocksProposal()]));

    expect(JSON.stringify(editor.getJSON())).toBe(before);
    expect(editor.can().undo()).toBe(false);
  });

  it('stops drawing a proposal that is taken away', () => {
    const editor = show([rangeProposal()]);

    editor.view.dispatch(presentProposals(editor.state.tr, []));

    expect(drawn(editor).querySelector('.proposal-removed')).toBeNull();
    expect(drawn(editor).querySelector('.proposal')).toBeNull();
  });

  it('follows the text when other text is typed before it', () => {
    const editor = show([rangeProposal({ target: { kind: 'range', anchor: { blockId: 'intro', start: 20, end: 40, quote: '6 of 10 tests passed' }, code: false } })]);

    editor.view.dispatch(editor.state.tr.insertText('Well. ', 1));

    expect(drawn(editor).querySelector('.proposal-removed')).toHaveTextContent('6 of 10 tests passed');
  });
});

describe('drawing a proposal on blocks', () => {
  it('strikes each block and shows the new blocks after the last of them', () => {
    const editor = show([blocksProposal()]);

    expect(drawn(editor).querySelectorAll('.proposal-removed--block')).toHaveLength(2);
    const added = drawn(editor).querySelector('.proposal--blocks');
    expect(added?.previousElementSibling).toHaveTextContent('It was a long week.');
    expect(added?.querySelector('h2')).toHaveTextContent('What changed');
    expect(added?.querySelector('p')).toHaveTextContent('The old index passed 8 of 10.');
    expect(added?.querySelector('[aria-label="Accept edit 2"]')).not.toBeNull();
  });
});

describe('a proposal that no longer fits the document', () => {
  it('is not drawn, and is reported as unplaced', () => {
    const onProposalsUnplaced = vi.fn();
    const editor = show([rangeProposal()], { onProposalsUnplaced });
    expect(onProposalsUnplaced).not.toHaveBeenCalled();

    editor.view.dispatch(editor.state.tr.insertText('7', 25, 26));
    editor.view.dispatch(editor.state.tr.insertText('x', 1));

    expect(onProposalsUnplaced).toHaveBeenCalledTimes(1);
    expect(onProposalsUnplaced).toHaveBeenCalledWith(['x-1']);
    expect(drawn(editor).querySelector('.proposal-removed')).toBeNull();
    expect(drawn(editor).querySelector('.proposal')).toBeNull();
  });

  it('is drawn again, and the report is withdrawn, when the text reads as it did, as after undoing a keystroke', () => {
    const onProposalsUnplaced = vi.fn();
    const editor = show([rangeProposal()], { onProposalsUnplaced });
    editor.view.dispatch(editor.state.tr.insertText('7', 25, 26));
    expect(drawn(editor).querySelector('.proposal-removed')).toBeNull();

    editor.commands.undo();

    expect(onProposalsUnplaced).toHaveBeenLastCalledWith([]);
    expect(drawn(editor).querySelector('.proposal-removed')).toHaveTextContent('6 of 10 tests passed');
  });

  it('is reported when the block is gone', () => {
    const onProposalsUnplaced = vi.fn();
    show([rangeProposal({ target: { kind: 'range', anchor: { blockId: 'gone', start: 0, end: 3, quote: 'abc' }, code: false } })], { onProposalsUnplaced });

    expect(onProposalsUnplaced).toHaveBeenCalledWith(['x-1']);
  });

  it('is reported for blocks whose text differs, or that are not next to each other', () => {
    const onProposalsUnplaced = vi.fn();
    show(
      [
        blocksProposal({ id: 'x-3', target: { kind: 'blocks', blockIds: ['next', 'last'], quote: 'Something else.', inPlace: false } }),
        blocksProposal({ id: 'x-4', target: { kind: 'blocks', blockIds: ['intro', 'last'], quote: 'x', inPlace: false } }),
      ],
      { onProposalsUnplaced },
    );

    expect(onProposalsUnplaced).toHaveBeenCalledWith(['x-3', 'x-4']);
  });

  it('is told once for as long as the set stays the same, and again when it changes', () => {
    const onProposalsUnplaced = vi.fn();
    const editor = show([blocksProposal()], { onProposalsUnplaced });
    editor.view.dispatch(editor.state.tr.insertText('!', editor.state.doc.content.size - 1));
    editor.view.dispatch(editor.state.tr.insertText('?', editor.state.doc.content.size - 1));
    expect(onProposalsUnplaced).toHaveBeenCalledTimes(1);

    editor.view.dispatch(editor.state.tr.delete(editor.state.doc.content.size - 3, editor.state.doc.content.size - 1));

    expect(onProposalsUnplaced).toHaveBeenCalledTimes(2);
    expect(onProposalsUnplaced).toHaveBeenLastCalledWith([]);
  });
});

describe('a proposal that answers comments', () => {
  it('is drawn where their marks are, although the offsets of its anchor are out of date', () => {
    const editor = show([rangeProposal({ commentIds: ['m1'], target: { kind: 'range', anchor: { blockId: 'intro', start: 3, end: 23, quote: '6 of 10 tests passed' }, code: false } })]);

    expect(drawn(editor).querySelector('.proposal-removed')).toHaveTextContent('6 of 10 tests passed');
  });

  it('is not drawn once the text under the marks is not the quote', () => {
    const onProposalsUnplaced = vi.fn();
    const editor = show([rangeProposal({ commentIds: ['m1'] })], { onProposalsUnplaced });

    editor.view.dispatch(editor.state.tr.insertText('7', 25, 26));

    expect(onProposalsUnplaced).toHaveBeenCalledWith(['x-1']);
  });
});

describe('a proposal in code', () => {
  const code = () => doc({ type: 'codeBlock', attrs: { id: 'c' }, content: [text('x = 1\ny = 2')] });
  const inCode = (code_: boolean): EditorProposal =>
    rangeProposal({ target: { kind: 'range', anchor: { blockId: 'c', start: 0, end: 5, quote: 'x = 1' }, code: code_ }, replacement: 'x = **3**' });

  it('shows the replacement as the text it is, with no formatting read from it', () => {
    const editor = createTestEditor(code());
    editor.view.dispatch(presentProposals(editor.state.tr, [inCode(true)]));

    expect(drawn(editor).querySelector('ins.proposal__added--code')).toHaveTextContent('x = **3**');
  });

  it('is not drawn when the block is not what the replacement was written for', () => {
    const onProposalsUnplaced = vi.fn();
    const editor = createTestEditor(code(), { onProposalsUnplaced });
    editor.view.dispatch(presentProposals(editor.state.tr, [inCode(false)]));

    expect(onProposalsUnplaced).toHaveBeenCalledWith(['x-1']);
  });
});

describe('a proposal on blocks that are not neighbours', () => {
  const list = () =>
    doc(
      paragraph('intro', text('Before.')),
      { type: 'bulletList', content: [{ type: 'listItem', content: [paragraph('a', text('First'))] }, { type: 'listItem', content: [paragraph('b', text('Second'))] }] },
    );
  const inPlace = (inPlaceFlag: boolean): EditorProposal =>
    blocksProposal({ target: { kind: 'blocks', blockIds: ['a', 'b'], quote: 'First\n\nSecond', inPlace: inPlaceFlag }, replacement: 'One.\n\nTwo.' });

  it('is drawn when it is to be replaced in place', () => {
    const editor = createTestEditor(list());
    editor.view.dispatch(presentProposals(editor.state.tr, [inPlace(true)]));

    expect(drawn(editor).querySelectorAll('.proposal-removed--block')).toHaveLength(2);
  });

  it('marks the blocks that would go as deleted and the new ones as inserted', () => {
    const editor = createTestEditor(list());
    editor.view.dispatch(presentProposals(editor.state.tr, [inPlace(true)]));

    const removed = [...drawn(editor).querySelectorAll('.proposal-removed--block')];
    expect(removed.map((block) => block.getAttribute('role'))).toEqual(['deletion', 'deletion']);
    expect(drawn(editor).querySelector('ins.proposal__added--blocks')).toHaveTextContent('One.');
    expect(drawn(editor).querySelector('.proposal .visually-hidden')).toHaveTextContent('Proposed replacement for comment');
  });

  it('is not drawn when it would have to take over the list', () => {
    const onProposalsUnplaced = vi.fn();
    const editor = createTestEditor(list(), { onProposalsUnplaced });
    editor.view.dispatch(presentProposals(editor.state.tr, [inPlace(false)]));

    expect(onProposalsUnplaced).toHaveBeenCalledWith(['x-2']);
  });
});

describe('loading another document', () => {
  it('keeps drawing the proposals that still fit it', () => {
    const editor = show([rangeProposal()]);

    setDocument(editor, article());

    expect(currentProposals(editor.state)).toHaveLength(1);
    expect(drawn(editor).querySelector('.proposal-removed')).toHaveTextContent('6 of 10 tests passed');
  });
});
