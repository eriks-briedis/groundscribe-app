import { useEffect, useRef, useState } from 'react';

import { InlineRename } from '../shared/InlineRename';

interface ProjectTitleProps {
  title: string;
  onRename: (title: string) => Promise<void>;
}

/** The project's name in the header; a click turns it into a field. */
export function ProjectTitle({ title, onRename }: ProjectTitleProps) {
  const [renaming, setRenaming] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const wasRenaming = useRef(false);

  // The field that had focus is gone: hand it back to the title.
  useEffect(() => {
    if (wasRenaming.current && !renaming) button.current?.focus();
    wasRenaming.current = renaming;
  }, [renaming]);

  if (renaming) {
    return <InlineRename title={title} label="Project title" onSave={onRename} onClose={() => setRenaming(false)} />;
  }
  return (
    <button ref={button} type="button" className="project-title" title="Rename project" onClick={() => setRenaming(true)}>
      {title}
    </button>
  );
}
