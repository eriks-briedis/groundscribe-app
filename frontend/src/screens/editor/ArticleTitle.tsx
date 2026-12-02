import { useEffect, useRef, useState } from 'react';

import { InlineRename } from '../shared/InlineRename';

interface ArticleTitleProps {
  title: string;
  onRename: (title: string) => Promise<void>;
}

/** The article's title in the header; a click turns it into a field. */
export function ArticleTitle({ title, onRename }: ArticleTitleProps) {
  const [renaming, setRenaming] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const wasRenaming = useRef(false);

  // The field that had focus is gone: hand it back to the title.
  useEffect(() => {
    if (wasRenaming.current && !renaming) button.current?.focus();
    wasRenaming.current = renaming;
  }, [renaming]);

  if (renaming) {
    return <InlineRename title={title} label="Article title" onSave={onRename} onClose={() => setRenaming(false)} />;
  }
  return (
    <button ref={button} type="button" className="article-title" title="Rename article" onClick={() => setRenaming(true)}>
      {title}
    </button>
  );
}
