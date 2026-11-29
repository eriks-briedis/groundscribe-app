import { describe, expect, it } from 'vitest';

import { compareDocuments } from '@/editor';
import { doc, paragraph, text } from '@/editor/testing';

import { comparisonItems, FOLD_FROM } from './comparisonItems';

const plain = (id: string, value: string) => paragraph(id, text(value));
const items = (current: Parameters<typeof compareDocuments>[0], revised: Parameters<typeof compareDocuments>[1]) => comparisonItems(compareDocuments(current, revised).rows);

describe('comparisonItems', () => {
  it('folds a long stretch of paragraphs that did not change, and keeps the changes in view', () => {
    const same = Array.from({ length: FOLD_FROM + 2 }, (_, index) => plain(`s${index}`, `Paragraph ${index}.`));
    const result = items(doc(...same, plain('x', 'The pass rate looked fine.')), doc(...same, plain('y', 'The pass rate hid the failure.')));
    expect(result.map((item) => item.kind)).toEqual(['unchanged', 'block']);
    expect(result[0]).toMatchObject({ kind: 'unchanged' });
    expect(result[0]?.kind === 'unchanged' ? result[0].blocks : []).toHaveLength(FOLD_FROM + 2);
  });

  it('leaves a short stretch open', () => {
    const result = items(doc(plain('a', 'One.'), plain('b', 'Two.')), doc(plain('a', 'One.'), plain('b', 'Two.'), plain('c', 'Three.')));
    expect(result.map((item) => item.kind)).toEqual(['block', 'block', 'block']);
  });

  it('weaves a paragraph with a few words changed into one, with the words marked', () => {
    const [item] = items(doc(plain('a', 'The pass rate looked fine on the whole suite.')), doc(plain('b', 'The pass rate looked poor on the whole suite.')));
    expect(item).toMatchObject({ kind: 'block', block: { change: 'changed' } });
    expect(item?.kind === 'block' ? item.block.segments.map(({ op }) => op) : []).toEqual(['equal', 'delete', 'insert', 'equal']);
  });

  it('shows a paragraph that is written anew as the old one and the new one', () => {
    const result = items(doc(plain('a', 'Overlap helps retrieval.')), doc(plain('b', 'Nothing about this was measured.')));
    expect(result.map((item) => (item.kind === 'block' ? item.block.change : item.kind))).toEqual(['removed', 'added']);
  });

  it('shows a moved paragraph as the same text with a label at its new place and nothing where it was', () => {
    const result = items(doc(plain('a', 'Background.'), plain('b', 'Result.'), plain('c', 'Close.')), doc(plain('b', 'Result.'), plain('a', 'Background.'), plain('c', 'Close.')));
    const blocks = result.flatMap((item) => (item.kind === 'block' ? [item.block] : item.blocks));
    expect(blocks.map(({ change }) => change).sort()).toEqual(['moved', 'unchanged', 'unchanged']);
    expect(blocks).toHaveLength(3);
    for (const { segments } of blocks) expect(segments.map(({ op }) => op)).toEqual(['equal']);
  });

  it('shows a heading whose level changed as changed formatting of the same words', () => {
    const level = (value: number) => ({ type: 'heading', attrs: { id: 'h', level: value }, content: [text('Method')] });
    const [item] = items(doc(level(2)), doc(level(3)));
    expect(item).toMatchObject({ kind: 'block', block: { change: 'changed', format_changed: true, level: 3, block_type: 'heading' } });
  });
});
