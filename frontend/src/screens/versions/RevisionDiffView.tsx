import type { RevisionDiff } from '@/api/articles';

import { DiffBlockView, DiffSheet } from '../shared/DiffBlock';

/**
 * What changed between a revision and the current one, drawn in the article.
 *
 * The server did the comparing; this only lays its answer out in order:
 * text that is only in the older revision struck through, text that is only
 * in the current one tinted.
 */
export function RevisionDiffView({ diff }: { diff: RevisionDiff }) {
  if (diff.identical) {
    return <p className="revision-pane__note">No differences from the current version.</p>;
  }
  return (
    <>
      {diff.granularity === 'block' ? (
        <p className="revision-pane__note">This article is large, so changes are shown per paragraph.</p>
      ) : null}
      {diff.only_formatting ? (
        <p className="revision-pane__note">
          The words are the same. Only formatting or structure differs, for example a heading level, a link or a list.
        </p>
      ) : null}
      <DiffSheet label={`Revision ${diff.revision.ordinal} compared with current`}>
        {diff.blocks.map((block, index) => (
          <DiffBlockView key={`${block.block_id}:${index}`} block={block} />
        ))}
      </DiffSheet>
    </>
  );
}
