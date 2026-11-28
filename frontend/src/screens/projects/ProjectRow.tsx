import { useEffect, useRef, useState } from 'react';

import type { Project } from '@/api/projects';
import { Link, buildPath } from '@/app/router';
import { Button } from '@/ui/Button';

import { InlineRename } from '../shared/InlineRename';
import { RelativeTime } from '../shared/RelativeTime';

function words(count: number): string {
  return count === 1 ? '1 word' : `${count} words`;
}

interface ProjectRowProps {
  project: Project;
  onRename: (project: Project, title: string) => Promise<void>;
  onDelete: (project: Project) => void;
}

export function ProjectRow({ project, onRename, onDelete }: ProjectRowProps) {
  const [renaming, setRenaming] = useState(false);
  const row = useRef<HTMLLIElement>(null);
  const wasRenaming = useRef(false);
  const editor = buildPath('/projects/:projectId/editor', { projectId: project.id });

  // The field that had focus is gone: hand it back to the button that opened it.
  useEffect(() => {
    if (wasRenaming.current && !renaming) row.current?.querySelector<HTMLElement>('[data-rename]')?.focus();
    wasRenaming.current = renaming;
  }, [renaming]);

  return (
    <li ref={row} className="card project-row">
      <div className="project-row__about">
        {renaming ? (
          <InlineRename
            title={project.title}
            label={`Title of ${project.title}`}
            buttons
            onSave={(title) => onRename(project, title)}
            onClose={() => setRenaming(false)}
          />
        ) : (
          <>
            <Link to={editor} className="project-row__title">
              {project.title}
            </Link>
            <span className="project-row__meta">
              revision {project.revision_ordinal} · {words(project.word_count)} · edited{' '}
              <RelativeTime at={project.updated_at} />
            </span>
          </>
        )}
      </div>
      <div className="project-row__actions">
        {renaming ? null : (
          <>
            <Button
              data-rename=""
              variant="quiet"
              aria-label={`Rename ${project.title}`}
              onClick={() => setRenaming(true)}
            >
              Rename
            </Button>
            <Button variant="quiet" aria-label={`Delete ${project.title}`} onClick={() => onDelete(project)}>
              Delete
            </Button>
          </>
        )}
        <Button href={editor} variant="outline" aria-label={`Open ${project.title}`}>
          Open
        </Button>
      </div>
    </li>
  );
}
