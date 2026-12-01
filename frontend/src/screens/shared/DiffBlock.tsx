import type { ReactNode } from 'react';

import type { RevisionDiff } from '@/api/projects';

import './diff-blocks.css';

export type DiffBlock = RevisionDiff['blocks'][number];
type Segment = DiffBlock['segments'][number];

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

function segments(block: DiffBlock): ReactNode {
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

/** A cell of a table is a block of text like the others, and is compared as one; this says where it is. */
const KIND_LABELS: Readonly<Record<string, string>> = { tableHeader: 'Table heading', tableCell: 'Table cell', table: 'Table' };

function blockLabel(block: DiffBlock): string | null {
  if (block.change === 'moved') return 'Moved';
  if (block.format_changed) return 'Formatting changed';
  if (block.coarse) return 'Compared as a whole paragraph';
  return KIND_LABELS[block.block_type] ?? null;
}

export function DiffBlockView({ block }: { block: DiffBlock }) {
  const label = blockLabel(block);
  const content = (
    <>
      {label === null ? null : <span className="revision-block__label">{label}</span>}
      {segments(block)}
    </>
  );
  const className = indentClass(block.depth);
  if (block.block_type === 'horizontalRule') return <hr className={className} />;
  if (block.block_type === 'heading') {
    const Heading = headingTag(block.level ?? 1);
    return <Heading className={className}>{content}</Heading>;
  }
  if (block.block_type === 'codeBlock') return <pre className={className}>{content}</pre>;
  if (block.block_type === 'table') return <p className={[className, 'revision-block--table'].filter(Boolean).join(' ')}>{content}</p>;
  return <p className={className}>{content}</p>;
}


/** The article's own sheet, in which a comparison is drawn: what the versions screen and the review of a revision share. */
export function DiffSheet({ label, children }: { label: string; children: ReactNode }) {
  return (
    <article className="prose-sheet revision-sheet" aria-label={label}>
      <div className="prose">{children}</div>
    </article>
  );
}
