/** Every primitive in every variant, for checking against the design in both themes. */
import { useState, type ReactNode } from 'react';

import { AppHeader } from '@/app/AppHeader';
import { Disclosure } from '@/components/Disclosure';
import { Section } from '@/components/Section';
import {
  Badge,
  Banner,
  Button,
  CLAIM_STATES,
  CLAIM_STATE_ORDER,
  Checkbox,
  ClaimBadge,
  ClaimMark,
  CountBadge,
  Dialog,
  EmptyState,
  ICON_NAMES,
  Icon,
  IconButton,
  LogoMark,
  Menu,
  NavTabs,
  PasswordField,
  RadioGroup,
  Select,
  Spinner,
  StatusPill,
  Table,
  Tabs,
  TextArea,
  TextField,
  type ButtonSize,
  type ButtonVariant,
} from '@/ui';

import './UiGallery.css';

const VARIANTS: readonly ButtonVariant[] = ['primary', 'outline', 'secondary', 'quiet', 'danger'];
const SIZES: readonly ButtonSize[] = ['sm', 'md', 'lg', 'xl'];

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="gallery__group">
      <h2 className="eyebrow">{title}</h2>
      {children}
    </section>
  );
}

function Headers() {
  return (
    <div className="gallery__stack gallery__frame">
      <AppHeader user={{ displayName: 'Writer', isAdmin: false }} onSignOut={() => undefined} />
      <AppHeader user={{ displayName: 'Admin', isAdmin: true }} onSignOut={() => undefined} />
      <AppHeader
        user={{ displayName: 'Writer', isAdmin: false }}
        project={{ id: 'sample', name: 'Retrieval evaluation' }}
      />
      <AppHeader
        project={{
          id: 'sample',
          name: 'Retrieval evaluation',
          article: {
            id: 'notes',
            title: 'Notes on a failed retrieval eval',
            switch: [
              { id: 'notes', label: 'Notes on a failed retrieval eval', group: 'articles', current: true, onSelect: () => undefined },
              { id: 'overlap', label: 'Chunk overlap, a first look', group: 'articles', onSelect: () => undefined },
              { id: 'new-article', label: 'New article', group: 'new', onSelect: () => undefined },
            ],
            problem: null,
          },
        }}
        actions={
          <>
            <span className="muted">Autosaved, revision 14</span>
            <IconButton icon="undo" label="Undo" />
            <IconButton icon="redo" label="Redo" />
            <Button variant="quiet" href="/projects/sample/articles/notes/versions">
              Versions
            </Button>
            <Button variant="primary" href="/projects/sample/articles/notes/export">
              Export
            </Button>
          </>
        }
      />
    </div>
  );
}

function Buttons() {
  return (
    <div className="gallery__stack">
      {VARIANTS.map((variant) => (
        <div key={variant} className="gallery__row">
          {SIZES.map((size) => (
            <Button key={size} variant={variant} size={size}>
              {variant} {size}
            </Button>
          ))}
          <Button variant={variant} disabled>
            disabled
          </Button>
          <Button variant={variant} href="/projects">
            as link
          </Button>
        </div>
      ))}
      <div className="gallery__row">
        <IconButton icon="undo" label="Undo" />
        <IconButton icon="redo" label="Redo" />
        <IconButton icon="close" label="Close" variant="secondary" size="sm" />
        <IconButton icon="upload" label="Upload" variant="primary" size="lg" />
        <IconButton icon="redo" label="Redo (unavailable)" disabled />
      </div>
      <div className="gallery__narrow">
        <Button variant="primary" size="xl" block>
          Block button
        </Button>
      </div>
    </div>
  );
}

