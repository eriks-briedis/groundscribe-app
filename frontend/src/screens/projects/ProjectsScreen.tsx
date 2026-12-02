import { useEffect, useRef, useState } from 'react';

import { listArticles } from '@/api/articles';
import { deleteProject, listProjects, renameProject, type Project } from '@/api/projects';
import { PageLayout } from '@/app/layouts';
import { Loaded, useResource } from '@/app/resource';
import { useSession } from '@/app/session';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';
import { EmptyState } from '@/ui/EmptyState';

import { forgetDeletedProject } from '../editor/forgetDeleted';
import { ConfirmDialog } from '../shared/ConfirmDialog';
import { SourceDropZone } from '../sources/SourceDropZone';

import { ConnectionHint } from './ConnectionHint';
import { ProjectRow } from './ProjectRow';
import { useCreateProject, type ProjectCreation } from './useCreateProject';

import '../shared/screen.css';
import './projects.css';

function NewProjectButton({ creation }: { creation: ProjectCreation }) {
  return (
    <Button variant="primary" size="lg" aria-disabled={creation.busy} onClick={() => void creation.create()}>
      {creation.busy ? 'Creating…' : 'New project'}
    </Button>
  );
}

export function ProjectsScreen() {
  const { user } = useSession();
  const projects = useResource(listProjects, []);
  const creation = useCreateProject();
  const [pending, setPending] = useState<Project | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  // The list a project was deleted from. The button that asked is gone with its row once the new list is drawn.
  const [deletedFrom, setDeletedFrom] = useState<Project[] | null>(null);

  useEffect(() => {
    if (deletedFrom === null || projects.data === deletedFrom) return;
    heading.current?.focus();
    setDeletedFrom(null);
  }, [deletedFrom, projects.data]);

  const rename = async (project: Project, title: string) => {
    await renameProject(project.id, title);
    projects.reload();
  };

  const remove = async (project: Project) => {
    // What the browser kept for the articles is theirs to forget once the project is gone, and their ids are known only now.
    const articles = await listArticles(project.id).catch(() => []);
    await deleteProject(project.id);
    if (user !== null) forgetDeletedProject(user.id, project.id, articles.map((article) => article.id));
    setPending(null);
    setDeletedFrom(projects.data);
    projects.reload();
  };

  return (
    <SourceDropZone variant="page" overlayText="Drop to start a project with these files" onFiles={creation.createFromFiles}>
      <PageLayout>
        <div className="projects-head">
          <header className="screen-head">
            <h1 ref={heading} tabIndex={-1} className="page-title">
              Projects
            </h1>
            <p className="screen-lead">
              A project holds the sources its articles share, and the articles themselves. Private to your account.
            </p>
          </header>
          <NewProjectButton creation={creation} />
        </div>
        {creation.problem ? <Banner tone="error">{creation.problem}</Banner> : null}
        <ConnectionHint />
        <Loaded resource={projects}>
          {(list) =>
            list.length === 0 ? (
              <EmptyState
                title="No projects yet"
                description="Start with an empty page. You can bring sources and a draft later."
                action={<NewProjectButton creation={creation} />}
              />
            ) : (
              <ul className="project-list" aria-label="Projects">
                {list.map((project) => (
                  <ProjectRow key={project.id} project={project} onRename={rename} onDelete={setPending} />
                ))}
              </ul>
            )
          }
        </Loaded>
        <p className="muted">
          Starting a project needs no model. Bring sources, paste a draft, or begin with an empty page.
        </p>
        {pending ? (
          <ConfirmDialog
            title="Delete this project?"
            consequence="The articles, all of their versions, the sources, the claims and the comments are deleted. This cannot be undone."
            confirmLabel="Delete project"
            danger
            onConfirm={() => remove(pending)}
            onClose={() => setPending(null)}
          />
        ) : null}
      </PageLayout>
    </SourceDropZone>
  );
}
