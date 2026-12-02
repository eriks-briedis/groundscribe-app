import { useEffect, useRef, useState } from 'react';

import { ApiError } from '@/api/client';
import { nameRevision, type ArticleRef, type Revision } from '@/api/articles';
import { Button } from '@/ui/Button';

import { InlineRename } from '../shared/InlineRename';

interface NameRevisionProps {
  article: ArticleRef;
  revision: Revision;
  onNamed: (revision: Revision) => void;
}

/** Gives a version a name worth looking for later, changes it, or takes it away. */
export function NameRevision({ article, revision, onNamed }: NameRevisionProps) {
  const [naming, setNaming] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const wasNaming = useRef(false);

  // The field that had focus is gone: hand it back to the button that opened it.
  useEffect(() => {
    if (wasNaming.current && !naming) button.current?.focus();
    wasNaming.current = naming;
  }, [naming]);

  const name = async (next: string | null) => {
    onNamed(await nameRevision(article, revision.ordinal, next));
  };

  const removeName = async () => {
    setProblem(null);
    try {
      await name(null);
      button.current?.focus();
    } catch (failure) {
      setProblem(failure instanceof ApiError ? failure.detail : String(failure));
    }
  };

  if (naming) {
    return (
      <InlineRename
        title={revision.name ?? ''}
        label="Version name"
        buttons
        onSave={name}
        onClose={() => setNaming(false)}
      />
    );
  }
  return (
    <>
      <Button ref={button} variant="secondary" size="lg" onClick={() => setNaming(true)}>
        {revision.name ? 'Rename' : 'Name this version'}
      </Button>
      {revision.name ? (
        <Button variant="quiet" size="lg" onClick={() => void removeName()}>
          Remove name
        </Button>
      ) : null}
      {problem ? (
        <span role="alert" className="revision-pane__problem">
          {problem}
        </span>
      ) : null}
    </>
  );
}