function Fields() {
  return (
    <div className="gallery__grid">
      <TextField label="Connection name" placeholder="my-endpoint" />
      <TextField label="Sign-in name" size="lg" defaultValue="writer" />
      <TextField
        label="Base URL"
        type="url"
        mono
        placeholder="https://[YOUR-ENDPOINT]/v1"
        hint="GroundScribe treats this as a plain API endpoint."
      />
      <TextField label="Model identifier" mono defaultValue="" error="Enter a model identifier." />
      <PasswordField
        label="Password"
        hint="Use a long passphrase. Only a salted hash is stored."
        autoComplete="new-password"
      />
      <TextField label="Voice guidance" optional placeholder="Plain, first person, no hype" />
      <Select
        label="Approximate length"
        options={[
          { value: 'short', label: 'Short, up to 600 words' },
          { value: 'medium', label: 'Medium, up to 1,200 words' },
          { value: 'long', label: 'Long, up to 2,000 words' },
        ]}
      />
      <TextField label="Disabled" disabled defaultValue="Cannot be changed" />
      <TextArea
        label="Main argument or takeaway"
        rows={2}
        placeholder="The pass rate hid the failure that mattered."
      />
      <TextArea label="Note for the history" error="Add a short note." />
    </div>
  );
}

type Passage = 'csv' | 'pdf' | 'image';
type Reason = 'source' | 'evidence' | 'interpretation';

function Choices() {
  const [passage, setPassage] = useState<Passage>('csv');
  const [reason, setReason] = useState<Reason>('source');
  return (
    <div className="gallery__grid">
      <div className="gallery__stack">
        <Checkbox label="Visible TODO markers" defaultChecked />
        <Checkbox label="Pending comments, as hidden Markdown comments" />
        <Checkbox
          label={<span className="mono">old-draft.docx</span>}
          description="As a writing example for voice, not as evidence."
          defaultChecked
        />
        <Checkbox
          label={<span className="mono">design-doc-v3.pdf</span>}
          description="Still extracting. Available when it finishes."
          disabled
        />
      </div>
      <RadioGroup<Reason>
        legend="Why does the sentence stay?"
        value={reason}
        onChange={setReason}
        options={[
          { value: 'source', label: 'The source is wrong or out of date' },
          { value: 'evidence', label: 'I have evidence that I cannot add as a source' },
          { value: 'interpretation', label: 'This is my interpretation, not a factual claim' },
        ]}
      />
      <RadioGroup<Passage>
        legend="Passages that mention it"
        variant="card"
        value={passage}
        onChange={setPassage}
        options={[
          {
            value: 'csv',
            label: <strong className="mono">retrieval-results.csv · column latency_ms, summary row</strong>,
            description: <span className="mono">p95, 184</span>,
          },
          {
            value: 'pdf',
            label: <strong className="mono">design-doc-v3.pdf · page 9</strong>,
            description: <span className="mono">Target: p95 latency under 200 ms.</span>,
          },
          {
            value: 'image',
            label: <strong className="mono">whiteboard-photo.png · whole file</strong>,
            description: 'Not readable as text. Link it by hand with a note saying what it shows.',
          },
        ]}
      />
    </div>
  );
}

function Banners() {
  return (
    <div className="gallery__stack">
      <Banner title="A check started on revision 14 finished after your edit." onDismiss={() => undefined}>
        Its results were kept only for sentences you did not change.
      </Banner>
      <Banner
        tone="warning"
        title="One source is still extracting."
        actions={<Button variant="secondary">Check again</Button>}
      >
        Claims that rely on it stay unchecked until it finishes.
      </Banner>
      <Banner tone="error" title="The endpoint refused the key." onDismiss={() => undefined}>
        Nothing was sent. Check the key in Settings.
      </Banner>
    </div>
  );
}

function Badges() {
  return (
    <div className="gallery__stack">
      <div className="gallery__row">
        {CLAIM_STATE_ORDER.map((state) => (
          <ClaimBadge key={state} state={state} />
        ))}
      </div>
      <div className="gallery__row">
        {CLAIM_STATE_ORDER.map((state) => (
          <ClaimBadge key={state} state={state} variant="tint" />
        ))}
      </div>
      <div className="gallery__row">
        <Badge icon="check">No open findings at the last check</Badge>
        <Badge tone="primary" variant="pill">
          This session
        </Badge>
        <Badge variant="outline">Named</Badge>
        <Badge variant="outline" uppercase>
          Optional
        </Badge>
        <Badge tone="danger" variant="tint" icon="not-readable">
          Not readable
        </Badge>
        <CountBadge count={1} label="Comment 1" />
        <CountBadge count={12} label="Comment 12" tone="marker" />
      </div>
      <div className="gallery__row">
        <StatusPill status="active">Active</StatusPill>
        <StatusPill status="pending">Created, setup link not used</StatusPill>
        <StatusPill status="disabled">Disabled. Sessions revoked, work kept.</StatusPill>
      </div>
    </div>
  );
}

