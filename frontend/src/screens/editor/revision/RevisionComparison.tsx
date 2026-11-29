import { useState } from 'react';

import type { DiffRow } from '@/editor';

import { DiffBlockView, DiffSheet } from '../../shared/DiffBlock';

import { comparisonItems } from './comparisonItems';

/** The article as it would read, with what the revision changes marked in it, and the stretches that stay as they are folded away. */
export function RevisionComparison({ rows }: { rows: readonly DiffRow[] }) {
  const [opened, setOpened] = useState<ReadonlySet<string>>(new Set());
  const items = comparisonItems(rows);

  return (
    <DiffSheet label="The article with the revision's changes marked">
      {items.map((item) => {
        if (item.kind === 'block') return <DiffBlockView key={item.key} block={item.block} />;
        const open = opened.has(item.key);
        return (
          <div key={item.key} className="revision-fold">
            <button
              type="button"
              className="revision-fold__toggle"
              aria-expanded={open}
              onClick={() => setOpened((current) => new Set(open ? [...current].filter((key) => key !== item.key) : [...current, item.key]))}
            >
              {open ? `Hide ${item.blocks.length} unchanged paragraphs` : `${item.blocks.length} unchanged paragraphs`}
            </button>
            {open ? item.blocks.map((block, index) => <DiffBlockView key={`${block.block_id}:${index}`} block={block} />) : null}
          </div>
        );
      })}
    </DiffSheet>
  );
}
