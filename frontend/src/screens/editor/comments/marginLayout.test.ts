import { describe, expect, it } from 'vitest';

import { CARD_GAP, layoutMargin, type MarginItem } from './marginLayout';

const item = (id: string, anchor: number, height = 60): MarginItem => ({ id, anchor, height });
const tops = (items: MarginItem[], selected: string | null = null) => Object.fromEntries(layoutMargin(items, selected));

describe('layoutMargin', () => {
  it('puts each card level with its text when there is room', () => {
    expect(tops([item('a', 10), item('b', 200), item('c', 400)])).toEqual({ a: 10, b: 200, c: 400 });
  });

  it('pushes a later card down when it would overlap the one before', () => {
    expect(tops([item('a', 100), item('b', 120), item('c', 130)])).toEqual({ a: 100, b: 100 + 60 + CARD_GAP, c: 100 + 2 * (60 + CARD_GAP) });
  });

  it('never lets two cards overlap, whatever the order of the text and the heights', () => {
    const items = [item('a', 0, 120), item('b', 10, 40), item('c', 20, 200), item('d', 25, 30), item('e', 900, 80)];
    for (const selected of [null, 'a', 'c', 'e']) {
      const placed = layoutMargin(items, selected);
      const sorted = items.map(({ id, height }) => ({ top: placed.get(id) ?? NaN, height }));
      sorted.slice(1).forEach(({ top }, index) => expect(top).toBeGreaterThanOrEqual((sorted[index]?.top ?? 0) + (sorted[index]?.height ?? 0)));
    }
  });

  it('gives the selected card its exact place and moves the others round it', () => {
    const placed = tops([item('a', 300), item('b', 310), item('c', 320)], 'b');
    expect(placed.b).toBe(310);
    expect(placed.a).toBe(310 - CARD_GAP - 60);
    expect(placed.c).toBe(310 + 60 + CARD_GAP);
  });

  it('leaves the cards before the selected one where they were when it does not reach them', () => {
    expect(tops([item('a', 10), item('b', 500), item('c', 510)], 'b')).toEqual({ a: 10, b: 500, c: 568 });
  });

  it('brings cards that would be pushed above the page back, with the rest', () => {
    const placed = tops([item('a', 0), item('b', 20), item('c', 30)], 'c');
    expect(placed.a).toBe(0);
    expect((placed.c ?? 0) - (placed.b ?? 0)).toBe(60 + CARD_GAP);
    expect((placed.b ?? 0) - (placed.a ?? 0)).toBe(60 + CARD_GAP);
  });

  it('is empty for no cards', () => {
    expect(layoutMargin([], null).size).toBe(0);
  });
});