function TabStrips() {
  const [panel, setPanel] = useState<'evidence' | 'comments'>('evidence');
  const [view, setView] = useState<'side' | 'inline'>('side');
  return (
    <div className="gallery__grid">
      <div className="card gallery__clip">
        <Tabs
          label="Side panel"
          value={panel}
          onChange={setPanel}
          tabs={[
            { id: 'evidence', label: 'Evidence', panel: <p className="gallery__pad">Selected claim</p> },
            { id: 'comments', label: 'Comments · 3', panel: <p className="gallery__pad">Pending</p> },
          ]}
        />
      </div>
      <Tabs
        label="Diff view"
        variant="pill"
        value={view}
        onChange={setView}
        tabs={[
          { id: 'side', label: 'Side by side', panel: <p className="gallery__pad">Two columns</p> },
          { id: 'inline', label: 'Inline', panel: <p className="gallery__pad">One column</p> },
        ]}
      />
      <NavTabs
        label="Gallery pages"
        variant="menu"
        items={[
          { to: '/_ui', label: 'Model connection' },
          { to: '/settings/password', label: 'Password' },
          { to: '/settings/sessions', label: 'Active sessions' },
        ]}
      />
    </div>
  );
}

function Accounts() {
  return (
    <Table caption="Accounts">
      <thead>
        <tr>
          <th>Person</th>
          <th>Role</th>
          <th>Status</th>
          <th data-align="end">Actions</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>
            <strong>Admin</strong> <span className="muted">(you)</span>
            <div className="mono muted">admin</div>
          </td>
          <td>Administrator</td>
          <td>
            <StatusPill status="active">Active</StatusPill>
          </td>
          <td data-align="end" className="muted">
            Change your password under Password
          </td>
        </tr>
        <tr>
          <td>
            <strong>Writer Two</strong>
            <div className="mono muted">writer2</div>
          </td>
          <td>User</td>
          <td>
            <StatusPill status="active">Active</StatusPill>
          </td>
          <td>
            <div className="gallery__row gallery__row--end">
              <Button>Reset password</Button>
              <Button>Disable</Button>
            </div>
          </td>
        </tr>
        <tr data-muted>
          <td>
            <strong>Writer</strong>
            <div className="mono muted">writer</div>
          </td>
          <td>User</td>
          <td>
            <StatusPill status="pending">Created, setup link not used</StatusPill>
          </td>
          <td>
            <div className="gallery__row gallery__row--end">
              <Button>New setup link</Button>
              <Button>Disable</Button>
            </div>
          </td>
        </tr>
      </tbody>
    </Table>
  );
}

function Prose() {
  return (
    <article className="prose prose-sheet gallery__sheet">
      <h1>Notes on a failed retrieval eval</h1>
      <p>
        We moved the retrieval suite to the new index last week.{' '}
        <ClaimMark state="evidence" selected>
          6 of 10 tests passed
        </ClaimMark>
        . I read that as a decent first result and moved on.
      </p>
      <p>
        <ClaimMark state="evidence">
          The four failures were Q3, Q5, Q8 and Q9, and all four are multi-hop questions
        </ClaimMark>
        . <ClaimMark state="contradicted">The reranker was switched off for this run</ClaimMark>, so I
        assumed the gap would close once it came back.
      </p>
      <p>
        For comparison,{' '}
        <ClaimMark state="recheck">the old index passed 8 of 10 on the same suite</ClaimMark>.{' '}
        <ClaimMark state="unsupported">Latency stayed under 200 ms at the 95th percentile</ClaimMark>, so
        speed was never the problem.
      </p>
      <h2>What went wrong</h2>
      <p>
        <span className="comment-mark">A pass rate treats every question as equal. Ours are not.</span>{' '}
        <CountBadge count={3} label="Comment 3" />{' '}
        <ClaimMark state="unchecked">Each chunk was 512 tokens with no overlap</ClaimMark>, and{' '}
        <span className="selection-mark">a multi-hop answer usually sits across two chunks</span>.
      </p>
      <p>
        <del>A pass rate treats every question as equal. Ours are not.</del>{' '}
        <ins>Q5 shows the problem: it is a multi-hop question, and it failed.</ins>
      </p>
      <p>
        {CLAIM_STATE_ORDER.map((state) => (
          <span key={state}>
            <ClaimMark state={state} selected>
              {CLAIM_STATES[state].label}, selected
            </ClaimMark>{' '}
          </span>
        ))}
      </p>
    </article>
  );
}

