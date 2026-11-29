import { useEffect, useRef, useState } from 'react';

import type { DraftState } from '@/api/draft';
import type { Project } from '@/api/projects';
import { PageLayout } from '@/app/layouts';
import { buildPath, usePageTitle } from '@/app/router';
import { Badge } from '@/ui/Badge';
import { Banner } from '@/ui/Banner';
import { Button } from '@/ui/Button';

import { FormRefusal } from '../shared/FormRefusal';
import { useForm } from '../shared/useForm';
import { SourceDropZone } from '../sources/SourceDropZone';
import { useProjectSources } from '../sources/useProjectSources';

import { BriefActions } from './BriefActions';
import { BriefFields } from './BriefFields';
import { keepUnsentBrief, readUnsentBrief } from './briefMemory';
import { briefOf, valuesOf, type BriefField } from './briefValues';
import { SourcePicker } from './SourcePicker';
import { useSourceChoice } from './useSourceChoice';
import { useStartDraft } from './useStartDraft';

import '../shared/screen.css';
import './draft.css';

interface OpenedDraftProps {
  project: Project;
  /** What the server said about the project's drafts when the screen was opened. */
  state: DraftState;
}

/** The brief for a draft, with the sources it may draw on beside it. */
export function OpenedDraft({ project, state }: OpenedDraftProps) {
  usePageTitle(`${project.title} — draft`);
  const running = state.running_job_id !== null;
  // What was typed and not sent is newer than the brief that was last sent.
  const [earlier] = useState(() => readUnsentBrief(project.id) ?? state.last?.brief ?? null);
  const sources = useProjectSources(project.id);
  const choice = useSourceChoice(sources.sources, sources.loading, earlier?.source_ids ?? null);
  const starting = useStartDraft(project.id);
  const { sourceIds } = choice;

  const form = useForm<BriefField>({
    initial: valuesOf(earlier),
    validate: () => ({}),
    send: (values) => starting.send(briefOf(values, sourceIds)),
  });

  // Kept as it is typed; the brief as it was opened is already kept, or was sent.
  const opening = useRef(true);
  useEffect(() => {
    if (opening.current) opening.current = false;
    else keepUnsentBrief(project.id, briefOf(form.values, sourceIds));
  }, [form.values, sourceIds, project.id]);

  return (
    <SourceDropZone variant="page" overlayText="Drop to add as sources" onFiles={sources.add}>
      <PageLayout width={1240} project={{ id: project.id, title: project.title }}>
        <div className="draft-page">
          <div className="draft-main">
            <header className="screen-head">
              <div className="draft-title">
                <h1 className="page-title">Draft from your sources</h1>
                <Badge variant="outline" uppercase>
                  Optional
                </Badge>
              </div>
              <p className="screen-lead">
                One short brief, all of it editable later. The editor works the same with an empty page or the draft you brought.
              </p>
            </header>
            {running ? (
              <Banner
                title="A draft is being written."
                actions={
                  <Button variant="secondary" href={buildPath('/projects/:projectId/editor', { projectId: project.id })}>
                    Go to the editor
                  </Button>
                }
              >
                It will be waiting in the editor when it is done.
              </Banner>
            ) : null}
            <form ref={form.ref} className="draft-form card form-card" onSubmit={form.onSubmit} noValidate>
              <BriefFields form={form} />
              <FormRefusal message={form.refusal} />
              <BriefActions projectId={project.id} sending={form.sending} running={running} noConnection={starting.noConnection} wait={starting.wait} />
            </form>
          </div>
          <aside className="draft-aside">
            <SourcePicker sources={sources} choice={choice} problem={starting.sourcesProblem} />
            <section className="aside-card card" aria-labelledby="draft-silent">
              <h2 id="draft-silent">Where the sources are silent</h2>
              <p>The draft leaves the point out or inserts a visible TODO. It does not invent facts, numbers, experiences or sources.</p>
            </section>
          </aside>
        </div>
      </PageLayout>
    </SourceDropZone>
  );
}
