/** Claims, evidence and the claim list as the backend answers with them. */
import { vi } from 'vitest';

import type { Claim, ClaimCounts, ClaimDetail, ClaimEvent, Evidence, ProjectClaims } from '@/api/claims';
import type { ApplyClaimsResult, ClaimPlacement, DocumentJSON, EditorHandle } from '@/editor';
import type { ProjectClaimsState } from '@/screens/editor/claims/useProjectClaims';
import { waitingForCheck } from '@/screens/editor/claims/waitingForCheck';
import type { DocumentSaving } from '@/screens/editor/useDocumentSaving';

const MOMENT = '2026-03-01T10:00:00Z';

export function evidence(overrides: Partial<Evidence> = {}): Evidence {
  return {
    id: 'e-1',
    source: { id: 's-1', name: 'eval-run-notes.md' },
    source_revision_ordinal: 1,
    segment_ordinal: 0,
    locator: { line_start: 3, line_end: 3 },
    locator_kind: 'line',
    segment_text: 'Suite: retrieval-v2. 6 of 10 tests passed.',
    quote: '6 of 10 tests passed',
    note: null,
    stance: 'supports',
    attached_by: 'model',
    stale: false,
    created_at: MOMENT,
    ...overrides,
  };
}

export function claim(overrides: Partial<Claim> = {}): Claim {
  return {
    id: 'c-1',
    text: '6 of 10 tests passed',
    state: 'unchecked',
    kind: 'factual',
    origin: 'author',
    reason: null,
    attached: true,
    pending_anchor: null,
    checked_at: null,
    checked_revision_ordinal: null,
    checked_by: null,
    resolution: null,
    evidence: [],
    updated_at: MOMENT,
    ...overrides,
  };
}

export function claimEvent(overrides: Partial<ClaimEvent> = {}): ClaimEvent {
  return {
    sequence: 1,
    kind: 'created',
    revision_ordinal: 3,
    actor: 'author',
    summary: 'Marked as a claim.',
    created_at: MOMENT,
    ...overrides,
  };
}

export function detail(of: Claim, events: ClaimEvent[] = [claimEvent()]): ClaimDetail {
  return { ...of, events };
}

const NO_COUNTS: ClaimCounts = {
  unchecked: 0,
  evidence_linked: 0,
  needs_rechecking: 0,
  unsupported: 0,
  contradicted: 0,
  resolved: 0,
};

/** The list the server sends for these claims: the counts follow from them. */
export function claimList(claims: Claim[], extra: Partial<Omit<ProjectClaims, 'claims'>> = {}): ProjectClaims {
  const counts = { ...NO_COUNTS };
  for (const { state } of claims) counts[state] += 1;
  return { counts, claims, pending: [], check: { running_job_id: null, last: null }, ...extra };
}

/** The saving hook's answer for an article that is in the given state, with every action a spy. */
export function fakeSaving(overrides: Partial<DocumentSaving> = {}): DocumentSaving {
  return {
    status: 'saved',
    revision: 3,
    problem: null,
    conflictRevision: null,
    title: 'Chunk overlap, a first look',
    backupFailed: false,
    change: vi.fn(),
    saveNow: vi.fn(),
    retryNow: vi.fn(),
    keepMine: vi.fn(),
    adopt: vi.fn(),
    saveBeforeLeaving: vi.fn(() => Promise.resolve()),
    setAside: vi.fn(() => null),
    recover: vi.fn(),
    retitle: vi.fn(),
    discardRecovered: vi.fn(),
    now: vi.fn(() => ({ status: 'saved' as const, revision: 3, problem: null, conflictRevision: null, title: 'Chunk overlap, a first look', backupFailed: false })),
    ...overrides,
  };
}

/** The part of the editor's handle the claims use, as spies over a document. */
export function fakeEditor(document: DocumentJSON, applied: Partial<ApplyClaimsResult> = {}) {
  const handle = {
    getDocument: vi.fn(() => document),
    applyClaims: vi.fn((placements: readonly ClaimPlacement[]) => ({
      applied: placements.map(({ claimId }) => claimId),
      stale: [],
      ...applied,
    })),
    removeAnnotation: vi.fn(() => true),
    scrollToAnnotation: vi.fn(() => true),
    focus: vi.fn(),
  };
  return { handle, ref: { current: handle as unknown as EditorHandle } };
}

/**
 * What the claims hook gives the screen, for components that are shown without it:
 * the counts and the lookup follow from `claims`, and every action is a spy.
 */
export function claimsState(claims: Claim[] = [], overrides: Partial<ProjectClaimsState> = {}): ProjectClaimsState {
  const byId = new Map(claims.map((each) => [each.id, each]));
  const selectedId = overrides.selectedId ?? null;
  return {
    loaded: true,
    loadFailed: false,
    reload: vi.fn(),
    saving: fakeSaving(),
    claims,
    counts: claimList(claims).counts,
    byId,
    claimStates: {},
    check: { running: false, progress: null, last: null, error: null, waitUntil: null },
    checkJobId: null,
    connection: 'present',
    markConnectionMissing: vi.fn(),
    draftSources: new Set(),
    hasReadySource: true,
    canCheck: true,
    notice: null,
    waiting: waitingForCheck(claims, true, null),
    selectedId,
    selected: selectedId === null ? null : (byId.get(selectedId) ?? null),
    select: vi.fn(),
    jumpTo: vi.fn(),
    checkNow: vi.fn(() => Promise.resolve()),
    recheck: vi.fn(() => Promise.resolve()),
    attach: vi.fn(() => Promise.resolve()),
    removeLink: vi.fn(() => Promise.resolve()),
    resolve: vi.fn(() => Promise.resolve()),
    reopen: vi.fn(() => Promise.resolve()),
    unmark: vi.fn(),
    ...overrides,
  };
}