function SampleDialog() {
  const [open, setOpen] = useState(false);
  const [passage, setPassage] = useState<'csv' | 'pdf'>('csv');
  return (
    <>
      <Button onClick={() => setOpen(true)}>Open dialog</Button>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title="Attach evidence"
        footer={
          <>
            <Button size="xl" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button size="xl" variant="primary" onClick={() => setOpen(false)}>
              Attach and recheck
            </Button>
          </>
        }
      >
        <div className="dialog-quote">
          <p className="dialog-quote__text">Latency stayed under 200 ms at the 95th percentile</p>
          <ClaimBadge state="unsupported">
            Potentially unsupported: no passage found at the last check
          </ClaimBadge>
        </div>
        <TextField label="Find a passage in your sources" type="search" placeholder="latency" />
        <RadioGroup
          legend="Passages that mention it"
          variant="card"
          value={passage}
          onChange={setPassage}
          options={[
            { value: 'csv', label: <strong className="mono">retrieval-results.csv · summary row</strong> },
            { value: 'pdf', label: <strong className="mono">design-doc-v3.pdf · page 9</strong> },
          ]}
        />
        <p className="muted">
          Attaching links the passage to the sentence. It does not mark the claim as supported.
        </p>
      </Dialog>
    </>
  );
}

export default function UiGallery() {
  return (
    <div className="gallery">
      <h1 className="page-title">UI gallery</h1>
      <Group title="Header">
        <Headers />
      </Group>
      <Group title="Buttons">
        <Buttons />
      </Group>
      <Group title="Fields">
        <Fields />
      </Group>
      <Group title="Checkboxes and radios">
        <Choices />
      </Group>
      <Group title="Banners">
        <Banners />
      </Group>
      <Group title="Badges and status">
        <Badges />
      </Group>
      <Group title="Tabs">
        <TabStrips />
      </Group>
      <Group title="Menu">
        <div className="gallery__row">
          <Menu
            label="More actions for eval-run-notes.md"
            items={[
              { id: 'rename', label: 'Rename', onSelect: () => undefined },
              { id: 'replace', label: 'Replace file', onSelect: () => undefined },
              { id: 'remove', label: 'Remove', onSelect: () => undefined, danger: true },
            ]}
          />
        </div>
      </Group>
      <Group title="Table">
        <Accounts />
      </Group>
      <Group title="Claim states, comments and changes on prose">
        <Prose />
      </Group>
      <Group title="Dialog">
        <div className="gallery__row">
          <SampleDialog />
        </div>
      </Group>
      <Group title="Spinner and empty state">
        <div className="gallery__row">
          <Spinner />
          <Spinner label="Extracting text, page 12 of 31" showLabel />
        </div>
        <EmptyState
          icon="upload"
          title="No sources yet"
          description="Upload a file or paste text. Starting a project needs no model."
          action={<Button variant="primary">Add a source</Button>}
        />
      </Group>
      <Group title="Disclosure and section">
        <Disclosure summary="History" defaultOpen>
          rev 14 · Checked: supported
        </Disclosure>
        <Section title="Sources" note="5" open>
          eval-run-notes.md, retrieval-results.csv
        </Section>
      </Group>
      <Group title="Icons">
        <div className="gallery__row">
          <LogoMark />
          <LogoMark size={26} />
          {ICON_NAMES.map((name) => (
            <span key={name} className="gallery__icon">
              <Icon name={name} size={name.startsWith('dot-') ? 10 : 20} />
              <span className="mono muted">{name}</span>
            </span>
          ))}
        </div>
      </Group>
    </div>
  );
}
