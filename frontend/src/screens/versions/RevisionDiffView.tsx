import type { ReactNode } from 'react';

import type { RevisionDiff } from '@/api/projects';

type Block = RevisionDiff['blocks'][number];
type Segment = Block['segments'][number];

/** The page's own headings are above the article's, so the article's first level is the page's second. */
function headingTag(level: number): 'h2' | 'h3' | 'h4' {
  const tags = ['h2', 'h3', 'h4'] as const;
  return tags[Math.min(Math.max(level, 1), tags.length) - 1] ?? 'h4';
}

/** The deepest indent there is a class for. */
const MAX_INDENT = 3;

const indentClass = (depth: number) => (depth > 0 ? `revision-block--depth-${Math.min(depth, MAX_INDENT)}` : undefined);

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

function blockLabel(block: Block): string | null {
  if (block.change === 'moved') return 'Moved';
  if (block.format_changed) return 'Formatting changed';
  if (block.coarse) return 'Compared as a whole paragraph';
  return null;
}

function DiffBlockView({ block }: { block: Block }) {
  const label = blockLabel(block);
  const content = (
    <>
      {label === null ? null : <span className="revision-block__label">{label}</span>}
      {segments(block)}
    </>
  );
  const className = indentClass(block.depth);
  if (block.block_type === 'heading') {
    const Heading = headingTag(block.level ?? 1);
    return <Heading className={className}>{content}</Heading>;
  }
  if (block.block_type === 'codeBlock') return <pre className={className}>{content}</pre>;
  return <p className={className}>{content}</p>;
}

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
      <article className="prose-sheet revision-sheet" aria-label={`Revision ${diff.revision.ordinal} compared with current`}>
        <div className="prose">
          {diff.blocks.map((block, index) => (
            <DiffBlockView key={`${block.block_id}:${index}`} block={block} />
          ))}
        </div>
      </article>
    </>
  );
}
