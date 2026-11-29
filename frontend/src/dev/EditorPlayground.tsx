/** The editor on its own, with a panel showing what it holds and buttons that drive its ref. */
import { useMemo, useRef, useState } from 'react';

import {
  Editor,
  EditorErrorBoundary,
  documentFromJSON,
  documentToMarkdown,
  extractAnnotations,
  type Anchor,
  type DocumentJSON,
  type EditorComment,
  type EditorHandle,
  type HistoryState,
} from '@/editor';
import { Button, IconButton } from '@/ui';

import { SAMPLE_CLAIM_STATES, SAMPLE_COMMENTS, SAMPLE_COMMENT_TEXTS, SAMPLE_DOCUMENT, SAMPLE_FOOTNOTES } from './editorSample';

import './EditorPlayground.css';

const PLACED_CLAIM: Anchor = { blockId: 'sample-wrong', start: 105, end: 154, quote: 'a multi-hop answer usually sits across two chunks' };
// Offsets that no longer fit: the quote is found elsewhere in the block.
const RELOCATED_CLAIM: Anchor = { blockId: 'sample-wrong', start: 0, end: 5, quote: 'hid four failures of the same kind' };
// The text says 6 now: a result for the older wording must not land.
const OUTDATED_CLAIM: Anchor = { blockId: 'sample-intro', start: 57, end: 77, quote: '9 of 10 tests passed' };
const REPLACED_PHRASE: Anchor = { blockId: 'sample-intro', start: 94, end: 115, quote: 'a decent first result' };

export default function EditorPlayground() {
  const editor = useRef<EditorHandle>(null);
  const [doc, setDoc] = useState<DocumentJSON>(SAMPLE_DOCUMENT);
  const [comments, setComments] = useState<EditorComment[]>(SAMPLE_COMMENTS);
  const [selectedClaimId, setSelectedClaimId] = useState<string | null>('claim-passed');
  const [history, setHistory] = useState<HistoryState>({ canUndo: false, canRedo: false, undoDepth: 0 });
  const [selection, setSelection] = useState('');
  const [outcome, setOutcome] = useState('Nothing run yet.');

  const annotations = useMemo(() => extractAnnotations(documentFromJSON(doc)), [doc]);
  const markdown = useMemo(
    () => documentToMarkdown(doc, { footnotes: SAMPLE_FOOTNOTES, comments: SAMPLE_COMMENT_TEXTS }),
    [doc],
  );

  const commentOnSelection = () => {
    const number = Math.max(0, ...comments.map((comment) => comment.number)) + 1;
    const id = `comment-${number}`;
    if (editor.current?.addComment(id)) setComments([...comments, { id, number, status: 'pending' }]);
  };

  const placeClaims = () => {
    const result = editor.current?.applyClaims([
      { claimId: 'claim-placed', anchor: PLACED_CLAIM },
      { claimId: 'claim-relocated', anchor: RELOCATED_CLAIM },
      { claimId: 'claim-outdated', anchor: OUTDATED_CLAIM },
    ]);
    setOutcome(`applyClaims: ${JSON.stringify(result)}`);
  };

  const replacePhrase = () => {
    const result = editor.current?.replaceAnchor(REPLACED_PHRASE, 'a **disappointing** first result');
    setOutcome(`replaceAnchor: ${JSON.stringify(result)}`);
  };

  return (
    <div className="playground">
      <main id="main" className="playground__main">
        <EditorErrorBoundary document={SAMPLE_DOCUMENT}>
          <Editor
            ref={editor}
            ariaLabel="Article"
            initialDocument={SAMPLE_DOCUMENT}
            claimStates={SAMPLE_CLAIM_STATES}
            selectedClaimId={selectedClaimId}
            comments={comments}
            onChange={setDoc}
            onHistoryChange={setHistory}
            onSelectionChange={({ text }) => setSelection(text)}
            onClaimClick={setSelectedClaimId}
            onCommentClick={(id) => setOutcome(`Comment clicked: ${id}`)}
            onRequestComment={commentOnSelection}
          />
        </EditorErrorBoundary>
      </main>
      <aside className="playground__panel" aria-label="Editor state">
        <div className="playground__row">
          <IconButton icon="undo" label="Undo" disabled={!history.canUndo} onClick={() => editor.current?.undo()} />
          <IconButton icon="redo" label="Redo" disabled={!history.canRedo} onClick={() => editor.current?.redo()} />
          <Button variant="quiet" onClick={placeClaims}>
            Apply sample claims
          </Button>
          <Button variant="quiet" onClick={replacePhrase}>
            Replace sample phrase
          </Button>
        </div>
        <p className="mono" data-testid="outcome">
          {outcome}
        </p>
        <h2 className="eyebrow">Document</h2>
        <p data-testid="size">{JSON.stringify(doc).length} characters of JSON</p>
        <p className="muted" data-testid="selection">
          Selection: {selection === '' ? 'none' : selection}
        </p>
        <h2 className="eyebrow">Annotations · {annotations.length}</h2>
        <ul className="playground__list mono" data-testid="annotations">
          {annotations.map((annotation) => (
            <li key={`${annotation.kind}:${annotation.id}`}>
              {annotation.kind} {annotation.id} @ {annotation.blockId} [{annotation.start}, {annotation.end}) “{annotation.text}”
            </li>
          ))}
        </ul>
        <h2 className="eyebrow">Markdown</h2>
        <pre className="playground__markdown" data-testid="markdown">
          {markdown}
        </pre>
      </aside>
    </div>
  );
}
