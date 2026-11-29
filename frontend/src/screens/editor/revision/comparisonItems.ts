import type { DiffRow, BlockUnit, WordSegment } from '@/editor';

import type { DiffBlock } from '../../shared/DiffBlock';

/** A run of unchanged blocks this long is folded away, with a way to open it. */
export const FOLD_FROM = 3;

/** A paragraph of which less than this share of the characters stays is shown as the old one and the new one, not woven together. */
const WOVEN_SHARE = 0.4;

interface ComparisonBlock {
  key: string;
  block: DiffBlock;
  unchanged: boolean;
}

export type ComparisonItem =
  | { kind: 'block'; key: string; block: DiffBlock }
  | { kind: 'unchanged'; key: string; blocks: DiffBlock[] };

function blockOf(unit: BlockUnit, change: DiffBlock['change'], segments: WordSegment[], formatChanged = false): DiffBlock {
  return {
    block_id: String(unit.node.attrs.id ?? unit.index),
    block_type: unit.kind,
    change,
    coarse: false,
    depth: unit.depth,
    format_changed: formatChanged,
    level: unit.level,
    segments,
  };
}

const whole = (unit: BlockUnit, op: WordSegment['op']): WordSegment[] => (unit.text === '' ? [] : [{ op, text: unit.text }]);

function staying(words: readonly WordSegment[]): number {
  return words.filter(({ op }) => op === 'equal').reduce((sum, { text }) => sum + text.length, 0);
}

/** Whether the old and the new words can be read as one paragraph with some words changed. */
const reads = (before: BlockUnit, after: BlockUnit, words: readonly WordSegment[]) =>
  staying(words) >= WOVEN_SHARE * Math.max(before.text.length, after.text.length);

/** The blocks of the comparison, in reading order. A moved block is shown at its new place only. */
export function comparisonBlocks(rows: readonly DiffRow[]): ComparisonBlock[] {
  return rows.flatMap((row, index): ComparisonBlock[] => {
    const key = String(index);
    switch (row.change) {
      case 'unchanged':
        return [{ key, block: blockOf(row.after, 'unchanged', whole(row.after, 'equal')), unchanged: true }];
      case 'moved':
        return [{ key, block: blockOf(row.after, 'moved', whole(row.after, 'equal')), unchanged: false }];
      case 'moved-away':
        return [];
      case 'removed':
        return [{ key, block: blockOf(row.before, 'removed', whole(row.before, 'delete')), unchanged: false }];
      case 'added':
        return [{ key, block: blockOf(row.after, 'added', whole(row.after, 'insert')), unchanged: false }];
      case 'changed':
        if (!reads(row.before, row.after, row.words)) {
          return [
            { key: `${key}a`, block: blockOf(row.before, 'removed', whole(row.before, 'delete')), unchanged: false },
            { key: `${key}b`, block: blockOf(row.after, 'added', whole(row.after, 'insert')), unchanged: false },
          ];
        }
        return [{ key, block: blockOf(row.after, 'changed', row.words, row.format), unchanged: false }];
    }
  });
}

/** The comparison as it is drawn: the changes in full, and the stretches that did not change folded. */
export function comparisonItems(rows: readonly DiffRow[]): ComparisonItem[] {
  const items: ComparisonItem[] = [];
  let run: { key: string; block: DiffBlock }[] = [];
  const endRun = () => {
    const first = run[0];
    if (first && run.length >= FOLD_FROM) items.push({ kind: 'unchanged', key: first.key, blocks: run.map(({ block }) => block) });
    else items.push(...run.map(({ key, block }): ComparisonItem => ({ kind: 'block', key, block })));
    run = [];
  };
  for (const { key, block, unchanged } of comparisonBlocks(rows)) {
    if (unchanged) run.push({ key, block });
    else {
      endRun();
      items.push({ kind: 'block', key, block });
    }
  }
  endRun();
  return items;
}
