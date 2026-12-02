import { useEffect, useRef, useState } from 'react';

import { InlineRename } from '../shared/InlineRename';

interface ProjectNameProps {
  name: string;
  onRename: (name: string) => Promise<void>;
}

/** The project's name as its page's heading; a click turns it into a field. */
export function ProjectName({ name, onRename }: ProjectNameProps) {
  const [renaming, setRenaming] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const wasRenaming = useRef(false);

  // The field that had focus is gone: hand it back to the name.
  useEffect(() => {
    if (wasRenaming.current && !renaming) button.current?.focus();
    wasRenaming.current = renaming;
  }, [renaming]);

  if (renaming) {
    return <InlineRename title={name} label="Project name" onSave={onRename} onClose={() => setRenaming(false)} />;
  }
  return (
    <button ref={button} type="button" className="project-name" title="Rename project" onClick={() => setRenaming(true)}>
      {name}
    </button>
  );
}
