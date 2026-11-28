import type { ReactNode } from 'react';

import type { RevisionDiff } from '@/api/projects';

type Block = RevisionDiff['blocks'][number];
type Segment = Block['segments'][number];

/** Level of a heading whose level is not known: removed text is not in the current document. */
const DEFAULT_LEVEL = 2;

/** The page's own headings are above the article's, so the article's first level is the page's second. */
function headingTag(level: number): 'h2' | 'h3' | 'h4' | 'h5' | 'h6' {
  const tags = ['h2', 'h3', 'h4', 'h5', 'h6'] as const;
  return tags[Math.min(level, tags.length) - 1] ?? 'h6';
}

/** Marked in words as well, so that the change does not rest on a colour or a line. */
function Inserted({ children }: { children: string }) {
  return (
    <ins>
      <span className="visually-hidden">Added: </span>
      {children}
    </ins>
  );
}

function Deleted({ children }: { children: string }) {
  return (
    <del>
      <span className="visually-hidden">Removed: </span>
      {children}
    </del>
  );
}

function segments(block: Block): ReactNode {
  const whole = block.segments.map((segment) => segment.text).join('');
  // A block that is new or gone is all of one kind, whatever its pieces say.
  if (block.change === 'added') return <Inserted>{whole}</Inserted>;
  if (block.change === 'removed') return <Deleted>{whole}</Deleted>;
  return block.segments.map((segment: Segment, index) => {
    if (segment.op === 'insert') return <Inserted key={index}>{segment.text}</Inserted>;
    if (segment.op === 'delete') return <Deleted key={index}>{segment.text}</Deleted>;
    return segment.text;
  });
}

function DiffBlockView({ block, levels }: { block: Block; levels: ReadonlyMap<string, number> }) {
  const content = (
    <>
      {block.change === 'moved' ? <span className="revision-block__moved">Moved</span> : null}
      {segments(block)}
    </>
  );
  if (block.block_type === 'heading') {
    const Heading = headingTag(levels.get(block.block_id) ?? DEFAULT_LEVEL);
    return <Heading>{content}</Heading>;
  }
  if (block.block_type === 'codeBlock') return <pre>{content}</pre>;
  return <p>{content}</p>;
}

interface RevisionDiffViewProps {
  diff: RevisionDiff;
  /** Heading levels by block id, from the current document. */
  levels: ReadonlyMap<string, number>;
}

/**
 * What changed between a revision and the current one, drawn in the article.
 *
 * The server did the comparing; this only lays its answer out in order:
 * text that is only in the older revision struck through, text that is only
 * in the current one tinted.
 */
export function RevisionDiffView({ diff, levels }: RevisionDiffViewProps) {
  if (diff.blocks.every((block) => block.change === 'unchanged')) {
    return <p className="revision-pane__note">No differences from the current version.</p>;
  }
  return (
    <>
      {diff.granularity === 'block' ? (
        <p className="revision-pane__note">This article is large, so changes are shown per paragraph.</p>
      ) : null}
      <article className="prose-sheet revision-sheet" aria-label={`Revision ${diff.revision.ordinal} compared with current`}>
        <div className="prose">
          {diff.blocks.map((block, index) => (
            <DiffBlockView key={`${block.block_id}:${index}`} block={block} levels={levels} />
          ))}
        </div>
      </article>
    </>
  );
}
